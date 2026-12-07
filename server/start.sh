#!/bin/sh
# Container entry point. With DATABASE_URL set, bring the tables up to date first. If the database can't be
# reached (Hugging Face Spaces block port 5432), start anyway and keep runs in memory.
if [ -n "$DATABASE_URL" ] && ! timeout 45 alembic upgrade head 2>/tmp/alembic.log; then
  echo "demo: the database can't be reached or updated, so runs are kept in memory until the next restart" >&2
  unset DATABASE_URL
fi
# No access log: event stream URLs carry a token. One worker: the limits live in this process.
exec uvicorn server.app:create_app --factory --host 0.0.0.0 --port 7860 --no-access-log --timeout-graceful-shutdown 5
