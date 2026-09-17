#!/bin/sh
set -eu

alembic upgrade head
PORT="${PORT:-5000}"
exec gunicorn wsgi:application --bind "0.0.0.0:${PORT}" --workers "${WEB_CONCURRENCY:-2}" --timeout 120
