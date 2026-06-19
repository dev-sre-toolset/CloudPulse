"""Persisted state for the mock GCP server.

Why this exists
---------------
The original mock-gcp built every dataset once at process import using a fixed
seed. That meant every Celery ingest cycle pulled the *exact same* numbers, so
the platform never showed real progress (no scale-down, no idle VM going away,
no new infra appearing). Worse, restarting the container reset everything.

This module gives the mock a single source of truth on disk:

    /data/mock_gcp_state.json   (mounted from a Docker volume)

Each builder calls ``load_or_build(name, factory)``:
  * If the JSON has an entry for ``name``, return it as-is.
  * Otherwise call ``factory()``, save the result, return it.

Mutators (``mutate_*``) update the in-memory lists in place and call
``persist()`` to write the whole snapshot back to disk. The next read sees the
new values; on container restart the disk state is replayed.

The mutation is small and bounded — drift, not chaos — so optimisation
recommendations remain stable enough to track over time but the dashboards
move with reality.
"""
from __future__ import annotations

import json
import logging
import os
import random
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger(__name__)

STATE_DIR  = Path(os.environ.get("MOCK_GCP_STATE_DIR", "/data"))
STATE_FILE = STATE_DIR / "mock_gcp_state.json"

# The original (single-tenant) dataset lives under this project id. When the
# on-disk state predates multi-account support we migrate it under this key.
BASE_PROJECT = os.environ.get("MOCK_GCP_BASE_PROJECT", "scaletech-prod")

# Collection names that, if found at the top level of an old state file, signal
# the legacy flat (single-project) layout that needs migrating.
_LEGACY_KEYS = {"instances", "billing", "security_findings", "mutation_log"}

_lock      = threading.Lock()
# New layout: {project_id: {collection_name: data}}
_state: dict[str, Any] = {}
_loaded    = False


def _ensure_dir() -> None:
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
    except Exception as e:  # read-only volume in CI etc. — fall back to /tmp
        log.warning("state dir %s not writable (%s), falling back to /tmp", STATE_DIR, e)
        global STATE_FILE
        STATE_FILE = Path("/tmp/mock_gcp_state.json")


def _load_disk() -> dict:
    _ensure_dir()
    if not STATE_FILE.exists():
        return {}
    try:
        with STATE_FILE.open("r") as fh:
            raw = json.load(fh)
    except Exception as e:
        log.warning("could not parse %s (%s), starting fresh", STATE_FILE, e)
        return {}
    # Migrate legacy flat layout → nested under BASE_PROJECT.
    if raw and _LEGACY_KEYS & set(raw.keys()):
        log.info("state_store: migrating legacy flat state under project %s", BASE_PROJECT)
        return {BASE_PROJECT: raw}
    return raw


def _flush_disk() -> None:
    _ensure_dir()
    tmp = STATE_FILE.with_suffix(".tmp")
    with tmp.open("w") as fh:
        json.dump(_state, fh, default=str)
    tmp.replace(STATE_FILE)


def _ensure_loaded() -> None:
    global _loaded
    if _loaded:
        return
    with _lock:
        if _loaded:
            return
        _state.update(_load_disk())
        _loaded = True


def _proj(project: str) -> dict:
    """Return the (mutable) collections dict for a project, creating it lazily."""
    return _state.setdefault(project, {})


def projects() -> list[str]:
    """List the project ids that currently have state built."""
    _ensure_loaded()
    return sorted(_state.keys())


def load_or_build(name: str, factory: Callable[[], Any], project: str = BASE_PROJECT) -> Any:
    """Return the persisted value for ``project/name``, or build + save + return it."""
    _ensure_loaded()
    bucket = _proj(project)
    if name in bucket:
        return bucket[name]
    with _lock:
        bucket = _proj(project)
        if name in bucket:
            return bucket[name]
        log.info("state_store: building %s for project %s for the first time", name, project)
        bucket[name] = factory()
        _flush_disk()
        return bucket[name]


def get(name: str, default: Any = None, project: str = BASE_PROJECT) -> Any:
    _ensure_loaded()
    return _proj(project).get(name, default)


