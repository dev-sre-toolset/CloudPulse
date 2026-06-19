"""DevOps Engineer dashboard API."""
from flask import Blueprint, jsonify, request

from ..extensions import db
from ..models import Recommendation, Resource, SecurityCheck
from ..config import Config
from ._scope import acc, account_id

devops_bp = Blueprint("devops", __name__)
CLIENT_ID = Config.DEFAULT_CLIENT_ID

_CAT = {
    "1": "Identity & Access", "2": "Logging",
    "3": "Networking", "4": "Compute",
    "5": "Storage", "6": "Database", "7": "BigQuery",
}

_CLI_STEPS = {
    "CIS-GCP-1.4": [
        "gcloud iam service-accounts keys list --iam-account=<SA_EMAIL> --project=scaletech-prod",
        "gcloud iam service-accounts keys delete <KEY_ID> --iam-account=<SA_EMAIL>",
        "gcloud iam service-accounts keys create new-key.json --iam-account=<SA_EMAIL>",
    ],
    "CIS-GCP-1.5": [
        "gcloud projects get-iam-policy scaletech-prod --format=json | jq '.bindings[]|select(.role|contains(\"roles/owner\"))'",
        "gcloud projects remove-iam-policy-binding scaletech-prod --member=serviceAccount:<SA> --role=roles/owner",
        "gcloud projects add-iam-policy-binding scaletech-prod --member=serviceAccount:<SA> --role=roles/compute.admin",
    ],
    "CIS-GCP-3.1": [
        "gcloud compute networks list --filter='name=default' --project=scaletech-prod",
        "gcloud compute networks delete default --project=scaletech-prod",
    ],
    "CIS-GCP-3.6": [
        "gcloud compute firewall-rules list --filter='allowed.ports:22' --project=scaletech-prod",
        "gcloud compute firewall-rules update <RULE_NAME> --source-ranges=<OFFICE_CIDR>/32",
        "# Or remove the rule entirely:",
        "gcloud compute firewall-rules delete <RULE_NAME>",
    ],
    "CIS-GCP-4.1": [
        "gcloud compute project-info add-metadata --metadata enable-oslogin=TRUE",
        "gcloud compute instances add-metadata <INSTANCE> --metadata enable-oslogin=TRUE --zone=<ZONE>",
    ],
    "CIS-GCP-4.3": [
        "gcloud compute instances list --filter='networkInterfaces.accessConfigs.natIP:*' --project=scaletech-prod",
        "gcloud compute instances delete-access-config <INSTANCE> --access-config-name='External NAT' --zone=<ZONE>",
    ],
    "CIS-GCP-5.1": [
        "gsutil iam get gs://<BUCKET_NAME>",
        "gsutil iam ch -d allUsers gs://<BUCKET_NAME>",
        "gsutil iam ch -d allAuthenticatedUsers gs://<BUCKET_NAME>",
    ],
    "CIS-GCP-6.1": [
        "gcloud sql instances patch <INSTANCE_NAME> --require-ssl --project=scaletech-prod",
    ],
    "CIS-GCP-6.2": [
        "gcloud sql instances patch <INSTANCE_NAME> --no-assign-ip --project=scaletech-prod",
        "gcloud sql instances patch <INSTANCE_NAME> --network=projects/scaletech-prod/global/networks/default",
    ],
}

_DOWNSIZE_MAP = {
    "n2-standard-32": "n2-standard-16",
    "n1-standard-16": "n1-standard-8",
    "n1-standard-8":  "n1-standard-4",
    "c2-standard-16": "n2-standard-8",
}


