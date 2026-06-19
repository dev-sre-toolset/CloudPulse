"""
Mock GCP API Server
====================
Simulates GCP Cloud APIs with realistic gaming-company data for ScaleTech.
Provides: Compute Engine, Cloud Monitoring, Cloud Billing, Security/Asset APIs.

State is persisted to /data/mock_gcp_state.json (Docker volume) so that
mutations applied by Celery via /admin/mutate survive container restarts and
build-up over time. See state_store.py for the storage / mutation primitives.
"""

import os
import random
import math
from datetime import datetime, timedelta, date, timezone
from dotenv import load_dotenv
from flask import Flask, jsonify, request
import numpy as np

import state_store
from services import BLUEPRINTS as EXT_BLUEPRINTS
from services import cloudsql as _cloudsql_mod
from services import memorystore as _redis_mod
from services import bigquery as _bq_mod
from services import gke_pools as _gke_mod
from services import loadbalancers as _lb_mod
from services import network_ext as _net_mod
from services import storage_ext as _storage_mod
from services import billing_ext as _billing_ext_mod
from services.common import seed_for as _seed_for

load_dotenv()

app = Flask(__name__)

# Register extended-service blueprints
for _bp in EXT_BLUEPRINTS:
    app.register_blueprint(_bp)

# ─── Deterministic seed for stable INITIAL data (mutations drift it from there) ─
random.seed(42)
np.random.seed(42)

PROJECT_ID = "scaletech-prod"
BILLING_ACCOUNT = "01A2B3-SCALETECH"

# ─── Multi-account support ─────────────────────────────────────────────────────
# Each GCP project is a distinct "account". The base project keeps the original
# fixed-seed dataset untouched; every other project reuses the SAME builders with
# a project-derived seed, so it gets distinct-but-valid data for free (different
# instance counts, costs, security pass-rates). Per-project state is namespaced in
# state_store; the headline collections (instances, billing, security) and the
# stateless generators below all key off the resolved project.
KNOWN_PROJECTS = ["scaletech-prod", "scaletech-staging", "novaforge-prod"]

# Billing endpoints key off a billing-account id rather than a project, so map
# the demo billing accounts back to their project. Unknown accounts fall back to
# the base project. The backend also passes ?project=<id> as a belt-and-braces hint.
BILLING_ACCOUNT_TO_PROJECT = {
    "01A2B3-SCALETECH":  "scaletech-prod",
    "01A2B3-SCALESTG":   "scaletech-staging",
    "01A2B3-NOVAFORGE":  "novaforge-prod",
}


def seed_for(project: str, base_seed: int) -> int:
    """Deterministic per-project seed (shared with the service modules)."""
    return _seed_for(project, base_seed)


def resolve_billing_project() -> str:
    """Resolve the project for a billing request from ?project= or the account map."""
    proj = request.args.get("project")
    if proj:
        return proj
    return BILLING_ACCOUNT_TO_PROJECT.get(request.view_args.get("account", ""), PROJECT_ID)

# Customers usually negotiate ~15 % off list price (CUDs / EDP / committed use).
# Per-resource override sits on the resource itself as `discountFactor`.
DEFAULT_DISCOUNT_FACTOR = float(os.environ.get("CUSTOMER_DISCOUNT_FACTOR", "0.85"))

# Anchor for the historical billing back-fill (1 March 2025 by default).
BILLING_HISTORY_START = os.environ.get("BILLING_HISTORY_START_DATE", "2025-03-01")

# ─── Game titles and regions ──────────────────────────────────────────────────
GAME_TITLES = ["Galaxy Siege", "RaceX Online", "Battle Royale Z", "Dungeon Crawlers", "Neon Drift"]
REGIONS = ["us-west1", "us-east1", "eu-west1", "asia-east1", "us-central1"]
ZONES = {
    "us-west1":    ["us-west1-a", "us-west1-b", "us-west1-c"],
    "us-east1":    ["us-east1-b", "us-east1-c", "us-east1-d"],
    "eu-west1":    ["eu-west1-b", "eu-west1-c", "eu-west1-d"],
    "asia-east1":  ["asia-east1-a", "asia-east1-b", "asia-east1-c"],
    "us-central1": ["us-central1-a", "us-central1-b", "us-central1-c"],
}

# ─── Instance definitions ────────────────────────────────────────────────────
MACHINE_TYPES = {
    "n1-standard-4":   {"vcpus": 4,  "memory_gb": 15,  "base_cost": 0.19},
    "n1-standard-8":   {"vcpus": 8,  "memory_gb": 30,  "base_cost": 0.38},
    "n1-standard-16":  {"vcpus": 16, "memory_gb": 60,  "base_cost": 0.76},
    "n2-standard-8":   {"vcpus": 8,  "memory_gb": 32,  "base_cost": 0.42},
    "n2-standard-32":  {"vcpus": 32, "memory_gb": 128, "base_cost": 1.68},
    "c2-standard-16":  {"vcpus": 16, "memory_gb": 64,  "base_cost": 0.84},
    "a2-highgpu-1g":   {"vcpus": 12, "memory_gb": 85,  "base_cost": 3.67, "gpu": "NVIDIA A100", "gpu_count": 1},
    "a2-highgpu-4g":   {"vcpus": 48, "memory_gb": 340, "base_cost": 14.69, "gpu": "NVIDIA A100", "gpu_count": 4},
    "n1-highmem-8":    {"vcpus": 8,  "memory_gb": 52,  "base_cost": 0.47},
    "e2-medium":       {"vcpus": 2,  "memory_gb": 4,   "base_cost": 0.05},
    "e2-standard-4":   {"vcpus": 4,  "memory_gb": 16,  "base_cost": 0.13},
}

