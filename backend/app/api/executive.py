"""Executive dashboard API."""
from flask import Blueprint, jsonify, current_app, request
from sqlalchemy import func, text

from ..extensions import db
from ..models import BillingData, Recommendation, Resource, OptimizationEvent
from ..agents.ccoa import CCOAAgent
from ..config import Config
from ._scope import acc, account_id

executive_bp = Blueprint("executive", __name__)
CLIENT_ID = Config.DEFAULT_CLIENT_ID


@executive_bp.get("/executive")
def executive_dashboard():
    aid = account_id()
    agent = CCOAAgent(CLIENT_ID, aid)

    # ── Forecast ──────────────────────────────────────────────────────────────
    forecast_data = agent.build_forecast(months_ahead=12)

    # ── Cost Allocation Treemap ───────────────────────────────────────────────
    rows = (
        acc(
            db.session.query(
                BillingData.game_title,
                BillingData.cost_type,
                BillingData.region,
                func.sum(BillingData.total_cost).label("total"),
            )
            .filter(
                BillingData.client_id == CLIENT_ID,
                BillingData.date_day >= text("CURRENT_DATE - INTERVAL '30 days'"),
            ),
            BillingData, aid,
        )
        .group_by(BillingData.game_title, BillingData.cost_type, BillingData.region)
        .all()
    )

    treemap = []
    game_totals: dict = {}
    for r in rows:
        game = r.game_title or "Other"
        ct = r.cost_type
        val = float(r.total)
        game_totals.setdefault(game, {"name": game, "value": 0, "children": {}})
        game_totals[game]["value"] += val
        game_totals[game]["children"].setdefault(ct, {"name": ct, "value": 0})
        game_totals[game]["children"][ct]["value"] += val

    for game, gd in game_totals.items():
        treemap.append({
            "name": game,
            "value": round(gd["value"], 2),
            "children": [
                {"name": k, "value": round(v["value"], 2)}
                for k, v in gd["children"].items()
            ],
        })

    # ── Regional Efficiency ───────────────────────────────────────────────────
    # Real metrics derived from ingested data. The previous version used a
    # random.Random(42) seed for p95_latency_ms / cost_per_player so neither
    # column meant anything — drop them. New columns:
    #   - 30d cost (from billing)
    #   - avg egress GB/day (from network.egress aggregates)
    #   - avg ingress GB/day (NAT throughput is a usable proxy for inbound)
    #   - total disk GB by category (compute + databases + storage buckets)

    region_rows = (
        acc(
            db.session.query(
                BillingData.region,
                func.sum(BillingData.total_cost).label("total"),
            )
            .filter(
                BillingData.client_id == CLIENT_ID,
                BillingData.date_day >= text("CURRENT_DATE - INTERVAL '30 days'"),
            ),
            BillingData, aid,
        )
        .group_by(BillingData.region)
        .all()
    )

    # Pre-aggregate disk + traffic per region from existing Resource rows.
    # disk_by_region[region][category] = total GB
    disk_by_region: dict = {}
    egress_by_region: dict = {}
    ingress_by_region: dict = {}

    for r in acc(Resource.query.filter_by(client_id=CLIENT_ID), Resource, aid).all():
        meta = r.raw_metadata_json or {}
        rgn = r.region or "unknown"
        # Disk bucket categorisation
        category = (
            "compute"  if r.resource_type == "compute.instance"
            else "database" if r.resource_type in ("sql.instance", "bigquery.dataset")
            else "storage"  if r.resource_type in ("storage.bucket", "storage.orphan_disk", "storage.snapshot_policy")
            else "kubernetes" if r.resource_type in ("gke.cluster", "gke.nodepool")
            else "cache" if r.resource_type in ("redis.instance", "memcache.instance")
            else "other"
        )
        disk_gb = (
            float(meta.get("diskSizeGb", 0) or 0)
            + float(meta.get("sizeGb", 0) or 0)
            + float(meta.get("totalStorageGb", 0) or 0)
        )
        if disk_gb > 0:
            disk_by_region.setdefault(rgn, {}).setdefault(category, 0.0)
            disk_by_region[rgn][category] += disk_gb

        # Egress: prefer per-region detailed egress aggregates.
        if r.resource_type == "network.egress":
            gb30d = float(meta.get("totalGb30d", 0) or sum(
                row.get("gb30d", 0) for row in (meta.get("rows") or [])
            ))
            if gb30d:
                egress_by_region[rgn] = egress_by_region.get(rgn, 0.0) + gb30d
        # Ingress proxy: NAT gateway 30d throughput (outbound-from-VPC; the
        # inverse direction of LB ingress, but it's the closest signal in
        # mock-gcp without making something up).
        if r.resource_type == "network.nat":
            gb30d = float(meta.get("totalGb30d", 0) or 0)
            if gb30d:
                ingress_by_region[rgn] = ingress_by_region.get(rgn, 0.0) + gb30d
        # Load-balancer throughput is a clean ingress signal.
        if r.resource_type == "network.loadbalancer":
            gb30d = float(meta.get("totalGb30d", 0) or 0)
            if gb30d:
                ingress_by_region[rgn] = ingress_by_region.get(rgn, 0.0) + gb30d

    regional_scorecard = []
    for r in region_rows:
        rgn = r.region or "unknown"
        if not r.region:
            continue
        disk_breakdown = disk_by_region.get(rgn, {})
        regional_scorecard.append({
            "region":              rgn,
            "cost":                round(float(r.total), 2),
            "avg_egress_gb_day":   round(egress_by_region.get(rgn, 0.0) / 30, 2),
            "avg_ingress_gb_day":  round(ingress_by_region.get(rgn, 0.0) / 30, 2),
            "total_disk_gb":       round(sum(disk_breakdown.values()), 2),
            "disk_by_category":    {k: round(v, 2) for k, v in disk_breakdown.items()},
        })

    # ── Budget vs Actual ──────────────────────────────────────────────────────
    mtd_row = (
        acc(
            db.session.query(func.sum(BillingData.total_cost))
            .filter(
                BillingData.client_id == CLIENT_ID,
                BillingData.date_day >= text("DATE_TRUNC('month', CURRENT_DATE)"),
            ),
            BillingData, aid,
        )
        .scalar()
    )
    mtd_spend = float(mtd_row or 0)
    monthly_budget = 140000
    days_elapsed = __import__("datetime").date.today().day
    projected_eom = (mtd_spend / days_elapsed * 30) if days_elapsed else mtd_spend

    # ── Top Savings ───────────────────────────────────────────────────────────
    top_recs = (
        acc(
            Recommendation.query
            .filter_by(client_id=CLIENT_ID, agent_source="CCOA", status="new"),
            Recommendation, aid,
        )
        .order_by(Recommendation.potential_savings.desc())
        .limit(3)
        .all()
    )
    top_savings = [
        {
            "rec_id": r.rec_id,
            "title": r.title,
            "potential_savings": float(r.potential_savings or 0),
            "severity": r.severity,
        }
        for r in top_recs
    ]

    # ── Egress Breakdown ─────────────────────────────────────────────────────
    egress_rows = (
        acc(
            db.session.query(
                BillingData.region,
                func.sum(BillingData.total_cost).label("total"),
            )
            .filter(
                BillingData.client_id == CLIENT_ID,
                BillingData.cost_type == "network",
                BillingData.date_day >= text("CURRENT_DATE - INTERVAL '30 days'"),
            ),
            BillingData, aid,
        )
        .group_by(BillingData.region)
        .all()
    )
    egress_breakdown = [
        {"region": r.region or "unknown", "egress_cost": round(float(r.total), 2)}
        for r in egress_rows
    ]

    total_savings = sum(float(r.potential_savings or 0)
                        for r in acc(Recommendation.query.filter_by(
                            client_id=CLIENT_ID, agent_source="CCOA", status="new"),
                            Recommendation, aid).all())

    return jsonify({
        "forecast_data": forecast_data,
        "cost_allocation_treemap": treemap,
        "regional_scorecard": regional_scorecard,
        "budget": {
            "monthly_budget": monthly_budget,
            "mtd_spend": round(mtd_spend, 2),
            "projected_eom": round(projected_eom, 2),
            "variance_pct": round((projected_eom - monthly_budget) / monthly_budget * 100, 1),
        },
        "top_savings_summaries": top_savings,
        "total_projected_annual_savings": round(total_savings, 2),
        "egress_breakdown": egress_breakdown,
    })


