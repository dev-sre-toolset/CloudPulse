# CCO Platform — AI-Powered DevOps Assistant for Gaming

A full-stack AI-driven platform for NexGen Studios (gaming company) providing
cloud cost optimization, security monitoring, and infrastructure intelligence
across three personas: Executives, Tech Leads, and DevOps Engineers.

## Quick Start

### Prerequisites
- Docker & Docker Compose
- (Optional) Google Gemini API key for live AI responses

### 1. Configure environment

```bash
cp .env.example .env
# Edit .env and add your GEMINI_API_KEY (optional)
```

### 2. Start everything

```bash
docker compose up --build
```

| Service        | URL                          |
|----------------|------------------------------|
| Frontend (UI)  | http://localhost:3000        |
| Backend API    | http://localhost:5000        |
| Mock GCP API   | http://localhost:8080        |
| PostgreSQL     | localhost:5432               |
| Redis          | localhost:6379               |

### 3. Login

Open http://localhost:3000 and choose a persona:

| Persona        | Focus                                   |
|----------------|-----------------------------------------|
| C-Level Executive | Cost forecasting, ROI, regional spend |
| Tech Lead / SRE   | IRS score, Kanban, GPU heatmap        |
| DevOps Engineer   | Right-sizing, spot savings, sec fixes |

---

## Architecture

```
┌─────────────────────────────────────────────────────┐
│  React SPA (Vite + Tailwind + Recharts)             │  :3000
│  3 Dashboards + Floating Gemini Chat Assistant      │
└───────────────────┬─────────────────────────────────┘
                    │ REST /v1/*
┌───────────────────▼─────────────────────────────────┐
│  Python / Flask API                                 │  :5000
│  Blueprints: executive · techlead · devops          │
│  JWT Auth · CORS                                    │
└──────┬──────────────────┬────────────────────────────┘
       │ Celery tasks      │ SQL (SQLAlchemy)
┌──────▼───────┐   ┌──────▼──────────────────────────┐
│ Redis 7      │   │ PostgreSQL 15                   │
│ Broker +     │   │ Clients · Resources · Billing   │
│ Result cache │   │ Recommendations · SecurityChecks│
└──────────────┘   └─────────────────────────────────┘
       │
┌──────▼────────────────────────────────────────────┐
│  Celery Worker + Beat (scheduled ingestion)       │
│  ├─ ingest_compute   (every 5 min)               │
│  ├─ ingest_billing   (every 5 min)               │
│  ├─ ingest_security  (every 5 min)               │
│  ├─ run_ccoa         (every 10 min)              │
│  └─ run_sca          (every 10 min)              │
└──────────────────────────────────────────────────┘
       │ HTTP
┌──────▼────────────────────────────────────────────┐
│  Mock GCP Server (Flask)                         │  :8080
│  120+ compute instances · 14 months billing data │
│  Security findings · GPU instances · GKE clusters│
│  Deterministic seeded data (stable across restart)│
└──────────────────────────────────────────────────┘
```

## AI Stack

| Component        | Technology                       | Purpose                               |
|------------------|----------------------------------|---------------------------------------|
| CCOA Agent       | ARIMA (statsmodels)              | 12-month cost forecasting             |
| CCOA Agent       | Statistical thresholds           | Idle/oversized instance detection     |
| SCA Agent        | Rule-based engine                | CIS benchmark compliance scoring      |
| IIAA Agent       | **Google Gemini Pro**            | Natural language Q&A (context cached) |
| IIAA Agent       | Ollama (optional, llama3)        | Offline local LLM fallback            |
| IIAA Agent       | Rules-based fallback             | Always-on responses                   |

### Gemini Context Caching

The IIAA agent builds a JSON snapshot of the current infrastructure state
(resources, recommendations, security posture) and creates a **Gemini Context Cache**
that persists for 1 hour. All chat queries within that window share the cached
context, reducing latency and token costs significantly.

## Development (without Docker)

```bash
# Backend
cd backend
pip install -r requirements.txt
# Set env vars (see .env.example)
flask run --port 5000

# Mock GCP
cd mock-gcp
pip install -r requirements.txt
python server.py

# Celery worker
cd backend
celery -A celery_worker.celery worker --loglevel=info

# Frontend
cd frontend
npm install
npm run dev   # http://localhost:3000
```

## Environment Variables

| Variable                    | Default            | Description                    |
|-----------------------------|--------------------|-------------------------------|
| `GEMINI_API_KEY`            | (empty)            | Google AI Studio API key      |
| `ENABLE_LOCAL_LLM`          | false              | Enable Ollama LLM fallback    |
| `OLLAMA_BASE_URL`           | http://localhost:11434 | Ollama server URL         |
| `INGESTION_INTERVAL_SECONDS`| 300                | GCP data refresh interval     |
| `GEMINI_MODEL`              | gemini-1.5-pro     | Gemini model for IIAA         |
