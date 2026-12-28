-- Fix CWE-284: SECURITY DEFINER functions in sql/alerting/003 and 004
-- had `SET search_path = alerting, pg_temp`, allowing a session to place
-- shadow objects in pg_temp before calling these functions.
-- Fix: replace pg_temp with pg_catalog as the leading schema; alerting and
-- g1 follow so internal table references resolve without full qualification.

BEGIN;

-- ─── G21 Alert Snooze ─────────────────────────────────────────────────────────

CREATE OR REPLACE FUNCTION alerting.g21_snooze_alert(
    p_tenant_id       TEXT,
    p_alert_id        TEXT,
    p_duration_minutes INT,
    p_snoozed_by      TEXT,
    p_reason          TEXT DEFAULT NULL
) RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, alerting, g1
AS $$
DECLARE
    v_expires_at TIMESTAMPTZ;
    v_id         TEXT;
BEGIN
    IF p_duration_minutes IS NULL OR p_duration_minutes <= 0 THEN
        RAISE EXCEPTION 'g21.invalid_duration: duration_minutes must be > 0';
    END IF;
    IF p_duration_minutes > 10080 THEN
        RAISE EXCEPTION 'g21.duration_too_long: max 10080 minutes (7 days)';
    END IF;

    UPDATE alerting.alert_snooze
       SET cancelled_at = now()
     WHERE alert_id     = p_alert_id
       AND tenant_id    = p_tenant_id
       AND cancelled_at IS NULL
       AND expires_at   > now();

    v_expires_at := now() + (p_duration_minutes || ' minutes')::interval;

    INSERT INTO alerting.alert_snooze
        (alert_id, tenant_id, expires_at, snoozed_by, reason)
    VALUES
        (p_alert_id, p_tenant_id, v_expires_at, p_snoozed_by, p_reason)
    RETURNING snooze_id INTO v_id;

    RETURN jsonb_build_object(
        'snooze_id',   v_id,
        'alert_id',    p_alert_id,
        'expires_at',  v_expires_at,
        'snoozed_by',  p_snoozed_by,
        'reason',      p_reason
    );
END;
$$;

