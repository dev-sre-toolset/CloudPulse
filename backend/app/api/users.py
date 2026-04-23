"""User management API (Admin only)."""
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt

from ..extensions import db
from ..models import User, Client

users_bp = Blueprint("users", __name__)

_VALID_ROLES = ("executive", "techlead", "devops")
_ROLE_PRIORITY = {"devops": 1, "techlead": 2, "executive": 3}


def _require_admin():
    claims = get_jwt()
    if not claims.get("is_admin") and claims.get("role") != "admin":
        return jsonify({"error": "Admin access required"}), 403
    return None


def _lowest_role(roles: list) -> str:
    ui = [r for r in roles if r in _ROLE_PRIORITY]
    return min(ui, key=lambda r: _ROLE_PRIORITY[r]) if ui else "devops"


def _user_dict(u: User) -> dict:
    roles = [r for r in (u.roles_json or []) if r in _ROLE_PRIORITY]
    return {
        "user_id":    u.user_id,
        "email":      u.email,
        "full_name":  u.full_name,
        "role":       u.role,
        "roles":      roles,
        "is_admin":   u.role == "admin",
        "status":     getattr(u, "status", "active"),
        "is_active":  u.is_active,
        "last_login": u.last_login.isoformat() if u.last_login else None,
        "created_at": u.created_at.isoformat(),
    }


# ── List active users ─────────────────────────────────────────────────────────

@users_bp.get("/")
@jwt_required()
def list_users():
    err = _require_admin()
    if err: return err
    claims = get_jwt()
    users = (
        User.query
        .filter_by(client_id=claims["client_id"])
        .filter(User.status != "pending")
        .order_by(User.created_at)
        .all()
    )
    return jsonify({"users": [_user_dict(u) for u in users]})


# ── Pending approval queue ────────────────────────────────────────────────────

@users_bp.get("/pending")
@jwt_required()
def list_pending():
    err = _require_admin()
    if err: return err
    claims = get_jwt()
    pending = (
        User.query
        .filter_by(client_id=claims["client_id"], status="pending")
        .order_by(User.created_at)
        .all()
    )
    return jsonify({"users": [_user_dict(u) for u in pending]})


# ── Approve a pending user + assign roles ─────────────────────────────────────

@users_bp.post("/<user_id>/approve")
@jwt_required()
def approve_user(user_id):
    err = _require_admin()
    if err: return err
    claims = get_jwt()
    user = User.query.filter_by(user_id=user_id, client_id=claims["client_id"]).first_or_404()

    data  = request.get_json(silent=True) or {}
    roles = [r for r in data.get("roles", ["devops"]) if r in _VALID_ROLES]
    if not roles:
        return jsonify({"error": "At least one valid role required"}), 400

    user.roles_json = roles
    user.role       = _lowest_role(roles)   # login landing role
    user.status     = "active"
    user.is_active  = True
    db.session.commit()
    return jsonify({"user": _user_dict(user)})


# ── Reject / remove a pending user ───────────────────────────────────────────

@users_bp.post("/<user_id>/reject")
@jwt_required()
def reject_user(user_id):
    err = _require_admin()
    if err: return err
    claims = get_jwt()
    user = User.query.filter_by(user_id=user_id, client_id=claims["client_id"]).first_or_404()
    db.session.delete(user)
    db.session.commit()
    return jsonify({"success": True})


# ── Update active user (roles, name, status) ──────────────────────────────────

@users_bp.put("/<user_id>")
@jwt_required()
def update_user(user_id):
    err = _require_admin()
    if err: return err
    claims = get_jwt()
    user = User.query.filter_by(user_id=user_id, client_id=claims["client_id"]).first_or_404()

    data = request.get_json(silent=True) or {}

    # Update assignable roles
    if "roles" in data:
        roles = [r for r in data["roles"] if r in _VALID_ROLES]
        user.roles_json = roles
        if roles:
            user.role = _lowest_role(roles)

    # Legacy single-role update (keep backward compat)
    if "role" in data and data["role"] in ("admin", *_VALID_ROLES):
        user.role = data["role"]

    if "is_active" in data:
        active = bool(data["is_active"])
        user.is_active = active
        user.status    = "active" if active else "inactive"
    if "full_name" in data and data["full_name"].strip():
        user.full_name = data["full_name"].strip()

    db.session.commit()
    return jsonify({"user": _user_dict(user)})


# ── Soft-delete ───────────────────────────────────────────────────────────────

@users_bp.delete("/<user_id>")
@jwt_required()
def delete_user(user_id):
    err = _require_admin()
    if err: return err
    claims = get_jwt()
    user = User.query.filter_by(user_id=user_id, client_id=claims["client_id"]).first_or_404()
    user.is_active = False
    user.status    = "inactive"
    db.session.commit()
    return jsonify({"success": True})


# ── Settings: product name ────────────────────────────────────────────────────

@users_bp.get("/settings")
def get_settings():
    """Public — returns app name for branding."""
    from ..config import Config
    client = db.session.get(Client, Config.DEFAULT_CLIENT_ID)
    return jsonify({"app_name": client.client_name if client else "CCO Platform"})


@users_bp.put("/settings")
@jwt_required()
def update_settings():
    err = _require_admin()
    if err: return err
    from ..config import Config
    data = request.get_json(silent=True) or {}
    client = db.session.get(Client, Config.DEFAULT_CLIENT_ID)
    if client and data.get("app_name", "").strip():
        client.client_name = data["app_name"].strip()
        db.session.commit()
    return jsonify({"app_name": client.client_name if client else "CCO Platform"})