@devops_bp.get("/devops")
def devops_dashboard():
    region_filter = request.args.get("region")
    type_filter   = request.args.get("resource_type")
    aid = account_id()

    # ── Resource Right-Sizing Scatter Plot ────────────────────────────────────
    q = acc(Resource.query.filter_by(client_id=CLIENT_ID, resource_type="compute.instance", status="RUNNING"), Resource, aid)
    if region_filter:
        q = q.filter(Resource.region == region_filter)

    instances = q.limit(200).all()
    scatter_data = []
    for r in instances:
        meta = r.raw_metadata_json or {}
        cpu = float(meta.get("currentCpuUtilization", 0))
        mem = float(meta.get("currentMemoryUtilization", 0))
        hourly = float(meta.get("hourlyCost", 0))
        mtype = meta.get("machineTypeName", "unknown")
        label = "right-sized"
        if cpu < 20 and mem < 40:           label = "underutilized"
        elif cpu > 80 or mem > 85:          label = "over-utilized"
        elif cpu < 30 and mem < 40:         label = "oversized-candidate"
        scatter_data.append({
            "name": r.resource_name,
            "region": r.region,
            "machineType": mtype,
            "cpuUtil": round(cpu, 2),
            "memUtil": round(mem, 2),
            "hourlyCost": hourly,
            "label": label,
            "isSpot": meta.get("isSpot", False),
            "gpuUtil": meta.get("currentGpuUtilization"),
            "tags": r.tags_json or {},
        })

    # ── Storage Cost Reduction ────────────────────────────────────────────────
    storage_data = []
    for r in acc(Resource.query.filter_by(client_id=CLIENT_ID, resource_type="compute.instance"), Resource, aid).limit(50).all():
        meta = r.raw_metadata_json or {}
        disk_gb = int(meta.get("diskSizeGb", 0))
        disk_type = meta.get("diskType", "pd-balanced")
        if disk_type in ("pd-ssd", "pd-extreme") and disk_gb > 200:
            current_cost   = round(disk_gb * {"pd-ssd": 0.17, "pd-extreme": 0.125}.get(disk_type, 0.17), 2)
            optimised_cost = round(disk_gb * 0.04, 2)  # archive tier
            storage_data.append({
                "name": r.resource_name,
                "diskSizeGb": disk_gb,
                "currentTier": disk_type,
                "suggestedTier": "pd-standard",
                "currentMonthlyCost": current_cost,
                "optimisedMonthlyCost": round(disk_gb * 0.04, 2),
                "potentialSaving": round(current_cost - optimised_cost, 2),
                "region": r.region,
            })

    storage_data = sorted(storage_data, key=lambda x: -x["potentialSaving"])[:20]

    # ── Spot Savings Ratio ────────────────────────────────────────────────────
    import requests as req_lib
    spot_data = []
    # Use the selected account's project (falls back to the default project).
    spot_project = Config.GCP_PROJECT_ID
    if aid:
        from ..models import CloudAccount
        _acct = db.session.get(CloudAccount, aid)
        if _acct and _acct.gcp_project_id:
            spot_project = _acct.gcp_project_id
    try:
        resp = req_lib.get(
            f"{Config.MOCK_GCP_BASE_URL}/compute/v1/projects/{spot_project}/spotSavings",
            timeout=5,
        )
        spot_data = resp.json().get("spotSavings", [])[-12:]
    except Exception:
        pass

    # ── Actionable Recommendations (DevOps) ──────────────────────────────────
    devops_recs = (
        acc(
            Recommendation.query
            .filter_by(client_id=CLIENT_ID, status="new")
            .filter(Recommendation.persona.in_(["devops", "all"])),
            Recommendation, aid,
        )
        .order_by(Recommendation.severity.desc(), Recommendation.potential_savings.desc())
        .limit(30)
        .all()
    )
    actionable = [
        {
            "rec_id": r.rec_id,
            "title": r.title,
            "agent": r.agent_source,
            "severity": r.severity,
            "description": r.description_md,
            "steps": r.remediation_steps_json or [],
            "potential_savings": float(r.potential_savings or 0),
            "resource_id": r.resource_id,
        }
        for r in devops_recs
    ]

    # ── Security Config Fixes ─────────────────────────────────────────────────
    sec_recs = (
        acc(
            Recommendation.query
            .filter_by(client_id=CLIENT_ID, agent_source="SCA", status="new")
            .filter(Recommendation.persona.in_(["devops", "all"])),
            Recommendation, aid,
        )
        .limit(10)
        .all()
    )
    security_fixes = [
        {
            "rec_id": r.rec_id,
            "title": r.title,
            "severity": r.severity,
            "steps": r.remediation_steps_json or [],
        }
        for r in sec_recs
    ]

    # ── Region list for filters ───────────────────────────────────────────────
    regions = [
        row[0] for row in
        acc(Resource.query.with_entities(Resource.region).filter_by(client_id=CLIENT_ID), Resource, aid)
        .distinct().all()
        if row[0]
    ]

    return jsonify({
        "resource_utilization_data": scatter_data,
        "storage_cost_reduction": storage_data,
        "spot_instance_savings": spot_data,
        "actionable_recommendations": actionable,
        "security_configuration_fixes": security_fixes,
        "available_regions": sorted(regions),
        "summary": {
            "total_instances": len(scatter_data),
            "underutilized": sum(1 for d in scatter_data if d["label"] == "underutilized"),
            "oversized_candidates": sum(1 for d in scatter_data if d["label"] == "oversized-candidate"),
            "spot_ratio": round(sum(1 for d in scatter_data if d.get("isSpot")) / max(len(scatter_data), 1) * 100, 1),
        },
    })