REVOKE ALL ON FUNCTION alerting.g21_snooze_alert(TEXT,TEXT,INT,TEXT,TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION alerting.g21_snooze_alert(TEXT,TEXT,INT,TEXT,TEXT)
    TO jlmirror_g21_snooze_app_invoker;


CREATE OR REPLACE FUNCTION alerting.g21_unsnooze_alert(
    p_tenant_id TEXT,
    p_alert_id  TEXT,
    p_actor     TEXT
) RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, alerting, g1
AS $$
DECLARE v_id TEXT;
BEGIN
    UPDATE alerting.alert_snooze
       SET cancelled_at = now()
     WHERE alert_id     = p_alert_id
       AND tenant_id    = p_tenant_id
       AND cancelled_at IS NULL
       AND expires_at   > now()
    RETURNING snooze_id INTO v_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'g21.snooze_not_found: no active snooze for alert %', p_alert_id;
    END IF;

    RETURN jsonb_build_object('alert_id', p_alert_id, 'unsnoozed', true);
END;
$$;

REVOKE ALL ON FUNCTION alerting.g21_unsnooze_alert(TEXT,TEXT,TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION alerting.g21_unsnooze_alert(TEXT,TEXT,TEXT)
    TO jlmirror_g21_snooze_app_invoker;


CREATE OR REPLACE FUNCTION alerting.g21_is_snoozed(
    p_tenant_id TEXT,
    p_alert_id  TEXT
) RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, alerting, g1
AS $$
BEGIN
    RETURN EXISTS (
        SELECT 1
          FROM alerting.alert_snooze
         WHERE alert_id     = p_alert_id
           AND tenant_id    = p_tenant_id
           AND cancelled_at IS NULL
           AND expires_at   > now()
    );
END;
$$;

REVOKE ALL ON FUNCTION alerting.g21_is_snoozed(TEXT,TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION alerting.g21_is_snoozed(TEXT,TEXT)
    TO jlmirror_g21_snooze_app_invoker;
GRANT EXECUTE ON FUNCTION alerting.g21_is_snoozed(TEXT,TEXT)
    TO jlmirror_g21_snooze_worker_invoker;


-- ─── G23 Escalation Policies ──────────────────────────────────────────────────

CREATE OR REPLACE FUNCTION alerting.g23_create_policy(
    p_tenant_id   TEXT,
    p_name        TEXT,
    p_description TEXT DEFAULT NULL
) RETURNS JSONB
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, alerting, g1
AS $$
DECLARE v_id TEXT;
BEGIN
    IF trim(p_name) = '' OR p_name IS NULL THEN
        RAISE EXCEPTION 'g23.empty_name: name must not be empty';
    END IF;
    INSERT INTO alerting.escalation_policy (tenant_id, name, description)
    VALUES (p_tenant_id, p_name, p_description)
    RETURNING policy_id INTO v_id;
    RETURN jsonb_build_object('policy_id', v_id, 'name', p_name);
END;
$$;

REVOKE ALL ON FUNCTION alerting.g23_create_policy(TEXT,TEXT,TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION alerting.g23_create_policy(TEXT,TEXT,TEXT)
    TO jlmirror_g23_esc_app_invoker;


CREATE OR REPLACE FUNCTION alerting.g23_delete_policy(
    p_tenant_id TEXT,
    p_policy_id TEXT
) RETURNS JSONB
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, alerting, g1
AS $$
BEGIN
    UPDATE alerting.escalation_policy
       SET deleted_at = now()
     WHERE policy_id = p_policy_id AND tenant_id = p_tenant_id
       AND deleted_at IS NULL;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'g23.policy_not_found: %', p_policy_id;
    END IF;
    RETURN jsonb_build_object('policy_id', p_policy_id, 'deleted', true);
END;
$$;

REVOKE ALL ON FUNCTION alerting.g23_delete_policy(TEXT,TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION alerting.g23_delete_policy(TEXT,TEXT)
    TO jlmirror_g23_esc_app_invoker;


CREATE OR REPLACE FUNCTION alerting.g23_add_step(
    p_tenant_id     TEXT,
    p_policy_id     TEXT,
    p_step_number   INT,
    p_delay_minutes INT,
    p_channel_class TEXT,
    p_dest_ref      TEXT,
    p_payload_ref   TEXT DEFAULT 'alert_notification'
) RETURNS JSONB
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, alerting, g1
AS $$
DECLARE v_id TEXT;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM alerting.escalation_policy
                    WHERE policy_id = p_policy_id AND tenant_id = p_tenant_id
                      AND deleted_at IS NULL) THEN
        RAISE EXCEPTION 'g23.policy_not_found: %', p_policy_id;
    END IF;
    IF p_delay_minutes <= 0 THEN
        RAISE EXCEPTION 'g23.invalid_delay: delay_minutes must be > 0';
    END IF;
    IF p_channel_class NOT IN ('whatsapp_business@1','email_smtp@1','slack@1') THEN
        RAISE EXCEPTION 'g23.invalid_channel: %', p_channel_class;
    END IF;
    INSERT INTO alerting.escalation_step
        (tenant_id, policy_id, step_number, delay_minutes,
         channel_class, destination_ref, payload_ref)
    VALUES (p_tenant_id, p_policy_id, p_step_number, p_delay_minutes,
            p_channel_class, p_dest_ref, p_payload_ref)
    RETURNING step_id INTO v_id;
    RETURN jsonb_build_object(
        'step_id', v_id, 'policy_id', p_policy_id,
        'step_number', p_step_number, 'delay_minutes', p_delay_minutes);
END;
$$;

REVOKE ALL ON FUNCTION alerting.g23_add_step(TEXT,TEXT,INT,INT,TEXT,TEXT,TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION alerting.g23_add_step(TEXT,TEXT,INT,INT,TEXT,TEXT,TEXT)
    TO jlmirror_g23_esc_app_invoker;


CREATE OR REPLACE FUNCTION alerting.g23_delete_step(
    p_tenant_id   TEXT,
    p_policy_id   TEXT,
    p_step_number INT
) RETURNS JSONB
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, alerting, g1
AS $$
BEGIN
    DELETE FROM alerting.escalation_step
     WHERE policy_id = p_policy_id AND tenant_id = p_tenant_id
       AND step_number = p_step_number;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'g23.step_not_found: policy=% step=%',
            p_policy_id, p_step_number;
    END IF;
    RETURN jsonb_build_object('policy_id', p_policy_id,
                              'step_number', p_step_number, 'deleted', true);
END;
$$;

REVOKE ALL ON FUNCTION alerting.g23_delete_step(TEXT,TEXT,INT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION alerting.g23_delete_step(TEXT,TEXT,INT)
    TO jlmirror_g23_esc_app_invoker;


CREATE OR REPLACE FUNCTION alerting.g23_arm_alert(
    p_tenant_id TEXT,
    p_alert_id  TEXT,
    p_policy_id TEXT
) RETURNS JSONB
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, alerting, g1
AS $$
DECLARE v_id TEXT;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM alerting.alert
                    WHERE alert_id = p_alert_id AND tenant_id = p_tenant_id
                      AND lifecycle_state = 'active') THEN
        RAISE EXCEPTION 'g23.alert_not_active: %', p_alert_id;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM alerting.escalation_policy
                    WHERE policy_id = p_policy_id AND tenant_id = p_tenant_id
                      AND deleted_at IS NULL) THEN
        RAISE EXCEPTION 'g23.policy_not_found: %', p_policy_id;
    END IF;
    INSERT INTO alerting.alert_escalation
        (alert_id, tenant_id, policy_id)
    VALUES (p_alert_id, p_tenant_id, p_policy_id)
    ON CONFLICT (alert_id, tenant_id) DO UPDATE
        SET policy_id    = EXCLUDED.policy_id,
            current_step = 1,
            armed_at     = now(),
            last_fired_at = NULL,
            completed_at  = NULL
    RETURNING escalation_id INTO v_id;
    RETURN jsonb_build_object(
        'escalation_id', v_id,
        'alert_id', p_alert_id,
        'policy_id', p_policy_id);
END;
$$;

REVOKE ALL ON FUNCTION alerting.g23_arm_alert(TEXT,TEXT,TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION alerting.g23_arm_alert(TEXT,TEXT,TEXT)
    TO jlmirror_g23_esc_app_invoker;


CREATE OR REPLACE FUNCTION alerting.g23_disarm_alert(
    p_tenant_id TEXT,
    p_alert_id  TEXT
) RETURNS JSONB
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, alerting, g1
AS $$
BEGIN
    UPDATE alerting.alert_escalation
       SET completed_at = now()
     WHERE alert_id = p_alert_id AND tenant_id = p_tenant_id
       AND completed_at IS NULL;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'g23.escalation_not_found: %', p_alert_id;
    END IF;
    RETURN jsonb_build_object('alert_id', p_alert_id, 'disarmed', true);
END;
$$;

REVOKE ALL ON FUNCTION alerting.g23_disarm_alert(TEXT,TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION alerting.g23_disarm_alert(TEXT,TEXT)
    TO jlmirror_g23_esc_app_invoker;


CREATE OR REPLACE FUNCTION alerting.g23_advance_step(
    p_tenant_id   TEXT,
    p_alert_id    TEXT,
    p_fired_step  INT
) RETURNS JSONB
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, alerting, g1
AS $$
DECLARE
    v_next_step INT;
    v_policy_id TEXT;
BEGIN
    SELECT policy_id INTO v_policy_id
      FROM alerting.alert_escalation
     WHERE alert_id = p_alert_id AND tenant_id = p_tenant_id
       AND completed_at IS NULL;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'g23.escalation_not_found: %', p_alert_id;
    END IF;

    v_next_step := p_fired_step + 1;

    IF EXISTS (SELECT 1 FROM alerting.escalation_step
                WHERE policy_id = v_policy_id AND tenant_id = p_tenant_id
                  AND step_number = v_next_step) THEN
        UPDATE alerting.alert_escalation
           SET current_step = v_next_step,
               last_fired_at = now()
         WHERE alert_id = p_alert_id AND tenant_id = p_tenant_id;
        RETURN jsonb_build_object('alert_id', p_alert_id,
                                  'next_step', v_next_step,
                                  'completed', false);
    ELSE
        UPDATE alerting.alert_escalation
           SET last_fired_at = now(),
               completed_at  = now()
         WHERE alert_id = p_alert_id AND tenant_id = p_tenant_id;
        RETURN jsonb_build_object('alert_id', p_alert_id,
                                  'completed', true);
    END IF;
END;
$$;

REVOKE ALL ON FUNCTION alerting.g23_advance_step(TEXT,TEXT,INT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION alerting.g23_advance_step(TEXT,TEXT,INT)
    TO jlmirror_g23_esc_worker_invoker;

COMMIT;
