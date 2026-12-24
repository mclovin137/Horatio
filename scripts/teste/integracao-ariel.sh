#!/usr/bin/env bash
# Testa o Horatio contra o Ariel de verdade. Precisa do repositório do Ariel com o jar pronto
# (`mvn -DskipTests package`), de PostgreSQL (variáveis PG* de um superusuário) e de RabbitMQ.
# O Ariel recria um banco próprio, `ariel_e2e`. Uso: integracao-ariel.sh <pasta do Ariel>
set -euo pipefail
ariel=$(cd "${1:?informe a pasta do Ariel}" && pwd)
cd "$(dirname "$0")/../../backend"
pasta=$(mktemp -d)
parar() { while read -r p; do kill -- -"$p" 2>/dev/null || true; done < "$pasta/pids"; }
trap parar EXIT
"$ariel/scripts/teste/subir.sh" "$pasta" --so-api
ARIEL_DE_TESTE_URL=${ARIEL_DE_TESTE_URL:-http://localhost:8080} uv run pytest -q tests/integracao/test_ariel_de_verdade.py
