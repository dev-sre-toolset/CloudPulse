"""Memorystore — Redis & Memcached managed caches."""
import random
from flask import Blueprint, jsonify

from .common import GAME_TITLES, REGIONS, game_slug, utc_iso_now, collection_for

bp = Blueprint("memorystore", __name__)


def build_redis_instances(seed: int = 3001):
    """~15 Redis instances — leaderboard cache, session cache, matchmaking queues."""
    rng = random.Random(seed)
    instances = []

    roles = [
        ("leaderboard", "STANDARD_HA", [8, 16, 32]),
        ("session",     "STANDARD_HA", [4, 8, 16]),
        ("matchmaking", "BASIC",       [2, 4, 8]),
        ("ratelimit",   "BASIC",       [1, 2, 4]),
    ]

    for game in GAME_TITLES:
        for role, default_tier, sizes in roles:
            if role == "ratelimit" and rng.random() < 0.4:
                continue  # not every game has this
            tier = default_tier
            # Some non-prod on Standard HA tier when Basic would suffice
            if role in ("matchmaking", "ratelimit") and rng.random() < 0.35:
                tier = "STANDARD_HA"
            size_gb = rng.choice(sizes)
            # Heavy over-provisioning is common
            usage_pct = rng.uniform(12, 78)
            if role == "ratelimit":
                usage_pct = rng.uniform(5, 20)
            hourly_rate = 0.049 if tier == "BASIC" else 0.125
            region = rng.choice(["us-west1", "us-east1", "eu-west1", "us-central1"])

            instances.append({
                "name": f"redis-{game_slug(game)}-{role}",
                "displayName": f"{game} {role.title()} Cache",
                "tier": tier,
                "memorySizeGb": size_gb,
                "currentUsageGb": round(size_gb * usage_pct / 100, 2),
                "currentUsagePct": round(usage_pct, 2),
                "redisVersion": rng.choice(["REDIS_6_X", "REDIS_7_0"]),
                "region": region,
                "locationId": f"{region}-{rng.choice(['a','b','c'])}",
                "state": "READY",
                "authEnabled": rng.random() > 0.25,
                "transitEncryptionMode": rng.choice(["SERVER_AUTHENTICATION", "DISABLED"]),
                "connectionsAvg": rng.randint(50, 2500) if role != "ratelimit" else rng.randint(10, 150),
                "maxmemoryPolicy": rng.choice(["allkeys-lru", "volatile-lru", "noeviction"]),
                "replicaCount": 2 if tier == "STANDARD_HA" else 0,
                "hourlyCost": round(size_gb * hourly_rate * rng.uniform(0.95, 1.1), 4),
                "monthlyCost": round(size_gb * hourly_rate * 730, 2),
                "tags": {"game": game, "role": role, "env": "production"},
                "createdAt": utc_iso_now(days_ago=rng.randint(30, 600)),
            })

    return instances


def build_memcached_instances(seed: int = 3101):
    """~5 Memcached for legacy session stores."""
    rng = random.Random(seed)
    out = []
    for game in GAME_TITLES:
        if rng.random() > 0.5:
            continue
        size_gb = rng.choice([4, 8, 16])
        out.append({
            "name": f"memcached-{game_slug(game)}-legacy",
            "displayName": f"{game} Legacy Session Store",
            "nodeCount": rng.choice([1, 2, 3]),
            "memorySizeMbPerNode": size_gb * 1024,
            "currentUsagePct": round(rng.uniform(4, 22), 2),
            "region": "us-central1",
            "state": "READY",
            "hourlyCost": round(size_gb * 0.032, 4),
            "monthlyCost": round(size_gb * 0.032 * 730, 2),
            "tags": {"game": game, "role": "session", "env": "legacy"},
            "createdAt": utc_iso_now(days_ago=rng.randint(300, 900)),
        })
    return out


_REDIS = build_redis_instances()
_MEMCACHED = build_memcached_instances()


@bp.get("/redis/v1/projects/<project>/locations/-/instances")
def list_redis(project):
    items = collection_for(project, "redis_instances", 3001, build_redis_instances)
    return jsonify({"instances": items, "totalSize": len(items)})


@bp.get("/memcache/v1/projects/<project>/locations/-/instances")
def list_memcached(project):
    items = collection_for(project, "memcached_instances", 3101, build_memcached_instances)
    return jsonify({"instances": items, "totalSize": len(items)})
