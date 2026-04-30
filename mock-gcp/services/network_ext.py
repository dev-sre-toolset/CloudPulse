"""Network extensions — static IPs, NAT gateways, Cloud CDN, VPN tunnels, detailed egress."""
import random
from flask import Blueprint, jsonify

from .common import GAME_TITLES, REGIONS, game_slug, utc_iso_now

bp = Blueprint("network_ext", __name__)


def build_static_ips():
    """~25 static external IPs, ~15 unused (common waste pattern)."""
    rng = random.Random(7001)
    ips = []
    # Used
    for game in GAME_TITLES:
        for purpose in ["frontend", "api", "vpn"]:
            ips.append({
                "name": f"ip-{game_slug(game)}-{purpose}",
                "address": f"34.{rng.randint(64,127)}.{rng.randint(0,255)}.{rng.randint(1,254)}",
                "region": rng.choice(REGIONS),
                "addressType": "EXTERNAL",
                "status": "IN_USE",
                "users": [f"//compute.googleapis.com/projects/x/.../{game_slug(game)}-{purpose}-lb"],
                "inUse": True,
                "monthlyCost": 0.0,  # in-use external IPs are free
                "tags": {"game": game, "purpose": purpose},
            })
    # Unused — billed at ~$2.92/month each for static IPs
    unused_names = [
        ("galaxy-legacy-prod",    "us-west1"),
        ("racex-migration-temp",  "us-east1"),
        ("battle-royalez-eu-old", "eu-west1"),
        ("dungeon-staging-01",    "us-central1"),
        ("dungeon-staging-02",    "us-central1"),
        ("neon-beta-frontend",    "asia-east1"),
        ("galaxy-reserve-pool-a", "us-west1"),
        ("galaxy-reserve-pool-b", "us-west1"),
        ("nat-reserved-01",       "us-east1"),
        ("nat-reserved-02",       "us-east1"),
        ("cdn-origin-old",        "us-central1"),
        ("test-infra-a",          "eu-west1"),
        ("test-infra-b",          "eu-west1"),
        ("demo-event-temp",       "asia-east1"),
        ("ops-scratchpad",        "us-west1"),
    ]
    for nm, region in unused_names:
        ips.append({
            "name": f"ip-{nm}",
            "address": f"34.{rng.randint(64,127)}.{rng.randint(0,255)}.{rng.randint(1,254)}",
            "region": region,
            "addressType": "EXTERNAL",
            "status": "RESERVED",
            "users": [],
            "inUse": False,
            "monthlyCost": 2.92,
            "reservedSinceDays": rng.randint(20, 400),
            "tags": {"env": "unknown"},
        })
    return ips


def build_nat_gateways():
    rng = random.Random(7101)
    gws = []
    for region in REGIONS:
        provisioned = rng.choice([64, 128, 256, 1024])
        used_pct = rng.uniform(8, 62)
        peak_pct = rng.uniform(used_pct, min(99, used_pct + 30))
        gws.append({
            "name": f"nat-{region}-primary",
            "region": region,
            "natIpAllocatePort": provisioned,
            "avgUtilizationPct": round(used_pct, 2),
            "peakUtilizationPct": round(peak_pct, 2),
            "enableEndpointIndependentMapping": rng.random() > 0.3,
            "logConfig": {"enable": rng.random() > 0.5, "filter": "ERRORS_ONLY"},
            "monthlyCost": round(provisioned * 0.045 + rng.uniform(80, 320), 2),
            "totalGb30d": round(rng.uniform(300, 12000), 2),
        })
    return gws


