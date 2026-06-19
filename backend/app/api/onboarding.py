"""Onboarding API — multi-account credential management & ingestion triggers.

The first signup becomes the org admin (see auth.py). The admin then attaches one
or more GCP projects ("accounts"), each with its own service-account JSON, via the
endpoints here. Ingested data is tagged per account so dashboards can filter to a
single account or aggregate across all of them.
"""
from datetime import datetime

from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt

from ..extensions import db
from ..models import Client, CloudAccount, Resource, BillingData, SecurityCheck, IngestionLog
from ..tasks import ingest_all, ingest_account, run_ccoa, run_sca
from ..config import Config

onboarding_bp = Blueprint("onboarding", __name__)


def _sync_account(account_id):
    """Ingest one account, then run the agents (org-wide) so recommendations/IRS
    reflect the new data. Uses a Celery chain when available so the agents run
    strictly after ingestion; falls back to inline sequential execution."""
    try:
        from celery import chain
        chain(ingest_account.si(account_id), run_ccoa.si(), run_sca.si()).delay()
        return "queued"
    except Exception:
        ingest_account(account_id)
        try:
            run_ccoa(); run_sca()
        except Exception:
            pass
        return "inline"


def _require_admin():
    """Return (client_id, None) for an admin, or (None, error_response) otherwise."""
    claims = get_jwt()
    if claims.get("role") != "admin" and not claims.get("is_admin"):
        return None, (jsonify({"error": "Admin only"}), 403)
    return claims.get("client_id") or Config.DEFAULT_CLIENT_ID, None


def _account_dict(acct: CloudAccount, with_stats: bool = False) -> dict:
    """Serialise an account WITHOUT leaking the raw service-account JSON."""
    sa = acct.service_account_json or {}
    out = {
        "account_id":       acct.account_id,
        "display_name":     acct.display_name,
        "gcp_project_id":   acct.gcp_project_id,
        "billing_account_id": acct.billing_account_id,
        "status":           acct.status,
        "has_credentials":  bool(sa.get("client_email") or sa.get("private_key")),
        "client_email":     sa.get("client_email"),  # safe identifier, not a secret
        "created_at":       acct.created_at.isoformat() if acct.created_at else None,
    }
    if with_stats:
        out["resource_count"] = Resource.query.filter_by(
            client_id=acct.client_id, account_id=acct.account_id).count()
        last = (IngestionLog.query
                .filter_by(client_id=acct.client_id, account_id=acct.account_id)
                .order_by(IngestionLog.started_at.desc()).first())
        out["last_ingest_at"] = last.started_at.isoformat() if last and last.started_at else None
        out["last_ingest_status"] = last.status if last else None
    return out


@onboarding_bp.get("/accounts")
@jwt_required()
def list_accounts():
    """List every cloud account attached to the org.

    Available to any authenticated user so the global account selector populates
    for all roles. Credentials are never returned (see _account_dict). Mutating
    endpoints below remain admin-only.
    """
    claims = get_jwt()
    client_id = claims.get("client_id") or Config.DEFAULT_CLIENT_ID
    accounts = CloudAccount.query.filter_by(client_id=client_id).order_by(
        CloudAccount.created_at.asc()).all()
    return jsonify({"accounts": [_account_dict(a, with_stats=True) for a in accounts]})


@onboarding_bp.post("/accounts")
@jwt_required()
def create_account():
    """Attach a new GCP project. Body: { display_name?, gcp_project_id?, service_account_json }.

    The service-account JSON is validated and stored as a config parameter on the
    account row. project_id / display_name default from the JSON when omitted.
    """
    client_id, err = _require_admin()
    if err:
        return err

    data = request.get_json(silent=True) or {}
    sa = data.get("service_account_json") or {}
    # Accept the JSON pasted as a raw string too.
    if isinstance(sa, str):
        import json
        try:
            sa = json.loads(sa) if sa.strip() else {}
        except ValueError:
            return jsonify({"error": "service_account_json is not valid JSON"}), 400

    if sa:
        if sa.get("type") != "service_account" or not sa.get("project_id") or not sa.get("client_email"):
            return jsonify({
                "error": "service_account_json must be a GCP service-account key "
                         "(type=service_account with project_id and client_email)"
            }), 400

    gcp_project_id = (data.get("gcp_project_id") or sa.get("project_id") or "").strip()
    display_name   = (data.get("display_name") or gcp_project_id).strip()
    if not gcp_project_id:
        return jsonify({"error": "gcp_project_id (or a service_account_json with project_id) is required"}), 400

    if CloudAccount.query.filter_by(client_id=client_id, gcp_project_id=gcp_project_id).first():
        return jsonify({"error": f"Project {gcp_project_id} is already attached"}), 409

    acct = CloudAccount(
        client_id=client_id,
        display_name=display_name,
        gcp_project_id=gcp_project_id,
        billing_account_id=(data.get("billing_account_id") or "").strip() or None,
        service_account_json=sa,
        status="ingesting",
    )
    db.session.add(acct)
    db.session.commit()

    # Kick off the first ingest + agent run for this account.
    mode = _sync_account(acct.account_id)
    acct.status = "active"
    db.session.commit()

    return jsonify({"account": _account_dict(acct), "sync": mode}), 201


