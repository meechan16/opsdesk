#!/bin/sh
set -e
python manage.py migrate --noinput
# Seed demo data on first start only (data persists across restarts).
python manage.py seed_demo --if-empty
exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3 --timeout 60 --access-logfile -
