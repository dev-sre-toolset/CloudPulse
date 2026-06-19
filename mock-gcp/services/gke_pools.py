"""GKE node pools, autopilot flag, control-plane SKU, EOL tracking."""
import random
from flask import Blueprint, jsonify

from .common import GAME_TITLES, REGIONS, game_slug, utc_iso_now, collection_for

bp = Blueprint("gke_pools", __name__)

NODE_MACHINE_TYPES = {
    "e2-standard-2":   {"vcpus": 2,  "memoryGb": 8,   "hourly": 0.067},
    "e2-standard-4":   {"vcpus": 4,  "memoryGb": 16,  "hourly": 0.134},
    "e2-standard-8":   {"vcpus": 8,  "memoryGb": 32,  "hourly": 0.268},
    "n2-standard-4":   {"vcpus": 4,  "memoryGb": 16,  "hourly": 0.194},
    "n2-standard-8":   {"vcpus": 8,  "memoryGb": 32,  "hourly": 0.388},
    "n2-standard-16":  {"vcpus": 16, "memoryGb": 64,  "hourly": 0.776},
    "c2-standard-8":   {"vcpus": 8,  "memoryGb": 32,  "hourly": 0.42},
}


def build_clusters(seed: int = 5001):
    """~8 clusters with node pools, control-plane SKU, EOL tracking."""
    rng = random.Random(seed)
    clusters = []

    def pool(cluster_name, name, role):
        mtype = rng.choice(list(NODE_MACHINE_TYPES.keys()))
        spec = NODE_MACHINE_TYPES[mtype]
        node_count = rng.randint(2, 30)
        autoscaling = rng.random() > 0.3
        min_nodes = max(1, node_count // 3) if autoscaling else node_count
        max_nodes = node_count * 2 if autoscaling else node_count
        cpu_util = rng.uniform(10, 75)
        if role == "batch":
            cpu_util = rng.uniform(4, 25)
        mem_util = rng.uniform(30, 80)
        return {
            "name": name,
            "cluster": cluster_name,
            "machineType": mtype,
            "vcpusPerNode": spec["vcpus"],
            "memoryGbPerNode": spec["memoryGb"],
            "currentNodeCount": node_count,
            "minNodeCount": min_nodes,
            "maxNodeCount": max_nodes,
            "autoscalingEnabled": autoscaling,
            "diskSizeGb": rng.choice([100, 200]),
            "spot": rng.random() < 0.2,
            "currentCpuUtilization": round(cpu_util, 2),
            "currentMemoryUtilization": round(mem_util, 2),
            "hourlyCost": round(spec["hourly"] * node_count * rng.uniform(0.95, 1.08), 4),
            "monthlyCost": round(spec["hourly"] * node_count * 730, 2),
            "role": role,
            "taints": [] if role != "batch" else [{"key": "batch", "effect": "NoSchedule"}],
        }

    for region in REGIONS:
        game = rng.choice(GAME_TITLES)
        env = rng.choice(["prod", "staging"])
        autopilot = rng.random() < 0.25
        regional_cp = env == "prod" or rng.random() < 0.4
        cluster_name = f"gke-{game_slug(game)}-{env}-{region}"
        pools = []
        if not autopilot:
            pools.append(pool(cluster_name, "system",  "system"))
            pools.append(pool(cluster_name, "gameservers", "gameserver"))
            if rng.random() < 0.6:
                pools.append(pool(cluster_name, "batch",   "batch"))
        k8s_version = rng.choice(["1.26.12", "1.27.8", "1.28.5", "1.29.2"])
        eol_date = "2025-09-30" if k8s_version.startswith("1.26") else "2026-12-31"

        clusters.append({
            "name": cluster_name,
            "location": region,
            "locationType": "REGIONAL" if regional_cp else "ZONAL",
            "currentMasterVersion": k8s_version,
            "currentNodeVersion": k8s_version,
            "status": "RUNNING",
            "nodeCount": sum(p["currentNodeCount"] for p in pools) if pools else rng.randint(3, 12),
            "autopilot": {"enabled": autopilot},
            "releaseChannel": {"channel": rng.choice(["REGULAR", "STABLE", "RAPID"])},
            "endOfLifeDate": eol_date,
            "monthlyControlPlaneCost": 73.0 if regional_cp else 0.0,
            "nodePools": pools,
            "tags": {"game": game, "env": env},
            "workloadIdentityEnabled": rng.random() > 0.3,
            "networkPolicyEnabled": rng.random() > 0.5,
            "createdAt": utc_iso_now(days_ago=rng.randint(60, 900)),
        })

    # A couple of dev clusters left running overnight
    for i in range(3):
        cluster_name = f"gke-experimental-dev-{i+1}"
        pools = [pool(cluster_name, "default", "gameserver")]
        clusters.append({
            "name": cluster_name,
            "location": "us-central1",
            "locationType": "ZONAL",
            "currentMasterVersion": "1.26.12",
            "currentNodeVersion": "1.26.12",
            "status": "RUNNING",
            "nodeCount": pools[0]["currentNodeCount"],
            "autopilot": {"enabled": False},
            "releaseChannel": {"channel": "RAPID"},
            "endOfLifeDate": "2025-09-30",
            "monthlyControlPlaneCost": 0.0,
            "nodePools": pools,
            "tags": {"game": "experimental", "env": "dev"},
            "workloadIdentityEnabled": False,
            "networkPolicyEnabled": False,
            "createdAt": utc_iso_now(days_ago=rng.randint(45, 400)),
        })

    return clusters


_CLUSTERS = build_clusters()


@bp.get("/container/v2/projects/<project>/locations/-/clusters")
def list_clusters_v2(project):
    """Expanded cluster list with node pools (v2 — keeps v1 intact in server.py)."""
    return jsonify({"clusters": collection_for(project, "gke_clusters", 5001, build_clusters)})


@bp.get("/container/v2/projects/<project>/clusters/<name>/nodePools")
def list_pools(project, name):
    for c in collection_for(project, "gke_clusters", 5001, build_clusters):
        if c["name"] == name:
            return jsonify({"nodePools": c["nodePools"]})
    return jsonify({"error": "Not found"}), 404