@devops_bp.get("/devops/security")
def devops_security():
    """DevOps: full security drill-down grouped by category with exact CLI remediation steps."""
    checks = acc(SecurityCheck.query.filter_by(client_id=CLIENT_ID), SecurityCheck).filter(
        SecurityCheck.status.in_(["FAIL", "WARN"])
    ).all()

    seen: dict = {}
    for c in checks:
        key = c.check_id_external or c.check_title or "unknown"
        if key not in seen:
            cat_num = ""
            if c.check_id_external:
                parts = c.check_id_external.split("-")
                if len(parts) >= 4:
                    cat_num = parts[3].split(".")[0]
            cat = _CAT.get(cat_num, "Other")
            seen[key] = {
                "check_id": c.check_id_external,
                "title": c.check_title,
                "severity": c.severity or "medium",
                "status": c.status,
                "category": cat,
                "finding_details": c.finding_details,
                "remediation_link": c.remediation_link,
                "cli_steps": _CLI_STEPS.get(c.check_id_external, [
                    "# Review affected resources in GCP Console → Security Command Center",
                    f"# Apply remediation per: {c.remediation_link or 'CIS GCP Benchmark'}",
                ]),
                "affected_resources": [],
                "count": 0,
            }
        if c.resource_id and len(seen[key]["affected_resources"]) < 5:
            res = Resource.query.get(c.resource_id)
            if res:
                seen[key]["affected_resources"].append({
                    "resource_id": str(c.resource_id),
                    "name": res.resource_name,
                    "region": res.region,
                })
        seen[key]["count"] += 1

    findings = sorted(
        seen.values(),
        key=lambda x: {"critical": 0, "high": 1, "medium": 2, "low": 3}.get(x["severity"], 4),
    )

    by_category: dict = {}
    for f in findings:
        by_category.setdefault(f["category"], []).append(f)

    return jsonify({
        "findings": findings,
        "by_category": by_category,
        "summary": {
            "total": len(findings),
            "critical": sum(1 for f in findings if f["severity"] == "critical"),
            "high":     sum(1 for f in findings if f["severity"] == "high"),
            "medium":   sum(1 for f in findings if f["severity"] == "medium"),
            "low":      sum(1 for f in findings if f["severity"] == "low"),
        },
    })


