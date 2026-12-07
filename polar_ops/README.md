# POLAR OPS — Digital Platform for Remote Management of Indian Antarctic Research Stations

Academic Django prototype implementing the **POLAR OPS** Software Requirements Specification (Course `INT253`).  
Designed for station-level operational coordination across **Maitri** (Schirmacher Oasis) and **Bharati** (Larsemann Hills), supporting low-bandwidth workflows, role-based access control, station scoping, transactional inventory tracking, immutable critical incident logs, telemetry freshness/sample tagging, offline sync staging, secure documents, and CSV/PDF reporting.

> **Operational & Academic Disclaimer:** All sample readings, telemetry, and expedition personnel records in this prototype are fictional. POLAR OPS is an academic coordination prototype and does **not** replace official NCPOR emergency, safety, or satellite communication procedures.

---

## Project Structure

```
polar_ops/
├── manage.py
├── config/                  # Django settings, URLs, WSGI, ASGI
├── apps/
│   ├── accounts/            # Custom User, RBAC permissions, AuditEvent, Notifications, SystemSetting
│   ├── stations/            # Station directory, status, and low-bandwidth operations dashboard
│   ├── personnel/           # Expedition roster and duty/shift assignments
│   ├── operations/          # Operational/maintenance tasks, research requests, shift logs
│   ├── assets/              # Equipment register and inspection history
│   ├── inventory/           # Stock items, atomic ledger movements, threshold alerts, replenishments
│   ├── incidents/           # Incident reporting, escalation rules, immutable updates
│   ├── telemetry/           # Telemetry readings, stale/sample indicators, API ingest, offline sync queue
│   ├── documents/           # Access-controlled document repository
│   └── reports/             # Date/station-filtered operational summaries, CSV/PDF export, audit log
├── templates/               # Low-bandwidth HTML templates
├── static/                  # Minimal self-contained CSS & JS
├── media/                   # Protected file uploads (development only)
├── tests/                   # SRS acceptance test suite (TC-01 through TC-14)
└── requirements.txt
```

---

## Quick Start (Local Academic Demo)

1. **Install dependencies** (Django 5.2+):
   ```bash
   cd polar_ops
   pip install -r requirements.txt
   ```
   *(Note: Local development defaults to SQLite; `psycopg` is used when `DB_ENGINE=postgresql`.)*

2. **Apply database migrations**:
   ```bash
   python3 manage.py migrate
   ```

3. **Seed fictional demonstration data**:
   ```bash
   python3 manage.py seed_polar_ops
   ```

4. **Start the development server**:
   ```bash
   python3 manage.py runserver
   ```
   Open `http://127.0.0.1:8000/` in your browser.

---

## Fictional Demo Accounts & Roles

All seeded accounts share the demo password **`PolarOps@123`**:

| Username | Role | Station Scope | Timezone |
| :--- | :--- | :--- | :--- |
| `hq_admin` | HQ Administrator | Global (All Stations) | `Asia/Kolkata` |
| `maitri_manager` | Station Manager | Maitri (`MAI`) | `Antarctica/Troll` |
| `bharati_manager` | Station Manager | Bharati (`BHA`) | `Antarctica/Mawson` |
| `maitri_engineer` | Engineer / Technician | Maitri (`MAI`) | `Antarctica/Troll` |
| `maitri_researcher` | Researcher | Maitri (`MAI`) | `UTC` |
| `maitri_logistics` | Logistics Officer | Maitri (`MAI`) | `Antarctica/Troll` |
| `auditor` | Auditor / Viewer (Read-Only) | Global (All Stations) | `Asia/Kolkata` |

---

## Production Deployment (Docker, Render & Cloud)

### Option 1: Docker Compose (Django ASGI + PostgreSQL + Redis)
```bash
cd polar_ops
docker compose up --build
```
This launches:
- **PostgreSQL 16** (`db`)
- **Redis 7** (`redis` for multi-worker Django Channels WebSockets)
- **Daphne ASGI Server** (`web` on port `8000` serving HTTP + `/ws/stations/<code>/` WebSockets + WhiteNoise static assets)

### Option 2: One-Click Render Blueprint
This repository includes [`render.yaml`](../render.yaml), [`Dockerfile`](Dockerfile), [`Procfile`](Procfile), and [`entrypoint.sh`](entrypoint.sh), plus a `/healthz/` readiness endpoint:
1. Push the repository to GitHub (GitHub Actions CI in `.github/workflows/ci.yml` runs checks & all tests automatically).
2. In **Render**, choose **New + -> Blueprint** and select the repo — Render provisions PostgreSQL, sets `DATABASE_URL`, runs migrations, seeds the academic demo dataset, and boots `daphne`.

---

## REST API v1 & Real-Time WebSockets
- **Interactive API Explorer**: `/api/docs/`
- **Healthcheck Probe**: `GET /healthz/`
- **JSON Endpoints (RBAC + Station-Scoped)**:
  - `GET /api/v1/stations/`
  - `GET /api/v1/stations/<code>/summary/` (includes Fuel Autonomy, Solar Daylight Regime & EVA Wind-Chill Index)
  - `GET /api/v1/tasks/`, `GET /api/v1/inventory/`, `GET /api/v1/incidents/`, `GET /api/v1/telemetry/`
  - `POST /telemetry/api/ingest/` & `POST /telemetry/api/sync/`
- **WebSocket Live Stream**: `ws://<host>/ws/stations/MAI/` (streams critical incident alerts & simulated IoT sensor bursts in real time when running under ASGI/Daphne).

---

## Configuration (Production / PostgreSQL)

Set environment variables before running in production (Section 7.2):

- `DJANGO_SECRET_KEY`: Strong random secret key
- `DJANGO_DEBUG`: `False`
- `DJANGO_ALLOWED_HOSTS`: Comma-separated hostnames
- `USE_HTTPS`: `True` (enables SSL redirect, secure cookies, HSTS)
- `DB_ENGINE`: `postgresql`
- `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`
- `TELEMETRY_INGEST_TOKEN`: Shared token for `/telemetry/api/ingest/` (`X-Telemetry-Token` header)
- `TELEMETRY_STALE_HOURS`: Default `6`

Run Django deployment checks:
```bash
python3 manage.py check --deploy
```

---

## Running Automated Tests

Execute the SRS acceptance test suite (`TC-01` through `TC-14` plus scoping & workflow tests):

```bash
python3 manage.py test tests
```

---

## Backup & Restore Procedures (TC-14)

### SQLite / Logical JSON Backup (Academic Demo)
```bash
# Create backup
python3 manage.py dumpdata --natural-foreign --natural-primary -e contenttypes -e auth.Permission --indent 2 > backup_polar_ops.json

# Restore into a fresh database
python3 manage.py migrate
python3 manage.py loaddata backup_polar_ops.json
```

### PostgreSQL Production Backup
```bash
pg_dump -Fc -U "$DB_USER" -h "$DB_HOST" "$DB_NAME" > polar_ops_$(date +%F).dump
pg_restore -U "$DB_USER" -h "$DB_HOST" -d "$DB_NAME" --clean --if-exists polar_ops_YYYY-MM-DD.dump
```
