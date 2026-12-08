# POLAR OPS — Digital Platform for Remote Management of Indian Antarctic Research Stations

[![CI](https://github.com/Vijetadangi/polar-ops/actions/workflows/ci.yml/badge.svg)](https://github.com/Vijetadangi/polar-ops/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.2-092E20?logo=django&logoColor=white)
![Channels](https://img.shields.io/badge/Django_Channels-ASGI_%2B_WebSockets-0284C7)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Production_Ready-336791?logo=postgresql&logoColor=white)
![PWA](https://img.shields.io/badge/Offline-PWA_%2B_IndexedDB-047857)

**POLAR OPS** is a centralized, low-bandwidth-conscious Django web & ASGI platform designed for remote operational coordination across India's Antarctic research stations — **Maitri** (*Schirmacher Oasis*) and **Bharati** (*Larsemann Hills*).

Built as a full-stack final-year engineering capstone following a formal Software Requirements Specification (SRS), it combines **6-role server-side RBAC**, **station-level data scoping**, **transactional inventory control**, **AI predictive maintenance**, **real-time WebSockets**, **REST API v1 with SHA-256 Bearer tokens**, **Antarctic solar & wind-chill calculations**, **an interactive Polar station map**, **a Digital Twin expedition simulator**, and **offline-first PWA synchronization**.

> **Operational & Academic Disclaimer:** All sample readings, simulated IoT packets, weather forecasts, and expedition personnel records in this prototype are fictional demonstration data. POLAR OPS is an academic coordination prototype and does **not** replace official NCPOR emergency, safety, or satellite communication procedures.

---

## Key Features

- **Role-Based Access Control (6 Roles) & Station Scoping**: `HQ Administrator`, `Station Manager`, `Engineer / Technician`, `Researcher`, `Logistics Officer`, and read-only `Auditor / Viewer` with server-side capability enforcement and per-user timezone localization (`UTC` storage → local display).
- **Command Center & Environmental Charts**: Real-time station KPIs, lightweight inline SVG area charts (temperature & generator power load), subsystem readiness meters, and recent activity feed.
- **Antarctic Solar Window & EVA Wind-Chill Physics**: Astronomical solar elevation / daylight regime (*Midnight Sun*, *Day/Night Cycle*, *Polar Night*), estimated Solar PV window, and NWS Wind-Chill ($T_{wc}$) frostbite hazard classification.
- **AI-Based Predictive Maintenance**: Linear regression slope & z-score anomaly detection on generator temperature, battery bank levels, and overdue asset inspections with risk & confidence scores and one-click maintenance task creation.
- **AI Operations Assistant (Chatbot + Floating Drawer)**: Natural-language operational query engine strictly scoped to the user's station and role permissions.
- **Interactive Antarctic Station Map**: Offline-ready SVG Polar Projection map plotting Maitri (`70.77°S, 11.73°E`) and Bharati (`69.41°S, 76.19°E`) with live weather, fuel autonomy, and alert inspectors.
- **Digital Twin Expedition & Resupply Simulator**: Interactive "What-If" simulator projecting fuel exhaustion dates, battery backup hours, and wind-chill advisories under cold snaps, generator derating, and resupply delays.
- **Atomic Inventory & Fuel Autonomy**: `transaction.atomic()` + `select_for_update()` ledger movements (`RECEIPT`, `ISSUE`, authorized `ADJUSTMENT`), negative-balance blocking, fuel days-remaining calculation, food/medical expiry watch, and low-stock notifications.
- **Immutable Incident & Audit Trails**: Auto-generated tracking IDs (`INC-MAI-0001`), automatic escalation for `HIGH`/`CRITICAL` severity, non-deletable critical incidents with append-only updates, and a paginated `AuditEvent` log.
- **Real-Time WebSockets & REST API v1**: Django Channels live alert stream (`/ws/stations/<code>/`), public `/healthz/` readiness probe, interactive `/api/docs/` explorer, and dual Session / SHA-256 hashed Bearer token (`Authorization: Bearer <token>`) API authentication.
- **Offline-First PWA & Synchronization**: Service Worker (`/sw.js`), Web App Manifest (`/manifest.json`), and browser `IndexedDB` queue syncing idempotently via `client_generated_id` deduplication.
- **Operational Reports**: Date-, station-, and module-filtered summaries with permission-checked **CSV** and **PDF** exports.

---

## System Architecture

```mermaid
flowchart LR
    U["HQ Admin / Station Teams / Auditors"] -->|HTTPS + CSRF / Session| D["Django 5.2 + Channels ASGI"]
    API["External Scripts & IoT Gateways"] -->|Bearer Token / X-Telemetry-Token| D
    PWA["Offline Browser PWA (IndexedDB)"] -->|Idempotent Sync| D

    subgraph Core["POLAR OPS Modular Core (10 Django Apps)"]
        D --> R["RBAC + Station Scope + Audit Layer"]
        R --> OPS["Personnel · Tasks · Assets · Inventory · Incidents"]
        R --> INT["AI Predictive Maint · Assistant · Polar Physics · Simulator"]
        R --> REP["Analytics · CSV/PDF Exports · REST API v1 · WebSockets"]
    end

    Core --> DB[("PostgreSQL / SQLite")]
    Core --> CH[("Redis / InMemory Channel Layer")]
    Core --> FS["Protected Document & Evidence Storage"]
```

---

## Repository Structure

```text
.
├── .github/workflows/ci.yml        # GitHub Actions CI (system checks, migrations, 23 tests)
├── render.yaml                     # One-click Render Blueprint (Web ASGI + PostgreSQL)
└── polar_ops/
    ├── manage.py
    ├── Dockerfile                  # Production Python 3.11 + Daphne ASGI container
    ├── docker-compose.yml          # Web + PostgreSQL 16 + Redis 7 stack
    ├── Procfile & entrypoint.sh
    ├── requirements.txt
    ├── config/                     # settings, urls, wsgi, asgi (HTTP + WebSockets)
    ├── apps/
    │   ├── accounts/               # Custom User, RBAC, ApiToken (SHA-256), AuditEvent, Notifications
    │   ├── stations/               # Command Center, Polar Map, Simulator, Assistant, Physics, REST API, WS
    │   ├── personnel/              # Expedition roster & duty/shift assignments
    │   ├── operations/             # Tasks, status transitions, overdue tracking, shift logs
    │   ├── assets/                 # Equipment register, inspections & AI Predictive Maintenance
    │   ├── inventory/              # Atomic stock ledger, fuel autonomy, expiry & replenishments
    │   ├── incidents/              # Incident escalation, non-deletable critical records & alerts
    │   ├── telemetry/              # IoT simulator, API ingest, stale/sample flags, IndexedDB sync
    │   ├── documents/              # Access-controlled document repository & safe upload checks
    │   └── reports/                # Analytics, Architecture/DFD diagrams, CSV/PDF exports, Audit log
    ├── templates/                  # Low-bandwidth HTML templates + 403/404/500 pages
    ├── static/                     # Self-contained CSS, JS & offline PWA client
    └── tests/                      # 23 automated acceptance, security, API & WebSocket tests
```

---

## Quick Start (Local Development)

```bash
cd polar_ops
pip install -r requirements.txt
python3 manage.py migrate
python3 manage.py seed_polar_ops
python3 manage.py runserver
```

Open **http://127.0.0.1:8000/** in your browser.

### Fictional Demo Accounts (`Password: PolarOps@123`)

| Username | Role | Station Scope | Timezone |
| :--- | :--- | :--- | :--- |
| `hq_admin` | HQ Administrator (also Django Admin) | Global (All Stations) | `Asia/Kolkata` |
| `maitri_manager` | Station Manager | Maitri (`MAI`) | `Antarctica/Troll` |
| `bharati_manager` | Station Manager | Bharati (`BHA`) | `Antarctica/Mawson` |
| `maitri_engineer` | Engineer / Technician | Maitri (`MAI`) | `Antarctica/Troll` |
| `maitri_researcher` | Researcher | Maitri (`MAI`) | `UTC` |
| `maitri_logistics` | Logistics Officer | Maitri (`MAI`) | `Antarctica/Troll` |
| `auditor` | Auditor / Viewer (Read-Only) | Global | `Asia/Kolkata` |

*(When `DJANGO_DEBUG=True`, a one-click demo role switcher appears on the login page and header; it is automatically disabled with HTTP `403` when `DJANGO_DEBUG=False`.)*

---

## REST API v1 & WebSockets

- **Interactive API Explorer**: `/api/docs/`
- **Healthcheck Probe**: `GET /healthz/`
- **Authenticated JSON Endpoints** (Session cookie or `Authorization: Bearer <token>` generated from `/accounts/profile/`):
  - `GET /api/v1/stations/`
  - `GET /api/v1/stations/<code>/summary/`
  - `GET /api/v1/tasks/`
  - `GET /api/v1/inventory/`
  - `GET /api/v1/incidents/`
  - `GET /api/v1/telemetry/`
  - `POST /telemetry/api/ingest/` (`X-Telemetry-Token` header)
  - `POST /telemetry/api/sync/` (idempotent offline batch sync)
- **WebSocket Stream**: `ws://<host>/ws/stations/<code>/`

---

## Deployment (Docker & Render)

### Docker Compose (PostgreSQL + Redis + Daphne ASGI)
```bash
cd polar_ops
docker compose up --build
```

### Render One-Click Blueprint
Connect this repository in Render (**New + → Blueprint**) — [`render.yaml`](render.yaml) automatically provisions a PostgreSQL database, sets `DATABASE_URL`, runs migrations & `seed_polar_ops`, collects static files via WhiteNoise, and starts `daphne`.

---

## Automated Testing

```bash
cd polar_ops
python3 manage.py check
python3 manage.py makemigrations --check --dry-run
python3 manage.py test tests -v 2
```

Includes **23 automated tests** covering SRS acceptance scenarios (`TC-01`–`TC-14`), RBAC & cross-station scoping, atomic inventory protection, AI predictive maintenance, AI assistant scoping, offline `IndexedDB` deduplication, SHA-256 Bearer API tokens, Digital Twin simulator, pagination, and async ASGI WebSocket delivery.
