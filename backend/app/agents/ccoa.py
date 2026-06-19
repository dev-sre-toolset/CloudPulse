"""
CCOA — Cloud Cost Optimization Agent
=====================================
Orchestrates per-domain cost checks (compute, storage, database, cache,
kubernetes, network, commitment, automation) and builds the monthly spend
forecast using Holt-Winters with ARIMA / linear-trend fallbacks.

Each check module under `app/agents/checks/` produces Recommendation rows
tagged with `category` (e.g. managed_scaling, storage_management) and
`subcategory` (finer-grained, e.g. gke_pool, bucket_tier) so the UI can
route them into the four user-facing buckets.
"""
import logging

import numpy as np
import pandas as pd
from sqlalchemy import func, text

from ..extensions import db
from ..models import BillingData, Resource, Recommendation
from .checks import ALL_CHECKS

log = logging.getLogger(__name__)


class CCOAAgent:
    def __init__(self, client_id: str, account_id: str | None = None):
        self.client_id = client_id
        # When set, read methods (forecast / savings rollups) scope to a single
        # CloudAccount; when None they aggregate across all of the org's accounts.
        # The write path (run → checks) is always org-wide — each rec is stamped
        # with its source resource's account_id by add_rec().
        self.account_id = account_id
        # Expose db so check modules can `agent.db.session.add(...)` without extra imports
        self.db = db

    def _scope_account(self, query, model):
        """Apply the per-account filter to a query when an account is selected."""
        if self.account_id:
            return query.filter(model.account_id == self.account_id)
        return query

    # ── Orchestration ──────────────────────────────────────────────────────────
    def run(self):
        log.info("CCOA: running for client %s (%d checks)", self.client_id, len(ALL_CHECKS))
        try:
            self._clear_old_recommendations()
            for check in ALL_CHECKS:
                try:
                    check(self)
                except Exception as e:  # one bad check shouldn't kill the run
                    log.exception("CCOA check %s failed: %s", check.__name__, e)
            db.session.commit()
            log.info("CCOA: done")
        except Exception as e:
            db.session.rollback()
            log.error("CCOA failed: %s", e)
            raise

    def _clear_old_recommendations(self):
        # Use synchronize_session=False to avoid the SQLAlchemy
        # NotImplementedError in _indexes_for_keys that can happen when
        # evaluate-mode bulk-delete is followed by an ORM SELECT in the same
        # transaction.
        Recommendation.query.filter_by(
            client_id=self.client_id, agent_source="CCOA", status="new"
        ).delete(synchronize_session=False)
        db.session.flush()
        db.session.expire_all()

    # ── Forecasting ────────────────────────────────────────────────────────────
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
        )
        rows = (
            self._scope_account(rows, BillingData)
            .group_by(text("month"))
            .order_by(text("month"))
            .all()
        )

        if len(rows) < 4:
            return {"error": "Insufficient billing data for forecasting"}

        periods = [str(r.month)[:7] for r in rows]
        values = [float(r.total) for r in rows]

        try:
            from statsmodels.tsa.holtwinters import ExponentialSmoothing
            hw = ExponentialSmoothing(
                values, trend="add", seasonal=None, damped_trend=True,
            )
            hw_fit = hw.fit(
                smoothing_level=0.35, smoothing_trend=0.10,
                damping_trend=0.88, optimized=False,
            )
            trend_fc = [max(0.0, float(v)) for v in hw_fit.forecast(months_ahead)]

            if len(values) >= 12:
                last_12 = np.array(values[-12:])
                mean_12 = float(np.mean(last_12))
                sf = (last_12 / mean_12).tolist() if mean_12 > 0 else [1.0] * 12
            else:
                sf = [1.0] * 12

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

        if periods:
            last = pd.Period(periods[-1], freq="M")
            future_periods = [str(last + i + 1) for i in range(months_ahead)]
        else:
            future_periods = []

        total_projected_savings = sum(
            float(r.potential_savings or 0)
            for r in self._scope_account(
                Recommendation.query.filter_by(
                    client_id=self.client_id, agent_source="CCOA", status="new"
                ),
                Recommendation,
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

    # ── Savings rollups for dashboards ─────────────────────────────────────────
    def savings_by_category(self):
        """Aggregate open CCOA + SCA recommendations by category."""
        q = (
            db.session.query(
                Recommendation.category,
                func.count(Recommendation.rec_id).label("count"),
                func.coalesce(func.sum(Recommendation.potential_savings), 0).label("savings"),
            )
            .filter(
                Recommendation.client_id == self.client_id,
                Recommendation.status == "new",
            )
        )
        rows = self._scope_account(q, Recommendation).group_by(Recommendation.category).all()
        return [
            {"category": r.category, "count": int(r.count), "annual_savings": float(r.savings)}
            for r in rows
        ]

    def savings_by_subcategory(self, category: str = None):
        q = db.session.query(
            Recommendation.category,
            Recommendation.subcategory,
            func.count(Recommendation.rec_id).label("count"),
            func.coalesce(func.sum(Recommendation.potential_savings), 0).label("savings"),
        ).filter(
            Recommendation.client_id == self.client_id,
            Recommendation.status == "new",
        )
        q = self._scope_account(q, Recommendation)
        if category:
            q = q.filter(Recommendation.category == category)
        rows = q.group_by(Recommendation.category, Recommendation.subcategory).all()
        return [
            {
                "category": r.category,
                "subcategory": r.subcategory or "other",
                "count": int(r.count),
                "annual_savings": float(r.savings),
            }
            for r in rows
        ]