@devops_bp.get("/devops/optimise")
def devops_optimise():
    """DevOps: resources to optimise/shutdown, grouped by game/service with CLI actions."""
    game_filter   = request.args.get("game")
    region_filter = request.args.get("region")
    action_filter = request.args.get("action")  # shutdown | rightsize | spot | storage

    resources = acc(Resource.query.filter_by(client_id=CLIENT_ID, resource_type="compute.instance"), Resource).all()

    by_game: dict = {}
    summary = {"shutdown_candidates": 0, "rightsize_candidates": 0, "spot_candidates": 0, "storage_candidates": 0}

    for r in resources:
        meta = r.raw_metadata_json or {}
        tags = meta.get("tags", {})
        game = tags.get("game") or "Unknown"

        if game_filter and game != game_filter:
            continue
        if region_filter and r.region != region_filter:
            continue

        cpu    = float(meta.get("currentCpuUtilization", 0))
        mem    = float(meta.get("currentMemoryUtilization", 0))
        hourly = float(meta.get("hourlyCost", 0))
        mtype  = meta.get("machineTypeName", "")
        role   = tags.get("role", "")
        disk_gb   = int(meta.get("diskSizeGb", 0))
        disk_type = meta.get("diskType", "")

        actions = []

        # Stopped/terminated — safe to decommission
        if r.status in ("TERMINATED", "STAGING"):
            actions.append({
                "type": "shutdown", "label": "Decommission",
                "detail": f"Instance is {r.status} — safe to delete",
                "annual_savings": round(hourly * 24 * 30 * 12, 2),
                "cli": f"gcloud compute instances delete {r.resource_name} --zone=<ZONE> --project=scaletech-prod",
            })
            summary["shutdown_candidates"] += 1

        # Idle running instances
        elif cpu < 10 and mem < 20 and r.status == "RUNNING":
            actions.append({
                "type": "shutdown", "label": "Idle – Terminate",
                "detail": f"CPU {cpu:.0f}% / Mem {mem:.0f}% — consistently idle",
                "annual_savings": round(hourly * 0.7 * 24 * 365, 2),
                "cli": f"gcloud compute instances stop {r.resource_name} --zone=<ZONE>",
            })
            summary["shutdown_candidates"] += 1

        # Right-size oversized instances
        if cpu < 30 and mem < 40 and mtype in _DOWNSIZE_MAP and r.status == "RUNNING":
            target = _DOWNSIZE_MAP[mtype]
            actions.append({
                "type": "rightsize", "label": f"Right-size → {target}",
                "detail": f"CPU {cpu:.0f}% / Mem {mem:.0f}% under target. {mtype} → {target}",
                "annual_savings": round(hourly * 0.45 * 24 * 365, 2),
                "cli": (
                    f"gcloud compute instances stop {r.resource_name} --zone=<ZONE> && "
                    f"gcloud compute instances set-machine-type {r.resource_name} --machine-type={target} --zone=<ZONE>"
                ),
            })
            summary["rightsize_candidates"] += 1

        # Enable Spot pricing for game servers
        if not meta.get("isSpot") and role == "game-server" and r.status == "RUNNING":
            actions.append({
                "type": "spot", "label": "Enable Spot Pricing",
                "detail": "Non-critical game-server. Spot/Preemptible saves ~65%.",
                "annual_savings": round(hourly * 0.65 * 24 * 365, 2),
                "cli": f"gcloud compute instances create {r.resource_name}-spot --machine-type={mtype} --preemptible --zone=<ZONE>",
            })
            summary["spot_candidates"] += 1

        # Storage tier downgrade
        if disk_type in ("pd-ssd", "pd-extreme") and disk_gb > 200:
            save = round((disk_gb * 0.17 - disk_gb * 0.04) * 12, 2)
            actions.append({
                "type": "storage", "label": f"Disk: {disk_type} → pd-standard",
                "detail": f"{disk_gb}GB {disk_type} — standard tier sufficient. ${save}/yr savings.",
                "annual_savings": save,
                "cli": f"gcloud compute disks update {r.resource_name}-boot --type=pd-standard --zone=<ZONE>",
            })
            summary["storage_candidates"] += 1

        if not actions:
            continue
        if action_filter:
            actions = [a for a in actions if a["type"] == action_filter]
            if not actions:
                continue

        total_saving = round(sum(a["annual_savings"] for a in actions), 2)
        if game not in by_game:
            by_game[game] = {"game": game, "resources": [], "total_annual_savings": 0}
        by_game[game]["resources"].append({
            "resource_id": r.resource_id, "name": r.resource_name,
            "region": r.region, "status": r.status, "machine_type": mtype,
            "cpu_util": round(cpu, 1), "mem_util": round(mem, 1),
            "hourly_cost": round(hourly, 4), "is_spot": meta.get("isSpot", False),
            "actions": actions, "total_annual_savings": total_saving,
        })
        by_game[game]["total_annual_savings"] = round(
            by_game[game]["total_annual_savings"] + total_saving, 2
        )

    games_list   = sorted(by_game.keys())
    regions_list = sorted({r.region for r in resources if r.region})

    return jsonify({
        "by_game": sorted(by_game.values(), key=lambda g: -g["total_annual_savings"]),
        "summary": summary,
        "total_annual_savings": round(sum(g["total_annual_savings"] for g in by_game.values()), 2),
        "games": games_list,
        "regions": regions_list,
    })


