"""Resource detail API — drill-down for individual resources."""
import random
from datetime import datetime, timedelta

from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt

from ..extensions import db
from ..models import Resource, MonitoringMetric, SecurityCheck, Recommendation, Task

resources_bp = Blueprint("resources", __name__)


def _resource_dict(r: Resource) -> dict:
    return {
        "resource_id":   r.resource_id,
        "resource_type": r.resource_type,
        "resource_name": r.resource_name,
        "region":        r.region,
        "status":        r.status,
        "tags":          r.tags_json or {},
        "metadata":      r.raw_metadata_json or {},
        "last_ingest_ts": r.last_ingest_ts.isoformat() if r.last_ingest_ts else None,
        "created_at":    r.created_at.isoformat(),
    }


@resources_bp.get("/<resource_id>")
@jwt_required()
def get_resource(resource_id):
    claims = get_jwt()
    r = Resource.query.filter_by(
        resource_id=resource_id, client_id=claims["client_id"]
    ).first_or_404()
    return jsonify({"resource": _resource_dict(r)})


@resources_bp.get("/<resource_id>/metrics")
@jwt_required()
def get_resource_metrics(resource_id):
    claims    = get_jwt()
    r = Resource.query.filter_by(
        resource_id=resource_id, client_id=claims["client_id"]
    ).first_or_404()

    period = request.args.get("period", "24h")
    delta_map = {"24h": 1, "7d": 7, "30d": 30}
    days = delta_map.get(period, 1)
    since = datetime.utcnow() - timedelta(days=days)

    rows = (
        MonitoringMetric.query
        .filter_by(resource_id=resource_id)
        .filter(MonitoringMetric.recorded_at >= since)
        .order_by(MonitoringMetric.recorded_at)
        .all()
    )

    # Build time-series dict keyed by timestamp
    ts_map: dict = {}
    for m in rows:
        key = m.recorded_at.strftime("%Y-%m-%dT%H:%M")
        if key not in ts_map:
            ts_map[key] = {"timestamp": key}
        ts_map[key][m.metric_type] = float(m.value or 0)

    series = sorted(ts_map.values(), key=lambda x: x["timestamp"])

    # If no real data, generate synthetic data for demo
    if not series:
        rng = random.Random(resource_id)
        now = datetime.utcnow()
        intervals = days * 24 if days <= 7 else days
        step_hours = days * 24 / intervals
        series = []
        cpu_base = rng.uniform(20, 85)
        mem_base = rng.uniform(30, 75)
        for i in range(min(intervals, 96)):
            ts = now - timedelta(hours=(intervals - i) * step_hours)
            series.append({
                "timestamp": ts.strftime("%Y-%m-%dT%H:%M"),
                "cpu_utilization": round(max(0, min(100, cpu_base + rng.gauss(0, 8))), 1),
                "memory_utilization": round(max(0, min(100, mem_base + rng.gauss(0, 5))), 1),
                "gpu_utilization": round(max(0, min(100, rng.uniform(0, 40) + rng.gauss(0, 10))), 1)
                    if "gpu" in r.resource_type.lower() else None,
            })

    return jsonify({"resource_id": resource_id, "period": period, "series": series})


@resources_bp.get("/<resource_id>/checks")
@jwt_required()
def get_resource_checks(resource_id):
    claims = get_jwt()
    Resource.query.filter_by(
        resource_id=resource_id, client_id=claims["client_id"]
    ).first_or_404()

    checks = SecurityCheck.query.filter_by(resource_id=resource_id).order_by(
        SecurityCheck.severity, SecurityCheck.checked_at.desc()
    ).all()
    return jsonify({"checks": [
        {
            "check_id":        c.check_id,
            "check_standard":  c.check_standard,
            "check_id_external": c.check_id_external,
            "check_title":     c.check_title,
            "status":          c.status,
            "severity":        c.severity,
            "finding_details": c.finding_details,
            "remediation_link": c.remediation_link,
            "checked_at":      c.checked_at.isoformat() if c.checked_at else None,
        }
        for c in checks
    ]})


@resources_bp.get("/<resource_id>/recommendations")
@jwt_required()
def get_resource_recommendations(resource_id):
    claims = get_jwt()
    Resource.query.filter_by(
        resource_id=resource_id, client_id=claims["client_id"]
    ).first_or_404()

    recs = Recommendation.query.filter_by(resource_id=resource_id).order_by(
        Recommendation.severity, Recommendation.created_at.desc()
    ).all()
    return jsonify({"recommendations": [
        {
            "rec_id":           r.rec_id,
            "title":            r.title,
            "severity":         r.severity,
            "agent_source":     r.agent_source,
            "status":           r.status,
            "potential_savings": float(r.potential_savings or 0),
            "description_md":  r.description_md,
        }
        for r in recs
    ]})


@resources_bp.get("/<resource_id>/tasks")
@jwt_required()
def get_resource_tasks(resource_id):
    claims = get_jwt()
    Resource.query.filter_by(
        resource_id=resource_id, client_id=claims["client_id"]
    ).first_or_404()

    tasks = Task.query.filter_by(
        related_resource_id=resource_id, client_id=claims["client_id"]
    ).order_by(Task.created_at.desc()).all()

    return jsonify({"tasks": [
        {
            "task_id":    t.task_id,
            "title":      t.title,
            "status":     t.status,
            "priority":   t.priority,
            "assigned_to": {"user_id": t.assignee.user_id, "full_name": t.assignee.full_name}
                           if t.assignee else None,
        }
        for t in tasks
    ]})
