"""Task management API."""
from datetime import datetime

from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt, get_jwt_identity

from ..extensions import db
from ..models import Task, User, Resource, Recommendation

tasks_bp = Blueprint("tasks", __name__)


def _user_summary(user_id):
    if not user_id:
        return None
    u = User.query.get(user_id)
    if not u:
        return None
    return {"user_id": u.user_id, "full_name": u.full_name, "role": u.role}


def _task_dict(t: Task, include_notes=True) -> dict:
    return {
        "task_id":                    t.task_id,
        "title":                      t.title,
        "description":                t.description,
        "status":                     t.status,
        "priority":                   t.priority,
        "created_by":                 _user_summary(t.created_by),
        "assigned_to":                _user_summary(t.assigned_to),
        "due_date":                   t.due_date.isoformat() if t.due_date else None,
        "related_resource_id":        t.related_resource_id,
        "related_recommendation_id":  t.related_recommendation_id,
        "notes":                      (t.notes_json or []) if include_notes else [],
        "created_at":                 t.created_at.isoformat(),
        "updated_at":                 t.updated_at.isoformat(),
    }


@tasks_bp.get("/users")
@jwt_required()
def list_org_users():
    """List all active users in the org (for assignment dropdowns)."""
    claims = get_jwt()
    users = User.query.filter_by(client_id=claims["client_id"], is_active=True).all()
    return jsonify({"users": [
        {"user_id": u.user_id, "full_name": u.full_name, "role": u.role, "email": u.email}
        for u in users
    ]})


@tasks_bp.get("/")
@jwt_required()
def list_tasks():
    claims   = get_jwt()
    user_id  = get_jwt_identity()
    role     = claims.get("role")
    client_id = claims["client_id"]

    q = Task.query.filter_by(client_id=client_id)

    # Filter: devops sees only their assigned tasks by default unless ?all=1
    show_all = request.args.get("all", "0") == "1"
    if role == "devops" and not show_all:
        q = q.filter_by(assigned_to=user_id)

    # Optional filters
    status   = request.args.get("status")
    priority = request.args.get("priority")
    if status:
        q = q.filter_by(status=status)
    if priority:
        q = q.filter_by(priority=priority)

    tasks = q.order_by(
        Task.priority.in_(["critical", "high"]),
        Task.created_at.desc()
    ).all()

    return jsonify({"tasks": [_task_dict(t, include_notes=False) for t in tasks]})


@tasks_bp.post("/")
@jwt_required()
def create_task():
    claims = get_jwt()
    role   = claims.get("role")
    if role not in ("admin", "techlead"):
        return jsonify({"error": "Only Engineering Leads and Admins can create tasks"}), 403

    user_id  = get_jwt_identity()
    data     = request.get_json(silent=True) or {}
    title    = (data.get("title") or "").strip()
    if not title:
        return jsonify({"error": "title is required"}), 400

    task = Task(
        client_id=claims["client_id"],
        title=title,
        description=data.get("description"),
        status="todo",
        priority=data.get("priority", "medium"),
        created_by=user_id,
        assigned_to=data.get("assigned_to"),
        due_date=_parse_date(data.get("due_date")),
        related_resource_id=data.get("related_resource_id"),
        related_recommendation_id=data.get("related_recommendation_id"),
        notes_json=[],
    )
    db.session.add(task)
    db.session.commit()
    return jsonify({"task": _task_dict(task)}), 201


@tasks_bp.get("/<task_id>")
@jwt_required()
def get_task(task_id):
    claims = get_jwt()
    task = Task.query.filter_by(task_id=task_id, client_id=claims["client_id"]).first_or_404()
    return jsonify({"task": _task_dict(task)})


@tasks_bp.put("/<task_id>")
@jwt_required()
def update_task(task_id):
    claims  = get_jwt()
    user_id = get_jwt_identity()
    task    = Task.query.filter_by(task_id=task_id, client_id=claims["client_id"]).first_or_404()

    data = request.get_json(silent=True) or {}

    if "title" in data and data["title"].strip():
        task.title = data["title"].strip()
    if "description" in data:
        task.description = data["description"]
    if "priority" in data and data["priority"] in ("critical", "high", "medium", "low"):
        task.priority = data["priority"]
    if "status" in data and data["status"] in ("todo", "in_progress", "blocked", "done", "cancelled"):
        task.status = data["status"]
    if "due_date" in data:
        task.due_date = _parse_date(data["due_date"])

    db.session.commit()
    return jsonify({"task": _task_dict(task)})


@tasks_bp.put("/<task_id>/assign")
@jwt_required()
def assign_task(task_id):
    claims = get_jwt()
    if claims.get("role") not in ("admin", "techlead"):
        return jsonify({"error": "Only Engineering Leads and Admins can assign tasks"}), 403

    task = Task.query.filter_by(task_id=task_id, client_id=claims["client_id"]).first_or_404()
    data = request.get_json(silent=True) or {}
    task.assigned_to = data.get("assigned_to")  # None to unassign
    db.session.commit()
    return jsonify({"task": _task_dict(task)})


@tasks_bp.post("/<task_id>/notes")
@jwt_required()
def add_note(task_id):
    claims  = get_jwt()
    user_id = get_jwt_identity()
    task    = Task.query.filter_by(task_id=task_id, client_id=claims["client_id"]).first_or_404()

    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    if not text:
        return jsonify({"error": "text is required"}), 400

    notes = list(task.notes_json or [])
    notes.append({
        "user":      claims.get("full_name", "Unknown"),
        "user_id":   user_id,
        "ts":        datetime.utcnow().isoformat(),
        "text":      text,
    })
    task.notes_json = notes
    db.session.commit()
    return jsonify({"notes": notes}), 201


@tasks_bp.delete("/<task_id>")
@jwt_required()
def delete_task(task_id):
    claims  = get_jwt()
    user_id = get_jwt_identity()
    task    = Task.query.filter_by(task_id=task_id, client_id=claims["client_id"]).first_or_404()

    if claims.get("role") != "admin" and task.created_by != user_id:
        return jsonify({"error": "Not authorized to delete this task"}), 403

    task.status = "cancelled"
    db.session.commit()
    return jsonify({"success": True})


def _parse_date(val):
    if not val:
        return None
    try:
        from datetime import date
        return date.fromisoformat(str(val))
    except Exception:
        return None
