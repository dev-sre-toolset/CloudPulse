"""Tech Lead / SRE dashboard API."""
from flask import Blueprint, jsonify

from ..extensions import db
from ..models import Recommendation, SecurityCheck, Resource, BillingData
from ..agents.sca import SCAAgent
from ..config import Config
from ._scope import acc, account_id

techlead_bp = Blueprint("techlead", __name__)
CLIENT_ID = Config.DEFAULT_CLIENT_ID

UPGRADE_MAP = {
    "n1-standard-4":  ("e2-standard-4",  0.30, "Low – stop/change type/restart"),
    "n1-standard-8":  ("e2-standard-8",  0.28, "Low – stop/change type/restart"),
    "n1-standard-16": ("e2-standard-16", 0.25, "Low – stop/change type/restart"),
    "n1-highmem-8":   ("e2-highmem-8",   0.24, "Low – stop/change type/restart"),
}

CAT_LOOKUP = {
    "1": "Identity & Access", "2": "Logging & Monitoring",
    "3": "Networking", "4": "Compute",
    "5": "Storage", "6": "Database", "7": "BigQuery",
}

EFFORT_MAP = {
    "Identity & Access": "2–4 h", "Networking": "4–8 h",
    "Compute": "1–2 days", "Storage": "2–4 h",
    "Database": "4–8 h", "Logging & Monitoring": "1–2 h",
    "BigQuery": "1–2 h", "Other": "4–8 h",
}


@techlead_bp.get("/techlead")
def techlead_dashboard():
    aid = account_id()
    sca = SCAAgent(CLIENT_ID, aid)

    # ── IRS Score ────────────────────────────────────────────────────────────
    irs = sca.compute_irs()

    # ── Compliance Trend (90 days) ────────────────────────────────────────────
    compliance_trend = sca.compliance_trend(days=90)

    # ── Security Alerts ───────────────────────────────────────────────────────
    critical_recs = (
        acc(
            Recommendation.query
            .filter_by(client_id=CLIENT_ID, agent_source="SCA", status="new")
            .filter(Recommendation.severity.in_(["critical", "high"])),
            Recommendation, aid,
        )
        .order_by(Recommendation.severity.desc(), Recommendation.created_at.desc())
        .limit(5)
        .all()
    )
    security_alerts = [
        {
            "rec_id": r.rec_id,
            "title": r.title,
            "severity": r.severity,
            "description": r.description_md,
            "resource_id": r.resource_id,
        }
        for r in critical_recs
    ]

    # ── Kanban Board (all recommendations, categorised) ───────────────────────
    all_recs = (
        acc(
            Recommendation.query
            .filter_by(client_id=CLIENT_ID)
            .filter(Recommendation.persona.in_(["techlead", "all"])),
            Recommendation, aid,
        )
        .order_by(Recommendation.severity.desc(), Recommendation.created_at.desc())
        .limit(50)
        .all()
    )
    severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    kanban = {
        "critical": [],
        "high": [],
        "medium": [],
        "low": [],
    }
    kanban_by_category = {
        "managed_scaling": [],
        "instance_optimization": [],
        "storage_management": [],
        "network_optimization": [],
        "commitment": [],
        "automation": [],
        "security": [],
        "other": [],
    }
    for r in all_recs:
        bucket = r.severity if r.severity in kanban else "low"
        card = {
            "rec_id": r.rec_id,
            "title": r.title,
            "agent_source": r.agent_source,
            "severity": r.severity,
            "category": r.category or "other",
            "subcategory": r.subcategory,
            "potential_savings": float(r.potential_savings or 0),
            "status": r.status,
            "created_at": r.created_at.isoformat(),
            "description": (r.description_md or "")[:200],
        }
        kanban[bucket].append(card)
        cat_bucket = card["category"] if card["category"] in kanban_by_category else "other"
        kanban_by_category[cat_bucket].append(card)

    # ── GPU Utilization Heatmap ───────────────────────────────────────────────
    gpu_resources = acc(Resource.query.filter_by(client_id=CLIENT_ID), Resource, aid).all()
    gpu_heatmap = []
    for r in gpu_resources:
        meta = r.raw_metadata_json or {}
        if meta.get("gpuType"):
            gpu_heatmap.append({
                "name": r.resource_name,
                "region": r.region,
                "gpu_type": meta.get("gpuType"),
                "gpu_count": meta.get("gpuCount", 1),
                "gpu_util": meta.get("currentGpuUtilization", 0),
                "status": r.status,
                "tags": r.tags_json,
            })

    # ── KPI cards ─────────────────────────────────────────────────────────────
    total_resources = acc(Resource.query.filter_by(client_id=CLIENT_ID), Resource, aid).count()
    gke_eol = _check_gke_eol()

    return jsonify({
        "reliability_score": irs,
        "compliance_trend_data": compliance_trend,
        "security_alerts": security_alerts,
        "kanban": kanban,
        "kanban_by_category": kanban_by_category,
        "gpu_heatmap": gpu_heatmap,
        "kpis": {
            "total_resources": total_resources,
            "open_critical": len(kanban["critical"]),
            "open_high": len(kanban["high"]),
            "gke_eol_warnings": gke_eol,
        },
    })


