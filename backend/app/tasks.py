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


# ─── Generic helper to refresh typed resource rows ───────────────────────────
def _refresh_resources(resource_type: str, items: list, name_key: str = "name",
                      region_key: str = "region", status_key: str = "state",
                      default_status: str = "RUNNING"):
    """Upsert a list of mock-GCP items as Resource rows of the given type.

    Rows of this resource_type that are no longer present in `items` are
    deleted so the table mirrors the live source of truth.
    """
    seen_names = set()
    for item in items:
        name = item.get(name_key) or item.get("datasetId") or item.get("displayName")
        if not name:
            continue
        seen_names.add(name)
        region = item.get(region_key) or item.get("location") or ""
        status = item.get(status_key) if status_key else None
        status = status or default_status
        existing = Resource.query.filter_by(
            client_id=CLIENT_ID, resource_type=resource_type, resource_name=name
        ).first()
        if existing:
            existing.raw_metadata_json = item
            existing.status = status
            existing.region = region
            existing.tags_json = item.get("tags") or item.get("labels") or {}
            existing.last_ingest_ts = datetime.utcnow()
        else:
            db.session.add(Resource(
                client_id=CLIENT_ID,
                resource_type=resource_type,
                resource_name=name,
                region=region,
                tags_json=item.get("tags") or item.get("labels") or {},
                raw_metadata_json=item,
                status=status,
            ))

    # Remove stale rows for this type
    stale = Resource.query.filter_by(client_id=CLIENT_ID, resource_type=resource_type).all()
    for r in stale:
        if r.resource_name not in seen_names:
            db.session.delete(r)
    return len(seen_names)


# ─── Database Ingestion (Cloud SQL + BigQuery) ───────────────────────────────
@celery.task(name="app.tasks.ingest_databases")
def ingest_databases():
    db.session.remove()
    log_id = _log_start(CLIENT_ID, "ingest_databases")
    try:
        total = 0
        sql = _gcp(f"/sql/v1/projects/{PROJECT}/instances").get("items", [])
        total += _refresh_resources("sql.instance", sql, status_key="state")

        bq = _gcp(f"/bigquery/v2/projects/{PROJECT}/datasets").get("datasets", [])
        total += _refresh_resources("bigquery.dataset", bq, name_key="datasetId",
                                     region_key="location", status_key=None,
                                     default_status="ACTIVE")
        db.session.commit()
        _log_finish(log_id, total)
        log.info("Ingested %d database resources", total)
    except Exception as e:
        db.session.rollback()
        _log_finish(log_id, error=e)
        log.error("ingest_databases failed: %s", e)


# ─── Cache Ingestion (Memorystore Redis + Memcached) ─────────────────────────
@celery.task(name="app.tasks.ingest_caches")
def ingest_caches():
    db.session.remove()
    log_id = _log_start(CLIENT_ID, "ingest_caches")
    try:
        total = 0
        redis = _gcp(f"/redis/v1/projects/{PROJECT}/locations/-/instances").get("instances", [])
        total += _refresh_resources("redis.instance", redis, status_key="state")

        mc = _gcp(f"/memcache/v1/projects/{PROJECT}/locations/-/instances").get("instances", [])
        total += _refresh_resources("memcache.instance", mc, status_key="state")
        db.session.commit()
        _log_finish(log_id, total)
        log.info("Ingested %d cache resources", total)
    except Exception as e:
        db.session.rollback()
        _log_finish(log_id, error=e)
        log.error("ingest_caches failed: %s", e)


# ─── Kubernetes Ingestion (GKE clusters + node pools) ────────────────────────
@celery.task(name="app.tasks.ingest_kubernetes")
def ingest_kubernetes():
    db.session.remove()
    log_id = _log_start(CLIENT_ID, "ingest_kubernetes")
    try:
        data = _gcp(f"/container/v2/projects/{PROJECT}/locations/-/clusters")
        clusters = data.get("clusters", [])
        total = _refresh_resources("gke.cluster", clusters, status_key="status")

        # Flatten node pools into their own resource rows for granular scaling recs
        all_pools = []
        for c in clusters:
            for p in c.get("nodePools", []) or []:
                # enrich with cluster context
                p2 = dict(p)
                p2["clusterName"] = c["name"]
                p2["clusterLocation"] = c["location"]
                p2["region"] = c["location"]
                p2["name"] = f"{c['name']}/{p['name']}"
                all_pools.append(p2)
        total += _refresh_resources("gke.nodepool", all_pools, status_key=None,
                                     default_status="RUNNING")
        db.session.commit()
        _log_finish(log_id, total)
        log.info("Ingested %d kubernetes resources", total)
    except Exception as e:
        db.session.rollback()
        _log_finish(log_id, error=e)
        log.error("ingest_kubernetes failed: %s", e)