def set_value(name: str, value: Any, project: str = BASE_PROJECT) -> None:
    _ensure_loaded()
    with _lock:
        _proj(project)[name] = value
        _flush_disk()


def persist() -> None:
    """Write the current snapshot to disk after a mutation."""
    with _lock:
        _flush_disk()


# ── Mutation primitives ──────────────────────────────────────────────────────
# These are intentionally bounded: cost-per-month should drift by single-digit
# percent per cycle so dashboards feel alive without losing analytical signal.

def _today_iso() -> str:
    return datetime.now(timezone.utc).replace(tzinfo=None).date().isoformat()


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + "Z"


def _record_mutation(kind: str, project: str = BASE_PROJECT, **payload) -> None:
    """Append a row to the project's mutation_log so we can reconstruct what
    changed between any two ingest cycles. Used by the new-infra-cost panel."""
    log_entries = _proj(project).setdefault("mutation_log", [])
    log_entries.append({"at": _now_iso(), "kind": kind, **payload})
    # Keep the log bounded — last 5 000 events is plenty for 1y at hourly cadence
    if len(log_entries) > 5000:
        del log_entries[: len(log_entries) - 5000]


def _drift(value: float, *, pct: float, rng: random.Random,
           lo: float = 0.0, hi: float | None = None) -> float:
    delta = value * rng.uniform(-pct, pct)
    out = value + delta
    out = max(lo, out)
    if hi is not None:
        out = min(hi, out)
    return round(out, 4)


def mutate_compute(rng: random.Random, project: str = BASE_PROJECT) -> dict:
    """Drift compute utilisation, occasionally stop/start an instance,
    occasionally provision a brand-new VM (tracked in mutation_log)."""
    bucket = _proj(project)
    instances = bucket.get("instances") or []
    summary = {"drifted": 0, "stopped": 0, "started": 0, "provisioned": 0, "decommissioned": 0}
    for inst in instances:
        if inst.get("status") == "RUNNING":
            inst["currentCpuUtilization"] = _drift(
                inst.get("currentCpuUtilization", 30), pct=0.10, rng=rng, lo=0, hi=100
            )
            inst["currentMemoryUtilization"] = _drift(
                inst.get("currentMemoryUtilization", 50), pct=0.08, rng=rng, lo=0, hi=100
            )
            if "currentGpuUtilization" in inst:
                inst["currentGpuUtilization"] = _drift(
                    inst["currentGpuUtilization"], pct=0.12, rng=rng, lo=0, hi=100
                )
            summary["drifted"] += 1
        # 1.5 % chance per cycle of an instance flipping state
        roll = rng.random()
        if inst.get("status") == "RUNNING" and roll < 0.015:
            inst["status"] = "TERMINATED"
            summary["stopped"] += 1
            _record_mutation("instance_stopped", project, name=inst["name"], region=inst.get("region"))
        elif inst.get("status") == "TERMINATED" and roll < 0.015:
            inst["status"] = "RUNNING"
            summary["started"] += 1
            _record_mutation("instance_started", project, name=inst["name"], region=inst.get("region"))

    # Occasional brand-new provision — keeps the "new infra cost" panel alive.
    if rng.random() < 0.30:
        from server import GAME_TITLES, REGIONS, ZONES, MACHINE_TYPES, make_instance_name  # local import to avoid cycle
        game = rng.choice(GAME_TITLES)
        region = rng.choice(REGIONS)
        zone = rng.choice(ZONES[region])
        mtype = rng.choice(["n1-standard-4", "n1-standard-8", "e2-standard-4"])
        spec = MACHINE_TYPES[mtype]
        idx = max((int(i.get("id", "0")) for i in instances), default=4_000_000) + 1
        # Pick a name that doesn't collide
        name_idx = sum(1 for i in instances if game.lower().replace(" ", "-") in i["name"]) + 1
        new_inst = {
            "id": str(idx),
            "name": make_instance_name(game, name_idx, "gs-new"),
            "machineType": f"zones/{zone}/machineTypes/{mtype}",
            "machineTypeName": mtype,
            "zone": f"zones/{zone}",
            "region": region,
            "status": "RUNNING",
            "cpuPlatform": "Intel Cascade Lake",
            "vcpus": spec["vcpus"],
            "memoryGb": spec["memory_gb"],
            "diskSizeGb": rng.choice([100, 200]),
            "diskType": "pd-balanced",
            "currentCpuUtilization": round(rng.uniform(20, 60), 2),
            "currentMemoryUtilization": round(rng.uniform(30, 70), 2),
            "hourlyCost": round(spec["base_cost"] * rng.uniform(0.95, 1.05), 4),
            "discountFactor": 0.85,
            "tags": {"game": game, "env": "production", "role": "game-server"},
            "labels": {"game-title": game.lower().replace(" ", "-"), "environment": "production"},
            "creationTimestamp": _now_iso(),
            "networkInterfaces": [{"networkIP": f"10.{rng.randint(1,254)}.{rng.randint(1,254)}.{rng.randint(1,254)}"}],
            "scheduling": {"preemptible": False},
            "isSpot": False,
        }
        instances.append(new_inst)
        summary["provisioned"] += 1
        monthly_cost = new_inst["hourlyCost"] * 730 * new_inst.get("discountFactor", 1.0)
        _record_mutation(
            "instance_provisioned", project,
            name=new_inst["name"], region=region, machine_type=mtype,
            monthly_cost=round(monthly_cost, 2), category="compute",
        )

    # Occasional permanent decommission — pick a long-stopped one to free
    stopped = [i for i in instances if i.get("status") == "TERMINATED"]
    if stopped and rng.random() < 0.20:
        victim = rng.choice(stopped)
        instances.remove(victim)
        summary["decommissioned"] += 1
        _record_mutation("instance_decommissioned", project, name=victim["name"], region=victim.get("region"))

    bucket["instances"] = instances
    return summary


