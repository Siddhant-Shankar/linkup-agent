#!/bin/sh
# Container entry point. With DATABASE_URL set, bring the tables up to date first.
set -e
if [ -n "$DATABASE_URL" ]; then
  alembic upgrade head
fi
# No access log: event stream URLs carry a token. One worker: the limits live in this process.
exec uvicorn server.app:create_app --factory --host 0.0.0.0 --port 7860 --no-access-log --timeout-graceful-shutdown 5
