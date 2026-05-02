"""Auth blueprint — registration, login, invite, JWT, setup status."""
import secrets
from datetime import datetime, timedelta

from flask import Blueprint, jsonify, request, current_app
from flask_jwt_extended import create_access_token, jwt_required, get_jwt_identity, get_jwt

from ..extensions import db
from ..models import Client, User

auth_bp = Blueprint("auth", __name__)

CLIENT_ID = "00000000-0000-0000-0000-000000000001"

# Role priority: lowest number = most operational = default landing role
_ROLE_PRIORITY = {"devops": 1, "techlead": 2, "executive": 3}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _hash_password(password: str) -> str:
    from werkzeug.security import generate_password_hash
    return generate_password_hash(password)


def _check_password(password: str, hashed: str) -> bool:
    from werkzeug.security import check_password_hash
    return check_password_hash(hashed, password)


def _active_role(user: User) -> str:
    """Lowest-priority UI role from roles_json; fallback to stored role."""
    ui_roles = [r for r in (user.roles_json or []) if r in _ROLE_PRIORITY]
    if ui_roles:
        return min(ui_roles, key=lambda r: _ROLE_PRIORITY[r])
    return user.role


def _user_token(user: User) -> str:
    roles = [r for r in (user.roles_json or []) if r in _ROLE_PRIORITY]
    return create_access_token(
        identity=user.user_id,
        additional_claims={
            "role":      _active_role(user),
            "roles":     roles if roles else [user.role],
            "is_admin":  user.role == "admin",
            "client_id": user.client_id,
            "full_name": user.full_name,
            "email":     user.email,
        },
    )


def _user_dict(user: User) -> dict:
    roles = [r for r in (user.roles_json or []) if r in _ROLE_PRIORITY]
    return {
        "user_id":   user.user_id,
        "email":     user.email,
        "full_name": user.full_name,
        "role":      _active_role(user),
        "roles":     roles if roles else [user.role],
        "is_admin":  user.role == "admin",
        "client_id": user.client_id,
        "is_active": user.is_active,
        "status":    getattr(user, "status", "active"),
    }


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@auth_bp.get("/setup-status")
def setup_status():
    """Public: returns whether the first-run setup has been completed by a real user."""
    client = db.session.get(Client, CLIENT_ID)
    # Only 'setup_complete' means a human ran Setup — 'active' is the demo seed default
    setup_done = (
        client is not None
        and client.onboard_status == "setup_complete"
    )
    app_name = client.client_name if client else "CloudPulse"
    return jsonify({"setup_complete": setup_done, "app_name": app_name})

@auth_bp.post("/register")
def register():
    """
    First call: creates the org + admin user → immediate login.
    Subsequent calls: creates a pending user → waits for admin approval.

    The applicant may pick a `requested_role` (executive / techlead / devops)
    so the admin knows what access to grant on approval. `admin` cannot be
    self-requested — existing admins must grant it explicitly.
    """
    data         = request.get_json(silent=True) or {}
    app_name     = (data.get("app_name") or data.get("company_name") or "CloudPulse").strip()
    full_name    = (data.get("full_name") or "").strip()
    email        = (data.get("email") or "").strip().lower()
    password     = data.get("password", "")
    requested_role = (data.get("requested_role") or "").strip().lower()

    if not all([full_name, email, password]):
        return jsonify({"error": "full_name, email and password are required"}), 400
    if len(password) < 8:
        return jsonify({"error": "Password must be at least 8 characters"}), 400
    if requested_role and requested_role not in ("executive", "techlead", "devops"):
        return jsonify({"error": "requested_role must be executive, techlead or devops"}), 400
    if User.query.filter_by(email=email).first():
        return jsonify({"error": "Email already registered"}), 409

    # ── First user: setup not yet done by a real user ─────────────────────────
    client = db.session.get(Client, CLIENT_ID)
    # Belt-and-braces: only treat this as first-run if BOTH the tenant flag
    # says so AND there is no existing admin. Prevents brand-new signups from
    # silently promoting themselves when the demo seed has already created
    # admin@scaletech.xyz but didn't flip onboard_status.
    existing_admin = User.query.filter_by(client_id=CLIENT_ID, role="admin").first()
    is_first = (
        (client is None or client.onboard_status != "setup_complete")
        and existing_admin is None
    )

    if is_first:
        if not client:
            client = Client(
                client_id=CLIENT_ID,
                client_name=app_name,
                cloud_provider="GCP",
                onboard_status="setup_complete",
            )
            db.session.add(client)
        else:
            client.client_name    = app_name
            client.onboard_status = "setup_complete"

        user = User(
            client_id=CLIENT_ID,
            email=email,
            password_hash=_hash_password(password),
            full_name=full_name,
            role="admin",
            roles_json=[],
            status="active",
            is_active=True,
        )
        db.session.add(user)
        db.session.commit()
        return jsonify({
            "access_token": _user_token(user),
            "user": _user_dict(user),
            "status": "active",
        }), 201

    # ── Subsequent users: pending approval, with applicant-picked role hint ──
    pending_role = requested_role or "devops"
    user = User(
        client_id=CLIENT_ID,
        email=email,
        password_hash=_hash_password(password),
        full_name=full_name,
        role=pending_role,                # displayed as the requested role
        roles_json=[pending_role],        # pre-populates the admin approval UI
        status="pending",
        is_active=False,
    )
    db.session.add(user)
    db.session.commit()
    return jsonify({
        "status": "pending",
        "requested_role": pending_role,
        "message": "Your account is awaiting admin approval. You'll be able to log in once approved.",
    }), 202


