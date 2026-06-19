"""Recommendations CRUD API."""
from datetime import datetime
from flask import Blueprint, jsonify, request

from ..extensions import db
from ..models import Recommendation
from ..config import Config
from ._scope import acc

rec_bp = Blueprint("recommendations", __name__)
CLIENT_ID = Config.DEFAULT_CLIENT_ID


@rec_bp.get("/")
def list_recommendations():
    persona      = request.args.get("persona")
    severity     = request.args.get("severity")
    status       = request.args.get("status", "new")
    agent        = request.args.get("agent")
    category     = request.args.get("category")
    subcategory  = request.args.get("subcategory")

    q = acc(Recommendation.query.filter_by(client_id=CLIENT_ID), Recommendation)
    if persona:     q = q.filter(Recommendation.persona.in_([persona, "all"]))
    if severity:    q = q.filter_by(severity=severity)
    if status:      q = q.filter_by(status=status)
    if agent:       q = q.filter_by(agent_source=agent)
    if category:    q = q.filter_by(category=category)
    if subcategory: q = q.filter_by(subcategory=subcategory)

    recs = q.order_by(Recommendation.severity.desc(), Recommendation.potential_savings.desc()).all()
    return jsonify([_rec_to_dict(r) for r in recs])


@rec_bp.get("/<rec_id>")
def get_recommendation(rec_id: str):
    r = db.session.get(Recommendation, rec_id)
    if not r:
        return jsonify({"error": "Not found"}), 404
    return jsonify(_rec_to_dict(r, full=True))


@rec_bp.put("/<rec_id>/status")
def update_status(rec_id: str):
    r = db.session.get(Recommendation, rec_id)
    if not r:
        return jsonify({"error": "Not found"}), 404
    data = request.get_json(silent=True) or {}
    new_status = data.get("new_status")
    allowed = ("new", "in_progress", "deferred", "implemented", "dismissed")
    if new_status not in allowed:
        return jsonify({"error": f"status must be one of {allowed}"}), 400
    r.status = new_status
    r.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify({"success": True, "rec_id": rec_id, "status": new_status})


def _rec_to_dict(r: Recommendation, full: bool = False) -> dict:
    d = {
        "rec_id": r.rec_id,
        "agent_source": r.agent_source,
        "persona": r.persona,
        "severity": r.severity,
        "category": r.category or "other",
        "subcategory": r.subcategory,
        "title": r.title,
        "potential_savings": float(r.potential_savings or 0),
        "status": r.status,
        "created_at": r.created_at.isoformat(),
    }
    if full:
        d["description_md"] = r.description_md
        d["remediation_steps"] = r.remediation_steps_json
        d["resource_id"] = r.resource_id
    return d
