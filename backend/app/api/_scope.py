"""Per-account scoping helper for dashboard endpoints.

Every dashboard query is already scoped to the org via ``client_id``. Multi-account
adds an OPTIONAL second filter: when the request carries ``?account_id=<id>`` we
narrow to that one CloudAccount; when it's absent (or ``all``) the query is left
untouched and therefore aggregates across every account in the org.
"""
from flask import request


def account_id():
    """The selected account id, or None for the aggregated ('all accounts') view."""
    aid = request.args.get("account_id")
    return aid if aid and aid != "all" else None


def acc(query, model, aid=None):
    """Apply the per-account filter to ``query`` when an account is selected.

    ``model`` is the mapped class whose ``account_id`` column to filter on. Pass
    an explicit ``aid`` to override the request-derived value.
    """
    aid = aid if aid is not None else account_id()
    if aid:
        return query.filter(model.account_id == aid)
    return query