def build_cdn_backends():
    rng = random.Random(7201)
    out = []
    for game in GAME_TITLES:
        cache_hit = rng.uniform(35, 92)
        gb_served_30d = rng.uniform(500, 40000)
        out.append({
            "name": f"cdn-{game_slug(game)}-assets",
            "backend": f"bucket:{game_slug(game)}-cdn",
            "cacheMode": rng.choice(["CACHE_ALL_STATIC", "USE_ORIGIN_HEADERS"]),
            "cacheHitRatio": round(cache_hit, 2),
            "totalGbServed30d": round(gb_served_30d, 2),
            "originEgressGb30d": round(gb_served_30d * (1 - cache_hit / 100), 2),
            "monthlyCost": round(gb_served_30d * 0.04 * (cache_hit / 100) + gb_served_30d * 0.12 * (1 - cache_hit / 100), 2),
            "enabled": True,
            "region": "global",
        })
    # A dataset or two with CDN NOT enabled but should be
    for game in GAME_TITLES[:2]:
        out.append({
            "name": f"origin-only-{game_slug(game)}-patches",
            "backend": f"bucket:{game_slug(game)}-patches",
            "cacheMode": "DISABLED",
            "cacheHitRatio": 0,
            "totalGbServed30d": round(rng.uniform(400, 3000), 2),
            "originEgressGb30d": round(rng.uniform(400, 3000), 2),
            "monthlyCost": round(rng.uniform(48, 380), 2),
            "enabled": False,
            "region": "global",
        })
    return out


def build_vpn_tunnels():
    rng = random.Random(7301)
    out = []
    partners = ["corp-datacenter-1", "publisher-studio-a", "platform-partner-x"]
    for p in partners:
        gb = rng.uniform(200, 5800)
        out.append({
            "name": f"vpn-{p}",
            "peerIp": f"198.51.{rng.randint(0,255)}.{rng.randint(1,254)}",
            "region": rng.choice(["us-west1", "us-east1", "eu-west1"]),
            "tunnelCount": rng.choice([1, 2]),
            "throughputGb30d": round(gb, 2),
            "monthlyTunnelCost": round(36.0 * rng.choice([1, 2]), 2),
            "monthlyEgressCost": round(gb * 0.08, 2),
            "monthlyCost": round(36.0 * rng.choice([1, 2]) + gb * 0.08, 2),
            "bgpEnabled": rng.random() > 0.3,
        })
    return out


def build_detailed_egress():
    """Per (source_region, destination_kind, tier) 30d egress totals."""
    rng = random.Random(7401)
    records = []
    kinds = [
        # (dest_kind,   $/Gb,  label)
        ("internet_same_continent", 0.08, "Internet egress (same continent)"),
        ("internet_cross_continent", 0.12, "Internet egress (cross continent)"),
        ("intra_region",             0.00, "Intra-region (free)"),
        ("inter_region_same_continent", 0.02, "Inter-region (same continent)"),
        ("inter_region_cross_continent", 0.05, "Inter-region (cross continent)"),
        ("interconnect",             0.02, "Dedicated interconnect"),
        ("cdn_edge",                 0.04, "CDN edge egress"),
    ]
    for src_region in REGIONS:
        for dest_kind, rate, label in kinds:
            for game in GAME_TITLES:
                base = {
                    "internet_same_continent": 8000,
                    "internet_cross_continent": 1500,
                    "intra_region":             30000,
                    "inter_region_same_continent": 2500,
                    "inter_region_cross_continent": 900,
                    "interconnect":             600,
                    "cdn_edge":                 5000,
                }[dest_kind]
                gb = rng.uniform(base * 0.15, base * 1.2)
                records.append({
                    "sourceRegion": src_region,
                    "destKind": dest_kind,
                    "destKindLabel": label,
                    "game": game,
                    "gb30d": round(gb, 2),
                    "ratePerGb": rate,
                    "monthlyCost": round(gb * rate, 2),
                })
    return records


_IPS      = build_static_ips()
_NATS     = build_nat_gateways()
_CDN      = build_cdn_backends()
_VPNS     = build_vpn_tunnels()
_EGRESS   = build_detailed_egress()


@bp.get("/compute/v1/projects/<project>/aggregatedList/addresses")
def list_addresses(project):
    return jsonify({"items": _IPS, "total": len(_IPS)})


@bp.get("/compute/v1/projects/<project>/aggregatedList/routers/nats")
def list_nats(project):
    return jsonify({"items": _NATS, "total": len(_NATS)})


@bp.get("/cdn/v1/projects/<project>/backends")
def list_cdn(project):
    return jsonify({"items": _CDN, "total": len(_CDN)})


@bp.get("/compute/v1/projects/<project>/aggregatedList/vpnTunnels")
def list_vpns(project):
    return jsonify({"items": _VPNS, "total": len(_VPNS)})


@bp.get("/compute/v1/projects/<project>/detailedEgress")
def list_detailed_egress(project):
    return jsonify({"egress": _EGRESS, "total": len(_EGRESS)})