# ── Extended Services Overview ────────────────────────────────────────────────
def _rec_summary(resource_id):
    """Count & savings of open recs targeting this resource.

    Surfaces the highest-savings open recommendation so the UI can render an
    inline "Action" column (title) plus a hover tooltip (description + steps).
    """
    rows = (
        Recommendation.query.filter_by(
            client_id=CLIENT_ID, resource_id=resource_id, status="new"
        )
        .order_by(Recommendation.potential_savings.desc())
        .all()
    )
    top = rows[0] if rows else None
    return {
        "recommendation_count": len(rows),
        "total_savings": round(sum(float(r.potential_savings or 0) for r in rows), 2),
        "top_rec": top.title if top else None,
        "top_rec_description": top.description_md if top else None,
        "top_rec_steps": (top.remediation_steps_json or []) if top else [],
        "top_rec_subcategory": top.subcategory if top else None,
        "top_rec_severity": top.severity if top else None,
    }


def _top_by_cost(resources, cost_key: str, n: int = 15):
    def cost(r):
        meta = r.raw_metadata_json or {}
        # Many services store a monthly cost under different keys; try a few
        for k in (cost_key, "monthlyCost", "hourlyCost"):
            if k in meta:
                v = meta[k]
                if k == "hourlyCost":
                    v = float(v) * 730
                return float(v or 0)
        return 0
    return sorted(resources, key=cost, reverse=True)[:n]


def _resource_view(r, cost_keys=("monthlyCost",)):
    meta = r.raw_metadata_json or {}
    row = {
        "resource_id": r.resource_id,
        "name": r.resource_name,
        "region": r.region,
        "status": r.status,
        "tags": r.tags_json or {},
    }
    # surface key numeric fields
    for k in ("monthlyCost", "hourlyCost", "tier", "memorySizeGb", "sizeGb", "storageClass",
              "currentUsagePct", "currentCpuUtilization", "currentMemoryUtilization",
              "nodeCount", "currentNodeCount", "pricingModel", "bytesScanned30dTb",
              "slotCommitment", "avgSlotUtilization", "idle", "inUse", "reservedSinceDays",
              "cacheHitRatio", "totalGb30d", "throughputGb30d", "lastAccessDays",
              "detachedDays", "retentionDays", "publicIpEnabled", "backupRetentionDays",
              "pointInTimeRecoveryEnabled", "peakUtilizationPct", "avgUtilizationPct",
              "natIpAllocatePort", "healthyBackendPct", "availabilityType"):
        if k in meta:
            row[k] = meta[k]
    row.update(_rec_summary(r.resource_id))
    return row