def mutate_managed(rng: random.Random, project: str = BASE_PROJECT) -> dict:
    """Drift CPU/mem/usage on Cloud SQL, Redis, Memcached, GKE node pools."""
    bucket = _proj(project)
    summary = {"sql": 0, "redis": 0, "memcached": 0, "gke_pools": 0}
    for k in ("sql_instances", "redis_instances", "memcached_instances"):
        for r in bucket.get(k, []):
            if "currentCpuUtilization" in r:
                r["currentCpuUtilization"] = _drift(r["currentCpuUtilization"], pct=0.08, rng=rng, lo=0, hi=100)
            if "currentMemoryUtilization" in r:
                r["currentMemoryUtilization"] = _drift(r["currentMemoryUtilization"], pct=0.07, rng=rng, lo=0, hi=100)
            if "currentUsagePct" in r:
                r["currentUsagePct"] = _drift(r["currentUsagePct"], pct=0.10, rng=rng, lo=0, hi=100)
            summary[k.split("_")[0]] = summary.get(k.split("_")[0], 0) + 1

    # GKE node pools live nested inside each cluster's `nodePools` list.
    for cluster in bucket.get("gke_clusters", []):
        for pool in cluster.get("nodePools") or []:
            if "currentCpuUtilization" in pool:
                pool["currentCpuUtilization"] = _drift(pool["currentCpuUtilization"], pct=0.08, rng=rng, lo=0, hi=100)
            if "currentMemoryUtilization" in pool:
                pool["currentMemoryUtilization"] = _drift(pool["currentMemoryUtilization"], pct=0.07, rng=rng, lo=0, hi=100)
            summary["gke_pools"] += 1

    # Occasional Redis tier downgrade (operator implemented an optimisation)
    redis = bucket.get("redis_instances", [])
    if redis and rng.random() < 0.05:
        target = rng.choice(redis)
        if target.get("tier") == "STANDARD_HA":
            old_cost = float(target.get("monthlyCost", 0) or 0)
            target["tier"] = "BASIC"
            target["monthlyCost"] = round(old_cost * 0.40, 2)
            saving = round(old_cost - target["monthlyCost"], 2)
            _record_mutation(
                "redis_downgraded", project, name=target["name"], region=target.get("region"),
                monthly_saving=saving, category="cache",
            )

    # Occasional GKE pool resize (walk into the nested pools)
    if rng.random() < 0.10:
        candidate_pools = []
        for cluster in bucket.get("gke_clusters", []):
            for pool in cluster.get("nodePools") or []:
                if int(pool.get("currentNodeCount", 0) or 0) >= 4:
                    candidate_pools.append((cluster, pool))
        if candidate_pools:
            cluster, pool = rng.choice(candidate_pools)
            nodes = int(pool["currentNodeCount"])
            new_count = nodes - 1
            old_cost = float(pool.get("monthlyCost", 0) or 0)
            new_cost = round(old_cost * (new_count / nodes), 2)
            pool["currentNodeCount"] = new_count
            pool["monthlyCost"] = new_cost
            _record_mutation(
                "gke_pool_scaled_down", project,
                name=f"{cluster['name']}/{pool['name']}", region=cluster.get("location"),
                from_nodes=nodes, to_nodes=new_count,
                monthly_saving=round(old_cost - new_cost, 2), category="kubernetes",
            )
    return summary


