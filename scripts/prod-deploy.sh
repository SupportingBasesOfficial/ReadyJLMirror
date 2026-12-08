#!/usr/bin/env bash
# prod-deploy.sh — deploy seguro para produção
# Fluxo: stop worker → build → migrate → start api + worker
# Uso: cd /opt/argos && bash scripts/prod-deploy.sh
set -euo pipefail

COMPOSE="docker compose -f docker-compose.yml -f docker-compose.prod.yml"

step() { echo ""; echo "=== [$1/$2] $3 ==="; }

step 1 4 "Parando worker (libera locks do banco)"
$COMPOSE stop worker 2>/dev/null || true

step 2 4 "Build da imagem (migrate)"
$COMPOSE build migrate

step 3 4 "Rodando migrations"
$COMPOSE up migrate

# Detecta exit code do container de migrate
MIGRATE_EXIT=$($COMPOSE ps -a migrate --format json 2>/dev/null \
    | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('ExitCode', d[0].get('ExitCode', 1) if isinstance(d,list) else 1))" 2>/dev/null || echo "1")

if [ "$MIGRATE_EXIT" != "0" ]; then
    echo ""
    echo "ERRO: migrate saiu com código $MIGRATE_EXIT. Abortando — API e worker NÃO foram reiniciados."
    echo "Veja os logs: $COMPOSE logs migrate"
    exit 1
fi

step 4 4 "Subindo API + Worker"
$COMPOSE up -d api worker

echo ""
echo "=== Deploy completo ==="
$COMPOSE ps
