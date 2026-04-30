"""Instance-optimisation checks — compute.instance resources."""
from ...models import Resource
from ._helpers import add_rec


def _running_instances(agent):
    return Resource.query.filter_by(
        client_id=agent.client_id, resource_type="compute.instance", status="RUNNING"
    ).all()


def check_idle_instances(agent):
    for r in _running_instances(agent):
        meta = r.raw_metadata_json or {}
        cpu = float(meta.get("currentCpuUtilization", 50))
        mem = float(meta.get("currentMemoryUtilization", 50))
        if cpu < 10 and mem < 20:
            hourly = float(meta.get("hourlyCost", 0.2))
            annual = hourly * 24 * 365 * 0.7
            add_rec(
                agent, resource=r,
                category="instance_optimization", subcategory="shutdown",
                severity="high", persona="devops",
                title=f"Idle instance: {r.resource_name}",
                description=(f"Instance **{r.resource_name}** ({meta.get('machineTypeName','n/a')}) "
                             f"in `{r.region}` has avg CPU **{cpu:.1f}%** and memory **{mem:.1f}%**. "
                             "Consider shutting down or downsizing."),
                steps=[
                    f"Review workloads on {r.resource_name} via GCP Console",
                    "Schedule shutdown during off-peak hours for validation",
                    "Replace with e2-medium at ~$0.034/hr if workload is needed",
                    f"`gcloud compute instances stop {r.resource_name}`",
                ],
                annual_savings=annual,
            )


def check_oversized_instances(agent):
    downsize = {
        "n2-standard-32": "n2-standard-16",
        "n1-standard-16": "n1-standard-8",
        "n1-standard-8":  "n1-standard-4",
        "c2-standard-16": "n2-standard-8",
    }
    savings_by = {"n2-standard-32": 0.84, "n1-standard-16": 0.38, "n1-standard-8": 0.19, "c2-standard-16": 0.42}
    for r in _running_instances(agent):
        meta = r.raw_metadata_json or {}
        cpu = float(meta.get("currentCpuUtilization", 50))
        mem = float(meta.get("currentMemoryUtilization", 50))
        mtype = meta.get("machineTypeName", "")
        if cpu < 30 and mem < 40 and mtype in downsize:
            annual = savings_by.get(mtype, 0.2) * 0.45 * 24 * 365
            add_rec(
                agent, resource=r,
                category="instance_optimization", subcategory="resize",
                severity="medium", persona="devops",
                title=f"Right-size {r.resource_name}: {mtype} → {downsize[mtype]}",
                description=(f"**{r.resource_name}** is over-provisioned (CPU: {cpu:.1f}%, Mem: {mem:.1f}%). "
                             f"Downgrade from `{mtype}` to `{downsize[mtype]}` for estimated savings."),
                steps=[
                    f"Create snapshot of {r.resource_name} as backup",
                    f"Stop instance and change machine type to {downsize[mtype]}",
                    "Restart and monitor for 72 hours before finalising",
                ],
                annual_savings=annual,
            )


def check_spot_opportunities(agent):
    for r in _running_instances(agent):
        meta = r.raw_metadata_json or {}
        if meta.get("isSpot"):
            continue
        labels = meta.get("labels", {}) or {}
        role = labels.get("role") or (meta.get("tags") or {}).get("role")
        if role == "game-server" and meta.get("machineTypeName", "").startswith(("n1-", "e2-")):
            hourly = float(meta.get("hourlyCost", 0.2))
            add_rec(
                agent, resource=r,
                category="instance_optimization", subcategory="spot",
                severity="low", persona="devops",
                title=f"Enable Spot pricing for {r.resource_name}",
                description=(f"Game-server **{r.resource_name}** is a candidate for Spot/Preemptible "
                             "pricing with up to 65% savings per hour."),
                steps=[
                    "Implement graceful shutdown handler for spot eviction",
                    f"Recreate {r.resource_name} with `--preemptible` flag",
                    "Add instance to a managed instance group for auto-recovery",
                ],
                annual_savings=hourly * 0.65 * 24 * 365,
            )


def check_iops(agent):
    for r in Resource.query.filter_by(
        client_id=agent.client_id, resource_type="compute.instance"
    ).all():
        meta = r.raw_metadata_json or {}
        iops = meta.get("provisionedIops", 0)
        if iops and iops > 5000:
            monthly = (iops - 3000) * 0.0012 * 730
            add_rec(
                agent, resource=r,
                category="instance_optimization", subcategory="iops",
                severity="medium", persona="devops",
                title=f"Reduce provisioned IOPS on {r.resource_name}: {iops} → 3000",
                description=(f"**{r.resource_name}** has {iops} provisioned IOPS — reduce to 3000 "
                             "based on observed peak I/O."),
                steps=[
                    f"Run `gcloud compute disks update {r.resource_name}-data --provisioned-iops=3000`",
                    "Monitor disk latency for 24h after change",
                ],
                annual_savings=monthly * 12,
            )


def check_gpu_underutilization(agent):
    for r in _running_instances(agent):
        meta = r.raw_metadata_json or {}
        gpu = meta.get("currentGpuUtilization")
        if gpu is None:
            continue
        hourly = float(meta.get("hourlyCost", 0))
        if gpu < 20 and hourly > 1.0:
            add_rec(
                agent, resource=r,
                category="instance_optimization", subcategory="gpu",
                severity="high", persona="devops",
                title=f"GPU underutilised on {r.resource_name}: {gpu:.1f}%",
                description=(f"**{r.resource_name}** ({meta.get('machineTypeName','?')}) has GPU "
                             f"utilisation of **{gpu:.1f}%**. Consolidate workloads or move to a smaller "
                             "GPU SKU (e.g. a2-highgpu-4g → a2-highgpu-1g)."),
                steps=[
                    "Move workload to a2-highgpu-1g for ~75% savings",
                    "Or consolidate multiple GPU jobs onto fewer instances",
                    "Consider Spot GPU pricing for batch jobs",
                ],
                annual_savings=hourly * 0.55 * 24 * 365,
            )


def check_n1_modernization(agent):
    upgrades = {"n1-standard-4": "n2-standard-4", "n1-standard-8": "n2-standard-8",
                "n1-standard-16": "n2-standard-16", "n1-highmem-8": "n2-highmem-8"}
    for r in _running_instances(agent):
        meta = r.raw_metadata_json or {}
        mtype = meta.get("machineTypeName", "")
        if mtype in upgrades:
            hourly = float(meta.get("hourlyCost", 0.2))
            # N2 is ~5% cheaper than N1 for similar perf
            add_rec(
                agent, resource=r,
                category="instance_optimization", subcategory="upgrade",
                severity="low", persona="devops",
                title=f"Modernise {r.resource_name}: {mtype} → {upgrades[mtype]}",
                description=(f"N1 series is a legacy SKU. Migrate to `{upgrades[mtype]}` for "
                             "better price/performance and continued support."),
                steps=[
                    f"Stop {r.resource_name}",
                    f"Change machine type to {upgrades[mtype]}",
                    "Restart and validate workload",
                ],
                annual_savings=hourly * 0.05 * 24 * 365,
            )