@devops_bp.get("/devops/services")
def devops_services():
    """Extended managed-services overview: databases, caches, k8s, network, storage.

    Returns per-service tables (top-N by cost) plus per-category savings rollup.
    """
    from ..agents.ccoa import CCOAAgent
    aid = account_id()
    agent = CCOAAgent(CLIENT_ID, aid)

    def fetch(rtype):
        return acc(Resource.query.filter_by(client_id=CLIENT_ID, resource_type=rtype), Resource, aid).all()

    # Databases
    sql = _top_by_cost(fetch("sql.instance"), "monthlyCost")
    bq  = _top_by_cost(fetch("bigquery.dataset"), "monthlyCost")
    # Caches
    redis = _top_by_cost(fetch("redis.instance"), "monthlyCost")
    memcached = _top_by_cost(fetch("memcache.instance"), "monthlyCost")
    # Kubernetes
    clusters = fetch("gke.cluster")
    nodepools = _top_by_cost(fetch("gke.nodepool"), "monthlyCost")
    # Network
    lbs = fetch("network.loadbalancer")
    ips = fetch("network.address")
    nats = fetch("network.nat")
    cdn = fetch("network.cdn")
    vpns = fetch("network.vpn")
    egress_aggs = fetch("network.egress")
    # Storage
    buckets = _top_by_cost(fetch("storage.bucket"), "monthlyCost")
    orphan_disks = fetch("storage.orphan_disk")
    snapshots = fetch("storage.snapshot_policy")

    by_category = agent.savings_by_category()
    by_subcategory = agent.savings_by_subcategory()

    def sum_cost(resources, key="monthlyCost"):
        total = 0.0
        for r in resources:
            m = r.raw_metadata_json or {}
            if key in m:
                total += float(m[key] or 0)
            elif "hourlyCost" in m:
                total += float(m["hourlyCost"] or 0) * 730
        return round(total, 2)

    return jsonify({
        "databases": {
            "sql": [_resource_view(r) for r in sql],
            "bigquery": [_resource_view(r) for r in bq],
            "total_monthly_cost": sum_cost(sql) + sum_cost(bq),
        },
        "caches": {
            "redis": [_resource_view(r) for r in redis],
            "memcached": [_resource_view(r) for r in memcached],
            "total_monthly_cost": sum_cost(redis) + sum_cost(memcached),
        },
        "kubernetes": {
            "clusters": [_resource_view(r) for r in clusters],
            "nodepools": [_resource_view(r) for r in nodepools],
            "total_monthly_cost": round(
                sum((r.raw_metadata_json or {}).get("monthlyControlPlaneCost", 0) for r in clusters) +
                sum_cost(nodepools), 2),
        },
        "network": {
            "loadbalancers": [_resource_view(r) for r in lbs],
            "addresses": [_resource_view(r) for r in ips],
            "nat_gateways": [_resource_view(r) for r in nats],
            "cdn_backends": [_resource_view(r) for r in cdn],
            "vpn_tunnels": [_resource_view(r) for r in vpns],
            "egress_aggregates": [
                {**_resource_view(r),
                 "rows": (r.raw_metadata_json or {}).get("rows", []),
                 "totalMonthlyCost": (r.raw_metadata_json or {}).get("totalMonthlyCost", 0)}
                for r in egress_aggs
            ],
            "total_monthly_cost": (
                sum_cost(lbs) + sum_cost(nats) + sum_cost(cdn) + sum_cost(vpns) +
                sum((r.raw_metadata_json or {}).get("totalMonthlyCost", 0) for r in egress_aggs) +
                sum((r.raw_metadata_json or {}).get("monthlyCost", 0) for r in ips if not (r.raw_metadata_json or {}).get("inUse", True))
            ),
        },
        "storage": {
            "buckets": [_resource_view(r) for r in buckets],
            "orphan_disks": [_resource_view(r) for r in orphan_disks],
            "snapshot_policies": [_resource_view(r) for r in snapshots],
            "total_monthly_cost": sum_cost(buckets) + sum_cost(orphan_disks) + sum_cost(snapshots),
        },
        "savings_by_category": by_category,
        "savings_by_subcategory": by_subcategory,
    })
