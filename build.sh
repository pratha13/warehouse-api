#!/usr/bin/env bash
# Build step for hosted deployment (e.g. Render): install deps, migrate, seed demo data.
set -o errexit
pip install -r requirements.txt
python manage.py migrate --noinput
python manage.py seed_demo
