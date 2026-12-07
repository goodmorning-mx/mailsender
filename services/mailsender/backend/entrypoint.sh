#!/bin/sh
set -eu
alembic upgrade head
if [ "${MAILSENDER_PROCESS:-api}" = "worker" ]; then
  exec python -m app.worker
fi
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
