-- F2-09: Adiciona 4 novos tipos de relatório ao CHECK constraint
-- inventory_report, security_report, synthetic_report, uptime_report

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
            'uptime_report'
        ));