DISK_TYPES = ["pd-ssd", "pd-balanced", "pd-standard", "pd-extreme"]
STATUSES = ["RUNNING", "RUNNING", "RUNNING", "RUNNING", "RUNNING", "TERMINATED", "STAGING"]


def make_instance_name(game, index, role):
    game_slug = game.lower().replace(" ", "-")
    return f"{game_slug}-{role}-{index:03d}"


def build_compute_instances(seed: int = 42):
    """Generate 120+ realistic compute instances across games and regions."""
    instances = []
    rng = random.Random(seed)
    idx = 1

    # Game servers per region
    for game in GAME_TITLES:
        for region in REGIONS:
            zone = rng.choice(ZONES[region])
            count = rng.randint(4, 14)
            for i in range(count):
                mtype = rng.choice(["n1-standard-4", "n1-standard-8", "n2-standard-8", "c2-standard-16"])
                spec = MACHINE_TYPES[mtype]
                status = rng.choices(STATUSES, weights=[70, 5, 5, 5, 5, 8, 2])[0]
                cpu_util = rng.uniform(5, 95) if status == "RUNNING" else 0
                mem_util = rng.uniform(20, 80) if status == "RUNNING" else 0
                instances.append({
                    "id": str(1000000 + idx),
                    "name": make_instance_name(game, i, "gs"),
                    "machineType": f"zones/{zone}/machineTypes/{mtype}",
                    "machineTypeName": mtype,
                    "zone": f"zones/{zone}",
                    "region": region,
                    "status": status,
                    "cpuPlatform": "Intel Cascade Lake",
                    "vcpus": spec["vcpus"],
                    "memoryGb": spec["memory_gb"],
                    "diskSizeGb": rng.choice([100, 200, 500]),
                    "diskType": rng.choice(["pd-ssd", "pd-balanced"]),
                    "currentCpuUtilization": round(cpu_util, 2),
                    "currentMemoryUtilization": round(mem_util, 2),
                    "hourlyCost": round(spec["base_cost"] * rng.uniform(0.9, 1.1), 4),
                    # Customer-negotiated discount on this resource — fed into
                    # itemised cost math (techlead reliability, optimisation deltas).
                    "discountFactor": round(DEFAULT_DISCOUNT_FACTOR + rng.uniform(-0.05, 0.05), 3),
                    "tags": {"game": game, "env": "production", "role": "game-server"},
                    "labels": {"game-title": game.lower().replace(" ", "-"), "environment": "production"},
                    "creationTimestamp": (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=rng.randint(30, 730))).isoformat() + "Z",
                    "networkInterfaces": [{"networkIP": f"10.{rng.randint(1,254)}.{rng.randint(1,254)}.{rng.randint(1,254)}"}],
                    "scheduling": {"preemptible": rng.random() < 0.25},
                    "isSpot": rng.random() < 0.25,
                })
                idx += 1

    # GPU instances for cloud gaming / rendering
    for game in ["Galaxy Siege", "RaceX Online", "Neon Drift"]:
        for region in ["us-west1", "eu-west1"]:
            zone = ZONES[region][0]
            for i in range(rng.randint(2, 5)):
                mtype = rng.choice(["a2-highgpu-1g", "a2-highgpu-4g"])
                spec = MACHINE_TYPES[mtype]
                gpu_util = rng.uniform(15, 92) if rng.random() > 0.2 else rng.uniform(3, 18)
                instances.append({
                    "id": str(2000000 + idx),
                    "name": make_instance_name(game, i, "gpu"),
                    "machineType": f"zones/{zone}/machineTypes/{mtype}",
                    "machineTypeName": mtype,
                    "zone": f"zones/{zone}",
                    "region": region,
                    "status": "RUNNING",
                    "cpuPlatform": "Intel Ice Lake",
                    "vcpus": spec["vcpus"],
                    "memoryGb": spec["memory_gb"],
                    "diskSizeGb": 1000,
                    "diskType": "pd-extreme",
                    "currentCpuUtilization": round(rng.uniform(30, 80), 2),
                    "currentMemoryUtilization": round(rng.uniform(40, 90), 2),
                    "currentGpuUtilization": round(gpu_util, 2),
                    "gpuType": spec.get("gpu", "NVIDIA A100"),
                    "gpuCount": spec.get("gpu_count", 1),
                    "hourlyCost": round(spec["base_cost"] * rng.uniform(0.95, 1.05), 4),
                    "discountFactor": round(DEFAULT_DISCOUNT_FACTOR + rng.uniform(-0.05, 0.05), 3),
                    "tags": {"game": game, "env": "production", "role": "gpu-render"},
                    "labels": {"game-title": game.lower().replace(" ", "-"), "environment": "production", "workload": "gpu"},
                    "creationTimestamp": (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=rng.randint(10, 180))).isoformat() + "Z",
                    "networkInterfaces": [{"networkIP": f"10.{rng.randint(1,254)}.{rng.randint(1,254)}.{rng.randint(1,254)}"}],
                    "scheduling": {"preemptible": False},
                    "isSpot": False,
                })
                idx += 1

    # DB instances
    for game in GAME_TITLES:
        for env in ["prod", "staging"]:
            region = rng.choice(["us-west1", "us-east1", "eu-west1"])
            game_slug = game.lower().replace(" ", "-")
            instances.append({
                "id": str(3000000 + idx),
                "name": f"db-{game_slug}-{env}-main",
                "machineType": f"zones/{ZONES[region][0]}/machineTypes/n1-highmem-8",
                "machineTypeName": "n1-highmem-8",
                "zone": f"zones/{ZONES[region][0]}",
                "region": region,
                "status": "RUNNING",
                "cpuPlatform": "Intel Skylake",
                "vcpus": 8,
                "memoryGb": 52,
                "diskSizeGb": rng.choice([500, 1000, 2000]),
                "diskType": "pd-ssd",
                "provisionedIops": rng.choice([5000, 8000, 12000]),
                "currentCpuUtilization": round(rng.uniform(10, 55), 2),
                "currentMemoryUtilization": round(rng.uniform(40, 75), 2),
                "hourlyCost": round(MACHINE_TYPES["n1-highmem-8"]["base_cost"] * 1.1, 4),
                "discountFactor": round(DEFAULT_DISCOUNT_FACTOR + rng.uniform(-0.05, 0.05), 3),
                "tags": {"game": game, "env": env, "role": "database"},
                "labels": {"game-title": game_slug, "environment": env, "workload": "database"},
                "creationTimestamp": (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=rng.randint(100, 900))).isoformat() + "Z",
                "networkInterfaces": [{"networkIP": f"10.{rng.randint(1,254)}.{rng.randint(1,254)}.{rng.randint(1,254)}"}],
                "publicAccessEnabled": env == "staging" and rng.random() < 0.4,  # security issue!
                "scheduling": {"preemptible": False},
                "isSpot": False,
            })
            idx += 1

    return instances


