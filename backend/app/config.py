"""App configuration from environment variables."""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env", override=True)


class Config:
    SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "dev-secret-change-me")
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "postgresql+psycopg://cco:cco_secret@localhost:5432/cco_db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 300}

    CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "redis://:redis_secret@localhost:6379/0")
    CELERY_RESULT_BACKEND = os.environ.get("CELERY_RESULT_BACKEND", "redis://:redis_secret@localhost:6379/1")
    REDIS_URL = os.environ.get("REDIS_URL", "redis://:redis_secret@localhost:6379/0")

    MOCK_GCP_BASE_URL = os.environ.get("MOCK_GCP_BASE_URL", "http://localhost:8080")
    GCP_PROJECT_ID = os.environ.get("GCP_PROJECT_ID", "scaletech-prod")
    GCP_BILLING_ACCOUNT = os.environ.get("GCP_BILLING_ACCOUNT", "01A2B3-SCALETECH")

    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
    # Single-model fallback (used when the two-tier pipeline can't reach the pro model).
    GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    # Two-tier pipeline:
    #   PRO   → heavy infrastructure-context analysis (large snapshot, cost reasoning)
    #   LITE  → cheap I/O: input parsing + role-appropriate response formatting
    GEMINI_MODEL_PRO = os.environ.get("GEMINI_MODEL_PRO", "gemini-2.5-pro")
    GEMINI_MODEL_LITE = os.environ.get("GEMINI_MODEL_LITE", "gemini-2.5-flash-lite")

    ENABLE_LOCAL_LLM = os.environ.get("ENABLE_LOCAL_LLM", "false").lower() == "true"
    OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
    OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3")

    INGESTION_INTERVAL_SECONDS = int(os.environ.get("INGESTION_INTERVAL_SECONDS", 3600))
    BILLING_HISTORY_MONTHS = int(os.environ.get("BILLING_HISTORY_MONTHS", 14))
    DEFAULT_CLIENT_ID = "00000000-0000-0000-0000-000000000001"

    # When false, skip seeding demo users + demo cloud accounts so the org starts
    # empty — the first signup becomes admin and attaches accounts via the UI
    # (the clean onboarding flow). Defaults true to preserve the populated demo.
    SEED_DEMO_DATA = os.environ.get("SEED_DEMO_DATA", "true").lower() == "true"

    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "dev-secret-change-me")
    JWT_ACCESS_TOKEN_EXPIRES = 86400  # 24 hours

    DEBUG = os.environ.get("FLASK_ENV", "development") == "development"
