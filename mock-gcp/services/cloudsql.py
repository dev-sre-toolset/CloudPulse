"""Cloud SQL — managed relational databases (MySQL / PostgreSQL)."""
import random
from flask import Blueprint, jsonify

from .common import GAME_TITLES, REGIONS, ZONES, game_slug, utc_iso_now, collection_for

bp = Blueprint("cloudsql", __name__)

SQL_TIERS = {
    "db-f1-micro":        {"vcpus": 1,  "memory_gb": 0.6,  "hourly": 0.025},
    "db-g1-small":        {"vcpus": 1,  "memory_gb": 1.7,  "hourly": 0.05},
    "db-n1-standard-2":   {"vcpus": 2,  "memory_gb": 7.5,  "hourly": 0.145},
    "db-n1-standard-4":   {"vcpus": 4,  "memory_gb": 15,   "hourly": 0.29},
    "db-n1-standard-8":   {"vcpus": 8,  "memory_gb": 30,   "hourly": 0.58},
    "db-n1-standard-16":  {"vcpus": 16, "memory_gb": 60,   "hourly": 1.16},
    "db-n1-highmem-4":    {"vcpus": 4,  "memory_gb": 26,   "hourly": 0.39},
    "db-n1-highmem-8":    {"vcpus": 8,  "memory_gb": 52,   "hourly": 0.78},
}


def build_sql_instances(seed: int = 2001):
    """~30 Cloud SQL instances across games and environments."""
    rng = random.Random(seed)
    instances = []
    idx = 1

    # Primary DBs per game per env
    for game in GAME_TITLES:
        for env in ["prod", "staging", "dev"]:
            region = rng.choice(["us-west1", "us-east1", "eu-west1"])
            tier = rng.choice(list(SQL_TIERS.keys())[3:])  # standard sizes & above for prod-like
            if env != "prod":
                tier = rng.choice(list(SQL_TIERS.keys())[:5])  # smaller for non-prod
            spec = SQL_TIERS[tier]
            disk_gb = rng.choice([100, 200, 500, 1000, 2000])
            cpu_util = rng.uniform(8, 55) if env == "prod" else rng.uniform(2, 25)
            mem_util = rng.uniform(30, 85) if env == "prod" else rng.uniform(15, 45)
            # non-prod often has excessive backup retention & PITR enabled unnecessarily
            backup_days = rng.choice([30, 14, 7]) if env != "prod" else rng.choice([7, 14, 30])
            pitr = (env != "prod" and rng.random() < 0.55) or (env == "prod" and rng.random() < 0.85)
            replicas = rng.randint(1, 3) if env == "prod" else 0
            ha = env == "prod" and rng.random() > 0.2

            instances.append({
                "name": f"sql-{game_slug(game)}-{env}-01",
                "project": "scaletech-prod",
                "databaseVersion": rng.choice(["POSTGRES_14", "POSTGRES_15", "MYSQL_8_0"]),
                "region": region,
                "gceZone": f"{region}-{rng.choice(['a','b','c'])}",
                "tier": tier,
                "vcpus": spec["vcpus"],
                "memoryGb": spec["memory_gb"],
                "diskSizeGb": disk_gb,
                "diskType": "PD_SSD",
                "state": "RUNNABLE",
                "availabilityType": "REGIONAL" if ha else "ZONAL",
                "currentCpuUtilization": round(cpu_util, 2),
                "currentMemoryUtilization": round(mem_util, 2),
                "currentDiskUtilization": round(rng.uniform(25, 75), 2),
                "connectionsAvg": rng.randint(5, 400) if env == "prod" else rng.randint(1, 30),
                "connectionsMax": rng.choice([100, 200, 400, 1000]),
                "hourlyCost": round(spec["hourly"] * (2.0 if ha else 1.0) * rng.uniform(0.95, 1.1), 4),
                "storageMonthlyCost": round(disk_gb * 0.17, 2),
                "backupRetentionDays": backup_days,
                "pointInTimeRecoveryEnabled": pitr,
                "publicIpEnabled": env != "prod" and rng.random() < 0.35,
                "sslMode": rng.choice(["REQUIRE", "ALLOW_UNENCRYPTED", "REQUIRE"]),
                "replicaCount": replicas,
                "tags": {"game": game, "env": env, "role": "database"},
                "labels": {"game-title": game_slug(game), "environment": env},
                "createdAt": utc_iso_now(days_ago=rng.randint(60, 900)),
            })
            idx += 1

    # A few archival / read-only reporting DBs that are idle
    for game in GAME_TITLES[:3]:
        tier = "db-n1-standard-4"
        spec = SQL_TIERS[tier]
        instances.append({
            "name": f"sql-{game_slug(game)}-reporting-archive",
            "project": "scaletech-prod",
            "databaseVersion": "POSTGRES_13",
            "region": "us-central1",
            "gceZone": "us-central1-b",
            "tier": tier,
            "vcpus": spec["vcpus"],
            "memoryGb": spec["memory_gb"],
            "diskSizeGb": 500,
            "diskType": "PD_SSD",
            "state": "RUNNABLE",
            "availabilityType": "REGIONAL",
            "currentCpuUtilization": round(rng.uniform(1, 6), 2),
            "currentMemoryUtilization": round(rng.uniform(8, 18), 2),
            "currentDiskUtilization": round(rng.uniform(35, 55), 2),
            "connectionsAvg": rng.randint(0, 4),
            "connectionsMax": 100,
            "hourlyCost": round(spec["hourly"] * 2.0, 4),
            "storageMonthlyCost": 85.0,
            "backupRetentionDays": 30,
            "pointInTimeRecoveryEnabled": True,
            "publicIpEnabled": False,
            "sslMode": "REQUIRE",
            "replicaCount": 1,
            "tags": {"game": game, "env": "archive", "role": "reporting"},
            "labels": {"game-title": game_slug(game), "environment": "archive"},
            "createdAt": utc_iso_now(days_ago=rng.randint(500, 1200)),
        })

    return instances


_SQL = build_sql_instances()


@bp.get("/sql/v1/projects/<project>/instances")
def list_sql_instances(project):
    items = collection_for(project, "sql_instances", 2001, build_sql_instances)
    return jsonify({"kind": "sql#instancesList", "items": items, "totalSize": len(items)})


@bp.get("/sql/v1/projects/<project>/instances/<name>")
def get_sql_instance(project, name):
    for i in collection_for(project, "sql_instances", 2001, build_sql_instances):
        if i["name"] == name:
            return jsonify(i)
    return jsonify({"error": "Not found"}), 404


def get_all_sql_instances():
    """Exposed for the server to count / link to billing (base project)."""
    return _SQL