@executive_bp.get("/executive/savings")
def executive_savings():
    """Executive: CUD savings plan, strategic opportunities, what-if scenarios, modernisation, unused infra."""
    from sqlalchemy import func, text
    aid = account_id()

    monthly_rows = (
        acc(
            db.session.query(
                func.date_trunc("month", BillingData.date_day).label("month"),
                func.sum(BillingData.total_cost).label("total"),
            )
            .filter(BillingData.client_id == CLIENT_ID),
            BillingData, aid,
        )
        .group_by(text("month"))
        .order_by(text("month"))
        .all()
    )
    values = [float(r.total) for r in monthly_rows]
    avg_monthly = sum(values[-3:]) / 3 if len(values) >= 3 else (sum(values) / len(values) if values else 0)
    projected_annual = avg_monthly * 12

    cud = {
        "projected_annual_spend": round(projected_annual, 2),
        "avg_monthly_spend": round(avg_monthly, 2),
        "savings_1yr": round(projected_annual * 0.20, 2),
        "savings_3yr": round(projected_annual * 0.37, 2),
        "eligible_pct": 65,
    }

    game_rows = (
        acc(
            db.session.query(BillingData.game_title, func.sum(BillingData.total_cost).label("total"))
            .filter(BillingData.client_id == CLIENT_ID,
                    BillingData.date_day >= text("CURRENT_DATE - INTERVAL '30 days'")),
            BillingData, aid,
        )
        .group_by(BillingData.game_title)
        .order_by(func.sum(BillingData.total_cost).desc())
        .all()
    )
    game_total = sum(float(r.total) for r in game_rows)
    strategic_by_game = [
        {
            "game": r.game_title or "Other",
            "monthly_cost": round(float(r.total), 2),
            "pct": round(float(r.total) / game_total * 100, 1) if game_total else 0,
            "saving_opportunity": round(float(r.total) * 0.15, 2),
        }
        for r in game_rows
    ]

    what_if_scenarios = [
        {
            "scenario": "Migrate 50% of game servers to Spot instances",
            "annual_savings": round(projected_annual * 0.25, 2),
            "risk": "medium", "effort": "4–6 weeks",
            "description": "Converting non-critical game-server fleets to Spot/Preemptible reduces compute by up to 65% for those workloads.",
        },
        {
            "scenario": "Apply 1-year Committed Use Discount across all regions",
            "annual_savings": round(projected_annual * 0.20, 2),
            "risk": "low", "effort": "1 week",
            "description": "Commit to 1-year usage for predictable compute. No architecture changes — commercial commitment only.",
        },
        {
            "scenario": "Consolidate EU-West and Asia-East game servers",
            "annual_savings": round(avg_monthly * 0.08 * 12, 2),
            "risk": "high", "effort": "8–12 weeks",
            "description": "Reduce cross-region cluster redundancy for titles with low APAC/EU player counts.",
        },
        {
            "scenario": "Downgrade all dev/staging instances to e2-medium",
            "annual_savings": round(avg_monthly * 0.06 * 12, 2),
            "risk": "low", "effort": "1–2 weeks",
            "description": "Dev and staging environments often run production-tier hardware. Right-sizing saves ~6% monthly.",
        },
    ]

    UPGRADE_MAP = {
        "n1-standard-4": ("e2-standard-4", 0.30),
        "n1-standard-8": ("e2-standard-8", 0.28),
        "n1-standard-16": ("e2-standard-16", 0.25),
        "n1-highmem-8": ("e2-highmem-8", 0.24),
    }
    resources = acc(Resource.query.filter_by(client_id=CLIENT_ID), Resource, aid).all()
    modernisation_candidates = []
    for r in resources:
        meta = r.raw_metadata_json or {}
        mtype = meta.get("machineTypeName", "")
        if mtype in UPGRADE_MAP:
            target, saving_pct = UPGRADE_MAP[mtype]
            hourly = float(meta.get("hourlyCost", 0.2))
            modernisation_candidates.append({
                "name": r.resource_name, "region": r.region,
                "current_type": mtype, "recommended_type": target,
                "annual_savings": round(hourly * saving_pct * 24 * 365, 2),
                "perf_note": "20–30% better price-performance on E2 series",
            })
    total_mod_savings = sum(m["annual_savings"] for m in modernisation_candidates)

    idle_recs = (
        acc(
            Recommendation.query
            .filter(Recommendation.client_id == CLIENT_ID,
                    Recommendation.agent_source == "CCOA",
                    Recommendation.status == "new",
                    Recommendation.title.like("%Idle%")),
            Recommendation, aid,
        )
        .all()
    )
    unused_savings = sum(float(r.potential_savings or 0) for r in idle_recs)

    all_recs = acc(Recommendation.query.filter_by(client_id=CLIENT_ID, status="new"),
                   Recommendation, aid).all()
    total_savings = sum(float(r.potential_savings or 0) for r in all_recs)

    agent = CCOAAgent(CLIENT_ID, aid)
    savings_by_category = agent.savings_by_category()
    savings_by_subcategory = agent.savings_by_subcategory()

    return jsonify({
        "summary": {
            "total_identified_annual_savings": round(total_savings, 2),
            "cud_opportunity": cud["savings_1yr"],
            "modernisation_savings": round(total_mod_savings, 2),
            "unused_infra_savings": round(unused_savings, 2),
            "strategic_optimisation": round(game_total * 0.15, 2),
        },
        "committed_use_discount": cud,
        "strategic_by_game": strategic_by_game,
        "what_if_scenarios": what_if_scenarios,
        "modernisation_candidates": modernisation_candidates[:20],
        "idle_resource_count": len(idle_recs),
        "idle_resource_annual_savings": round(unused_savings, 2),
        "savings_by_category": savings_by_category,
        "savings_by_subcategory": savings_by_subcategory,
    })


