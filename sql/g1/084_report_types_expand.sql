-- F2-09: Expande tipos de relatório no CHECK constraint
-- Adiciona: inventory_report, security_report, synthetic_report,
--           uptime_report, capacity_report, patch_report, audit_summary

ALTER TABLE g1.report_template
    DROP CONSTRAINT IF EXISTS report_template_report_type_check;

ALTER TABLE g1.report_template
    ADD CONSTRAINT report_template_report_type_check
        CHECK (report_type IN (
            'alert_summary',
            'sla_summary',
            'incident_summary',
            'inventory_report',
            'security_report',
            'synthetic_report',
            'uptime_report',
            'capacity_report',
            'patch_report',
            'audit_summary'
        ));
