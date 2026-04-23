"""Onboarding API — credential upload & initial ingestion trigger."""
from flask import Blueprint, jsonify, request

from ..extensions import db
from ..models import Client, BillingData
from ..tasks import ingest_all, ingest_billing_full, ingest_billing
from ..config import Config

onboarding_bp = Blueprint("onboarding", __name__)


@onboarding_bp.post("/credentials")
def upload_credentials():
    data = request.get_json(silent=True) or {}
    provider       = data.get("provider", "GCP")
    credential_json = data.get("credential_json", {})
    client_name    = data.get("client_name", "New Client")

    client = Client(
        client_name=client_name,
        cloud_provider=provider,
        gcp_project_id=credential_json.get("project_id", Config.GCP_PROJECT_ID),
        onboard_status="ingesting",
    )
    db.session.add(client)
    db.session.commit()

    task = ingest_all.delay()
    return jsonify({
        "client_id": client.client_id,
        "onboard_task_id": task.id,
        "status": "ingesting",
    }), 202


@onboarding_bp.get("/status/<client_id>")
def onboard_status(client_id: str):
    client = db.session.get(Client, client_id)
    if not client:
        return jsonify({"error": "Not found"}), 404
    return jsonify({
        "client_id": client.client_id,
        "client_name": client.client_name,
        "status": client.onboard_status,
        "cloud_provider": client.cloud_provider,
    })


@onboarding_bp.post("/reingest")
def trigger_reingest():
    """Force a full billing + compute re-ingest. Runs synchronously — no Celery needed."""
    from ..tasks import (
        ingest_compute as _compute,
        ingest_billing as _billing,
        ingest_security as _security,
    )
    billing_count = BillingData.query.filter_by(client_id=Config.DEFAULT_CLIENT_ID).count()
    full = (request.get_json(silent=True, force=True) or {}).get("full", False) or billing_count == 0

    results = {}
    try:
        if full:
            # Wipe and reload all billing data
            BillingData.query.filter_by(client_id=Config.DEFAULT_CLIENT_ID).delete()
            db.session.commit()
            import requests as req
            data = req.get(
                f"{Config.MOCK_GCP_BASE_URL}/billing/v1/billingAccounts/{Config.GCP_BILLING_ACCOUNT}/reports",
                timeout=30,
            ).json()
            records = data.get("records", [])
            for rec in records:
                db.session.add(BillingData(
                    client_id=Config.DEFAULT_CLIENT_ID,
                    date_day=rec["date"],
                    total_cost=rec["cost"],
                    cost_type=rec["cost_type"],
                    region=rec.get("region"),
                    game_title=rec.get("game_title"),
                    currency=rec.get("currency", "USD"),
                ))
            db.session.commit()
            results["billing"] = f"Full reload: {len(records)} records"
        else:
            _billing.apply()
            results["billing"] = "Incremental ingest triggered"
    except Exception as e:
        results["billing_error"] = str(e)

    new_count = BillingData.query.filter_by(client_id=Config.DEFAULT_CLIENT_ID).count()
    return jsonify({"status": "ok", "results": results, "billing_records_now": new_count})
