#!/usr/bin/env sh
set -eu

if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
  echo "Running Alembic migrations..."
  alembic upgrade head
fi

if [ "${RUN_SEED:-true}" = "true" ]; then
  echo "Running idempotent RBAC & template seed..."
  python -m app.core.seed
fi

exec "$@"

