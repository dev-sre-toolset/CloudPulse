"""Seed demo users on first startup."""
from datetime import datetime
from werkzeug.security import generate_password_hash

DEFAULT_CLIENT_ID = "00000000-0000-0000-0000-000000000001"

DEMO_USERS = [
    {"email": "admin@scaletech.xyz",    "full_name": "Alex Admin",         "role": "admin"},
    {"email": "cfo@scaletech.xyz",      "full_name": "Jordan CFO",         "role": "executive"},
    {"email": "englead@scaletech.xyz",  "full_name": "Sam Engineering Lead","role": "techlead"},
    {"email": "devops1@scaletech.xyz",  "full_name": "Devon Ops",          "role": "devops"},
]

DEMO_PASSWORD = "demo1234"


def seed_demo_users(db, User, Client):
    """Insert demo users if they don't exist yet."""
    client = Client.query.get(DEFAULT_CLIENT_ID)
    if not client:
        return  # client not seeded yet, skip

    for u in DEMO_USERS:
        if not User.query.filter_by(email=u["email"]).first():
            user = User(
                client_id=DEFAULT_CLIENT_ID,
                email=u["email"],
                password_hash=generate_password_hash(DEMO_PASSWORD),
                full_name=u["full_name"],
                role=u["role"],
                is_active=True,
            )
            db.session.add(user)
    # Mark the tenant as "setup_complete" so /register stops treating new
    # signups as the first-ever user (which would grant them admin).
    if client.onboard_status != "setup_complete":
        client.onboard_status = "setup_complete"
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
