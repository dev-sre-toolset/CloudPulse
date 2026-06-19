"""BigQuery — datasets, tables, reservations, query usage."""
import random
from flask import Blueprint, jsonify

from .common import GAME_TITLES, game_slug, utc_iso_now, collection_for

bp = Blueprint("bigquery", __name__)


def build_bq_datasets(seed: int = 4001):
    """~20 datasets across telemetry, analytics, archival."""
    rng = random.Random(seed)
    datasets = []

    dataset_kinds = [
        ("events",    "US",        "analytics",  "on-demand"),
        ("telemetry", "US",        "analytics",  "flat-rate"),
        ("analytics", "US",        "analytics",  "flat-rate"),
        ("archive",   "US",        "archival",   "on-demand"),
    ]

    for game in GAME_TITLES:
        for kind, location, purpose, pricing in dataset_kinds:
            storage_gb = rng.randint(500, 120_000) if purpose == "archival" else rng.randint(200, 25_000)
            tables = rng.randint(5, 60)
            # Realistic scan volume for a mid-size gaming estate: 0.2 – 12 TB / mo per dataset.
            bytes_scanned_30d_tb = round(rng.uniform(0.2, 12.0), 2) if pricing == "on-demand" else round(rng.uniform(0.1, 6.0), 2)
            slot_commit = rng.choice([0, 100, 500, 1000]) if pricing == "flat-rate" else 0
            avg_slot_util = round(rng.uniform(35, 85), 2) if slot_commit else 0
            table_expiration_days = rng.choice([None, 365, 730]) if purpose == "archival" else rng.choice([None, 90, 180, 365])
            partition_expiration_days = rng.choice([None, 90, 365]) if purpose != "archival" else None
            long_term_fraction = rng.uniform(0.55, 0.85) if purpose == "archival" else rng.uniform(0.10, 0.55)
            active_gb  = round(storage_gb * (1 - long_term_fraction), 2)
            lt_gb      = round(storage_gb * long_term_fraction, 2)
            storage_cost_monthly = round(active_gb * 0.020 + lt_gb * 0.010, 2)
            # On-demand BQ queries are billed at $6.25 / TB scanned (current GCP list price).
            # Flat-rate slots are ~$0.04 / slot-hour (monthly = slot_commit × 0.04 × 730 ÷ 100).
            query_cost_monthly = (
                round(bytes_scanned_30d_tb * 6.25, 2)
                if pricing == "on-demand"
                else round(slot_commit * 0.04 * 730 / 100, 2)
            )

            datasets.append({
                "datasetId": f"{game_slug(game)}_{kind}",
                "friendlyName": f"{game} — {kind}",
                "location": location,
                "purpose": purpose,
                "tableCount": tables,
                "totalStorageGb": storage_gb,
                "activeStorageGb": active_gb,
                "longTermStorageGb": lt_gb,
                "pricingModel": pricing,
                "bytesScanned30dTb": bytes_scanned_30d_tb,
                "slotCommitment": slot_commit,
                "avgSlotUtilization": avg_slot_util,
                "tableExpirationDays": table_expiration_days,
                "partitionExpirationDays": partition_expiration_days,
                "storageMonthlyCost": storage_cost_monthly,
                "queryMonthlyCost": query_cost_monthly,
                "monthlyCost": round(storage_cost_monthly + query_cost_monthly, 2),
                "tags": {"game": game, "kind": kind, "purpose": purpose},
                "createdAt": utc_iso_now(days_ago=rng.randint(180, 1500)),
            })

    return datasets


_DATASETS = build_bq_datasets()


@bp.get("/bigquery/v2/projects/<project>/datasets")
def list_datasets(project):
    datasets = collection_for(project, "bq_datasets", 4001, build_bq_datasets)
    return jsonify({"kind": "bigquery#datasetList", "datasets": datasets, "totalItems": len(datasets)})


@bp.get("/bigquery/v2/projects/<project>/reservations")
def list_reservations(project):
    """Return aggregate slot reservations inferred from datasets."""
    datasets = collection_for(project, "bq_datasets", 4001, build_bq_datasets)
    total_slots = sum(d["slotCommitment"] for d in datasets)
    util_weighted = 0
    committed = 0
    for d in datasets:
        if d["slotCommitment"]:
            committed += d["slotCommitment"]
            util_weighted += d["slotCommitment"] * d["avgSlotUtilization"]
    avg_util = round(util_weighted / committed, 2) if committed else 0
    return jsonify({
        "reservations": [{
            "name": f"{project}-default",
            "slotCapacity": total_slots,
            "avgUtilization": avg_util,
            "commitmentPlan": "ANNUAL" if total_slots else None,
        }] if total_slots else [],
        "totalCommittedSlots": total_slots,
    })