def _check_gke_eol():
    """Return list of GKE clusters approaching/past EOL."""
    import requests
    from ..config import Config
    try:
        resp = requests.get(
            f"{Config.MOCK_GCP_BASE_URL}/container/v1/projects/{Config.GCP_PROJECT_ID}/locations/-/clusters",
            timeout=5,
        )
        clusters = resp.json().get("clusters", [])
        return [
            {"name": c["name"], "version": c.get("currentMasterVersion"),
             "eol_date": c.get("endOfLifeDate"), "region": c.get("location")}
            for c in clusters
            if c.get("endOfLifeDate", "9999") < "2026-01-01"
        ]
    except Exception:
        return []


@techlead_bp.get("/techlead/savings")
def techlead_savings():
    """TechLead: idle resources, spot candidates, deprecated machine types, CUD eligibility."""
    resources = acc(Resource.query.filter_by(client_id=CLIENT_ID), Resource).all()

    idle, spot_candidates, deprecated, cud_eligible = [], [], [], []

    for r in resources:
        meta = r.raw_metadata_json or {}
        mtype = meta.get("machineTypeName", "")
        hourly = float(meta.get("hourlyCost", 0))
        cpu = float(meta.get("currentCpuUtilization", 50))
        mem = float(meta.get("currentMemoryUtilization", 50))
        tags = meta.get("tags", {})
        role = tags.get("role", "")

        # Idle resources
        if r.status == "RUNNING" and cpu < 10 and mem < 20:
            idle.append({
                "resource_id": r.resource_id, "name": r.resource_name,
                "region": r.region, "machine_type": mtype,
                "cpu_util": round(cpu, 1), "mem_util": round(mem, 1),
                "hourly_cost": round(hourly, 4),
                "annual_waste": round(hourly * 24 * 365, 2),
                "action": "Terminate or hibernate",
            })

        # Spot candidates
        if r.status == "RUNNING" and not meta.get("isSpot") and role == "game-server":
            spot_candidates.append({
                "resource_id": r.resource_id, "name": r.resource_name,
                "region": r.region, "machine_type": mtype,
                "hourly_cost": round(hourly, 4),
                "estimated_spot_hourly": round(hourly * 0.35, 4),
                "annual_savings": round(hourly * 0.65 * 24 * 365, 2),
            })

        # Deprecated machine types
        if mtype in UPGRADE_MAP:
            target, saving_pct, effort = UPGRADE_MAP[mtype]
            deprecated.append({
                "resource_id": r.resource_id, "name": r.resource_name,
                "region": r.region, "current_type": mtype,
                "recommended_type": target, "migration_effort": effort,
                "annual_savings": round(hourly * saving_pct * 24 * 365, 2),
                "perf_note": "E2 delivers 20–30% better price-performance vs N1",
            })

        # CUD eligible (stable, consistently used)
        if r.status == "RUNNING" and cpu > 30:
            cud_eligible.append({
                "resource_id": r.resource_id, "name": r.resource_name,
                "region": r.region, "machine_type": mtype, "avg_cpu": round(cpu, 1),
                "hourly_cost": round(hourly, 4),
                "annual_savings_1yr_cud": round(hourly * 0.20 * 24 * 365, 2),
            })

    spot_candidates.sort(key=lambda x: -x["annual_savings"])
    cud_eligible.sort(key=lambda x: -x["annual_savings_1yr_cud"])

    return jsonify({
        "summary": {
            "idle_count": len(idle),
            "idle_annual_waste": round(sum(r["annual_waste"] for r in idle), 2),
            "spot_candidate_count": len(spot_candidates),
            "spot_annual_savings": round(sum(r["annual_savings"] for r in spot_candidates[:30]), 2),
            "deprecated_count": len(deprecated),
            "deprecated_annual_savings": round(sum(r["annual_savings"] for r in deprecated), 2),
            "cud_eligible_count": len(cud_eligible),
        },
        "idle_resources": idle[:25],
        "spot_candidates": spot_candidates[:25],
        "deprecated_resources": deprecated[:25],
        "cud_candidates": cud_eligible[:25],
    })


