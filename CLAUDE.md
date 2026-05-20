# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Running the Project

```bash
# Start everything (first time)
cp .env.example .env
docker compose up --build -d

# Start without rebuilding
docker compose up -d

# Stop
docker compose down

# View logs
docker compose logs -f backend
docker compose logs -f celery-worker
```

**Current port mappings** (host ports remapped to avoid conflicts on this machine):

| Service   | Host Port |
|-----------|-----------|
| Frontend  | 3007      |
| Backend   | 5000      |
| Mock GCP  | 8080      |
| Postgres  | 5439      |
| Redis     | 6382      |

## Development Without Docker

```bash
# Backend (from /backend)
pip install -r requirements.txt
flask run --port 5000

# Mock GCP (from /mock-gcp)
python server.py  # runs on :8080

# Celery worker (from /backend)
celery -A celery_worker.celery worker --loglevel=info

# Celery beat scheduler (from /backend)
celery -A celery_worker.celery beat --loglevel=info

# Frontend (from /frontend)
npm install && npm run dev  # runs on :3000
```

## Demo Credentials

All seeded users share password `demo1234`:
- `admin@scaletech.xyz` — Admin
- `cfo@scaletech.xyz` — Executive
- `englead@scaletech.xyz` — Tech Lead
- `devops1@scaletech.xyz` — DevOps

## Architecture

**Multi-service stack:** React SPA → Flask API → PostgreSQL + Redis ← Celery workers → Mock GCP server

### Data Flow

Celery Beat triggers ingestion tasks every 5 minutes. Tasks call the **Mock GCP server** (`http://mock-gcp:8080`) via plain HTTP — there is no real GCP SDK. The mock server returns deterministic seeded data (14 months of billing, 120+ compute instances). Ingested data lands in PostgreSQL. The CCOA and SCA agents then run every 10 minutes and write recommendations back to PostgreSQL. The Flask API serves this data to the frontend.

### Three AI Agents

- **CCOA** (`backend/app/agents/ccoa.py`) — Cost optimization. Uses Holt-Winters ARIMA for 12-month forecasting. Delegates to domain-specific check modules in `agents/checks/`.
- **SCA** (`backend/app/agents/sca.py`) — Security & compliance. Computes an Infrastructure Reliability Score (IRS) from CIS benchmark findings.
- **IIAA** (`backend/app/agents/iiaa.py`) — Natural language Q&A via Gemini 2.5. Builds a ~30KB JSON snapshot of infra state, caches it in Redis as a Gemini Context Cache (1-hour TTL). Subsequent chat queries reuse the cache, costing ~500 tokens instead of ~30K. Falls back to Ollama → rules-based if Gemini is unavailable.

### API Blueprints

Each role has its own blueprint with dedicated endpoints:
- `api/executive.py` — cost forecasts, savings treemap, regional efficiency
- `api/techlead.py` — IRS score, compliance trends, GPU heatmap
- `api/devops.py` — task inbox, resource scatter, storage/network views
- `api/query.py` — IIAA chat submission
- `api/recommendations.py`, `api/tasks_api.py`, `api/resources_api.py` — shared CRUD

### Frontend Routing

Role-based routing is enforced via `RoleRoute` in `App.jsx`. Each persona has its own page directory: `pages/Executive/`, `pages/TechLead/`, `pages/DevOps/`. State lives in Zustand (`store/index.js`): auth token, active role, persona preference.

## Critical Gotchas

**All ingestion is hardcoded to one tenant.** `tasks.py` uses `CLIENT_ID = Config.DEFAULT_CLIENT_ID` (`00000000-0000-0000-0000-000000000001`). The DB schema is multi-tenant but none of the Celery tasks iterate over clients.

**GCP credentials uploaded at onboarding are never used.** The `POST /v1/onboarding/credentials` endpoint stores the JSON but ingestion always points at the mock server regardless.

**`MonitoringMetric` model exists but is unused.** Nothing writes to or reads from the `monitoring_metrics` table — it's a placeholder for a future real-time metrics feature.

**`GEMINI_API_KEY` is optional.** The app runs fully without it — IIAA falls back gracefully to rules-based responses. The AI chat is the main differentiator so get a key from Google AI Studio for any real demo.

**Mock GCP mutates state on each `ingest_all` run** via a `POST /admin/mutate` call, simulating infrastructure drift. This is intentional — the dashboard metrics change over time even with no user action.
