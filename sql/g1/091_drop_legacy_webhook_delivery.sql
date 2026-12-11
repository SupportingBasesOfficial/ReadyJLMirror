-- Migration 091: remove tabela legada nunca usada
-- g1.legacy_webhook_delivery tem 0 linhas e nenhuma referencia no codigo.

DROP TABLE IF EXISTS g1.legacy_webhook_delivery;