@auth_bp.post("/login")
def login():
    """Email + password login. Blocked for pending/inactive accounts."""
    data     = request.get_json(silent=True) or {}
    email    = (data.get("email") or "").strip().lower()
    password = data.get("password", "")

    user = User.query.filter_by(email=email).first()
    if not user or not _check_password(password, user.password_hash):
        return jsonify({"error": "Invalid email or password"}), 401

    user_status = getattr(user, "status", "active")
    if user_status == "pending":
        return jsonify({
            "error": "Your account is pending admin approval.",
            "status": "pending",
        }), 403
    if user_status == "inactive" or not user.is_active:
        return jsonify({"error": "Your account has been deactivated."}), 403

    user.last_login = datetime.utcnow()
    db.session.commit()

    return jsonify({"access_token": _user_token(user), "user": _user_dict(user)})


@auth_bp.post("/invite")
@jwt_required()
def invite_user():
    """Admin creates a pending user invite."""
    claims = get_jwt()
    if claims.get("role") not in ("admin",):
        return jsonify({"error": "Admin only"}), 403

    data      = request.get_json(silent=True) or {}
    email     = (data.get("email") or "").strip().lower()
    role      = data.get("role", "devops")
    full_name = (data.get("full_name") or "").strip()

    if not email or role not in ("admin", "executive", "techlead", "devops"):
        return jsonify({"error": "email and valid role required"}), 400
    if User.query.filter_by(email=email).first():
        return jsonify({"error": "Email already exists"}), 409

    token   = secrets.token_urlsafe(32)
    expires = datetime.utcnow() + timedelta(days=7)

    user = User(
        client_id=claims["client_id"],
        email=email,
        password_hash="",  # not set until invite accepted
        full_name=full_name or email.split("@")[0],
        role=role,
        is_active=False,
        invited_by=get_jwt_identity(),
        invite_token=token,
        invite_expires=expires,
    )
    db.session.add(user)
    db.session.commit()

    return jsonify({
        "invite_token": token,
        "invite_url":   f"/accept-invite/{token}",
        "user":         _user_dict(user),
    }), 201


@auth_bp.post("/accept-invite")
def accept_invite():
    """Accept an invite and set password."""
    data      = request.get_json(silent=True) or {}
    token     = data.get("invite_token", "")
    password  = data.get("password", "")
    full_name = (data.get("full_name") or "").strip()

    if not token or len(password) < 8:
        return jsonify({"error": "invite_token and password (≥8 chars) required"}), 400

    user = User.query.filter_by(invite_token=token, is_active=False).first()
    if not user:
        return jsonify({"error": "Invalid or expired invite token"}), 404
    if user.invite_expires and user.invite_expires < datetime.utcnow():
        return jsonify({"error": "Invite token has expired"}), 410

    user.password_hash = _hash_password(password)
    user.is_active     = True
    user.invite_token  = None
    user.invite_expires = None
    if full_name:
        user.full_name = full_name
    user.last_login = datetime.utcnow()
    db.session.commit()

    return jsonify({"access_token": _user_token(user), "user": _user_dict(user)})


@auth_bp.get("/me")
@jwt_required()
def me():
    """Return current user profile."""
    user_id = get_jwt_identity()
    user = User.query.get(user_id)
    if not user:
        return jsonify({"error": "User not found"}), 404
    return jsonify({"user": _user_dict(user)})


@auth_bp.post("/demo")
def demo_login():
    """Issue a demo token (only in DEBUG mode)."""
    if not current_app.config.get("DEBUG", False):
        return jsonify({"error": "Demo login disabled in production"}), 403

    DEMO_MAP = {
        "executive": "cfo@scaletech.xyz",
        "techlead":  "englead@scaletech.xyz",
        "devops":    "devops1@scaletech.xyz",
        "admin":     "admin@scaletech.xyz",
    }
    data   = request.get_json(silent=True) or {}
    persona = data.get("persona", "executive")
    email   = DEMO_MAP.get(persona, DEMO_MAP["executive"])

    user = User.query.filter_by(email=email).first()
    if not user:
        # Fallback: issue a synthetic token for demo without a real DB user
        token = create_access_token(
            identity=f"demo-{persona}",
            additional_claims={
                "role":      persona,
                "client_id": CLIENT_ID,
                "full_name": persona.title(),
                "email":     email,
            },
        )
        return jsonify({
            "access_token": token,
            "user": {"user_id": f"demo-{persona}", "email": email,
                     "full_name": persona.title(), "role": persona,
                     "client_id": CLIENT_ID, "is_active": True},
        })

    user.last_login = datetime.utcnow()
    db.session.commit()
    return jsonify({"access_token": _user_token(user), "user": _user_dict(user)})
