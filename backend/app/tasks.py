"""
Celery async tasks — GCP ingestion, AI agent runs, query processing.
"""
import logging
from datetime import datetime, date, timedelta

import requests
from celery import shared_task
from flask import current_app

from .extensions import db, celery
from .models import (
    Client, Resource, BillingData, SecurityCheck, IngestionLog
)
from .config import Config

log = logging.getLogger(__name__)

GCP_BASE = Config.MOCK_GCP_BASE_URL
PROJECT   = Config.GCP_PROJECT_ID
BILLING   = Config.GCP_BILLING_ACCOUNT
CLIENT_ID = Config.DEFAULT_CLIENT_ID


def _gcp(path, params=None):
    try:
        r = requests.get(f"{GCP_BASE}{path}", params=params, timeout=30)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        log.warning("Mock GCP request failed %s: %s", path, e)
        return {}


def _log_start(client_id, task_type):
    log_entry = IngestionLog(client_id=client_id, task_type=task_type, status="running")
    db.session.add(log_entry)
    db.session.commit()
    return log_entry.log_id


def _log_finish(log_id, count=0, error=None):
    entry = db.session.get(IngestionLog, log_id)
    if entry:
        entry.status = "error" if error else "success"
        entry.records_fetched = count
        entry.error_message = str(error) if error else None
        entry.finished_at = datetime.utcnow()
        db.session.commit()


# ─── Compute Ingestion ───────────────────────────────────────────────────────
@celery.task(name="app.tasks.ingest_compute")
def ingest_compute():
    db.session.remove()
    log_id = _log_start(CLIENT_ID, "ingest_compute")
    try:
        data = _gcp(f"/compute/v1/projects/{PROJECT}/aggregatedList/instances")
        items = data.get("items", {})
        count = 0
        for zone_data in items.values():
            for inst in zone_data.get("instances", []):
                existing = Resource.query.filter_by(
                    client_id=CLIENT_ID,
                    resource_name=inst["name"],
                    resource_type="compute.instance"
                ).first()
                if existing:
                    existing.raw_metadata_json = inst
                    existing.status = inst.get("status", "RUNNING")
                    existing.region = inst.get("region", "")
                    existing.last_ingest_ts = datetime.utcnow()
                else:
                    r = Resource(
                        client_id=CLIENT_ID,
                        resource_type="compute.instance",
                        resource_name=inst["name"],
                        region=inst.get("region", ""),
                        tags_json=inst.get("labels", {}),
                        raw_metadata_json=inst,
                        status=inst.get("status", "RUNNING"),
                    )
                    db.session.add(r)
                count += 1
        db.session.commit()
        _log_finish(log_id, count)
        log.info("Ingested %d compute instances", count)
    except Exception as e:
        db.session.rollback()
        _log_finish(log_id, error=e)
        log.error("ingest_compute failed: %s", e)


# ─── Billing Ingestion ───────────────────────────────────────────────────────
@celery.task(name="app.tasks.ingest_billing")
def ingest_billing():
    db.session.remove()
    log_id = _log_start(CLIENT_ID, "ingest_billing")
    try:
        start_date = date.today() - timedelta(days=30)
        data = _gcp(f"/billing/v1/billingAccounts/{BILLING}/reports",
                    params={"start": start_date.isoformat()})
        records = data.get("records", [])

        BillingData.query.filter(
            BillingData.client_id == CLIENT_ID,
            BillingData.date_day >= start_date,   # date object, not string
        ).delete()

        for rec in records:
            bd = BillingData(
                client_id=CLIENT_ID,
                date_day=rec["date"],
                total_cost=rec["cost"],
                cost_type=rec["cost_type"],
                region=rec.get("region"),
                game_title=rec.get("game_title"),
                currency=rec.get("currency", "USD"),
            )
            db.session.add(bd)

        db.session.commit()
        _log_finish(log_id, len(records))
        log.info("Ingested %d billing records", len(records))
    except Exception as e:
        db.session.rollback()
        _log_finish(log_id, error=e)
        log.error("ingest_billing failed: %s", e)