@techlead_bp.get("/techlead/security")
def techlead_security():
    """TechLead: security findings with effort estimates and priority bucketing."""
    aid = account_id()
    checks = acc(SecurityCheck.query.filter_by(client_id=CLIENT_ID), SecurityCheck, aid).all()
    irs = SCAAgent(CLIENT_ID, aid).compute_irs()
    compliance_trend = SCAAgent(CLIENT_ID, aid).compliance_trend(days=90)

    # Deduplicate findings by check_id, collect resource counts
    seen: dict = {}
    for c in checks:
        if c.status not in ("FAIL", "WARN"):
            continue
        key = c.check_id_external or c.check_title or "unknown"
        if key not in seen:
            cat_num = ""
            if c.check_id_external:
                parts = c.check_id_external.split("-")
                if len(parts) >= 4:
                    cat_num = parts[3].split(".")[0]
            cat = CAT_LOOKUP.get(cat_num, "Other")
            sev = c.severity or "medium"
            priority = (
                "P0 – Immediate" if sev == "critical" else
                "P1 – This Sprint" if sev == "high" else
                "P2 – Next Sprint" if sev == "medium" else "P3 – Backlog"
            )
            seen[key] = {
                "check_id": c.check_id_external, "title": c.check_title,
                "severity": sev, "status": c.status,
                "category": cat, "finding_details": c.finding_details,
                "remediation_link": c.remediation_link,
                "effort_estimate": EFFORT_MAP.get(cat, "4–8 h"),
                "priority": priority, "affected_resources": 0,
            }
        seen[key]["affected_resources"] += 1

    findings = sorted(
        seen.values(),
        key=lambda x: {"critical": 0, "high": 1, "medium": 2, "low": 3}.get(x["severity"], 4),
    )

    priority_buckets: dict = {
        "P0 – Immediate": [], "P1 – This Sprint": [],
        "P2 – Next Sprint": [], "P3 – Backlog": [],
    }
    for f in findings:
        b = f.get("priority", "P3 – Backlog")
        if b in priority_buckets:
            priority_buckets[b].append(f)

    return jsonify({
        "irs": irs,
        "compliance_trend": compliance_trend[::5],
        "findings": findings,
        "priority_buckets": priority_buckets,
        "summary": {
            "total_findings": len(findings),
            "immediate": len(priority_buckets["P0 – Immediate"]),
            "this_sprint": len(priority_buckets["P1 – This Sprint"]),
            "next_sprint": len(priority_buckets["P2 – Next Sprint"]),
            "backlog": len(priority_buckets["P3 – Backlog"]),
        },
    })


