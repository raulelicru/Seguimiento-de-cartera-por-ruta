#!/usr/bin/env bash
# Arranque local de la aplicacion. En produccion usar un servicio (systemd,
# contenedor) detras de un proxy con TLS. Ver README.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d .venv ]; then
  python3 -m venv .venv
  ./.venv/bin/pip install --upgrade pip >/dev/null
  ./.venv/bin/pip install -r requirements.txt
fi

[ -f .env ] && set -a && . ./.env && set +a

exec ./.venv/bin/uvicorn backend.app.main:app --host "${APP_HOST:-127.0.0.1}" --port "${APP_PORT:-8000}"
