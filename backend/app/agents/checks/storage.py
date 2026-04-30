"""Storage-management checks — buckets, orphan disks, snapshots."""
from ...models import Resource
from ._helpers import add_rec

CLASS_RATES = {"STANDARD": 0.02, "NEARLINE": 0.01, "COLDLINE": 0.004, "ARCHIVE": 0.0012}


def _buckets(agent):
    return Resource.query.filter_by(
        client_id=agent.client_id, resource_type="storage.bucket"
    ).all()


def check_bucket_tier(agent):
    """Downgrade bucket storage class based on lastAccessDays."""
    for r in _buckets(agent):
        meta = r.raw_metadata_json or {}
        days = meta.get("lastAccessDays", 0)
        current = meta.get("storageClass", "STANDARD")
        size_gb = meta.get("sizeGb", 0)
        target = None
        if days > 365 and current != "ARCHIVE":
            target = "ARCHIVE"
        elif days > 90 and current in ("STANDARD", "NEARLINE"):
            target = "COLDLINE"
        elif days > 30 and current == "STANDARD":
            target = "NEARLINE"
        if target and target != current:
            savings_monthly = size_gb * (CLASS_RATES.get(current, 0.02) - CLASS_RATES.get(target, 0.004))
            if savings_monthly < 1:
                continue
            add_rec(
                agent, resource=r,
                category="storage_management", subcategory="bucket_tier",
                severity="medium" if savings_monthly > 20 else "low", persona="devops",
                title=f"Move bucket {r.resource_name} from {current} → {target}",
                description=(f"Bucket **{r.resource_name}** ({size_gb} GB) has not been accessed for "
                             f"{days} days. Move to `{target}` class for lower storage rates."),
                steps=[
                    f"`gsutil lifecycle set lifecycle.json gs://{r.resource_name}`",
                    f"Or `gsutil rewrite -s {target} gs://{r.resource_name}/**`",
                    "Validate no hot paths still reading the bucket",
                ],
                annual_savings=savings_monthly * 12,
            )


def check_lifecycle_rules(agent):
    for r in _buckets(agent):
        meta = r.raw_metadata_json or {}
        if meta.get("lifecycleRulesConfigured"):
            continue
        size_gb = meta.get("sizeGb", 0)
        if size_gb < 500:
            continue  # not worth automating under 500 GB
        monthly_cost = meta.get("monthlyCost", 0)
        savings_monthly = monthly_cost * 0.25  # typical lifecycle automation saves 20-30%
        add_rec(
            agent, resource=r,
            category="storage_management", subcategory="lifecycle",
            severity="low", persona="devops",
            title=f"Add lifecycle rules to {r.resource_name}",
            description=(f"Bucket **{r.resource_name}** ({size_gb} GB, "
                         f"${monthly_cost:.0f}/mo) has no lifecycle rules. Add automated "
                         "age-based tier transitions and deletion policies."),
            steps=[
                "Define lifecycle.json with tier transitions at 30/90/365 days",
                f"`gsutil lifecycle set lifecycle.json gs://{r.resource_name}`",
            ],
            annual_savings=savings_monthly * 12,
        )


def check_orphan_disks(agent):
    for r in Resource.query.filter_by(
        client_id=agent.client_id, resource_type="storage.orphan_disk"
    ).all():
        meta = r.raw_metadata_json or {}
        monthly = meta.get("monthlyCost", 0)
        days = meta.get("detachedDays", 0)
        if days < 7:
            continue
        add_rec(
            agent, resource=r,
            category="storage_management", subcategory="orphan_disk",
            severity="high" if monthly > 50 else "medium", persona="devops",
            title=f"Orphan disk: {r.resource_name} (detached {days}d)",
            description=(f"Disk **{r.resource_name}** ({meta.get('sizeGb')} GB {meta.get('diskType')}) "
                         f"has been detached for {days} days at **${monthly}/mo**. Snapshot and delete."),
            steps=[
                f"Snapshot the disk for safety: `gcloud compute disks snapshot {r.resource_name}`",
                f"Delete disk: `gcloud compute disks delete {r.resource_name}`",
            ],
            annual_savings=monthly * 12,
        )


def check_snapshot_retention(agent):
    for r in Resource.query.filter_by(
        client_id=agent.client_id, resource_type="storage.snapshot_policy"
    ).all():
        meta = r.raw_metadata_json or {}
        retention = meta.get("retentionDays", 0)
        if retention <= 30:
            continue
        monthly = meta.get("monthlyCost", 0)
        target = 30 if retention > 90 else 14
        factor = 1 - target / retention
        add_rec(
            agent, resource=r,
            category="storage_management", subcategory="snapshot_retention",
            severity="medium", persona="devops",
            title=f"Reduce snapshot retention on {r.resource_name}: {retention}d → {target}d",
            description=(f"Snapshot policy **{r.resource_name}** keeps **{retention} days** of snapshots "
                         f"at ${monthly:.0f}/mo. Reducing to {target} days saves roughly "
                         f"{factor*100:.0f}% while retaining recovery capability."),
            steps=[
                f"Update snapshot schedule retention to {target} days",
                "Archive older snapshots to Cloud Storage ARCHIVE class if long-term recovery required",
            ],
            annual_savings=monthly * factor * 12,
        )


def check_versioned_objects(agent):
    for r in _buckets(agent):
        meta = r.raw_metadata_json or {}
        if not meta.get("versioningEnabled"):
            continue
        vgb = meta.get("versionedObjectsGb", 0)
        size_gb = meta.get("sizeGb", 0)
        if size_gb == 0 or vgb / size_gb < 0.2:
            continue
        rate = CLASS_RATES.get(meta.get("storageClass", "STANDARD"), 0.02)
        monthly = vgb * rate
        add_rec(
            agent, resource=r,
            category="storage_management", subcategory="object_versioning",
            severity="low", persona="devops",
            title=f"Clean up noncurrent versions on {r.resource_name}",
            description=(f"Bucket **{r.resource_name}** carries **{vgb:.0f} GB** of noncurrent "
                         "versioned objects. Add a lifecycle rule to delete versions >30 days old."),
            steps=[
                "Add lifecycle rule: action=Delete, condition.numNewerVersions=3",
                f"`gsutil lifecycle set lifecycle.json gs://{r.resource_name}`",
            ],
            annual_savings=monthly * 12 * 0.6,
        )
