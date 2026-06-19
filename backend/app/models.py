"""SQLAlchemy ORM models."""
import uuid
from datetime import datetime
from sqlalchemy.dialects.postgresql import UUID
from .extensions import db


def _uuid():
    return str(uuid.uuid4())


class Client(db.Model):
    """The tenant / organization. Owns users and one or more CloudAccounts."""
    __tablename__ = "clients"
    client_id      = db.Column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    client_name    = db.Column(db.String(255), nullable=False)
    cloud_provider = db.Column(db.String(50), default="GCP")
    gcp_project_id = db.Column(db.String(255))
    gcp_secret_id  = db.Column(db.String(255))
    onboard_status = db.Column(db.String(50), default="pending")
    created_at     = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at     = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class CloudAccount(db.Model):
    """A single GCP project attached to an organization.

    Each account carries its own service-account JSON (pasted by an admin at
    onboarding) and maps to one GCP project. All ingested data rows are stamped
    with both ``client_id`` (the org) and ``account_id`` so dashboards can either
    filter to a single account or aggregate across every account in the org.
    """
    __tablename__ = "cloud_accounts"
    account_id           = db.Column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    client_id            = db.Column(UUID(as_uuid=False), db.ForeignKey("clients.client_id"), nullable=False)
    display_name         = db.Column(db.String(255), nullable=False)        # "ScaleTech Prod"
    gcp_project_id       = db.Column(db.String(255), nullable=False)        # "scaletech-prod"
    billing_account_id   = db.Column(db.String(255))                        # optional override
    service_account_json = db.Column(db.JSON, default=dict)                 # pasted creds (plaintext)
    status               = db.Column(db.String(50), default="active")       # active | ingesting | error | disabled
    created_at           = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at           = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint("client_id", "gcp_project_id", name="uq_account_project"),
    )


class Resource(db.Model):
    __tablename__ = "resources"
    resource_id       = db.Column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    client_id         = db.Column(UUID(as_uuid=False), db.ForeignKey("clients.client_id"), nullable=False)
    account_id        = db.Column(UUID(as_uuid=False), db.ForeignKey("cloud_accounts.account_id"), nullable=True)
    resource_type     = db.Column(db.String(100), nullable=False)
    resource_name     = db.Column(db.String(255), nullable=False)
    region            = db.Column(db.String(100))
    tags_json         = db.Column(db.JSON, default=dict)
    raw_metadata_json = db.Column(db.JSON, default=dict)
    status            = db.Column(db.String(50), default="RUNNING")
    last_ingest_ts    = db.Column(db.DateTime, default=datetime.utcnow)
    created_at        = db.Column(db.DateTime, default=datetime.utcnow)


class BillingData(db.Model):
    __tablename__ = "billing_data"
    billing_id  = db.Column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    client_id   = db.Column(UUID(as_uuid=False), db.ForeignKey("clients.client_id"), nullable=False)
    account_id  = db.Column(UUID(as_uuid=False), db.ForeignKey("cloud_accounts.account_id"), nullable=True)
    date_day    = db.Column(db.Date, nullable=False)
    total_cost  = db.Column(db.Numeric(12, 4), default=0)
    cost_type   = db.Column(db.String(100), nullable=False)
    resource_id = db.Column(UUID(as_uuid=False), db.ForeignKey("resources.resource_id"), nullable=True)
    region      = db.Column(db.String(100))
    game_title  = db.Column(db.String(255))
    currency    = db.Column(db.String(3), default="USD")
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)


