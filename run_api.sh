#!/usr/bin/env bash
# Arranque de la API HTTP (opcional: para integraciones con otros sistemas).
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d .venv-api ]; then
  python3 -m venv .venv-api
  ./.venv-api/bin/pip install --upgrade pip >/dev/null
  ./.venv-api/bin/pip install -r requirements-api.txt
fi

[ -f .env ] && set -a && . ./.env && set +a

exec ./.venv-api/bin/uvicorn backend.app.main:app \
  --host "${APP_HOST:-127.0.0.1}" --port "${APP_PORT_API:-8000}"
