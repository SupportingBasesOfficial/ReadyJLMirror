-- Migration 090: adiciona output_content a report_delivery
-- Permite recuperar o conteúdo do relatório gerado sem reprocessar.

ALTER TABLE g1.report_delivery
    ADD COLUMN IF NOT EXISTS output_content JSONB;

COMMENT ON COLUMN g1.report_delivery.output_content IS
    'Conteúdo estruturado do relatório (rows + metadados), gravado antes do envio';