# Persisted on first build — subsequent restarts replay the same list with
# whatever mutations Celery has applied. Built lazily per-project via
# instances_for(); the base project is built eagerly here for the startup banner.
_INSTANCES = state_store.load_or_build("instances", build_compute_instances)


def instances_for(project: str):
    """Per-project instance list (base project reuses the eagerly-built one)."""
    if project == PROJECT_ID:
        return _INSTANCES
    return state_store.load_or_build(
        "instances", lambda: build_compute_instances(seed_for(project, 42)), project=project
    )


def build_billing_history(months: int = 14, start_date: str | None = None, seed: int = 99):
    """Generate realistic billing data with gaming seasonality (weekends, events).

    If ``start_date`` is supplied (ISO YYYY-MM-DD) we walk forward from that
    date to today — used for the historical back-fill from 2025-03-01.
    Otherwise we walk backwards ``months`` months from today.
    """
    rng = random.Random(seed)
    records = []
    today = date.today()

    # Base costs by category (monthly)
    base_monthly = {
        "compute":  62000,
        "gpu":      28000,
        "storage":  8500,
        "network":  14000,
        "database": 11000,
        "other":    3500,
    }

    if start_date:
        # Forward walk from anchor → today, full months only
        anchor = date.fromisoformat(start_date)
        first = anchor.replace(day=1)
        month_iter = []
        cursor = first
        while cursor <= today:
            month_iter.append(cursor)
            year, mo = (cursor.year + 1, 1) if cursor.month == 12 else (cursor.year, cursor.month + 1)
            cursor = date(year, mo, 1)
    else:
        month_iter = []
        for m in range(months, -1, -1):
            month_iter.append(today.replace(day=1) - timedelta(days=m * 30) if m else today.replace(day=1))

    months_total = len(month_iter)
    for ix, month_start in enumerate(month_iter):
        days_in_month = 30
        # Gentle ~2.5 %/mo growth so MoM panel shows trend (with optimisations
        # bringing it back down where they happen).
        growth_factor = 1 + ix * 0.025
        month_num = ((month_start.month - 1) % 12) + 1
        seasonal = 1.0
        if month_num in [7, 8]:   seasonal = 1.20  # Summer
        if month_num in [11, 12]: seasonal = 1.35  # Holiday launch

        for day_offset in range(days_in_month):
            day = month_start + timedelta(days=day_offset)
            if day > today:
                break
            is_weekend = day.weekday() >= 5
            day_multi = 1.18 if is_weekend else 1.0

            for game in GAME_TITLES:
                game_factor = rng.uniform(0.6, 1.4)
                for cost_type, base in base_monthly.items():
                    if cost_type == "gpu" and game not in ["Galaxy Siege", "RaceX Online", "Neon Drift"]:
                        continue
                    daily_base = (base / days_in_month) * growth_factor * seasonal * day_multi * game_factor
                    noise = rng.uniform(0.88, 1.12)
                    for region in REGIONS:
                        region_factor = {"us-west1": 1.1, "eu-west1": 1.2, "asia-east1": 0.85,
                                         "us-east1": 1.0, "us-central1": 0.95}.get(region, 1.0)
                        cost = round(daily_base * noise * region_factor / len(REGIONS), 4)
                        if cost > 0:
                            records.append({
                                "date": day.isoformat(),
                                "cost_type": cost_type,
                                "game_title": game,
                                "region": region,
                                "cost": cost,
                                "currency": "USD",
                            })
    return records