# ══════════════════════════════════════════════════════════════════════════════
# Reliability & Optimization dashboards (Engineering Lead)
# ══════════════════════════════════════════════════════════════════════════════
# The Engineering Lead persona cares about two tensions:
#   - Reliability: increase HA / redundancy / recovery posture (usually ↑ cost)
#   - Optimization: architectural rearrangements to reduce cost without
#                   meaningfully hurting reliability (usually ↓ cost)
#
# These endpoints inspect the mock-GCP metadata and synthesise recommendations
# in both directions. They deliberately do not re-query the recommendations
# table — Reliability findings are often *gaps* the CCOA doesn't flag (because
# CCOA optimises for cost), while Optimization findings read the CCOA recs
# through an architectural lens (consolidation, tier changes, region moves).


def _sql_instances():
    return acc(Resource.query.filter_by(client_id=CLIENT_ID, resource_type="sql.instance"), Resource).all()


def _redis_instances():
    return acc(Resource.query.filter_by(client_id=CLIENT_ID, resource_type="redis.instance"), Resource).all()


def _gke_clusters():
    return acc(Resource.query.filter_by(client_id=CLIENT_ID, resource_type="gke.cluster"), Resource).all()


def _gke_nodepools():
    return acc(Resource.query.filter_by(client_id=CLIENT_ID, resource_type="gke.nodepool"), Resource).all()


def _load_balancers():
    return acc(Resource.query.filter_by(client_id=CLIENT_ID, resource_type="network.loadbalancer"), Resource).all()


def _buckets():
    return acc(Resource.query.filter_by(client_id=CLIENT_ID, resource_type="storage.bucket"), Resource).all()


def _meta(r):
    return r.raw_metadata_json or {}


def _tags(r):
    return (_meta(r).get("tags") or {})


# ── Real per-resource cost math ──────────────────────────────────────────────
# Reliability cost-deltas previously used hand-picked multipliers (monthly *
# 0.70 for HA, $73 * 12 for a regional control plane, etc.). Those numbers
# ignored the customer's negotiated pricing. Each mock resource now ships a
# `discountFactor` (1.0 = list price, 0.85 = 15% off via CUDs/EDP), so the
# effective monthly cost is `monthly_list * discountFactor`. The "extra cost"
# of an HA upgrade is computed as `effective_monthly * tier_uplift_pct`.

# Tier uplift percentages — sourced from current GCP list-price ratios between
# the cheaper / less-redundant SKU and its HA / regional counterpart. Edit if
# a customer's contract bakes in different ratios.
_TIER_UPLIFT_PCT = {
    "sql_zonal_to_regional":     0.70,   # HA Cloud SQL ≈ 1.7× zonal
    "sql_pitr_storage":          0.15,   # PITR adds ~15 % to storage line
    "sql_extended_backups":      0.05,   # +1 wk retention beyond default
    "redis_basic_to_standard_ha":0.90,   # STANDARD_HA ≈ 1.9× BASIC
    "gke_zonal_to_regional_cp":  None,   # absolute uplift (see below)
    "storage_versioning":        0.20,   # versioning + retention adds ~20 %
}

# Regional control-plane is billed at a flat $0.10/hr regardless of cluster
# size, so it's an absolute uplift, not a percentage of the cluster cost.
_REGIONAL_CP_LIST_MONTHLY = 73.0


def _effective_monthly(meta: dict, key: str = "monthlyCost") -> float:
    """Itemised monthly cost for the resource after the customer's discount.

    Falls back to hourlyCost × 730 if monthlyCost isn't on the metadata.
    """
    monthly = meta.get(key)
    if monthly is None:
        hourly = meta.get("hourlyCost")
        monthly = float(hourly or 0) * 730
    discount = float(meta.get("discountFactor", 1.0) or 1.0)
    return float(monthly or 0) * discount


def _cost_delta_pct(meta: dict, uplift_key: str, base_key: str = "monthlyCost") -> float:
    """Annualised $ uplift for moving the resource to the higher tier."""
    pct = _TIER_UPLIFT_PCT.get(uplift_key)
    if pct is None:
        return 0.0
    return round(_effective_monthly(meta, base_key) * pct * 12, 2)


