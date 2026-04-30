"""Commitment / Reserved-capacity checks."""
from ...models import Resource
from ._helpers import add_rec


def check_compute_cud(agent):
    """Flag stable, high-utilisation compute + DB workloads for 1yr / 3yr CUDs."""
    # Aggregate by machine type
    tally = {}
    for r in Resource.query.filter_by(
        client_id=agent.client_id, resource_type="compute.instance", status="RUNNING"
    ).all():
        meta = r.raw_metadata_json or {}
        cpu = float(meta.get("currentCpuUtilization", 0))
        mtype = meta.get("machineTypeName", "")
        hourly = float(meta.get("hourlyCost", 0))
        if cpu >= 30 and not meta.get("isSpot"):
            tally.setdefault(mtype, {"count": 0, "hourly": 0.0, "sample": r})
            tally[mtype]["count"] += 1
            tally[mtype]["hourly"] += hourly
    for mtype, agg in tally.items():
        if agg["count"] < 3:
            continue
        # 1-year CUD = 20% off, 3-year = 37% off
        savings_1yr_annual = agg["hourly"] * 24 * 365 * 0.20
        add_rec(
            agent, resource=agg["sample"],
            category="commitment", subcategory="compute_cud",
            severity="medium", persona="executive",
            title=f"Buy 1-yr CUD for {agg['count']} × {mtype}",
            description=(f"**{agg['count']} {mtype}** instances run at >30% CPU sustained — "
                         "ideal candidates for 1-year Committed Use Discount (~20% saving)."),
            steps=[
                "Use GCP Recommender to size exact commitment",
                "Purchase 1-year CUD for vCPUs + memory in affected regions",
                "Re-evaluate for 3-year at renewal (~37% saving)",
            ],
            annual_savings=savings_1yr_annual,
        )


def check_sql_commit(agent):
    """Cloud SQL has separate commitment plans."""
    rows = Resource.query.filter_by(
        client_id=agent.client_id, resource_type="sql.instance"
    ).all()
    prod_total_hourly = 0
    sample = None
    prod_count = 0
    for r in rows:
        meta = r.raw_metadata_json or {}
        env = (meta.get("tags") or {}).get("env", "")
        if env == "prod":
            prod_total_hourly += float(meta.get("hourlyCost", 0))
            prod_count += 1
            sample = r
    if prod_count >= 3 and sample:
        savings_annual = prod_total_hourly * 24 * 365 * 0.25
        add_rec(
            agent, resource=sample,
            category="commitment", subcategory="sql_commit",
            severity="medium", persona="executive",
            title=f"Buy Cloud SQL commitment for {prod_count} prod databases",
            description=(f"{prod_count} production Cloud SQL instances (${prod_total_hourly*24*30:.0f}/mo) "
                         "are stable enough for 1-year commitment pricing (~25% saving)."),
            steps=[
                "Inspect Cloud SQL Recommender",
                "Buy CUD via billing console",
            ],
            annual_savings=savings_annual,
        )