def _parse_sa(data):
    """Validate and normalise an optional service_account_json from the body.
    Returns (sa_dict_or_None, error_response_or_None). None sa = 'not provided'."""
    sa = data.get("service_account_json")
    if sa in (None, "", {}):
        return None, None
    if isinstance(sa, str):
        import json
        try:
            sa = json.loads(sa) if sa.strip() else {}
        except ValueError:
            return None, (jsonify({"error": "service_account_json is not valid JSON"}), 400)
        if not sa:
            return None, None
    if sa.get("type") != "service_account" or not sa.get("project_id") or not sa.get("client_email"):
        return None, (jsonify({
            "error": "service_account_json must be a GCP service-account key "
                     "(type=service_account with project_id and client_email)"
        }), 400)
    return sa, None


@onboarding_bp.put("/accounts/<account_id>")
@jwt_required()
def update_account(account_id):
    """Edit an existing account — display name, project id, billing account, and/or
    the service-account JSON. The JSON is only replaced when a non-empty value is
    supplied (so editing the name doesn't wipe stored credentials). Re-ingests when
    the project or credentials change.
    """
    client_id, err = _require_admin()
    if err:
        return err
    acct = CloudAccount.query.filter_by(client_id=client_id, account_id=account_id).first()
    if not acct:
        return jsonify({"error": "Account not found"}), 404

    data = request.get_json(silent=True) or {}
    sa, sa_err = _parse_sa(data)
    if sa_err:
        return sa_err

    old_project = acct.gcp_project_id
    new_project = (data.get("gcp_project_id") or (sa or {}).get("project_id") or old_project).strip()

    # Guard the (client_id, gcp_project_id) uniqueness if the project changed.
    if new_project != old_project and CloudAccount.query.filter_by(
            client_id=client_id, gcp_project_id=new_project).first():
        return jsonify({"error": f"Project {new_project} is already attached"}), 409

    if "display_name" in data and data["display_name"].strip():
        acct.display_name = data["display_name"].strip()
    if "billing_account_id" in data:
        acct.billing_account_id = (data.get("billing_account_id") or "").strip() or None
    acct.gcp_project_id = new_project
    if sa is not None:
        acct.service_account_json = sa
    if data.get("status") in ("active", "disabled"):
        acct.status = data["status"]
    db.session.commit()

    # Re-ingest + retrain when the project or credentials changed (data source may differ).
    reingested = False
    if acct.status == "active" and (new_project != old_project or sa is not None):
        _sync_account(acct.account_id)
        reingested = True

    return jsonify({"account": _account_dict(acct, with_stats=True), "reingested": reingested})


@onboarding_bp.delete("/accounts/<account_id>")
@jwt_required()
def delete_account(account_id):
    """Detach an account. ?hard=true deletes its ingested data; otherwise disables it."""
    client_id, err = _require_admin()
    if err:
        return err
    acct = CloudAccount.query.filter_by(client_id=client_id, account_id=account_id).first()
    if not acct:
        return jsonify({"error": "Account not found"}), 404

    hard = (request.args.get("hard", "").lower() in ("1", "true", "yes"))
    if hard:
        for model in (Resource, BillingData, SecurityCheck, IngestionLog):
            model.query.filter_by(account_id=account_id).delete(synchronize_session=False)
        db.session.delete(acct)
        db.session.commit()
        return jsonify({"status": "deleted", "account_id": account_id})

    acct.status = "disabled"
    db.session.commit()
    return jsonify({"status": "disabled", "account_id": account_id})


@onboarding_bp.get("/status/<account_id>")
@jwt_required()
def account_status(account_id):
    client_id, err = _require_admin()
    if err:
        return err
    acct = CloudAccount.query.filter_by(client_id=client_id, account_id=account_id).first()
    if not acct:
        return jsonify({"error": "Not found"}), 404
    return jsonify(_account_dict(acct, with_stats=True))


@onboarding_bp.post("/reingest")
@jwt_required()
def trigger_reingest():
    """Re-ingest all accounts (admin). Runs asynchronously via Celery when available."""
    client_id, err = _require_admin()
    if err:
        return err
    try:
        task = ingest_all.delay()
        return jsonify({"status": "ingesting", "task_id": task.id}), 202
    except Exception:
        ingest_all()
        return jsonify({"status": "ingested"}), 200
