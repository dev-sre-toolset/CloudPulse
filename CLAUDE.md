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

Celery Beat triggers ingestion tasks every 5 minutes. `ingest_all` iterates every **active CloudAccount** for the org; for each it mutates that account's mock-GCP project and ingests its compute/billing/security/… data, tagged with both `client_id` (the org) and `account_id` (the GCP project). Tasks call the **Mock GCP server** (`http://mock-gcp:8080`) via plain HTTP — there is no real GCP SDK. The mock server returns deterministic seeded data **per project** (each GCP project id gets a distinct-but-stable dataset; see Multi-Account below). The CCOA and SCA agents then run once org-wide and write recommendations back to PostgreSQL, stamping each with its source row's `account_id`. The Flask API serves this data to the frontend.

### Multi-Account

An organization (`Client`) owns one or more **`CloudAccount`** rows — one per GCP project, each carrying its own service-account JSON (stored plaintext as a config parameter). The first signup becomes the org admin (`auth.py register()`); the admin attaches accounts via `POST /v1/onboarding/accounts` (Admin page → "Cloud Accounts"). All data tables carry a nullable `account_id`.

Dashboards filter or aggregate via a global TopBar account selector: the frontend axios interceptor appends `?account_id=<id>` to dashboard/recommendations/query calls when a single account is selected; **omitting it (the "All accounts" view) returns the org-wide aggregate**. Backend endpoints apply this through the shared `api/_scope.py` `acc(query, Model)` helper, and the agents through their `_scope_account` method. Three demo accounts (`scaletech-prod`, `scaletech-staging`, `novaforge-prod`) are seeded so the selector is populated out of the box.

### Three AI Agents

- **CCOA** (`backend/app/agents/ccoa.py`) — Cost optimization. Uses Holt-Winters ARIMA for 12-month forecasting. Delegates to domain-specific check modules in `agents/checks/`. Constructed with `(client_id, account_id=None)`; `account_id=None` aggregates across accounts.
- **SCA** (`backend/app/agents/sca.py`) — Security & compliance. Computes an Infrastructure Reliability Score (IRS) from CIS benchmark findings. Same optional `account_id` scoping.
- **IIAA** (`backend/app/agents/iiaa.py`) — Natural language Q&A via Gemini 2.5. Builds a ~30KB JSON snapshot of infra state, caches it in Redis as a Gemini Context Cache (1-hour TTL). Subsequent chat queries reuse the cache, costing ~500 tokens instead of ~30K. Falls back to Ollama → rules-based if Gemini is unavailable.

### API Blueprints

Each role has its own blueprint with dedicated endpoints:
- `api/executive.py` — cost forecasts, savings treemap, regional efficiency
- `api/techlead.py` — IRS score, compliance trends, GPU heatmap
- `api/devops.py` — task inbox, resource scatter, storage/network views
- `api/query.py` — IIAA chat submission
- `api/onboarding.py` — cloud-account CRUD (`/v1/onboarding/accounts`) + reingest
- `api/recommendations.py`, `api/tasks_api.py`, `api/resources_api.py` — shared CRUD
- `api/_scope.py` — `account_id()` + `acc(query, Model)` per-account filter helper

### Frontend Routing

Role-based routing is enforced via `RoleRoute` in `App.jsx`. Each persona has its own page directory: `pages/Executive/`, `pages/TechLead/`, `pages/DevOps/`. State lives in Zustand (`store/index.js`): auth token, active role, persona preference, and the active cloud account (`activeAccountId`, default `all`).

## Critical Gotchas

**Ingestion iterates accounts, not clients.** `ingest_all` loops over each active `CloudAccount` for `CLIENT_ID = Config.DEFAULT_CLIENT_ID` (`00000000-0000-0000-0000-000000000001`). The schema is multi-tenant at the org level but only this one org is wired up; multi-org would mean iterating `Client` rows too.

**Uploaded service-account JSON selects the project but isn't authenticated against.** Each `CloudAccount.service_account_json` is stored and its `project_id` drives which mock-GCP project is ingested, but the mock server doesn't verify credentials — swapping `MOCK_GCP_BASE_URL` (and `_gcp`'s auth) for the real GCP API is the remaining step. Credentials are stored plaintext (encryption is a planned enhancement).

**Per-project mock data covers all services.** Each GCP project gets a distinct dataset by re-seeding the builders with `seed_for(project, base_seed)` — the headline collections (compute, billing, security in `server.py`) and the extended services (`mock-gcp/services/*`: Cloud SQL, BigQuery, Redis/Memcached, GKE, load balancers, network, storage) via the shared `services/common.py` `collection_for(...)` helper, cached per-project in `state_store`. The base project (`scaletech-prod`) keeps its original fixed-seed data unchanged. Collections with structurally-fixed counts keep the same shape across projects but distinct values (sizing/cost/utilization); rng-driven counts (e.g. Redis/Memcached) also differ.

**`MonitoringMetric` model exists but is unused.** Nothing writes to or reads from the `monitoring_metrics` table — it's a placeholder for a future real-time metrics feature.

**`GEMINI_API_KEY` is optional.** The app runs fully without it — IIAA falls back gracefully to rules-based responses. The AI chat is the main differentiator so get a key from Google AI Studio for any real demo.

**Mock GCP mutates state per project on each ingest cycle** via `POST /admin/mutate?project=<id>`, simulating infrastructure drift. This is intentional — the dashboard metrics change over time even with no user action.