# Historical backfill from BILLING_HISTORY_START → today; persisted afterwards.
_BILLING = state_store.load_or_build(
    "billing", lambda: build_billing_history(start_date=BILLING_HISTORY_START)
)


def billing_for(project: str):
    """Per-project billing history (base project reuses the eagerly-built one)."""
    if project == PROJECT_ID:
        return _BILLING
    return state_store.load_or_build(
        "billing",
        lambda: build_billing_history(start_date=BILLING_HISTORY_START, seed=seed_for(project, 99)),
        project=project,
    )


def build_security_findings(seed: int = 77):
    """Generate CIS benchmark findings across resources."""
    rng = random.Random(seed)
    findings = []
    cis_checks = [
        ("CIS-GCP-1.1",  "Ensure that corporate login credentials are used",            "identity",  "high",   "PASS"),
        ("CIS-GCP-1.2",  "Ensure 2-step verification is enforced for all users",        "identity",  "high",   "PASS"),
        ("CIS-GCP-1.4",  "Ensure service account keys are rotated within 90 days",     "iam",       "medium", "FAIL"),
        ("CIS-GCP-1.5",  "Ensure service accounts do not have admin privileges",        "iam",       "high",   "FAIL"),
        ("CIS-GCP-2.1",  "Ensure Cloud Audit Logs are configured properly",            "logging",   "medium", "PASS"),
        ("CIS-GCP-2.2",  "Ensure log retention policy is set",                          "logging",   "low",    "PASS"),
        ("CIS-GCP-3.1",  "Ensure the default network does not exist",                  "network",   "high",   "FAIL"),
        ("CIS-GCP-3.6",  "Ensure SSH access is restricted from internet",              "network",   "critical","FAIL"),
        ("CIS-GCP-3.7",  "Ensure RDP access is restricted from internet",              "network",   "critical","PASS"),
        ("CIS-GCP-4.1",  "Ensure OS Login is enabled for all instances",               "compute",   "high",   "FAIL"),
        ("CIS-GCP-4.3",  "Ensure Compute instances are not publicly exposed",          "compute",   "high",   "FAIL"),
        ("CIS-GCP-4.6",  "Ensure Compute instances do not use default service account","compute",   "medium", "FAIL"),
        ("CIS-GCP-5.1",  "Ensure Cloud Storage buckets are not publicly accessible",   "storage",   "critical","FAIL"),
        ("CIS-GCP-5.2",  "Ensure Cloud Storage buckets have uniform access control",   "storage",   "medium", "WARN"),
        ("CIS-GCP-6.1",  "Ensure Cloud SQL instances require SSL",                     "database",  "high",   "FAIL"),
        ("CIS-GCP-6.2",  "Ensure Cloud SQL databases do not have public IPs",         "database",  "high",   "FAIL"),
        ("CIS-GCP-6.3",  "Ensure automated backups are enabled for SQL instances",     "database",  "medium", "PASS"),
        ("CIS-GCP-7.1",  "Ensure BigQuery datasets are not publicly accessible",      "bigquery",  "critical","PASS"),
    ]

    finding_details = {
        "FAIL": [
            "Resource violates benchmark control. Immediate remediation recommended.",
            "Configuration drift detected. Resource no longer compliant with baseline.",
            "Automated scan found non-compliant setting on this resource.",
        ],
        "WARN": ["Resource partially meets requirements. Review and update configuration."],
        "PASS": ["Resource meets all requirements for this control."],
    }

    for check_id, title, category, severity, default_status in cis_checks:
        # Apply some randomness to status
        status = default_status
        if default_status == "FAIL" and rng.random() < 0.1:
            status = "WARN"

        affected_resources = rng.randint(1, 8) if status in ("FAIL", "WARN") else 0
        for i in range(max(1, affected_resources)):
            resource_name = f"{category}-resource-{rng.randint(1000, 9999)}"
            findings.append({
                "check_id": check_id,
                "title": title,
                "category": category,
                "severity": severity,
                "status": status,
                "resource_name": resource_name,
                "finding_details": rng.choice(finding_details[status]),
                "remediation_link": f"https://cloud.google.com/security/best-practices#{check_id.lower()}",
                "checked_at": (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=rng.randint(0, 6))).isoformat() + "Z",
            })
    return findings


_SECURITY = state_store.load_or_build("security_findings", build_security_findings)


def security_for(project: str):
    """Per-project security findings (base project reuses the eagerly-built one)."""
    if project == PROJECT_ID:
        return _SECURITY
    return state_store.load_or_build(
        "security_findings", lambda: build_security_findings(seed_for(project, 77)), project=project
    )


