"""Flask application factory."""
from flask import Flask, jsonify
from flask_cors import CORS

from .config import Config
from .extensions import db, jwt, celery


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Extensions
    db.init_app(app)
    jwt.init_app(app)
    CORS(app, origins="*")

    # Configure Celery
    celery.conf.update(
        broker_url=app.config["CELERY_BROKER_URL"],
        result_backend=app.config["CELERY_RESULT_BACKEND"],
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        broker_connection_retry_on_startup=True,
        beat_schedule={
            "ingest-gcp-data": {
                "task": "app.tasks.ingest_all",
                "schedule": app.config["INGESTION_INTERVAL_SECONDS"],
            },
            "run-ccoa-agent": {
                "task": "app.tasks.run_ccoa",
                "schedule": app.config["INGESTION_INTERVAL_SECONDS"] * 2,
            },
            "run-sca-agent": {
                "task": "app.tasks.run_sca",
                "schedule": app.config["INGESTION_INTERVAL_SECONDS"] * 2,
            },
            "refresh-context-cache": {
                "task": "app.tasks.refresh_context_cache",
                "schedule": app.config["INGESTION_INTERVAL_SECONDS"],
            },
        },
    )
    celery.set_default()

    # Register blueprints
    from .api import (
        executive_bp, techlead_bp, devops_bp,
        query_bp, rec_bp, onboarding_bp, auth_bp,
        users_bp, tasks_bp, resources_bp,
    )
    app.register_blueprint(executive_bp,   url_prefix="/v1/dashboard")
    app.register_blueprint(techlead_bp,    url_prefix="/v1/dashboard")
    app.register_blueprint(devops_bp,      url_prefix="/v1/dashboard")
    app.register_blueprint(query_bp,       url_prefix="/v1/query")
    app.register_blueprint(rec_bp,         url_prefix="/v1/recommendations")
    app.register_blueprint(onboarding_bp,  url_prefix="/v1/onboarding")
    app.register_blueprint(auth_bp,        url_prefix="/v1/auth")
    app.register_blueprint(users_bp,       url_prefix="/v1/users")
    app.register_blueprint(tasks_bp,       url_prefix="/v1/tasks")
    app.register_blueprint(resources_bp,   url_prefix="/v1/resources")

    @app.get("/health")
    def health():
        return jsonify({"status": "ok", "service": "cco-backend"})

    with app.app_context():
        db.create_all()
        # Add new columns to existing tables if they don't exist yet
        try:
            from sqlalchemy import text
            db.session.execute(text(
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS roles_json JSONB DEFAULT '[]'"
            ))
            db.session.execute(text(
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS status VARCHAR(20) DEFAULT 'active'"
            ))
            # Multi-account: stamp every data-bearing table with the owning account.
            # Nullable so pre-existing rows survive; backfilled to the default
            # account in _seed() below.
            for tbl in ("resources", "billing_data", "recommendations",
                        "security_checks", "ingestion_log", "optimization_events"):
                db.session.execute(text(
                    f"ALTER TABLE {tbl} ADD COLUMN IF NOT EXISTS account_id UUID "
                    f"REFERENCES cloud_accounts(account_id)"
                ))
            db.session.commit()
        except Exception:
            db.session.rollback()
        _seed(app)

    return app


def _seed(app):
    """Seed demo data on first startup (unless SEED_DEMO_DATA is disabled)."""
    if not Config.SEED_DEMO_DATA:
        app.logger.info("SEED_DEMO_DATA=false — skipping demo users/accounts (clean onboarding mode)")
        return
    try:
        from .seed import seed_demo_users, seed_cloud_accounts
        from .models import User, Client, CloudAccount
        seed_demo_users(db, User, Client)
        seed_cloud_accounts(db, CloudAccount)
    except Exception as exc:
        app.logger.warning("Seed skipped: %s", exc)