@celery.task(name="app.tasks.ingest_billing_full")
def ingest_billing_full(force: bool = False):
    db.session.remove()
    """Full historical billing load. Skip if historical data (>35 days old) already exists."""
    if not force:
        historical = BillingData.query.filter(
            BillingData.client_id == CLIENT_ID,
            BillingData.date_day < date.today() - timedelta(days=35),
        ).count()
        if historical > 100:
            log.info("Historical billing data already loaded (%d records), skipping.", historical)
            return

    log_id = _log_start(CLIENT_ID, "ingest_billing_full")
    try:
        data = _gcp(f"/billing/v1/billingAccounts/{BILLING}/reports")
        records = data.get("records", [])
        for rec in records:
            bd = BillingData(
                client_id=CLIENT_ID,
                date_day=rec["date"],
                total_cost=rec["cost"],
                cost_type=rec["cost_type"],
                region=rec.get("region"),
                game_title=rec.get("game_title"),
                currency=rec.get("currency", "USD"),
            )
            db.session.add(bd)
        db.session.commit()
        _log_finish(log_id, len(records))
        log.info("Full billing ingest: %d records", len(records))
    except Exception as e:
        db.session.rollback()
        _log_finish(log_id, error=e)


# ─── Security Ingestion ──────────────────────────────────────────────────────
@celery.task(name="app.tasks.ingest_security")
def ingest_security():
    db.session.remove()
    log_id = _log_start(CLIENT_ID, "ingest_security")
    try:
        data = _gcp(f"/security/v1/projects/{PROJECT}/findings")
        findings = data.get("findings", [])
        SecurityCheck.query.filter_by(client_id=CLIENT_ID).delete()
        for f in findings:
            sc = SecurityCheck(
                client_id=CLIENT_ID,
                check_standard="CIS",
                check_id_external=f.get("check_id"),
                check_title=f.get("title"),
                status=f.get("status", "FAIL"),
                severity=f.get("severity", "medium"),
                finding_details=f.get("finding_details"),
                remediation_link=f.get("remediation_link"),
                checked_at=datetime.utcnow(),
            )
            db.session.add(sc)
        db.session.commit()
        _log_finish(log_id, len(findings))
    except Exception as e:
        db.session.rollback()
        _log_finish(log_id, error=e)


# ─── Master Ingestion Task ───────────────────────────────────────────────────
@celery.task(name="app.tasks.ingest_all")
def ingest_all():
    """Orchestrate all ingestion tasks."""
    log.info("Starting full GCP ingestion cycle...")
    ingest_billing_full.delay()
    ingest_compute.delay()
    ingest_billing.delay()
    ingest_security.delay()
    run_ccoa.delay()
    run_sca.delay()


# ─── CCOA Agent Task ─────────────────────────────────────────────────────────
@celery.task(name="app.tasks.run_ccoa")
def run_ccoa():
    db.session.remove()
    from .agents.ccoa import CCOAAgent
    agent = CCOAAgent(CLIENT_ID)
    agent.run()


# ─── SCA Agent Task ──────────────────────────────────────────────────────────
@celery.task(name="app.tasks.run_sca")
def run_sca():
    db.session.remove()
    from .agents.sca import SCAAgent
    agent = SCAAgent(CLIENT_ID)
    agent.run()


# ─── IIAA Context Cache Refresh ──────────────────────────────────────────────
@celery.task(name="app.tasks.refresh_context_cache")
def refresh_context_cache():
    db.session.remove()
    """Build Gemini context cache from current DB state and store in Redis."""
    from .agents.iiaa import IIAAAgent
    log.info("Refreshing IIAA context cache...")
    IIAAAgent(CLIENT_ID).build_and_store_cache()
    log.info("IIAA context cache refresh complete")