# ── Mirror extended-service collections into the state store ─────────────────
# The extended modules build their own datasets at import time. We register
# them with state_store so that:
#   1. Mutations to instances/sql/redis/etc. all persist to the same JSON.
#   2. /admin/mutate has a single authoritative store to nudge.
# Reads still go through the originating module's `_X` constant — we just
# point that constant at the persisted list so it survives restarts.
state_store.set_value("sql_instances",      _cloudsql_mod._SQL)        if not state_store.get("sql_instances")      else None
state_store.set_value("redis_instances",    _redis_mod._REDIS)         if not state_store.get("redis_instances")    else None
state_store.set_value("memcached_instances",_redis_mod._MEMCACHED)     if not state_store.get("memcached_instances")else None
state_store.set_value("bq_datasets",        _bq_mod._DATASETS)         if not state_store.get("bq_datasets")        else None
state_store.set_value("gke_clusters",       _gke_mod._CLUSTERS)        if not state_store.get("gke_clusters")       else None
state_store.set_value("loadbalancers",      _lb_mod._LBS)              if not state_store.get("loadbalancers")      else None
state_store.set_value("static_ips",         _net_mod._IPS)             if not state_store.get("static_ips")         else None
state_store.set_value("nats",               _net_mod._NATS)            if not state_store.get("nats")               else None
state_store.set_value("cdn",                _net_mod._CDN)             if not state_store.get("cdn")                else None
state_store.set_value("vpns",               _net_mod._VPNS)            if not state_store.get("vpns")               else None
state_store.set_value("egress",             _net_mod._EGRESS)          if not state_store.get("egress")             else None
state_store.set_value("buckets",            _storage_mod._BUCKETS)     if not state_store.get("buckets")            else None
state_store.set_value("orphan_disks",       _storage_mod._DISKS)       if not state_store.get("orphan_disks")       else None
state_store.set_value("snapshots",          _storage_mod._SNAPS)       if not state_store.get("snapshots")          else None

# Now point every module's local list back at the persisted version so the
# mutation in state_store is observed by the read endpoints.
_cloudsql_mod._SQL        = state_store.get("sql_instances")
_redis_mod._REDIS         = state_store.get("redis_instances")
_redis_mod._MEMCACHED     = state_store.get("memcached_instances")
_bq_mod._DATASETS         = state_store.get("bq_datasets")
_gke_mod._CLUSTERS        = state_store.get("gke_clusters")
_lb_mod._LBS              = state_store.get("loadbalancers")
_net_mod._IPS             = state_store.get("static_ips")
_net_mod._NATS            = state_store.get("nats")
_net_mod._CDN             = state_store.get("cdn")
_net_mod._VPNS            = state_store.get("vpns")
_net_mod._EGRESS          = state_store.get("egress")
_storage_mod._BUCKETS     = state_store.get("buckets")
_storage_mod._DISKS       = state_store.get("orphan_disks")
_storage_mod._SNAPS       = state_store.get("snapshots")


def get_metric_timeseries(resource_name, metric_type, hours=24):
    """Generate fake monitoring time-series data."""
    rng = random.Random(hash(resource_name + metric_type) % 10000)
    points = []
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    base = {"cpu_utilization": 35, "memory_utilization": 55, "gpu_utilization": 62,
            "disk_read_iops": 1200, "disk_write_iops": 800, "network_in_bytes": 50000000,
            "network_out_bytes": 120000000}.get(metric_type, 50)

    for i in range(hours * 4):  # 15-min intervals
        ts = now - timedelta(minutes=i * 15)
        # Simulate gaming traffic patterns (peak during evening US time)
        hour_of_day = ts.hour
        peak_multi = 1.0
        if 18 <= hour_of_day <= 23:  peak_multi = 1.45  # evening peak
        if 0 <= hour_of_day <= 5:    peak_multi = 0.60  # overnight low
        noise = rng.uniform(0.85, 1.15)
        value = round(base * peak_multi * noise, 3)
        value = max(0, min(100, value)) if metric_type.endswith("_utilization") else value
        points.append({
            "interval": {"startTime": (ts - timedelta(minutes=15)).isoformat() + "Z",
                         "endTime": ts.isoformat() + "Z"},
            "value": {"doubleValue": value},
        })
    return list(reversed(points))


# ─── Routes ───────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return jsonify({"status": "ok", "service": "mock-gcp", "project": PROJECT_ID,
                    "available_projects": KNOWN_PROJECTS})


# ── Compute Engine ─────────────────────────────────────────────────────────────
@app.get("/compute/v1/projects/<project>/aggregatedList/instances")
def list_instances(project):
    """Returns all VM instances grouped by zone (GCP aggregatedList format)."""
    items = {}
    for inst in instances_for(project):
        zone = inst["zone"].replace("zones/", "")
        key = f"zones/{zone}"
        if key not in items:
            items[key] = {"instances": []}
        items[key]["instances"].append(inst)
    return jsonify({"kind": "compute#instanceAggregatedList", "id": project,
                    "items": items, "selfLink": f"https://mock-gcp/{project}/instances"})