class Recommendation(db.Model):
    __tablename__ = "recommendations"
    rec_id                  = db.Column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    client_id               = db.Column(UUID(as_uuid=False), db.ForeignKey("clients.client_id"), nullable=False)
    account_id              = db.Column(UUID(as_uuid=False), db.ForeignKey("cloud_accounts.account_id"), nullable=True)
    resource_id             = db.Column(UUID(as_uuid=False), db.ForeignKey("resources.resource_id"), nullable=True)
    agent_source            = db.Column(db.String(50), nullable=False)
    persona                 = db.Column(db.String(50), nullable=False)
    severity                = db.Column(db.String(20), default="medium")
    category                = db.Column(db.String(50), default="other", nullable=False)
    subcategory             = db.Column(db.String(100), nullable=True)
    title                   = db.Column(db.String(500), nullable=False)
    description_md          = db.Column(db.Text)
    remediation_steps_json  = db.Column(db.JSON, default=list)
    potential_savings       = db.Column(db.Numeric(12, 4), default=0)
    status                  = db.Column(db.String(20), default="new")
    created_at              = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at              = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class SecurityCheck(db.Model):
    __tablename__ = "security_checks"
    check_id           = db.Column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    client_id          = db.Column(UUID(as_uuid=False), db.ForeignKey("clients.client_id"), nullable=False)
    account_id         = db.Column(UUID(as_uuid=False), db.ForeignKey("cloud_accounts.account_id"), nullable=True)
    resource_id        = db.Column(UUID(as_uuid=False), db.ForeignKey("resources.resource_id"), nullable=True)
    check_standard     = db.Column(db.String(100), default="CIS")
    check_id_external  = db.Column(db.String(100))
    check_title        = db.Column(db.String(500))
    status             = db.Column(db.String(10), default="FAIL")
    severity           = db.Column(db.String(20), default="medium")
    finding_details    = db.Column(db.Text)
    remediation_link   = db.Column(db.String(1000))
    checked_at         = db.Column(db.DateTime, default=datetime.utcnow)
    created_at         = db.Column(db.DateTime, default=datetime.utcnow)


class Query(db.Model):
    __tablename__ = "queries"
    query_id           = db.Column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    client_id          = db.Column(UUID(as_uuid=False), db.ForeignKey("clients.client_id"), nullable=False)
    user_persona       = db.Column(db.String(50), nullable=False)
    query_text         = db.Column(db.Text, nullable=False)
    ai_response_text   = db.Column(db.Text)
    response_data_json = db.Column(db.JSON, default=dict)
    status             = db.Column(db.String(20), default="pending")
    error_message      = db.Column(db.Text)
    created_at         = db.Column(db.DateTime, default=datetime.utcnow)
    completed_at       = db.Column(db.DateTime)


class IngestionLog(db.Model):
    __tablename__ = "ingestion_log"
    log_id          = db.Column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    client_id       = db.Column(UUID(as_uuid=False), db.ForeignKey("clients.client_id"), nullable=False)
    account_id      = db.Column(UUID(as_uuid=False), db.ForeignKey("cloud_accounts.account_id"), nullable=True)
    task_type       = db.Column(db.String(100), nullable=False)
    status          = db.Column(db.String(20), default="running")
    records_fetched = db.Column(db.Integer, default=0)
    error_message   = db.Column(db.Text)
    started_at      = db.Column(db.DateTime, default=datetime.utcnow)
    finished_at     = db.Column(db.DateTime)


class MonitoringMetric(db.Model):
    __tablename__ = "monitoring_metrics"
    metric_id   = db.Column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    client_id   = db.Column(UUID(as_uuid=False), db.ForeignKey("clients.client_id"), nullable=False)
    resource_id = db.Column(UUID(as_uuid=False), db.ForeignKey("resources.resource_id"), nullable=True)
    metric_type = db.Column(db.String(100), nullable=False)
    value       = db.Column(db.Numeric(10, 4))
    unit        = db.Column(db.String(50))
    recorded_at = db.Column(db.DateTime, nullable=False)
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)


