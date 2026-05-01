"""Managed-services checks for Cloud SQL + BigQuery."""
from ...models import Resource
from ._helpers import add_rec


def _sql(agent):
    return Resource.query.filter_by(
        client_id=agent.client_id, resource_type="sql.instance"
    ).all()


def _bq(agent):
    return Resource.query.filter_by(
        client_id=agent.client_id, resource_type="bigquery.dataset"
    ).all()


def check_sql_rightsize(agent):
    for r in _sql(agent):
        meta = r.raw_metadata_json or {}
        cpu = float(meta.get("currentCpuUtilization", 0))
        mem = float(meta.get("currentMemoryUtilization", 0))
        conns = meta.get("connectionsAvg", 0)
        max_conns = meta.get("connectionsMax", 100)
        tier = meta.get("tier", "")
        hourly = float(meta.get("hourlyCost", 0))
        if cpu < 20 and mem < 40 and conns < max_conns * 0.25 and hourly > 0.15:
            add_rec(
                agent, resource=r,
                category="managed_scaling", subcategory="sql_scaling",
                severity="high" if hourly > 0.5 else "medium", persona="devops",
                title=f"Right-size Cloud SQL {r.resource_name}: {tier} → smaller tier",
                description=(f"Cloud SQL **{r.resource_name}** ({tier}) averages "
                             f"CPU **{cpu:.1f}%**, memory **{mem:.1f}%**, connections "
                             f"**{conns}/{max_conns}**. Drop one tier for ~40-50% savings."),
                steps=[
                    f"Take a manual backup: `gcloud sql backups create --instance={r.resource_name}`",
                    f"`gcloud sql instances patch {r.resource_name} --tier=<smaller>`",
                    "Monitor query latency for 24h before finalising",
                ],
                annual_savings=hourly * 0.45 * 24 * 365,
            )


def check_sql_backup_retention(agent):
    for r in _sql(agent):
        meta = r.raw_metadata_json or {}
        days = meta.get("backupRetentionDays", 7)
        env = (meta.get("tags") or {}).get("env", "prod")
        disk = meta.get("diskSizeGb", 100)
        if env != "prod" and days > 7:
            # ~$0.08/GB/mo for backup storage
            monthly = disk * 0.08 * (days - 7) / 30
            add_rec(
                agent, resource=r,
                category="storage_management", subcategory="snapshot_retention",
                severity="low", persona="devops",
                title=f"Reduce backup retention on {r.resource_name} ({env}): {days}d → 7d",
                description=(f"Non-prod SQL **{r.resource_name}** keeps {days} days of backups. "
                             "7 days is usually sufficient for non-prod environments."),
                steps=[
                    f"`gcloud sql instances patch {r.resource_name} --backup-start-time=03:00 --retained-backups-count=7`",
                ],
                annual_savings=monthly * 12,
            )


def check_sql_pitr_nonprod(agent):
    for r in _sql(agent):
        meta = r.raw_metadata_json or {}
        env = (meta.get("tags") or {}).get("env", "prod")
        pitr = meta.get("pointInTimeRecoveryEnabled", False)
        if env != "prod" and pitr:
            # PITR adds ~15% to storage cost
            storage_cost = meta.get("storageMonthlyCost", 0)
            add_rec(
                agent, resource=r,
                category="managed_scaling", subcategory="sql_scaling",
                severity="low", persona="devops",
                title=f"Disable PITR on non-prod {r.resource_name}",
                description=(f"Cloud SQL **{r.resource_name}** ({env}) has Point-in-Time Recovery "
                             "enabled. PITR typically adds ~15% to storage cost and is rarely needed "
                             "outside production."),
                steps=[
                    f"`gcloud sql instances patch {r.resource_name} --no-enable-point-in-time-recovery`",
                ],
                annual_savings=storage_cost * 0.15 * 12,
            )


