"""Load Balancers — HTTP(S), TCP, Internal. Forwarding rules + health checks."""
import random
from flask import Blueprint, jsonify

from .common import GAME_TITLES, REGIONS, game_slug, utc_iso_now, collection_for

bp = Blueprint("loadbalancers", __name__)


def build_load_balancers(seed: int = 6001):
    """~12 LBs: 5 active game frontends, a few internal, a couple idle/legacy."""
    rng = random.Random(seed)
    lbs = []

    # Game frontend HTTPS LBs — 1 global per game
    for game in GAME_TITLES:
        gb_30d = rng.uniform(800, 48000)
        active = True
        backend_health_pct = rng.uniform(92, 100)
        lbs.append({
            "name": f"lb-{game_slug(game)}-frontend",
            "type": "HTTPS",
            "scheme": "EXTERNAL_MANAGED",
            "region": "global",
            "status": "ACTIVE",
            "forwardingRuleCount": 1,
            "backendServiceCount": rng.randint(3, 7),
            "healthyBackendPct": round(backend_health_pct, 2),
            "avgRequestsPerSec": round(gb_30d * 1000 / (30 * 86400), 2),
            "totalGb30d": round(gb_30d, 2),
            "sslCertCount": rng.randint(1, 3),
            "cdnEnabled": rng.random() > 0.4,
            "monthlyCost": round(20.0 + gb_30d * 0.008, 2),   # forwarding rule + data egress markup
            "lastTrafficAt": utc_iso_now(hours_ago=rng.randint(0, 3)),
            "idle": False,
            "active": active,
            "tags": {"game": game, "role": "frontend"},
        })

    # Internal TCP LBs for backend services
    for region in ["us-west1", "us-east1", "eu-west1"]:
        lbs.append({
            "name": f"lb-internal-{region}-matchmaker",
            "type": "TCP",
            "scheme": "INTERNAL",
            "region": region,
            "status": "ACTIVE",
            "forwardingRuleCount": rng.randint(1, 3),
            "backendServiceCount": rng.randint(2, 4),
            "healthyBackendPct": round(rng.uniform(90, 100), 2),
            "avgRequestsPerSec": round(rng.uniform(50, 800), 2),
            "totalGb30d": round(rng.uniform(200, 4000), 2),
            "sslCertCount": 0,
            "cdnEnabled": False,
            "monthlyCost": round(rng.uniform(45, 220), 2),
            "lastTrafficAt": utc_iso_now(hours_ago=rng.randint(0, 4)),
            "idle": False,
            "active": True,
            "tags": {"env": "production", "role": "matchmaker"},
        })

    # Idle / legacy LBs — still on the bill
    legacy = [
        ("lb-legacy-galaxy-beta",      "global",     "HTTPS", "Galaxy Siege"),
        ("lb-old-racex-eu-launch",     "eu-west1",   "TCP",   "RaceX Online"),
        ("lb-dungeon-marketing-demo",  "us-central1","HTTPS", "Dungeon Crawlers"),
        ("lb-neon-test-internal",      "us-west1",   "INTERNAL", "Neon Drift"),
    ]
    for name, region, t, game in legacy:
        lbs.append({
            "name": name,
            "type": t if t != "INTERNAL" else "TCP",
            "scheme": "INTERNAL" if t == "INTERNAL" else "EXTERNAL_MANAGED",
            "region": region,
            "status": "ACTIVE",
            "forwardingRuleCount": 1,
            "backendServiceCount": rng.randint(0, 2),
            "healthyBackendPct": round(rng.uniform(0, 40), 2),
            "avgRequestsPerSec": round(rng.uniform(0, 0.5), 3),
            "totalGb30d": round(rng.uniform(0, 3), 2),
            "sslCertCount": 1 if t == "HTTPS" else 0,
            "cdnEnabled": False,
            "monthlyCost": round(rng.uniform(18, 55), 2),
            "lastTrafficAt": utc_iso_now(days_ago=rng.randint(30, 180)),
            "idle": True,
            "active": False,
            "tags": {"game": game, "env": "legacy"},
        })

    return lbs


_LBS = build_load_balancers()


@bp.get("/compute/v1/projects/<project>/aggregatedList/loadBalancers")
def list_lbs(project):
    lbs = collection_for(project, "loadbalancers", 6001, build_load_balancers)
    return jsonify({"items": lbs, "total": len(lbs)})


@bp.get("/compute/v1/projects/<project>/aggregatedList/forwardingRules")
def list_forwarding_rules(project):
    rules = []
    for lb in collection_for(project, "loadbalancers", 6001, build_load_balancers):
        for i in range(lb["forwardingRuleCount"]):
            rules.append({
                "name": f"{lb['name']}-fr-{i}",
                "loadBalancer": lb["name"],
                "region": lb["region"],
                "ipProtocol": "TCP" if lb["type"] in ("TCP", "INTERNAL") else "HTTP",
                "portRange": "443" if lb["type"] == "HTTPS" else "80",
                "idle": lb["idle"],
                "monthlyCost": round(lb["monthlyCost"] / max(1, lb["forwardingRuleCount"]), 2),
            })
    return jsonify({"items": rules, "total": len(rules)})