# ── Cost trend (MoM + new-infra) ─────────────────────────────────────────────
# Powers the MoM cost reduction panel AND the new-infrastructure-cost panel
# on both the Executive and Engineering Lead dashboards.
#
# Returns one row per month for the past N months:
#   {
#     "period":              "YYYY-MM",
#     "total_cost":           sum of BillingData.total_cost in that month,
#     "mom_delta_usd":        diff vs previous month (negative = saved),
#     "mom_delta_pct":        same as a percentage,
#     "new_infra_cost":       monthly cost of resources first provisioned
#                             that month (from optimization_events kind=
#                             'instance_provisioned'),
#     "realised_savings":     sum of monthly_saving from events that occurred
#                             that month (orphan deletes, redis downgrades,
#                             gke pool scale-downs, instance decommissions),
#   }
#
# Engineering Lead reads the same endpoint so we don't duplicate logic.

@executive_bp.get("/executive/cost-trend")
def executive_cost_trend():
    months_back = int(request.args.get("months", 14))
    aid = account_id()

    rows = (
        acc(
            db.session.query(
                func.date_trunc("month", BillingData.date_day).label("month"),
                func.sum(BillingData.total_cost).label("total"),
            )
            .filter(
                BillingData.client_id == CLIENT_ID,
                BillingData.date_day >= text(f"CURRENT_DATE - INTERVAL '{months_back * 31} days'"),
            ),
            BillingData, aid,
        )
        .group_by(text("month"))
        .order_by(text("month"))
        .all()
    )

    # Group optimisation events by month for new-infra and realised-savings cols.
    ev_rows = (
        acc(
            db.session.query(
                func.date_trunc("month", OptimizationEvent.occurred_at).label("month"),
                func.sum(OptimizationEvent.monthly_cost).label("new_infra"),
                func.sum(OptimizationEvent.monthly_saving).label("savings"),
                func.count(OptimizationEvent.event_id).label("event_count"),
            )
            .filter(OptimizationEvent.client_id == CLIENT_ID),
            OptimizationEvent, aid,
        )
        .group_by(text("month"))
        .all()
    )
    ev_by_month = {
        str(r.month)[:7]: {
            "new_infra": float(r.new_infra or 0),
            "savings":   float(r.savings or 0),
            "events":    int(r.event_count or 0),
        }
        for r in ev_rows
    }

    out = []
    prev_total = None
    for r in rows:
        period = str(r.month)[:7]
        total = round(float(r.total or 0), 2)
        delta_usd = round(total - prev_total, 2) if prev_total is not None else 0
        delta_pct = round((delta_usd / prev_total * 100), 2) if prev_total else 0
        ev = ev_by_month.get(period, {"new_infra": 0, "savings": 0, "events": 0})
        out.append({
            "period":            period,
            "total_cost":        total,
            "mom_delta_usd":     delta_usd,
            "mom_delta_pct":     delta_pct,
            "new_infra_cost":    round(ev["new_infra"], 2),
            "realised_savings":  round(ev["savings"], 2),
            "event_count":       ev["events"],
        })
        prev_total = total

    # New-infra detail breakdown (last 90d) — what was provisioned and where.
    new_infra_rows = (
        acc(
            OptimizationEvent.query
            .filter(OptimizationEvent.client_id == CLIENT_ID,
                    OptimizationEvent.kind == "instance_provisioned",
                    OptimizationEvent.occurred_at >= text("CURRENT_DATE - INTERVAL '90 days'")),
            OptimizationEvent, aid,
        )
        .order_by(OptimizationEvent.occurred_at.desc())
        .limit(50)
        .all()
    )
    new_infra_detail = [
        {
            "occurred_at":   e.occurred_at.isoformat(),
            "name":          e.resource_name,
            "category":      e.category,
            "region":        e.region,
            "monthly_cost":  float(e.monthly_cost or 0),
            "machine_type":  (e.payload_json or {}).get("machine_type"),
        }
        for e in new_infra_rows
    ]

    realised_rows = (
        acc(
            OptimizationEvent.query
            .filter(OptimizationEvent.client_id == CLIENT_ID,
                    OptimizationEvent.monthly_saving > 0,
                    OptimizationEvent.occurred_at >= text("CURRENT_DATE - INTERVAL '90 days'")),
            OptimizationEvent, aid,
        )
        .order_by(OptimizationEvent.occurred_at.desc())
        .limit(50)
        .all()
    )
    realised_detail = [
        {
            "occurred_at":     e.occurred_at.isoformat(),
            "name":            e.resource_name,
            "category":        e.category,
            "region":          e.region,
            "monthly_saving":  float(e.monthly_saving or 0),
            "kind":            e.kind,
        }
        for e in realised_rows
    ]

    summary_window = out[-3:] if len(out) >= 3 else out
    summary = {
        "months_returned":          len(out),
        "total_new_infra_90d":      round(sum(r["monthly_cost"] for r in new_infra_detail), 2),
        "total_realised_savings_90d": round(sum(r["monthly_saving"] for r in realised_detail), 2),
        "avg_mom_delta_pct_3mo":    round(sum(r["mom_delta_pct"] for r in summary_window) / max(1, len(summary_window)), 2),
    }

    return jsonify({
        "summary":          summary,
        "monthly":          out,
        "new_infra_detail": new_infra_detail,
        "realised_detail":  realised_detail,
    })