def _cost_delta_regional_cp(meta: dict) -> float:
    """Regional control plane uplift — absolute, not percentage."""
    discount = float(meta.get("discountFactor", 1.0) or 1.0)
    return round(_REGIONAL_CP_LIST_MONTHLY * discount * 12, 2)


def _env(r):
    return _tags(r).get("env", "prod")


@techlead_bp.get("/techlead/reliability")
def techlead_reliability():
    """Reliability Improvements — HA gaps, redundancy, backup posture.

    These items generally *increase* cost. They are surfaced for the
    Engineering Lead to weigh against RTO/RPO goals, not as quick wins.
    """
    findings = []
    summary = {
        "ha_gaps": 0, "backup_gaps": 0, "multiregion_gaps": 0,
        "single_point_of_failure": 0, "estimated_cost_add_annual": 0.0,
    }

    # ── Prod Cloud SQL without HA (ZONAL instead of REGIONAL) ────────────────
    for r in _sql_instances():
        meta = _meta(r)
        if _env(r) != "prod":
            continue
        avail = meta.get("availabilityType", "ZONAL")
        if avail != "REGIONAL":
            # HA = duplicate primary + sync replica → 70 % uplift on the
            # itemised line, applied AFTER the customer's negotiated discount.
            cost_delta = _cost_delta_pct(meta, "sql_zonal_to_regional")
            findings.append({
                "area": "database_ha",
                "severity": "high",
                "resource_id": r.resource_id,
                "resource_name": r.resource_name,
                "region": r.region,
                "title": f"Enable HA on prod Cloud SQL `{r.resource_name}`",
                "why": ("Production database runs ZONAL — a zone outage takes the game offline "
                        "until manual failover. REGIONAL HA gives synchronous standby in a second zone."),
                "architectural_change": (
                    "Promote to REGIONAL availability: `gcloud sql instances patch "
                    f"{r.resource_name} --availability-type=REGIONAL`. "
                    "Alternatively, move read-heavy workloads to a read replica and keep primary regional."),
                "rto_rpo_impact": "RTO: minutes → seconds. RPO: <1s sync replication.",
                "cost_delta_annual": round(cost_delta, 2),
            })
            summary["ha_gaps"] += 1
            summary["estimated_cost_add_annual"] += cost_delta

    # ── Prod Cloud SQL without PITR or short backup retention ────────────────
    for r in _sql_instances():
        meta = _meta(r)
        if _env(r) != "prod":
            continue
        backup_days = int(meta.get("backupRetentionDays", 7) or 7)
        pitr = bool(meta.get("pointInTimeRecoveryEnabled"))
        issues = []
        cost_delta = 0
        if not pitr:
            issues.append("no PITR")
            cost_delta += _cost_delta_pct(meta, "sql_pitr_storage", base_key="storageMonthlyCost")
        if backup_days < 14:
            issues.append(f"backup retention only {backup_days}d")
            cost_delta += _cost_delta_pct(meta, "sql_extended_backups", base_key="storageMonthlyCost")
        if issues:
            findings.append({
                "area": "database_backup",
                "severity": "medium",
                "resource_id": r.resource_id,
                "resource_name": r.resource_name,
                "region": r.region,
                "title": f"Harden recovery posture on `{r.resource_name}` ({', '.join(issues)})",
                "why": ("Limited backup/PITR window means ransomware or accidental-DROP "
                        "incidents become unrecoverable once they age out."),
                "architectural_change": (
                    "Enable PITR and extend backup retention to 14-30 days. "
                    "For critical tables, export daily snapshots to a separate project."),
                "rto_rpo_impact": "RPO: hours → <5 min (PITR). Longer backups raise max recovery horizon.",
                "cost_delta_annual": round(cost_delta, 2),
            })
            summary["backup_gaps"] += 1
            summary["estimated_cost_add_annual"] += cost_delta

    # ── GKE prod clusters on zonal control plane ─────────────────────────────
    for r in _gke_clusters():
        meta = _meta(r)
        if _env(r) != "prod":
            continue
        if meta.get("locationType") == "ZONAL":
            cost_delta = _cost_delta_regional_cp(meta)
            findings.append({
                "area": "gke_ha",
                "severity": "high",
                "resource_id": r.resource_id,
                "resource_name": r.resource_name,
                "region": r.region,
                "title": f"Move prod cluster `{r.resource_name}` to a regional control plane",
                "why": ("Zonal control plane fails if its zone goes down — kubectl/API stops, "
                        "new pods cannot schedule, autoscaler cannot react."),
                "architectural_change": (
                    "Create regional control plane (nodes stay multi-zonal): "
                    "`gcloud container clusters create ... --region=<REGION>` with the same node pools. "
                    "Migrate workloads via Anthos Config Sync or a blue/green cluster swap."),
                "rto_rpo_impact": "Control-plane RTO: minutes (zone outage) → 0 (regional).",
                "cost_delta_annual": round(cost_delta, 2),
            })
            summary["ha_gaps"] += 1
            summary["estimated_cost_add_annual"] += cost_delta

    # ── GKE node pools without autoscaling (capacity at peak) ────────────────
    for r in _gke_nodepools():
        meta = _meta(r)
        if _env(r) != "prod":
            continue
        if meta.get("autoscalingEnabled"):
            continue
        nodes = int(meta.get("currentNodeCount", 0) or 0)
        if nodes < 3:
            continue
        # Burst headroom = 15 % more capacity allocated; itemised on the pool's
        # actual monthly cost so a cheap pool's uplift is small and a big
        # pool's uplift scales accordingly.
        cost_delta = round(_effective_monthly(meta) * 0.15 * 12, 2)
        findings.append({
            "area": "gke_capacity",
            "severity": "medium",
            "resource_id": r.resource_id,
            "resource_name": r.resource_name,
            "region": r.region,
            "title": f"Enable autoscaler on node pool `{r.resource_name}` (capacity safety)",
            "why": ("Fixed-size pool has no burst headroom. Launch-day traffic or "
                    "a viral event evicts pods when the pool saturates."),
            "architectural_change": (
                f"`gcloud container clusters update <cluster> --enable-autoscaling "
                f"--min-nodes={nodes} --max-nodes={int(nodes * 1.5)} --node-pool=<pool>` "
                "— set min = current to preserve floor capacity."),
            "rto_rpo_impact": "Reduces launch-day saturation risk.",
            "cost_delta_annual": round(cost_delta, 2),
        })
        summary["ha_gaps"] += 1
        summary["estimated_cost_add_annual"] += cost_delta

    # ── Memorystore Redis Basic tier in prod (no replication) ────────────────
    for r in _redis_instances():
        meta = _meta(r)
        if _env(r) != "prod":
            continue
        tier = meta.get("tier", "BASIC")
        role = _tags(r).get("role", "")
        if tier == "BASIC" and role in ("session", "auth", "leaderboard"):
            cost_delta = _cost_delta_pct(meta, "redis_basic_to_standard_ha")
            findings.append({
                "area": "cache_ha",
                "severity": "high",
                "resource_id": r.resource_id,
                "resource_name": r.resource_name,
                "region": r.region,
                "title": f"Upgrade Redis `{r.resource_name}` (role={role}) to STANDARD_HA",
                "why": (f"`{role}` cache on BASIC tier loses all state on a zone failure — "
                        "player sessions drop, leaderboards reset."),
                "architectural_change": (
                    "Recreate as STANDARD_HA with read replicas. Warm the new instance with a "
                    "dual-write window before cutover."),
                "rto_rpo_impact": "RTO on zone failure: manual → automatic <30s.",
                "cost_delta_annual": round(cost_delta, 2),
            })
            summary["ha_gaps"] += 1
            summary["estimated_cost_add_annual"] += cost_delta

    # ── Single-region load balancers for player-facing services ──────────────
    regions_per_service: dict = {}
    for r in _load_balancers():
        meta = _meta(r)
        service = _tags(r).get("service") or _tags(r).get("game") or "unknown"
        regions_per_service.setdefault(service, set()).add(r.region)
    for service, regions in regions_per_service.items():
        if len(regions) == 1 and service != "unknown":
            # Adding a DR region roughly doubles LB + inter-region replication cost
            findings.append({
                "area": "network_multiregion",
                "severity": "medium",
                "resource_id": None,
                "resource_name": service,
                "region": next(iter(regions)),
                "title": f"Service `{service}` has no multi-region failover",
                "why": ("All traffic terminates in a single region. A regional outage takes the "
                        "service fully offline — no DNS-based failover path exists."),
                "architectural_change": (
                    "Stand up a warm-standby stack in a second region fronted by a Global HTTP(S) "
                    "Load Balancer with weighted URL maps. Cross-region Cloud SQL read replica "
                    "+ Memorystore replication for state."),
                "rto_rpo_impact": "Region outage RTO: hours → minutes (with warm standby).",
                "cost_delta_annual": 0.0,  # varies — engineer judgement
            })
            summary["multiregion_gaps"] += 1

    # ── Buckets with no versioning on player-save data ───────────────────────
    for r in _buckets():
        meta = _meta(r)
        purpose = _tags(r).get("purpose") or ""
        if purpose not in ("player-saves", "game-state", "user-content"):
            continue
        if meta.get("versioningEnabled"):
            continue
        cost_delta = _cost_delta_pct(meta, "storage_versioning")
        findings.append({
            "area": "storage_versioning",
            "severity": "medium",
            "resource_id": r.resource_id,
            "resource_name": r.resource_name,
            "region": r.region,
            "title": f"Enable object versioning on bucket `{r.resource_name}`",
            "why": ("Player-save / user-content buckets without versioning can't recover from "
                    "accidental overwrites or ransomware."),
            "architectural_change": (
                f"`gsutil versioning set on gs://{r.resource_name}` + lifecycle rule to expire "
                "noncurrent versions after 30-60 days."),
            "rto_rpo_impact": "Object-level RPO: none → last write.",
            "cost_delta_annual": round(cost_delta, 2),
        })
        summary["single_point_of_failure"] += 1
        summary["estimated_cost_add_annual"] += cost_delta

    # Severity sort: high first, then medium
    sev_order = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda f: (sev_order.get(f["severity"], 9), -f["cost_delta_annual"]))

    by_area: dict = {}
    for f in findings:
        by_area.setdefault(f["area"], []).append(f)

    summary["estimated_cost_add_annual"] = round(summary["estimated_cost_add_annual"], 2)
    summary["total_findings"] = len(findings)

    return jsonify({
        "summary": summary,
        "findings": findings,
        "by_area": by_area,
    })


