"""Shared helpers for CCOA check modules."""
from decimal import Decimal
from ...models import Recommendation


# A single recommendation can never claim more than this fraction of the
# underlying resource's annual cost. Reflects the enterprise reality that
# well-run GCP estates already follow best practices + negotiated discounts,
# so headline savings from any one lever top out at ~30-40%.
PER_REC_SAVINGS_CAP_PCT = 0.35

# Absolute-dollar cap for recommendations that lack a clear per-resource cost
# anchor (e.g. CUDs, org-wide commitments). Keeps any single rec realistic.
ABSOLUTE_SAVINGS_CAP_USD = 150_000.0


def _resource_annual_cost(resource) -> float:
    """Derive annual $ cost for a resource from its raw metadata."""
    if resource is None:
        return 0.0
    meta = resource.raw_metadata_json or {}
    # Prefer explicit monthly/hourly; fall back to 0 (no cap enforced).
    monthly = meta.get("monthlyCost")
    if monthly:
        return float(monthly) * 12.0
    hourly = meta.get("hourlyCost")
    if hourly:
        return float(hourly) * 24.0 * 365.0
    return 0.0


def _cap(annual_savings: float, resource) -> float:
    """Clamp an annual_savings estimate to an enterprise-realistic ceiling.

    Rules:
      1. Never negative.
      2. If we can derive a resource-level annual cost, cap at
         PER_REC_SAVINGS_CAP_PCT (35%) of that cost.
      3. Otherwise, cap at ABSOLUTE_SAVINGS_CAP_USD so org-wide recs stay sane.
    """
    s = max(0.0, float(annual_savings or 0))
    anchor = _resource_annual_cost(resource)
    if anchor > 0:
        return min(s, anchor * PER_REC_SAVINGS_CAP_PCT)
    return min(s, ABSOLUTE_SAVINGS_CAP_USD)


def add_rec(agent, *, resource, category, subcategory, severity, persona,
            title, description, steps, annual_savings):
    """Build and stage a Recommendation row with a realistic savings cap."""
    capped = _cap(annual_savings, resource)
    # Stamp the rec with the account that owns the underlying resource so the
    # dashboards can filter recommendations per account. Org-wide recs that
    # have no resource anchor (e.g. commitments) fall back to the agent's
    # account_id (None for an org-wide run) and so only show in the aggregate view.
    account_id = resource.account_id if resource is not None else getattr(agent, "account_id", None)
    rec = Recommendation(
        client_id=agent.client_id,
        account_id=account_id,
        resource_id=resource.resource_id if resource else None,
        agent_source="CCOA",
        persona=persona,
        severity=severity,
        category=category,
        subcategory=subcategory,
        title=title[:500],
        description_md=description,
        remediation_steps_json=steps,
        potential_savings=Decimal(str(round(capped, 2))),
    )
    agent.db.session.add(rec)
    return rec
