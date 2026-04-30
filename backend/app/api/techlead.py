"""Tech Lead / SRE dashboard API."""
from flask import Blueprint, jsonify

from ..extensions import db
from ..models import Recommendation, SecurityCheck, Resource
from ..agents.sca import SCAAgent
from ..config import Config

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
    sca = SCAAgent(CLIENT_ID)

    # ── IRS Score ────────────────────────────────────────────────────────────
    irs = sca.compute_irs()

    # ── Compliance Trend (90 days) ────────────────────────────────────────────
    compliance_trend = sca.compliance_trend(days=90)

    # ── Security Alerts ───────────────────────────────────────────────────────
    critical_recs = (
        Recommendation.query
        .filter_by(client_id=CLIENT_ID, agent_source="SCA", status="new")
        .filter(Recommendation.severity.in_(["critical", "high"]))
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
        Recommendation.query
        .filter_by(client_id=CLIENT_ID)
        .filter(Recommendation.persona.in_(["techlead", "all"]))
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
    gpu_resources = Resource.query.filter_by(client_id=CLIENT_ID).all()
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
    total_resources = Resource.query.filter_by(client_id=CLIENT_ID).count()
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
    resources = Resource.query.filter_by(client_id=CLIENT_ID).all()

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
    checks = SecurityCheck.query.filter_by(client_id=CLIENT_ID).all()
    irs = SCAAgent(CLIENT_ID).compute_irs()
    compliance_trend = SCAAgent(CLIENT_ID).compliance_trend(days=90)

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
