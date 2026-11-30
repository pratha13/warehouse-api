# Warehouse API (Django REST Framework)

Backend for the warehouse management take-home. UI repo (with DESIGN.md, AI_USAGE.md, Playwright tests): **<UI_REPO_URL>**.

**Python 3.12** (3.11+ should work) · Django 5.2 · DRF 3.16 · SQLite locally, Postgres when `DATABASE_URL` is set.

## Run locally

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt

# choose disposable demo passwords (12-128 chars, no spaces, different per account)
export EVAL_ADMIN_PASSWORD=... EVAL_AUDITOR_PASSWORD=... EVAL_TECHNICIAN_PASSWORD=...
export SQLITE_PATH=./db.sqlite3                      # optional, defaults to ./db.sqlite3
export CORS_ALLOWED_ORIGINS=http://127.0.0.1:3000    # the UI origin

python manage.py migrate --noinput
python manage.py seed_demo                           # idempotent
python manage.py runserver 127.0.0.1:8000 --noreload
python manage.py test                                # 11 API tests
```

`GET /health/` is the unauthenticated readiness probe (checks the DB). `evaluation.json` wires `seed_demo`, CORS and the ready path for the evaluator.

## Environment variables
| Name | Purpose |
|---|---|
| `SQLITE_PATH` | SQLite file (default `./db.sqlite3`) |
| `DATABASE_URL` | Postgres URL for hosted use; overrides SQLite |
| `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS` | standard settings |
| `WAREHOUSE_TIME_ZONE` | zone used to bucket "daily" occupancy (default UTC) |
| `LOGIN_THROTTLE_RATE` | login rate limit per IP (default `60/min`) |
| `EVAL_{ADMIN,AUDITOR,TECHNICIAN}_{USERNAME,PASSWORD}` | demo accounts read by `seed_demo`. Username defaults to `demo_admin` / `demo_auditor` / `demo_technician`; an account with no password is skipped |

## Seeding (`seed_demo`)
Creates or updates the 3 demo users (role/active/password re-applied, never duplicated), ensures the 25 locations + shuttle exist, inserts 6 fixed sample history days, and — **only on a warehouse that has never held a pallet** — 14 sample pallets. Re-running never touches other data.
Destructive option, SQLite only, must name the exact DB file: `python manage.py seed_demo --reset-warehouse --confirm-sqlite-path /abs/path/to/file.sqlite3` (deletes pallets, events, snapshots; keeps users).

## API summary
All JSON, `Authorization: Token <key>`. Errors: `{"detail", "code", "errors"?}`.

| Route | Roles |
|---|---|
| `POST /api/auth/login/`, `POST /api/auth/logout/`, `GET /api/auth/me/` | any / authenticated |
| `GET /api/warehouse/` (grid + pallet details + counts), `GET /api/shuttle/` | all |
| `POST /api/warehouse/load/`, `POST /api/locations/<code>/unload/` | technician, admin |
| `GET /api/dashboard/` | auditor, admin |
| `GET/POST /api/users/`, `PATCH/DELETE /api/users/<id>/` | admin |

## Hosted deployment notes
Deployed on <PROVIDER>: gunicorn (`config.wsgi`), Postgres via `DATABASE_URL` (the only material difference from local: the partial unique indexes and row locks run on Postgres instead of SQLite). `build.sh` runs migrate + seed on each deploy. Free web services sleep when idle, so the first request after a pause can take ~30-60 s. Set `DJANGO_DEBUG=0`, a real `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, and `CORS_ALLOWED_ORIGINS=<hosted UI origin>`.