@executive_bp.get("/executive/security")
def executive_security():
    """Executive: high-level security posture, category breakdown, top critical findings."""
    from ..models import SecurityCheck
    from ..agents.sca import SCAAgent

    aid = account_id()
    checks = acc(SecurityCheck.query.filter_by(client_id=CLIENT_ID), SecurityCheck, aid).all()
    irs = SCAAgent(CLIENT_ID, aid).compute_irs()

    total = len(checks)
    passed = sum(1 for c in checks if c.status == "PASS")
    by_severity = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    category_map = {}

    CAT_LOOKUP = {
        "1": "Identity & Access", "2": "Logging & Monitoring",
        "3": "Networking", "4": "Compute",
        "5": "Storage", "6": "Database", "7": "BigQuery",
    }

    for c in checks:
        if c.status != "FAIL":
            continue
        sev = c.severity or "medium"
        by_severity[sev] = by_severity.get(sev, 0) + 1

        cat_num = ""
        if c.check_id_external:
            parts = c.check_id_external.split("-")
            if len(parts) >= 4:
                cat_num = parts[3].split(".")[0]
        cat = CAT_LOOKUP.get(cat_num, "Other")

        if cat not in category_map:
            category_map[cat] = {"category": cat, "critical": 0, "high": 0, "medium": 0, "low": 0, "total": 0}
        category_map[cat][sev] += 1
        category_map[cat]["total"] += 1

    seen, top_findings = set(), []
    for c in sorted(checks, key=lambda x: {"critical": 0, "high": 1, "medium": 2}.get(x.severity, 3)):
        if c.status != "FAIL":
            continue
        key = c.check_id_external or c.check_title
        if key not in seen:
            seen.add(key)
            top_findings.append({
                "check_id": c.check_id_external,
                "title": c.check_title,
                "severity": c.severity,
            })

    risk_rating = (
        "CRITICAL" if by_severity.get("critical", 0) > 0 else
        "HIGH" if by_severity.get("high", 0) > 3 else "MEDIUM"
    )

    return jsonify({
        "irs": irs,
        "overall": {
            "total_checks": total, "passed": passed, "failed": total - passed,
            "pass_rate": round(passed / total * 100, 1) if total else 0,
            **by_severity,
        },
        "by_category": list(category_map.values()),
        "top_critical_findings": top_findings[:8],
        "risk_rating": risk_rating,
    })


