"""Widened billing — add database, cache, kubernetes, loadbalancer, bigquery,
cdn, logging categories so the dashboards and forecasting have per-service visibility.

The base 6 categories (compute/gpu/storage/network/database/other) stay in server.py.
This module exposes /billing/v2/... with the richer breakdown.
"""
import random
from datetime import date, timedelta
from flask import Blueprint, jsonify, request

from .common import GAME_TITLES, REGIONS

bp = Blueprint("billing_ext", __name__)


# Per-category base monthly spend (USD)
BASE_MONTHLY = {
    "compute":         62000,
    "gpu":             28000,
    "storage":          8500,
    "database":        11000,
    "cache":            4500,
    "kubernetes":       9800,
    "loadbalancer":     2200,
    "bigquery":         7400,
    "cdn":              3100,
    "network":         11500,
    "logging":          1800,
    "other":            3500,
}


def build_extended_billing(months=14):
    rng = random.Random(9001)
    records = []
    today = date.today()

    for m in range(months, -1, -1):
        month_start = today.replace(day=1) if m == 0 else today.replace(day=1) - timedelta(days=m * 30)
        days_in_month = 30
        growth_factor = 1 + (months - m) * 0.028
        month_num = ((month_start.month - 1) % 12) + 1
        seasonal = 1.20 if month_num in (7, 8) else 1.35 if month_num in (11, 12) else 1.0

        for day_offset in range(days_in_month):
            day = month_start + timedelta(days=day_offset)
            if day > today:
                break
            is_weekend = day.weekday() >= 5
            day_multi = 1.15 if is_weekend else 1.0

            for game in GAME_TITLES:
                game_factor = rng.uniform(0.65, 1.35)
                for cost_type, base in BASE_MONTHLY.items():
                    # GPU only for 3 games; cdn only for games with CDN; bigquery evenly
                    if cost_type == "gpu" and game not in ("Galaxy Siege", "RaceX Online", "Neon Drift"):
                        continue
                    daily_base = (base / days_in_month) * growth_factor * seasonal * day_multi * game_factor
                    noise = rng.uniform(0.88, 1.12)
                    for region in REGIONS:
                        region_factor = {"us-west1": 1.1, "eu-west1": 1.2, "asia-east1": 0.85,
                                         "us-east1": 1.0, "us-central1": 0.95}.get(region, 1.0)
                        cost = round(daily_base * noise * region_factor / len(REGIONS), 4)
                        if cost > 0:
                            records.append({
                                "date": day.isoformat(),
                                "cost_type": cost_type,
                                "game_title": game,
                                "region": region,
                                "cost": cost,
                                "currency": "USD",
                            })
    return records


_BILLING_EXT = build_extended_billing()


@bp.get("/billing/v2/billingAccounts/<account>/reports")
def reports_ext(account):
    start = request.args.get("start")
    end = request.args.get("end")
    records = _BILLING_EXT
    if start:
        records = [r for r in records if r["date"] >= start]
    if end:
        records = [r for r in records if r["date"] <= end]
    return jsonify({"billingAccount": account, "records": records, "count": len(records)})


@bp.get("/billing/v2/billingAccounts/<account>/summary")
def summary_ext(account):
    monthly = {}
    for r in _BILLING_EXT:
        ym = r["date"][:7]
        if ym not in monthly:
            monthly[ym] = {"period": ym, "total": 0, "by_type": {}, "by_game": {}, "by_region": {}}
        monthly[ym]["total"] = round(monthly[ym]["total"] + r["cost"], 2)
        for key, field in (("cost_type", "by_type"), ("game_title", "by_game"), ("region", "by_region")):
            k = r[key]
            monthly[ym][field][k] = round(monthly[ym][field].get(k, 0) + r["cost"], 2)
    return jsonify({"billingAccount": account,
                    "monthly": sorted(monthly.values(), key=lambda x: x["period"])})