class User(db.Model):
    __tablename__ = "users"
    user_id        = db.Column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    client_id      = db.Column(UUID(as_uuid=False), db.ForeignKey("clients.client_id"), nullable=False)
    email          = db.Column(db.String(255), nullable=False, unique=True)
    password_hash  = db.Column(db.String(512), nullable=False)
    full_name      = db.Column(db.String(255), nullable=False)
    role           = db.Column(db.String(20), nullable=False, default="devops")  # active/login role
    roles_json     = db.Column(db.JSON, default=list)   # all assigned roles e.g. ["techlead","devops"]
    status         = db.Column(db.String(20), default="active")  # pending | active | inactive
    is_active      = db.Column(db.Boolean, default=True)
    invited_by     = db.Column(UUID(as_uuid=False), db.ForeignKey("users.user_id"), nullable=True)
    invite_token   = db.Column(db.String(128), nullable=True)
    invite_expires = db.Column(db.DateTime, nullable=True)
    last_login     = db.Column(db.DateTime, nullable=True)
    created_at     = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at     = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Task(db.Model):
    __tablename__ = "tasks"
    task_id                    = db.Column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    client_id                  = db.Column(UUID(as_uuid=False), db.ForeignKey("clients.client_id"), nullable=False)
    title                      = db.Column(db.String(500), nullable=False)
    description                = db.Column(db.Text)
    status                     = db.Column(db.String(20), default="todo")
    priority                   = db.Column(db.String(20), default="medium")
    created_by                 = db.Column(UUID(as_uuid=False), db.ForeignKey("users.user_id"), nullable=False)
    assigned_to                = db.Column(UUID(as_uuid=False), db.ForeignKey("users.user_id"), nullable=True)
    due_date                   = db.Column(db.Date, nullable=True)
    related_resource_id        = db.Column(UUID(as_uuid=False), db.ForeignKey("resources.resource_id"), nullable=True)
    related_recommendation_id  = db.Column(UUID(as_uuid=False), db.ForeignKey("recommendations.rec_id"), nullable=True)
    notes_json                 = db.Column(db.JSON, default=list)
    created_at                 = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at                 = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    creator  = db.relationship("User", foreign_keys=[created_by],  lazy="joined")
    assignee = db.relationship("User", foreign_keys=[assigned_to], lazy="joined")


class OptimizationEvent(db.Model):
    """Audit row for any cloud-state change worth tracking on the MoM panel.

    Two flavours:
      * `kind` containing 'saving' or *_downgraded / *_scaled_down / orphan_*
        → counts as realised optimisation savings (negative cost contribution).
      * `kind` containing 'provisioned' / 'instance_started'
        → counts as new infrastructure cost (positive cost contribution).

    Sourced from the mock-gcp /admin/mutations log; in production this is
    where you'd write rows whenever a recommendation moves to 'implemented'
    or whenever the cloud asset feed reports a new resource.
    """
    __tablename__ = "optimization_events"
    event_id        = db.Column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    client_id       = db.Column(UUID(as_uuid=False), db.ForeignKey("clients.client_id"), nullable=False)
    account_id      = db.Column(UUID(as_uuid=False), db.ForeignKey("cloud_accounts.account_id"), nullable=True)
    occurred_at     = db.Column(db.DateTime, nullable=False)
    kind            = db.Column(db.String(50), nullable=False)   # e.g. instance_provisioned, gke_pool_scaled_down
    category        = db.Column(db.String(50))                   # compute, cache, kubernetes, storage, ...
    resource_name   = db.Column(db.String(255))
    region          = db.Column(db.String(100))
    monthly_cost    = db.Column(db.Numeric(12, 4), default=0)    # > 0 for new infra
    monthly_saving  = db.Column(db.Numeric(12, 4), default=0)    # > 0 for optimisation
    payload_json    = db.Column(db.JSON, default=dict)
    created_at      = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (
        db.Index("idx_optevent_client_when", "client_id", "occurred_at"),
        db.UniqueConstraint("client_id", "occurred_at", "kind", "resource_name",
                             name="uq_optevent_dedupe"),
    )
