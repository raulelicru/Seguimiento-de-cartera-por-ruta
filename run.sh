#!/usr/bin/env bash
# Arranque local del tablero Streamlit. En producción, ver el README:
# servicio systemd + proxy con TLS + volumen cifrado para la base.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d .venv ]; then
  python3 -m venv .venv
  ./.venv/bin/pip install --upgrade pip >/dev/null
  ./.venv/bin/pip install -r requirements.txt
fi

[ -f .env ] && set -a && . ./.env && set +a

exec ./.venv/bin/streamlit run streamlit_app.py \
  --server.address "${APP_HOST:-127.0.0.1}" \
  --server.port "${APP_PORT:-8501}"
