"""Schedule / automation-based savings — off-hours pausing of non-prod workloads."""
from ...models import Resource
from ._helpers import add_rec


def check_nonprod_off_hours(agent):
    """Flag non-prod Cloud SQL + GKE clusters that could be paused nights & weekends.

    Assumption: 12 hrs/day × 7 days off would reclaim ~50% of hourly cost.
    """
    # Cloud SQL non-prod
    for r in Resource.query.filter_by(
        client_id=agent.client_id, resource_type="sql.instance"
    ).all():
        meta = r.raw_metadata_json or {}
        env = (meta.get("tags") or {}).get("env", "prod")
        if env not in ("dev", "staging"):
            continue
        hourly = float(meta.get("hourlyCost", 0))
        if hourly < 0.1:
            continue
        add_rec(
            agent, resource=r,
            category="automation", subcategory="non_prod_pause",
            severity="medium", persona="devops",
            title=f"Auto-pause {env} SQL {r.resource_name} nights & weekends",
            description=(f"Non-prod Cloud SQL **{r.resource_name}** ({env}) runs 24x7 at "
                         f"${hourly:.2f}/hr. Schedule a Cloud Scheduler job to stop at "
                         "19:00 on weeknights and resume at 07:00 — saves ~50%."),
            steps=[
                "Add Cloud Scheduler cron: `0 19 * * 1-5` → `sql instances patch --activation-policy=NEVER`",
                "Add matching 07:00 weekday-morning start cron",
            ],
            annual_savings=hourly * 24 * 365 * 0.5,
        )

    # GKE dev clusters
    for r in Resource.query.filter_by(
        client_id=agent.client_id, resource_type="gke.cluster"
    ).all():
        meta = r.raw_metadata_json or {}
        env = (meta.get("tags") or {}).get("env", "prod")
        if env != "dev":
            continue
        # Use total node-pool cost as a proxy
        pools_monthly = sum(p.get("monthlyCost", 0) for p in meta.get("nodePools", []) or [])
        if pools_monthly < 100:
            continue
        add_rec(
            agent, resource=r,
            category="automation", subcategory="off_hours_shutdown",
            severity="medium", persona="devops",
            title=f"Scale dev cluster {r.resource_name} to zero after-hours",
            description=(f"Dev GKE **{r.resource_name}** runs ${pools_monthly:.0f}/mo of node pools. "
                         "Scale node pools to 0 outside 07:00-19:00 on weekdays."),
            steps=[
                "Add Cloud Scheduler job to resize all node pools to 0 at 19:00",
                "Resize to min-nodes at 07:00 on weekdays",
                "Or enable cluster-autoscaler with scale-down-to-zero",
            ],
            annual_savings=pools_monthly * 0.55 * 12,
        )
