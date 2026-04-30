"""Cache (Memorystore) checks — Redis + Memcached."""
from ...models import Resource
from ._helpers import add_rec


def _redis(agent):
    return Resource.query.filter_by(
        client_id=agent.client_id, resource_type="redis.instance"
    ).all()


def _memcached(agent):
    return Resource.query.filter_by(
        client_id=agent.client_id, resource_type="memcache.instance"
    ).all()


def check_redis_tier_downgrade(agent):
    """Standard HA on a non-prod / low-criticality cache = waste."""
    for r in _redis(agent):
        meta = r.raw_metadata_json or {}
        tier = meta.get("tier")
        role = (meta.get("tags") or {}).get("role", "")
        size_gb = meta.get("memorySizeGb", 0)
        monthly = meta.get("monthlyCost", 0)
        if tier == "STANDARD_HA" and role in ("matchmaking", "ratelimit"):
            add_rec(
                agent, resource=r,
                category="managed_scaling", subcategory="cache_scaling",
                severity="medium", persona="devops",
                title=f"Downgrade Redis {r.resource_name} to Basic tier",
                description=(f"Memorystore Redis **{r.resource_name}** ({size_gb} GB, {tier}) serves "
                             f"`{role}` workload which does not require HA replication. Basic tier "
                             "reduces cost by ~60%."),
                steps=[
                    "Schedule a 5-minute maintenance window",
                    f"Recreate as Basic tier: `gcloud redis instances create ... --tier=basic`",
                    "Migrate with Memorystore export/import",
                ],
                annual_savings=monthly * 0.6 * 12,
            )


def check_redis_memory_rightsize(agent):
    for r in _redis(agent):
        meta = r.raw_metadata_json or {}
        size_gb = meta.get("memorySizeGb", 0)
        usage_pct = meta.get("currentUsagePct", 0)
        monthly = meta.get("monthlyCost", 0)
        if usage_pct < 40 and size_gb >= 4:
            target_gb = max(1, int(size_gb * max(0.5, usage_pct / 50)))
            if target_gb >= size_gb:
                continue
            savings = monthly * (1 - target_gb / size_gb)
            add_rec(
                agent, resource=r,
                category="managed_scaling", subcategory="cache_scaling",
                severity="medium" if savings > 30 else "low", persona="devops",
                title=f"Shrink Redis {r.resource_name}: {size_gb} GB → {target_gb} GB",
                description=(f"Memorystore **{r.resource_name}** runs at {usage_pct:.0f}% memory "
                             f"utilisation. Shrink from {size_gb} to {target_gb} GB."),
                steps=[
                    f"`gcloud redis instances update {r.resource_name} --size={target_gb}`",
                ],
                annual_savings=savings * 12,
            )


def check_memcached_idle(agent):
    for r in _memcached(agent):
        meta = r.raw_metadata_json or {}
        usage_pct = meta.get("currentUsagePct", 0)
        monthly = meta.get("monthlyCost", 0)
        if usage_pct < 15:
            add_rec(
                agent, resource=r,
                category="managed_scaling", subcategory="cache_scaling",
                severity="high" if monthly > 80 else "medium", persona="devops",
                title=f"Retire idle Memcached {r.resource_name}",
                description=(f"Legacy Memcached **{r.resource_name}** runs at **{usage_pct:.0f}%** "
                             "utilisation. Migrate traffic to Redis or delete."),
                steps=[
                    "Audit which services still connect to this cluster",
                    "Migrate those services to Redis",
                    f"`gcloud memcache instances delete {r.resource_name}`",
                ],
                annual_savings=monthly * 12,
            )