@app.get("/compute/v1/projects/<project>/zones/<zone>/instances/<name>")
def get_instance(project, zone, name):
    for inst in instances_for(project):
        if inst["name"] == name:
            return jsonify(inst)
    return jsonify({"error": "Not found"}), 404


@app.get("/compute/v1/projects/<project>/aggregatedList/disks")
def list_disks(project):
    rng = random.Random(seed_for(project, 55))
    disks = []
    for inst in instances_for(project):
        disks.append({
            "name": f"{inst['name']}-boot",
            "sizeGb": inst.get("diskSizeGb", 200),
            "type": inst.get("diskType", "pd-ssd"),
            "status": "READY",
            "zone": inst["zone"],
            "region": inst["region"],
            "lastAttachTimestamp": inst["creationTimestamp"],
            "lastAccessTimestamp": (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=rng.randint(0, 48))).isoformat() + "Z",
            "monthlyStorageCost": round(inst.get("diskSizeGb", 200) * 0.17 / 30, 4),
            "tags": inst.get("tags", {}),
        })
    return jsonify({"disks": disks})


# ── Cloud Monitoring ───────────────────────────────────────────────────────────
@app.get("/monitoring/v3/projects/<project>/timeSeries")
def time_series(project):
    metric_type = request.args.get("filter", "cpu_utilization").split("metric.type=")[-1].strip('"')
    resource_name = request.args.get("resource", "default")
    hours = int(request.args.get("hours", 24))
    points = get_metric_timeseries(resource_name, metric_type, hours)
    return jsonify({
        "timeSeries": [{
            "metric": {"type": metric_type, "labels": {"resource": resource_name}},
            "resource": {"type": "gce_instance"},
            "points": points,
        }]
    })


@app.get("/monitoring/v3/projects/<project>/summary")
def monitoring_summary(project):
    """Aggregate resource utilization summary for all instances."""
    rng = random.Random(seed_for(project, 88))
    summary = []
    for inst in instances_for(project):
        if inst.get("status") != "RUNNING":
            continue
        cpu = inst.get("currentCpuUtilization", rng.uniform(10, 90))
        mem = inst.get("currentMemoryUtilization", rng.uniform(20, 80))
        gpu = inst.get("currentGpuUtilization", None)
        label = "right-sized"
        if cpu < 20 and mem < 30:     label = "underutilized"
        elif cpu > 80 or mem > 85:    label = "oversized-candidate"

        entry = {
            "name": inst["name"],
            "region": inst["region"],
            "machineType": inst["machineTypeName"],
            "vcpus": inst["vcpus"],
            "memoryGb": inst["memoryGb"],
            "cpuUtil": round(cpu, 2),
            "memUtil": round(mem, 2),
            "hourlyCost": inst.get("hourlyCost", 0),
            "label": label,
            "tags": inst.get("tags", {}),
            "isSpot": inst.get("isSpot", False),
        }
        if gpu is not None:
            entry["gpuUtil"] = round(gpu, 2)
            entry["gpuType"] = inst.get("gpuType")
        summary.append(entry)
    return jsonify({"instances": summary, "total": len(summary)})


# ── Cloud Billing ──────────────────────────────────────────────────────────────
@app.get("/billing/v1/billingAccounts/<account>/reports")
def billing_reports(account):
    """Return all billing records; client can filter by date range."""
    start = request.args.get("start")
    end = request.args.get("end")
    records = billing_for(resolve_billing_project())
    if start:
        records = [r for r in records if r["date"] >= start]
    if end:
        records = [r for r in records if r["date"] <= end]
    return jsonify({"billingAccount": account, "records": records, "count": len(records)})


@app.get("/billing/v1/billingAccounts/<account>/summary")
def billing_summary(account):
    """Monthly aggregated costs."""
    monthly = {}
    for r in billing_for(resolve_billing_project()):
        ym = r["date"][:7]
        if ym not in monthly:
            monthly[ym] = {"period": ym, "total": 0, "by_type": {}, "by_game": {}, "by_region": {}}
        monthly[ym]["total"] = round(monthly[ym]["total"] + r["cost"], 2)
        ct = r["cost_type"]
        monthly[ym]["by_type"][ct] = round(monthly[ym]["by_type"].get(ct, 0) + r["cost"], 2)
        gm = r["game_title"]
        monthly[ym]["by_game"][gm] = round(monthly[ym]["by_game"].get(gm, 0) + r["cost"], 2)
        rg = r["region"]
        monthly[ym]["by_region"][rg] = round(monthly[ym]["by_region"].get(rg, 0) + r["cost"], 2)

    return jsonify({"billingAccount": account,
                    "monthly": sorted(monthly.values(), key=lambda x: x["period"])})


# ── Asset Inventory / Security ─────────────────────────────────────────────────
@app.get("/cloudasset/v1/projects/<project>/assets")
def list_assets(project):
    assets = []
    for inst in instances_for(project):
        assets.append({
            "name": f"//compute.googleapis.com/projects/{project}/zones/{inst['zone']}/instances/{inst['name']}",
            "assetType": "compute.googleapis.com/Instance",
            "resource": inst,
        })
    return jsonify({"assets": assets, "total": len(assets)})