def check_sql_public_ip(agent):
    for r in _sql(agent):
        meta = r.raw_metadata_json or {}
        if meta.get("publicIpEnabled"):
            add_rec(
                agent, resource=r,
                category="security", subcategory="public_access",
                severity="high", persona="techlead",
                title=f"Disable public IP on Cloud SQL {r.resource_name}",
                description=("Public IP on Cloud SQL is a frequent breach vector. "
                             "Switch to private IP via VPC peering."),
                steps=[
                    f"`gcloud sql instances patch {r.resource_name} --no-assign-ip`",
                    "Ensure VPC peering / Serverless VPC Access is configured for clients",
                ],
                annual_savings=0,
            )


def check_bq_slot_reservations(agent):
    """Recommend switching on-demand BigQuery to flat-rate when spend > $2k/mo
    or recommend resizing existing reservations with low utilisation."""
    for r in _bq(agent):
        meta = r.raw_metadata_json or {}
        pricing = meta.get("pricingModel")
        if pricing == "on-demand":
            q = meta.get("queryMonthlyCost", 0)
            if q > 2000:
                # Realistic flat-rate savings on predictable workloads: ~25%.
                # Negotiated enterprise commitments rarely beat 30-35%.
                savings_monthly = q * 0.25
                add_rec(
                    agent, resource=r,
                    category="managed_scaling", subcategory="bigquery_slots",
                    severity="medium" if q > 5000 else "low", persona="techlead",
                    title=f"Move {r.resource_name} to BigQuery flat-rate reservation",
                    description=(f"Dataset **{r.resource_name}** spends ${q:.0f}/mo on on-demand "
                                 "BigQuery queries. A flat-rate reservation typically caps this at "
                                 "~75% of current spend for predictable workloads."),
                    steps=[
                        "Size reservation via BigQuery slot estimator",
                        "Buy a monthly or annual commitment for predictable spend",
                    ],
                    annual_savings=savings_monthly * 12,
                )
        elif pricing == "flat-rate":
            util = meta.get("avgSlotUtilization", 100)
            slot_commit = meta.get("slotCommitment", 0)
            if util < 35 and slot_commit > 100:
                # Reduce commit by half → save ~50% of the slot-cost portion of monthlyCost,
                # but cap at realistic 30% of the dataset's monthly cost overall.
                monthly_cost = meta.get("monthlyCost", 0) or 0
                savings_monthly = min(monthly_cost * 0.30, slot_commit * 0.04 * 730 / 100 * 0.5)
                add_rec(
                    agent, resource=r,
                    category="managed_scaling", subcategory="bigquery_slots",
                    severity="medium", persona="techlead",
                    title=f"Reduce BigQuery slot reservation for {r.resource_name}",
                    description=(f"Reservation used by **{r.resource_name}** runs at {util:.0f}% "
                                 f"utilisation with {slot_commit} committed slots. Cut commit in half."),
                    steps=[
                        "Edit reservation to halve slot count",
                        "Monitor query queue time for 7 days",
                    ],
                    annual_savings=savings_monthly * 12,
                )


def check_bq_partition_expiration(agent):
    for r in _bq(agent):
        meta = r.raw_metadata_json or {}
        pe = meta.get("partitionExpirationDays")
        te = meta.get("tableExpirationDays")
        purpose = meta.get("purpose")
        lt_gb = meta.get("longTermStorageGb", 0)
        if purpose == "archival":
            continue
        if pe is None and te is None and lt_gb > 500:
            savings_monthly = lt_gb * 0.01 * 0.4  # assume 40% of long-term storage is expired
            add_rec(
                agent, resource=r,
                category="storage_management", subcategory="lifecycle",
                severity="low", persona="techlead",
                title=f"Set partition expiration on {r.resource_name}",
                description=(f"BigQuery dataset **{r.resource_name}** has {lt_gb:.0f} GB of long-term "
                             "storage and no partition/table expiration — add one to auto-prune old data."),
                steps=[
                    f"`bq update --default_partition_expiration=7776000 {r.resource_name}`  # 90 days",
                ],
                annual_savings=savings_monthly * 12,
            )
