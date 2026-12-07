#!/bin/sh
# Container entry point. The port comes from $PORT (Render sets it), 7860 otherwise.
#
# With DATABASE_URL set, bring the tables up to date first. If that fails the page still starts, and the
# server refuses runs until it can read today's spend, so the daily limit can't be reset by a restart.
if [ -n "$DATABASE_URL" ]; then
  if timeout 180 alembic upgrade head 2>/tmp/alembic.log; then
    echo "demo: database ready"
  else
    # The error's type only: its message can hold connection details.
    echo "demo: database not ready: $(grep -oE '^[A-Za-z_.]+(Error|Timeout)' /tmp/alembic.log | tail -n 1)" >&2
  fi
fi
# No access log: event stream URLs carry a token. One worker: the limits live in this process.
exec uvicorn server.app:create_app --factory --host 0.0.0.0 --port "${PORT:-7860}" --no-access-log --timeout-graceful-shutdown 5