@app.get("/security/v1/projects/<project>/findings")
def security_findings(project):
    findings = security_for(project)
    return jsonify({"findings": findings, "total": len(findings)})


@app.get("/security/v1/projects/<project>/summary")
def security_summary(project):
    security = security_for(project)
    total = len(security)
    by_status = {}
    by_severity = {}
    by_category = {}
    for f in security:
        s = f["status"]
        by_status[s] = by_status.get(s, 0) + 1
        sev = f["severity"]
        by_severity[sev] = by_severity.get(sev, 0) + 1
        cat = f["category"]
        by_category[cat] = by_category.get(cat, 0) + 1

    pass_rate = round(by_status.get("PASS", 0) / total * 100, 1) if total else 0
    return jsonify({
        "total_checks": total,
        "pass_rate": pass_rate,
        "by_status": by_status,
        "by_severity": by_severity,
        "by_category": by_category,
        "critical_count": by_severity.get("critical", 0),
        "high_count": by_severity.get("high", 0),
    })


# ── KMS / IAM ─────────────────────────────────────────────────────────────────
@app.get("/iam/v1/projects/<project>/serviceAccounts")
def service_accounts(project):
    rng = random.Random(seed_for(project, 33))
    sas = []
    for game in GAME_TITLES:
        game_slug = game.lower().replace(" ", "-")
        for role in ["compute", "storage", "db", "monitor"]:
            sas.append({
                "name": f"{game_slug}-{role}-sa@{project}.iam.gserviceaccount.com",
                "email": f"{game_slug}-{role}-sa@{project}.iam.gserviceaccount.com",
                "displayName": f"{game} {role.capitalize()} Service Account",
                "disabled": False,
                "keyRotationDays": rng.randint(30, 365),
                "hasAdminRoles": rng.random() < 0.15,
            })
    return jsonify({"serviceAccounts": sas})


# ── Storage ────────────────────────────────────────────────────────────────────
@app.get("/storage/v1/b")
def list_buckets():
    rng = random.Random(44)
    buckets = []
    for game in GAME_TITLES:
        game_slug = game.lower().replace(" ", "-")
        for bucket_type in ["assets", "backups", "logs", "cdn"]:
            size_gb = rng.randint(100, 50000)
            storage_class = rng.choice(["STANDARD", "NEARLINE", "COLDLINE", "ARCHIVE"])
            buckets.append({
                "name": f"{game_slug}-{bucket_type}-{rng.randint(1000,9999)}",
                "storageClass": storage_class,
                "location": rng.choice(["US", "EU", "ASIA"]),
                "sizeGb": size_gb,
                "objectCount": rng.randint(1000, 5000000),
                "publicAccess": rng.random() < 0.12,  # some buckets are public (security issue!)
                "lastAccessTimestamp": (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=rng.randint(0, 90))).isoformat() + "Z",
                "monthlyCost": round(size_gb * {"STANDARD": 0.02, "NEARLINE": 0.01,
                                                "COLDLINE": 0.004, "ARCHIVE": 0.0012}.get(storage_class, 0.02), 2),
                "tags": {"game": game, "type": bucket_type},
                "uniformBucketLevelAccess": rng.random() > 0.3,
            })
    return jsonify({"items": buckets})


# ── GKE Clusters ──────────────────────────────────────────────────────────────
@app.get("/container/v1/projects/<project>/locations/-/clusters")
def list_clusters(project):
    rng = random.Random(seed_for(project, 22))
    clusters = []
    for region in REGIONS:
        game = rng.choice(GAME_TITLES)
        game_slug = game.lower().replace(" ", "-")
        clusters.append({
            "name": f"gke-{game_slug}-{region}",
            "location": region,
            "currentMasterVersion": rng.choice(["1.27.8", "1.28.5", "1.29.2", "1.26.12"]),
            "currentNodeVersion": rng.choice(["1.27.8", "1.28.5", "1.29.2", "1.26.12"]),
            "status": "RUNNING",
            "nodeCount": rng.randint(3, 20),
            "autopilot": {"enabled": rng.random() < 0.3},
            "releaseChannel": {"channel": rng.choice(["REGULAR", "STABLE", "RAPID"])},
            "resourceUsageExportConfig": {"bigqueryDestination": {}},
            "endOfLifeDate": "2025-09-30" if rng.random() < 0.2 else "2026-12-31",
            "tags": {"game": game, "env": "production"},
        })
    return jsonify({"clusters": clusters})


# ── Egress / Network ──────────────────────────────────────────────────────────
@app.get("/compute/v1/projects/<project>/aggregatedList/networkUsage")
def network_usage(project):
    rng = random.Random(seed_for(project, 66))
    usage = []
    for src_region in REGIONS:
        for dst_region in REGIONS:
            if src_region == dst_region:
                continue
            for game in GAME_TITLES:
                gb_egress = rng.uniform(10, 2000)
                cost_per_gb = {"eu-west1": 0.12, "asia-east1": 0.12}.get(dst_region, 0.08)
                usage.append({
                    "sourceRegion": src_region,
                    "destRegion": dst_region,
                    "game": game,
                    "egressGb": round(gb_egress, 2),
                    "cost": round(gb_egress * cost_per_gb, 4),
                })
    return jsonify({"networkUsage": usage})