@techlead_bp.get("/techlead/optimization")
def techlead_optimization():
    """Optimization Opportunities — architectural cost reductions.

    Goes beyond per-resource right-sizing: consolidation, region co-location,
    tier migration, workload repatriation. Pulls CCOA recs and regroups them
    under architectural themes so the Engineering Lead can prioritise the
    work-packages that move the needle most.
    """
    # Fetch open CCOA recs — re-group under architectural themes
    aid = account_id()
    recs = (
        acc(
            Recommendation.query
            .filter_by(client_id=CLIENT_ID, agent_source="CCOA", status="new"),
            Recommendation, aid,
        )
        .all()
    )

    # Theme buckets — what a human architect would group them into
    THEMES = {
        "consolidate_and_shutdown": {
            "label": "Consolidate & retire idle infrastructure",
            "description": (
                "Completely unused LBs, detached disks, idle Memcached clusters, and terminated VMs "
                "are the cleanest savings: no workload impact, no reliability regression."),
            "match_categories": {"network_optimization"},
            "match_subcategories": {"idle_lb", "unused_ip", "orphan_disk", "shutdown"},
            "recs": [], "total_savings": 0.0,
        },
        "rightsize_and_autoscale": {
            "label": "Right-size & enable autoscaling",
            "description": (
                "Scale fleets closer to real demand. Lower risk than tier migration — "
                "nodes/instances shrink in place. Autoscaling adds burst headroom for free."),
            "match_categories": {"managed_scaling", "instance_optimization"},
            "match_subcategories": {"gke_pool", "autoscale", "resize", "sql_scaling", "cache_scaling"},
            "recs": [], "total_savings": 0.0,
        },
        "tier_and_commitment": {
            "label": "Storage tiers & committed-use discounts",
            "description": (
                "Move cold data to Nearline/Coldline/Archive, add partition expiration, "
                "buy CUDs for workloads that already run 24/7. Requires finance alignment "
                "but no architectural change."),
            "match_categories": {"storage_management", "commitment"},
            "match_subcategories": {"bucket_tier", "lifecycle", "snapshot_retention",
                                     "object_versioning", "compute_cud", "sql_commit",
                                     "bigquery_slots"},
            "recs": [], "total_savings": 0.0,
        },
        "schedule_and_automate": {
            "label": "Schedule non-prod & automate off-hours",
            "description": (
                "Dev / staging environments running 24/7 are the biggest quiet waste. "
                "Scheduled shutdown nights + weekends reduces non-prod spend by ~60%."),
            "match_categories": {"automation"},
            "match_subcategories": {"non_prod_pause", "off_hours_shutdown"},
            "recs": [], "total_savings": 0.0,
        },
        "architectural_rearrangement": {
            "label": "Architectural rearrangement",
            "description": (
                "Structural changes: Spot for stateless services, GKE Autopilot for small non-prod, "
                "CDN in front of high-egress backends, VPN → Interconnect for steady cross-cloud traffic. "
                "These need design review but unlock 20-30% on specific workloads."),
            "match_categories": set(),
            "match_subcategories": {"spot", "gpu", "iops", "upgrade", "gke_control_plane",
                                     "egress_consolidation", "cdn_gap", "nat_rightsize",
                                     "vpn_interconnect"},
            "recs": [], "total_savings": 0.0,
        },
    }

    def _theme_for(rec):
        sc = rec.subcategory or ""
        cat = rec.category or ""
        for name, theme in THEMES.items():
            if sc in theme["match_subcategories"]:
                return name
            if cat in theme["match_categories"]:
                return name
        return "architectural_rearrangement"

    for r in recs:
        theme = _theme_for(r)
        THEMES[theme]["recs"].append({
            "rec_id": r.rec_id,
            "title": r.title,
            "severity": r.severity,
            "category": r.category,
            "subcategory": r.subcategory,
            "resource_id": r.resource_id,
            "annual_savings": float(r.potential_savings or 0),
            "description": (r.description_md or "")[:300],
        })
        THEMES[theme]["total_savings"] += float(r.potential_savings or 0)

    # Trim per theme to top 20 by savings
    themes_out = []
    total_savings = 0.0
    total_recs = 0
    for name, t in THEMES.items():
        t["recs"].sort(key=lambda x: -x["annual_savings"])
        total_savings += t["total_savings"]
        total_recs += len(t["recs"])
        themes_out.append({
            "key": name,
            "label": t["label"],
            "description": t["description"],
            "total_savings_annual": round(t["total_savings"], 2),
            "count": len(t["recs"]),
            "top_recs": t["recs"][:20],
        })
    themes_out.sort(key=lambda x: -x["total_savings_annual"])

    # Compute annual spend baseline and savings%
    from sqlalchemy import func, text
    annual_spend = float(
        acc(
            db.session.query(func.coalesce(func.sum(BillingData.total_cost), 0))
            .filter(
                BillingData.client_id == CLIENT_ID,
                BillingData.date_day >= text("CURRENT_DATE - INTERVAL '365 days'"),
            ),
            BillingData, aid,
        )
        .scalar() or 0
    )
    savings_pct = round((total_savings / annual_spend * 100), 1) if annual_spend > 0 else 0.0

    return jsonify({
        "summary": {
            "total_annual_savings": round(total_savings, 2),
            "total_recommendations": total_recs,
            "annual_spend_baseline": round(annual_spend, 2),
            "savings_pct_of_spend": savings_pct,
        },
        "themes": themes_out,
    })
