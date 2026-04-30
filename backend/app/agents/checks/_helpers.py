"""Shared helpers for CCOA check modules."""
from decimal import Decimal
from ...models import Recommendation


def add_rec(agent, *, resource, category, subcategory, severity, persona,
            title, description, steps, annual_savings):
    """Build and stage a Recommendation row."""
    rec = Recommendation(
        client_id=agent.client_id,
        resource_id=resource.resource_id if resource else None,
        agent_source="CCOA",
        persona=persona,
        severity=severity,
        category=category,
        subcategory=subcategory,
        title=title[:500],
        description_md=description,
        remediation_steps_json=steps,
        potential_savings=Decimal(str(round(max(0, annual_savings), 2))),
    )
    agent.db.session.add(rec)
    return rec
