"""Seed demo users and cloud accounts on first startup."""
from datetime import datetime
from werkzeug.security import generate_password_hash
from sqlalchemy import text

DEFAULT_CLIENT_ID = "00000000-0000-0000-0000-000000000001"

DEMO_USERS = [
    {"email": "admin@scaletech.xyz",    "full_name": "Alex Admin",         "role": "admin"},
    {"email": "cfo@scaletech.xyz",      "full_name": "Jordan CFO",         "role": "executive"},
    {"email": "englead@scaletech.xyz",  "full_name": "Sam Engineering Lead","role": "techlead"},
    {"email": "devops1@scaletech.xyz",  "full_name": "Devon Ops",          "role": "devops"},
]

DEMO_PASSWORD = "demo1234"

# Three demo GCP accounts. account_id values match db/init.sql so fresh and
# existing volumes converge on the same ids. The prod account is the one
# pre-existing (single-tenant) data is backfilled onto.
PROD_ACCOUNT_ID = "00000000-0000-0000-0000-0000000000a1"
DEMO_ACCOUNTS = [
    {"account_id": PROD_ACCOUNT_ID,
     "display_name": "ScaleTech Prod", "gcp_project_id": "scaletech-prod",
     "billing_account_id": "01A2B3-SCALETECH"},
    {"account_id": "00000000-0000-0000-0000-0000000000a2",
     "display_name": "ScaleTech Staging", "gcp_project_id": "scaletech-staging",
     "billing_account_id": "01A2B3-SCALESTG"},
    {"account_id": "00000000-0000-0000-0000-0000000000a3",
     "display_name": "NovaForge Prod", "gcp_project_id": "novaforge-prod",
     "billing_account_id": "01A2B3-NOVAFORGE"},
]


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


def seed_cloud_accounts(db, CloudAccount):
    """Insert the 3 demo cloud accounts and backfill account_id on any
    pre-existing single-tenant data rows so older volumes light up too."""
    created = False
    for a in DEMO_ACCOUNTS:
        if not db.session.get(CloudAccount, a["account_id"]):
            db.session.add(CloudAccount(
                account_id=a["account_id"],
                client_id=DEFAULT_CLIENT_ID,
                display_name=a["display_name"],
                gcp_project_id=a["gcp_project_id"],
                billing_account_id=a["billing_account_id"],
                service_account_json={},
                status="active",
            ))
            created = True
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        return

    # One-time backfill: any data ingested before multi-account had a NULL
    # account_id — attribute it to the prod account so dashboards aren't empty
    # when filtering. The next ingest cycle re-stamps everything correctly.
    if created:
        for tbl in ("resources", "billing_data", "security_checks",
                    "recommendations", "optimization_events", "ingestion_log"):
            try:
                db.session.execute(text(
                    f"UPDATE {tbl} SET account_id = :aid "
                    f"WHERE client_id = :cid AND account_id IS NULL"
                ), {"aid": PROD_ACCOUNT_ID, "cid": DEFAULT_CLIENT_ID})
            except Exception:
                db.session.rollback()
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