@executive_bp.get("/executive/service-breakdown")
def service_breakdown():
    """Drill-down: cost by individual resource within a game_title × cost_type."""
    from flask_jwt_extended import verify_jwt_in_request
    try:
        verify_jwt_in_request()
    except Exception:
        pass  # allow unauthenticated for demo fallback

    game_title = request.args.get("game_title")
    cost_type  = request.args.get("cost_type")
    period     = int(request.args.get("period_days", 30))

    q = (
        acc(
            db.session.query(
                BillingData.resource_id,
                func.sum(BillingData.total_cost).label("total"),
            )
            .filter(
                BillingData.client_id == CLIENT_ID,
                BillingData.date_day >= text(f"CURRENT_DATE - INTERVAL '{period} days'"),
            ),
            BillingData,
        )
    )
    if game_title:
        q = q.filter(BillingData.game_title == game_title)
    if cost_type:
        q = q.filter(BillingData.cost_type == cost_type)

    rows = q.group_by(BillingData.resource_id).order_by(func.sum(BillingData.total_cost).desc()).limit(20).all()

    # Enrich with resource names
    from ..models import Resource
    result = []
    for r in rows:
        res = Resource.query.get(r.resource_id) if r.resource_id else None
        result.append({
            "resource_id":   str(r.resource_id) if r.resource_id else None,
            "resource_name": res.resource_name if res else "Unknown",
            "resource_type": res.resource_type if res else "unknown",
            "region":        res.region if res else "unknown",
            "total_cost":    round(float(r.total), 2),
        })

    return jsonify({
        "game_title": game_title,
        "cost_type":  cost_type,
        "period_days": period,
        "services":   result,
    })
