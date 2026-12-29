-- The escalation worker and alerting_eval insert notification intents as
-- jlmirror_worker, which only had SELECT. INSERT only: no UPDATE or DELETE.

BEGIN;

GRANT INSERT ON notification.notification_intent TO jlmirror_worker;

COMMIT;
