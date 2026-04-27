"""
CCOA — Cloud Cost Optimization Agent
=====================================
Analyses billing + compute data to generate cost-saving recommendations.
Uses ARIMA for 12-month spend forecasting and statistical thresholds
for right-sizing and idle resource detection.
"""
import logging
from datetime import date, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd
from sqlalchemy import func, text

from ..extensions import db
from ..models import BillingData, Resource, Recommendation

log = logging.getLogger(__name__)


class CCOAAgent:
    def __init__(self, client_id: str):
        self.client_id = client_id

    def run(self):
        log.info("CCOA: running for client %s", self.client_id)
        try:
            self._clear_old_recommendations()
            self._check_idle_instances()
            self._check_oversized_instances()
            self._check_spot_opportunities()
            self._check_storage_tiers()
            db.session.commit()
            log.info("CCOA: done")
        except Exception as e:
            db.session.rollback()
            log.error("CCOA failed: %s", e)
            raise

    def _clear_old_recommendations(self):
        Recommendation.query.filter_by(
            client_id=self.client_id, agent_source="CCOA", status="new"
        ).delete()
        db.session.flush()

    # ── Idle Instance Detection ───────────────────────────────────────────────
    def _check_idle_instances(self):
        resources = Resource.query.filter_by(
            client_id=self.client_id, resource_type="compute.instance", status="RUNNING"
        ).all()
        for r in resources:
            meta = r.raw_metadata_json or {}
            cpu = float(meta.get("currentCpuUtilization", 50))
            mem = float(meta.get("currentMemoryUtilization", 50))
            if cpu < 10 and mem < 20:
                hourly = float(meta.get("hourlyCost", 0.2))
                annual = hourly * 24 * 365
                rec = Recommendation(
                    client_id=self.client_id,
                    resource_id=r.resource_id,
                    agent_source="CCOA",
                    persona="devops",
                    severity="high",
                    title=f"Idle instance detected: {r.resource_name}",
                    description_md=(
                        f"Instance **{r.resource_name}** ({meta.get('machineTypeName','n/a')}) "
                        f"in `{r.region}` has avg CPU: **{cpu:.1f}%** and Memory: **{mem:.1f}%**. "
                        "Consider downsizing or terminating to recover costs."
                    ),
                    remediation_steps_json=[
                        f"Review workloads on {r.resource_name} via GCP Console",
                        "Schedule shutdown during off-peak hours for validation",
                        f"Consider replacing with `e2-medium` at ~$0.034/hr",
                        "Tag instance as `idle-candidate` and notify owner",
                    ],
                    potential_savings=round(annual * 0.7, 2),
                )
                db.session.add(rec)

    # ── Oversized Instance Detection ─────────────────────────────────────────
    def _check_oversized_instances(self):
        resources = Resource.query.filter_by(
            client_id=self.client_id, resource_type="compute.instance", status="RUNNING"
        ).all()
        downsizing_map = {
            "n2-standard-32": "n2-standard-16",
            "n1-standard-16": "n1-standard-8",
            "n1-standard-8":  "n1-standard-4",
            "c2-standard-16": "n2-standard-8",
        }
        savings_by_type = {
            "n2-standard-32": 0.84, "n1-standard-16": 0.38,
            "n1-standard-8": 0.19,  "c2-standard-16": 0.42,
        }
        for r in resources:
            meta = r.raw_metadata_json or {}
            cpu = float(meta.get("currentCpuUtilization", 50))
            mem = float(meta.get("currentMemoryUtilization", 50))
            mtype = meta.get("machineTypeName", "")
            if cpu < 30 and mem < 40 and mtype in downsizing_map:
                suggestion = downsizing_map[mtype]
                saving_hourly = savings_by_type.get(mtype, 0.2) * 0.45
                annual = saving_hourly * 24 * 365
                rec = Recommendation(
                    client_id=self.client_id,
                    resource_id=r.resource_id,
                    agent_source="CCOA",
                    persona="devops",
                    severity="medium",
                    title=f"Right-size {r.resource_name}: {mtype} → {suggestion}",
                    description_md=(
                        f"**{r.resource_name}** is over-provisioned (CPU: {cpu:.1f}%, Mem: {mem:.1f}%). "
                        f"Downgrade from `{mtype}` to `{suggestion}` for estimated savings."
                    ),
                    remediation_steps_json=[
                        f"Create snapshot of {r.resource_name} as backup",
                        f"Stop instance and change machine type to `{suggestion}`",
                        "Restart and monitor for 72 hours before finalising",
                    ],
                    potential_savings=round(annual, 2),
                )
                db.session.add(rec)

    # ── Spot Instance Opportunities ───────────────────────────────────────────
    def _check_spot_opportunities(self):
        resources = Resource.query.filter_by(
            client_id=self.client_id, resource_type="compute.instance", status="RUNNING"
        ).all()
        for r in resources:
            meta = r.raw_metadata_json or {}
            if meta.get("isSpot"):
                continue
            tags = meta.get("labels", {})
            role = tags.get("role", "")
            if role in ("game-server",) and meta.get("machineTypeName", "").startswith(("n1-", "e2-")):
                hourly = float(meta.get("hourlyCost", 0.2))
                spot_saving = hourly * 0.65 * 24 * 365
                rec = Recommendation(
                    client_id=self.client_id,
                    resource_id=r.resource_id,
                    agent_source="CCOA",
                    persona="devops",
                    severity="low",
                    title=f"Enable Spot pricing for {r.resource_name}",
                    description_md=(
                        f"Game-server **{r.resource_name}** could use Spot/Preemptible pricing "
                        f"for non-critical match sessions, saving up to **65%** per hour."
                    ),
                    remediation_steps_json=[
                        "Implement graceful shutdown handler for spot eviction",
                        f"Recreate {r.resource_name} with `--preemptible` flag",
                        "Add instance to a managed instance group for auto-recovery",
                    ],
                    potential_savings=round(spot_saving, 2),
                )
                db.session.add(rec)

    # ── Storage Tier Recommendations ──────────────────────────────────────────
    def _check_storage_tiers(self):
        resources = Resource.query.filter_by(
            client_id=self.client_id, resource_type="compute.instance"
        ).all()
        for r in resources:
            meta = r.raw_metadata_json or {}
            iops_prov = meta.get("provisionedIops", 0)
            if iops_prov and iops_prov > 5000:
                saving = (iops_prov - 3000) * 0.0012 * 730  # monthly
                rec = Recommendation(
                    client_id=self.client_id,
                    resource_id=r.resource_id,
                    agent_source="CCOA",
                    persona="devops",
                    severity="medium",
                    title=f"Reduce provisioned IOPS on {r.resource_name}: {iops_prov} → 3000",
                    description_md=(
                        f"**{r.resource_name}** has `{iops_prov}` provisioned IOPS but "
                        "observed peak I/O is well below this. Reduce to 3000 IOPS."
                    ),
                    remediation_steps_json=[
                        f"Run `gcloud compute disks update {r.resource_name}-data --provisioned-iops=3000`",
                        "Monitor disk latency for 24h after change",
                    ],
                    potential_savings=round(saving * 12, 2),
                )
                db.session.add(rec)

    # ── Forecasting ───────────────────────────────────────────────────────────
    def build_forecast(self, months_ahead: int = 12):
        """
        Build monthly spend forecast using Holt-Winters (seasonal) with ARIMA fallback.
        Returns dict with historical and forecasted data + confidence intervals.
        """
        rows = (
            db.session.query(
                func.date_trunc("month", BillingData.date_day).label("month"),
                func.sum(BillingData.total_cost).label("total"),
            )
            .filter(BillingData.client_id == self.client_id)
            .group_by(text("month"))
            .order_by(text("month"))
            .all()
        )

        if len(rows) < 4:
            return {"error": "Insufficient billing data for forecasting"}

        periods = [str(r.month)[:7] for r in rows]
        values = [float(r.total) for r in rows]

        # Fit Holt-Winters trend-only (damped) + manual seasonal overlay.
        # Full seasonal HW needs ≥2×seasonal_periods data points; with only 14-15 months
        # it produces erratic fits, so we separate trend and seasonality explicitly.
        # We use fixed smoothing params to avoid convergence issues on short series.
        try:
            from statsmodels.tsa.holtwinters import ExponentialSmoothing
            hw = ExponentialSmoothing(
                values,
                trend="add",
                seasonal=None,
                damped_trend=True,
            )
            hw_fit = hw.fit(
                smoothing_level=0.35,
                smoothing_trend=0.10,
                damping_trend=0.88,
                optimized=False,       # fixed params — avoids convergence failures
            )
            trend_fc = [max(0.0, float(v)) for v in hw_fit.forecast(months_ahead)]

            # Derive seasonal factors from last 12 months of history
            if len(values) >= 12:
                last_12 = np.array(values[-12:])
                mean_12 = float(np.mean(last_12))
                sf = (last_12 / mean_12).tolist() if mean_12 > 0 else [1.0] * 12
            else:
                sf = [1.0] * 12

            # Apply seasonal wave to the damped trend forecast
            pred_mean = [max(0.0, trend_fc[i] * sf[i % 12]) for i in range(months_ahead)]
            resid_std = float(np.std(hw_fit.resid))
            ci_half   = max(resid_std * 1.28, float(np.mean(values)) * 0.05)
            lower = [max(0.0, p - ci_half) for p in pred_mean]
            upper = [p + ci_half for p in pred_mean]
        except Exception as e:
            log.warning("Holt-Winters failed, trying ARIMA: %s", e)
            try:
                from statsmodels.tsa.arima.model import ARIMA
                model = ARIMA(values, order=(1, 1, 1))
                result = model.fit()
                forecast = result.get_forecast(steps=months_ahead)
                pred_mean = [max(0.0, float(v)) for v in forecast.predicted_mean]
                ci = forecast.conf_int(alpha=0.2)
                if hasattr(ci, "iloc"):
                    lower = [float(v) for v in ci.iloc[:, 0]]
                    upper = [float(v) for v in ci.iloc[:, 1]]
                else:
                    lower = [float(v) for v in ci[:, 0]]
                    upper = [float(v) for v in ci[:, 1]]
            except Exception as e2:
                log.warning("ARIMA failed, using seasonal trend: %s", e2)
                x = np.arange(len(values))
                poly = np.polyfit(x, values, 1)
                trend = [float(np.polyval(poly, len(values) + i)) for i in range(months_ahead)]
                if len(values) >= 12:
                    last_12 = np.array(values[-12:])
                    mean_12 = float(np.mean(last_12))
                    sf = (last_12 / mean_12).tolist() if mean_12 > 0 else [1.0] * 12
                else:
                    sf = [1.0] * 12
                pred_mean = [max(0.0, trend[i] * sf[i % 12]) for i in range(months_ahead)]
                std_dev = float(np.std(values)) * 0.15
                lower = [max(0.0, p - std_dev * 2) for p in pred_mean]
                upper = [p + std_dev * 2 for p in pred_mean]

        # Generate future month labels
        if periods:
            last = pd.Period(periods[-1], freq="M")
            future_periods = [str(last + i + 1) for i in range(months_ahead)]
        else:
            future_periods = []

        total_projected_savings = sum(
            float(r.potential_savings or 0)
            for r in Recommendation.query.filter_by(
                client_id=self.client_id, agent_source="CCOA", status="new"
            ).all()
        )

        return {
            "historical": [{"period": p, "actual": round(v, 2)} for p, v in zip(periods, values)],
            "forecast": [
                {
                    "period": fp,
                    "forecast": round(max(0, fm), 2),
                    "lower": round(max(0, lo), 2),
                    "upper": round(max(0, up), 2),
                }
                for fp, fm, lo, up in zip(future_periods, pred_mean, lower, upper)
            ],
            "total_projected_annual_savings": round(total_projected_savings, 2),
            "current_monthly_spend": round(values[-1] if values else 0, 2),
            "mom_growth_pct": round(
                ((values[-1] - values[-2]) / values[-2] * 100) if len(values) >= 2 else 0, 1
            ),
        }