# ─── Network Ingestion (LBs, IPs, NAT, CDN, VPN, detailed egress) ────────────
@celery.task(name="app.tasks.ingest_network")
def ingest_network():
    db.session.remove()
    log_id = _log_start(CLIENT_ID, "ingest_network")
    try:
        total = 0
        lbs = _gcp(f"/compute/v1/projects/{PROJECT}/aggregatedList/loadBalancers").get("items", [])
        total += _refresh_resources("network.loadbalancer", lbs, status_key="status")

        ips = _gcp(f"/compute/v1/projects/{PROJECT}/aggregatedList/addresses").get("items", [])
        total += _refresh_resources("network.address", ips, status_key="status")

        nats = _gcp(f"/compute/v1/projects/{PROJECT}/aggregatedList/routers/nats").get("items", [])
        total += _refresh_resources("network.nat", nats, status_key=None,
                                     default_status="RUNNING")

        cdn = _gcp(f"/cdn/v1/projects/{PROJECT}/backends").get("items", [])
        total += _refresh_resources("network.cdn", cdn, status_key=None,
                                     default_status="ACTIVE")

        vpns = _gcp(f"/compute/v1/projects/{PROJECT}/aggregatedList/vpnTunnels").get("items", [])
        total += _refresh_resources("network.vpn", vpns, status_key=None,
                                     default_status="ESTABLISHED")

        # Egress breakdown is a snapshot collection — store one row per source region
        egress = _gcp(f"/compute/v1/projects/{PROJECT}/detailedEgress").get("egress", [])
        egress_by_src = {}
        for row in egress:
            src = row["sourceRegion"]
            egress_by_src.setdefault(src, []).append(row)
        egress_items = [{
            "name": f"egress-{src}",
            "region": src,
            "tags": {"kind": "egress-aggregate"},
            "rows": rows,
            "totalGb30d": round(sum(r["gb30d"] for r in rows), 2),
            "totalMonthlyCost": round(sum(r["monthlyCost"] for r in rows), 2),
        } for src, rows in egress_by_src.items()]
        total += _refresh_resources("network.egress", egress_items, status_key=None,
                                     default_status="ACTIVE")

        db.session.commit()
        _log_finish(log_id, total)
        log.info("Ingested %d network resources", total)
    except Exception as e:
        db.session.rollback()
        _log_finish(log_id, error=e)
        log.error("ingest_network failed: %s", e)


# ─── Storage Extended Ingestion (buckets + orphan disks + snapshots) ─────────
@celery.task(name="app.tasks.ingest_storage_ext")
def ingest_storage_ext():
    db.session.remove()
    log_id = _log_start(CLIENT_ID, "ingest_storage_ext")
    try:
        total = 0
        buckets = _gcp("/storage/v2/b").get("items", [])
        total += _refresh_resources("storage.bucket", buckets, region_key="location",
                                     status_key=None, default_status="ACTIVE")

        disks = _gcp(f"/compute/v1/projects/{PROJECT}/aggregatedList/orphanDisks").get("items", [])
        total += _refresh_resources("storage.orphan_disk", disks, status_key="status")

        snaps = _gcp(f"/compute/v1/projects/{PROJECT}/snapshotPolicies").get("items", [])
        total += _refresh_resources("storage.snapshot_policy", snaps, status_key=None,
                                     default_status="ACTIVE")
        db.session.commit()
        _log_finish(log_id, total)
        log.info("Ingested %d extended-storage resources", total)
    except Exception as e:
        db.session.rollback()
        _log_finish(log_id, error=e)
        log.error("ingest_storage_ext failed: %s", e)


# ─── Master Ingestion Task ───────────────────────────────────────────────────
@celery.task(name="app.tasks.ingest_all")
def ingest_all():
    """Orchestrate all ingestion tasks."""
    log.info("Starting full GCP ingestion cycle...")
    ingest_billing_full.delay()
    ingest_compute.delay()
    ingest_databases.delay()
    ingest_caches.delay()
    ingest_kubernetes.delay()
    ingest_network.delay()
    ingest_storage_ext.delay()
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
