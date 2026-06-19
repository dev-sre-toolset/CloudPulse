"""Extended storage — buckets enriched with lifecycle, access patterns, versioning,
orphan disks, and snapshot retention.
"""
import random
from flask import Blueprint, jsonify, request

from .common import GAME_TITLES, REGIONS, game_slug, utc_iso_now, collection_for

bp = Blueprint("storage_ext", __name__)

CLASS_RATES = {"STANDARD": 0.02, "NEARLINE": 0.01, "COLDLINE": 0.004, "ARCHIVE": 0.0012}


def build_buckets_ext(seed: int = 8001):
    """~30 buckets with lifecycle flags & last-access tracking."""
    rng = random.Random(seed)
    buckets = []
    purposes = [
        ("assets",     ["STANDARD"],                      0,   5),
        ("cdn",        ["STANDARD"],                      0,   2),
        ("backups",    ["NEARLINE", "COLDLINE"],          60,  180),
        ("logs",       ["STANDARD", "NEARLINE"],          30,  120),
        ("snapshots",  ["NEARLINE", "COLDLINE", "ARCHIVE"], 90, 400),
        ("archive",    ["COLDLINE", "ARCHIVE"],           180, 900),
    ]
    for game in GAME_TITLES:
        for purpose, classes, lo, hi in purposes:
            size_gb = rng.randint(200, 80000)
            last_access_days = rng.randint(lo, hi)
            # Current class is sometimes WRONG vs access pattern
            if purpose in ("assets", "cdn"):
                storage_class = "STANDARD"
            else:
                storage_class = rng.choice(classes)
                # 35% chance bucket is on too-hot tier for its access pattern
                if rng.random() < 0.35:
                    storage_class = "STANDARD"

            lifecycle = bool(rng.random() > 0.55) if purpose != "assets" else bool(rng.random() > 0.3)
            versioned = rng.random() > 0.6
            versioned_objects_gb = round(size_gb * rng.uniform(0.05, 0.45), 2) if versioned else 0
            rate = CLASS_RATES[storage_class]
            monthly_cost = round(size_gb * rate + versioned_objects_gb * rate, 2)

            buckets.append({
                "name": f"{game_slug(game)}-{purpose}-{rng.randint(1000,9999)}",
                "purpose": purpose,
                "storageClass": storage_class,
                "location": rng.choice(["US", "EU", "ASIA", "US-CENTRAL1"]),
                "sizeGb": size_gb,
                "objectCount": rng.randint(5000, 6_000_000),
                "lastAccessDays": last_access_days,
                "lastAccessTimestamp": utc_iso_now(days_ago=last_access_days),
                "publicAccess": rng.random() < 0.08,
                "uniformBucketLevelAccess": rng.random() > 0.3,
                "versioningEnabled": versioned,
                "versionedObjectsGb": versioned_objects_gb,
                "lifecycleRulesConfigured": lifecycle,
                "retentionPolicyDays": rng.choice([None, 90, 180, 365, 2555]) if purpose in ("backups", "archive", "snapshots") else None,
                "monthlyCost": monthly_cost,
                "tags": {"game": game, "purpose": purpose},
                "createdAt": utc_iso_now(days_ago=rng.randint(180, 1400)),
            })
    return buckets


def build_persistent_disks(seed: int = 8101):
    """Snapshot of persistent disks — including orphans (detached)."""
    rng = random.Random(seed)
    disks = []
    # Attached disks on compute instances already exist in server.py — emit orphans here
    orphans = [
        ("galaxy-siege-legacy-data",       "us-west1",   500,  "pd-ssd", 47),
        ("racex-migration-snapshot-src",   "us-east1",   1000, "pd-standard", 92),
        ("battle-royalez-old-db",          "eu-west1",   2000, "pd-ssd", 31),
        ("dungeon-beta-assets",            "us-central1",300,  "pd-balanced", 120),
        ("neon-drift-cloned-db",           "asia-east1", 1000, "pd-ssd", 65),
        ("ops-backup-temp",                "us-west1",   500,  "pd-standard", 280),
        ("migration-stage-a",              "us-east1",   100,  "pd-ssd", 14),
        ("migration-stage-b",              "us-east1",   100,  "pd-ssd", 14),
    ]
    for nm, region, gb, disk_type, detached_days in orphans:
        monthly_rate = {"pd-ssd": 0.17, "pd-balanced": 0.10, "pd-standard": 0.04, "pd-extreme": 0.29}.get(disk_type, 0.17)
        disks.append({
            "name": f"disk-{nm}",
            "region": region,
            "zone": f"{region}-{rng.choice(['a','b','c'])}",
            "sizeGb": gb,
            "diskType": disk_type,
            "status": "READY",
            "attachedTo": None,
            "detachedDays": detached_days,
            "monthlyCost": round(gb * monthly_rate, 2),
            "lastAttachTimestamp": utc_iso_now(days_ago=detached_days + rng.randint(1, 30)),
            "orphan": True,
            "tags": {"env": "unknown"},
        })
    return disks


def build_snapshots(seed: int = 8201):
    """Persistent disk snapshots with retention counts."""
    rng = random.Random(seed)
    snaps = []
    for game in GAME_TITLES:
        # Automated daily snapshots — some with huge backlog
        count = rng.choice([14, 30, 90, 365])
        per_snap_gb = rng.randint(50, 800)
        snaps.append({
            "name": f"snap-policy-{game_slug(game)}",
            "resourceTargets": [f"db-{game_slug(game)}-prod-main"],
            "region": rng.choice(["us-west1", "us-east1", "eu-west1"]),
            "retentionDays": count,
            "snapshotCount": count,
            "totalStorageGb": count * per_snap_gb,
            "monthlyCost": round(count * per_snap_gb * 0.026, 2),
            "schedule": "DAILY",
            "tags": {"game": game},
        })
    return snaps


_BUCKETS = build_buckets_ext()
_DISKS = build_persistent_disks()
_SNAPS = build_snapshots()


@bp.get("/storage/v2/b")
def list_buckets_ext():
    # No project in the GCS bucket path — the backend passes ?project=<id>.
    items = collection_for(request.args.get("project"), "buckets", 8001, build_buckets_ext)
    return jsonify({"items": items, "total": len(items)})


@bp.get("/compute/v1/projects/<project>/aggregatedList/orphanDisks")
def list_orphan_disks(project):
    items = collection_for(project, "orphan_disks", 8101, build_persistent_disks)
    return jsonify({"items": items, "total": len(items)})


@bp.get("/compute/v1/projects/<project>/snapshotPolicies")
def list_snapshot_policies(project):
    items = collection_for(project, "snapshots", 8201, build_snapshots)
    return jsonify({"items": items, "total": len(items)})