# ── Spot Instance Savings ─────────────────────────────────────────────────────
@app.get("/compute/v1/projects/<project>/spotSavings")
def spot_savings(project):
    rng = random.Random(seed_for(project, 11))
    records = []
    today = date.today()
    for m in range(12, 0, -1):
        month = today.replace(day=1) - timedelta(days=m * 30)
        for game in GAME_TITLES:
            total_hours = rng.randint(5000, 20000)
            spot_hours = int(total_hours * rng.uniform(0.2, 0.6))
            on_demand_rate = rng.uniform(0.30, 0.80)
            spot_rate = on_demand_rate * rng.uniform(0.2, 0.35)
            records.append({
                "period": month.strftime("%Y-%m"),
                "game": game,
                "totalInstanceHours": total_hours,
                "spotInstanceHours": spot_hours,
                "onDemandHours": total_hours - spot_hours,
                "spotSavings": round(spot_hours * (on_demand_rate - spot_rate), 2),
                "spotRatio": round(spot_hours / total_hours * 100, 1),
            })
    return jsonify({"spotSavings": records})


# ── Admin endpoints (state mutation + introspection) ─────────────────────────
# Celery hits /admin/mutate at the start of every ingest cycle. The mutation
# is small and bounded — see state_store.mutate_*.

@app.post("/admin/mutate")
def admin_mutate():
    """Apply a small bounded mutation to a project's persisted state.

    Accepts ?project=<id> (defaults to the base project). Idempotent in the
    sense that calling it twice in a row is fine — the mutation magnitude is
    small. Returns a per-collection diff summary so the caller can log what
    changed. The backend calls this once per account at the start of each
    ingest cycle.
    """
    project = request.args.get("project", PROJECT_ID)
    # Ensure the project's headline collections exist before drifting them.
    instances_for(project)
    billing_for(project)
    rng = random.Random()  # non-deterministic — drift should differ each call
    summary = {
        "project":   project,
        "compute":   state_store.mutate_compute(rng, project=project),
        "managed":   state_store.mutate_managed(rng, project=project),
        "storage":   state_store.mutate_storage(rng, project=project),
        "billing":   state_store.mutate_billing(rng, project=project),
        "at":        datetime.utcnow().isoformat() + "Z",
    }
    state_store.persist()
    return jsonify({"status": "ok", "mutations": summary})


@app.get("/admin/mutations")
def admin_mutations():
    """Return a project's mutation log (filtered by since=ISO and kinds=csv)."""
    project = request.args.get("project", PROJECT_ID)
    since = request.args.get("since")
    kinds = request.args.get("kinds")
    kinds_t = tuple(kinds.split(",")) if kinds else None
    return jsonify({"events": state_store.get_mutation_log(since=since, kinds=kinds_t, project=project)})


@app.get("/admin/state-info")
def admin_state_info():
    """Quick sanity endpoint — sizes of each collection."""
    pool_count = sum(len(c.get("nodePools") or []) for c in _gke_mod._CLUSTERS)
    return jsonify({
        "instances":           len(_INSTANCES),
        "billing":             len(_BILLING),
        "security":            len(_SECURITY),
        "sql_instances":       len(_cloudsql_mod._SQL),
        "redis_instances":     len(_redis_mod._REDIS),
        "memcached_instances": len(_redis_mod._MEMCACHED),
        "bq_datasets":         len(_bq_mod._DATASETS),
        "gke_clusters":        len(_gke_mod._CLUSTERS),
        "gke_nodepools":       pool_count,
        "loadbalancers":       len(_lb_mod._LBS),
        "static_ips":          len(_net_mod._IPS),
        "buckets":             len(_storage_mod._BUCKETS),
        "orphan_disks":        len(_storage_mod._DISKS),
        "mutation_log":        len(state_store.get_mutation_log()),
    })


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    print(f"[Mock GCP] Starting on port {port} — project: {PROJECT_ID}")
    print(f"[Mock GCP] Compute: {len(_INSTANCES)} instances | Billing: {len(_BILLING)} base records | Security: {len(_SECURITY)} checks")
    print(f"[Mock GCP] Extended: "
          f"{len(_cloudsql_mod._SQL)} SQL | "
          f"{len(_redis_mod._REDIS)} Redis + {len(_redis_mod._MEMCACHED)} Memcached | "
          f"{len(_bq_mod._DATASETS)} BQ | "
          f"{len(_gke_mod._CLUSTERS)} GKE | "
          f"{len(_lb_mod._LBS)} LB | "
          f"{len(_net_mod._IPS)} IPs ({sum(1 for i in _net_mod._IPS if not i['inUse'])} unused) | "
          f"{len(_net_mod._NATS)} NAT | {len(_net_mod._CDN)} CDN | {len(_net_mod._VPNS)} VPN | "
          f"{len(_storage_mod._BUCKETS)} buckets | {len(_storage_mod._DISKS)} orphan disks | {len(_storage_mod._SNAPS)} snapshot policies | "
          f"{len(_billing_ext_mod._BILLING_EXT)} ext-billing records")
    app.run(host="0.0.0.0", port=port, debug=False)
