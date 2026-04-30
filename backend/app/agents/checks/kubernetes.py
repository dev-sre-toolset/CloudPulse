"""Kubernetes (GKE) managed-scaling checks."""
from datetime import date
from ...models import Resource
from ._helpers import add_rec


def _clusters(agent):
    return Resource.query.filter_by(
        client_id=agent.client_id, resource_type="gke.cluster"
    ).all()


def _pools(agent):
    return Resource.query.filter_by(
        client_id=agent.client_id, resource_type="gke.nodepool"
    ).all()


def check_nodepool_rightsize(agent):
    for r in _pools(agent):
        meta = r.raw_metadata_json or {}
        cpu = float(meta.get("currentCpuUtilization", 0))
        mem = float(meta.get("currentMemoryUtilization", 0))
        nodes = meta.get("currentNodeCount", 0)
        monthly = meta.get("monthlyCost", 0)
        if cpu < 25 and mem < 45 and nodes >= 3 and monthly > 100:
            target = max(1, int(nodes * max(0.4, cpu / 50)))
            if target >= nodes:
                continue
            savings_monthly = monthly * (1 - target / nodes)
            add_rec(
                agent, resource=r,
                category="managed_scaling", subcategory="gke_pool",
                severity="high" if savings_monthly > 150 else "medium", persona="devops",
                title=f"Right-size node pool {r.resource_name}: {nodes} → {target} nodes",
                description=(f"Node pool **{r.resource_name}** averages CPU {cpu:.0f}%, "
                             f"mem {mem:.0f}% across {nodes} nodes. Drop to {target} or shrink machine type."),
                steps=[
                    f"`gcloud container clusters resize {meta.get('clusterName')} --node-pool={meta.get('name').split('/')[-1]} --num-nodes={target}`",
                    "Or enable autoscaling with min=1, max=current",
                ],
                annual_savings=savings_monthly * 12,
            )


def check_autoscaling_missing(agent):
    for r in _pools(agent):
        meta = r.raw_metadata_json or {}
        if meta.get("autoscalingEnabled"):
            continue
        nodes = meta.get("currentNodeCount", 0)
        monthly = meta.get("monthlyCost", 0)
        if nodes < 3 or monthly < 100:
            continue
        add_rec(
            agent, resource=r,
            category="managed_scaling", subcategory="autoscale",
            severity="medium", persona="devops",
            title=f"Enable cluster autoscaler on {r.resource_name}",
            description=(f"Node pool **{r.resource_name}** runs a fixed {nodes} nodes. Enable "
                         "autoscaling so off-peak traffic scales the pool down."),
            steps=[
                f"`gcloud container clusters update <cluster> --enable-autoscaling --min-nodes=1 --max-nodes={nodes} --node-pool={meta.get('name').split('/')[-1]}`",
            ],
            annual_savings=monthly * 0.20 * 12,  # typical ~20% off-peak savings
        )


def check_regional_cp_nonprod(agent):
    for r in _clusters(agent):
        meta = r.raw_metadata_json or {}
        env = (meta.get("tags") or {}).get("env", "prod")
        cp_cost = meta.get("monthlyControlPlaneCost", 0)
        if env != "prod" and meta.get("locationType") == "REGIONAL" and cp_cost > 0:
            add_rec(
                agent, resource=r,
                category="managed_scaling", subcategory="gke_control_plane",
                severity="low", persona="devops",
                title=f"Downgrade {r.resource_name} control plane to zonal",
                description=(f"Non-prod cluster **{r.resource_name}** uses a regional control plane "
                             f"(${cp_cost}/mo). Zonal is free for a single cluster and sufficient for {env}."),
                steps=[
                    "Recreate cluster with --zone (not --region)",
                    "Or migrate workloads to an existing zonal cluster",
                ],
                annual_savings=cp_cost * 12,
            )


def check_eol_upgrade(agent):
    today = date.today().isoformat()
    for r in _clusters(agent):
        meta = r.raw_metadata_json or {}
        eol = meta.get("endOfLifeDate")
        if not eol:
            continue
        version = meta.get("currentMasterVersion", "")
        if eol < today or (eol and eol < "2026-01-01"):
            add_rec(
                agent, resource=r,
                category="managed_scaling", subcategory="upgrade",
                severity="high" if eol < today else "medium", persona="techlead",
                title=f"Upgrade {r.resource_name}: Kubernetes {version} reaches EOL {eol}",
                description=(f"Cluster **{r.resource_name}** runs {version}, EOL on **{eol}**. "
                             "After EOL Google begins charging per-cluster premium + security risk."),
                steps=[
                    f"`gcloud container clusters upgrade {r.resource_name} --master --cluster-version=1.29.2`",
                    "Upgrade node pools one at a time after the master is upgraded",
                ],
                annual_savings=500,  # avoidance of EOL premium
            )


def check_autopilot_candidate(agent):
    for r in _clusters(agent):
        meta = r.raw_metadata_json or {}
        if meta.get("autopilot", {}).get("enabled"):
            continue
        env = (meta.get("tags") or {}).get("env", "prod")
        nodes = meta.get("nodeCount", 0)
        if env in ("staging", "dev") and nodes < 10:
            add_rec(
                agent, resource=r,
                category="managed_scaling", subcategory="gke_pool",
                severity="low", persona="devops",
                title=f"Consider GKE Autopilot for {r.resource_name}",
                description=(f"Small non-prod cluster **{r.resource_name}** ({nodes} nodes) is a "
                             "candidate for Autopilot. Pay per pod instead of per node — typically "
                             "20-30% lower for bursty workloads."),
                steps=[
                    "Evaluate Autopilot constraints (no DaemonSets/privileged)",
                    "Create a new Autopilot cluster and migrate",
                ],
                annual_savings=meta.get("monthlyControlPlaneCost", 0) * 12 + nodes * 20 * 12,
            )