def mutate_storage(rng: random.Random, project: str = BASE_PROJECT) -> dict:
    """Drift bucket access ages; occasionally mark an orphan disk as deleted."""
    bucket = _proj(project)
    summary = {"buckets_aged": 0, "orphan_disks_deleted": 0}
    for b in bucket.get("buckets", []):
        b["lastAccessDays"] = max(0, int(b.get("lastAccessDays", 0)) + rng.choice([-1, 0, 1, 1]))
        summary["buckets_aged"] += 1
    disks = bucket.get("orphan_disks", [])
    if disks and rng.random() < 0.10:
        victim = rng.choice(disks)
        disks.remove(victim)
        summary["orphan_disks_deleted"] += 1
        saving = float(victim.get("monthlyCost", 0) or 0)
        _record_mutation(
            "orphan_disk_deleted", project, name=victim.get("name"), region=victim.get("region"),
            monthly_saving=saving, category="storage",
        )
    return summary


def mutate_billing(rng: random.Random, project: str = BASE_PROJECT) -> dict:
    """Append today's billing rows if they're missing.

    Real GCP billing surfaces yesterday's data the next morning; here we just
    make sure each ingest cycle finds a fresh per-day record so MoM trend
    panels keep moving.
    """
    from server import GAME_TITLES, REGIONS  # avoid cycle
    bucket = _proj(project)
    rows = bucket.get("billing", [])
    today = date.today()
    have = {(r["date"], r["cost_type"], r["game_title"], r["region"]) for r in rows}

    base_monthly = {
        "compute":  62000, "gpu": 28000, "storage": 8500,
        "network": 14000, "database": 11000, "other": 3500,
    }
    days_in_month = 30
    appended = 0
    for cost_type, base in base_monthly.items():
        for game in GAME_TITLES:
            if cost_type == "gpu" and game not in ("Galaxy Siege", "RaceX Online", "Neon Drift"):
                continue
            for region in REGIONS:
                key = (today.isoformat(), cost_type, game, region)
                if key in have:
                    continue
                game_factor = rng.uniform(0.7, 1.3)
                region_factor = {"us-west1": 1.1, "eu-west1": 1.2, "asia-east1": 0.85,
                                 "us-east1": 1.0, "us-central1": 0.95}.get(region, 1.0)
                noise = rng.uniform(0.9, 1.1)
                cost = round(base / days_in_month * game_factor * region_factor * noise / len(REGIONS), 4)
                if cost > 0:
                    rows.append({
                        "date": today.isoformat(), "cost_type": cost_type,
                        "game_title": game, "region": region,
                        "cost": cost, "currency": "USD",
                    })
                    appended += 1
    bucket["billing"] = rows
    return {"appended_today": appended}


def get_mutation_log(since: str | None = None, kinds: tuple[str, ...] | None = None,
                     project: str = BASE_PROJECT) -> list[dict]:
    """Return mutation events for a project. ``since`` is an ISO timestamp / date prefix."""
    _ensure_loaded()
    out = _proj(project).get("mutation_log", [])
    if since:
        out = [e for e in out if e.get("at", "") >= since]
    if kinds:
        out = [e for e in out if e.get("kind") in kinds]
    return out
