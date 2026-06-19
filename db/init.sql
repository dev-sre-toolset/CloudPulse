-- ============================================================
-- CCO Platform — PostgreSQL Schema
-- ============================================================

-- Enable UUID support
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ─── Clients ──────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS clients (
    client_id       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_name     VARCHAR(255) NOT NULL,
    cloud_provider  VARCHAR(50)  NOT NULL DEFAULT 'GCP',
    gcp_project_id  VARCHAR(255),
    gcp_secret_id   VARCHAR(255),  -- reference to Secret Manager (or local env)
    onboard_status  VARCHAR(50)  NOT NULL DEFAULT 'pending'
                    CHECK (onboard_status IN ('pending','ingesting','active','setup_complete','error')),
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

-- Default demo client
INSERT INTO clients (client_id, client_name, cloud_provider, gcp_project_id, onboard_status)
VALUES (
    '00000000-0000-0000-0000-000000000001',
    'ScaleTech',
    'GCP',
    'scaletech-prod',
    'active'
) ON CONFLICT DO NOTHING;

-- ─── Cloud Accounts ────────────────────────────────────────────────────────────
-- One GCP project per row, each with its own service-account JSON. Belongs to a
-- client (the organization). Ingested data rows carry account_id so dashboards
-- can filter to one account or aggregate across all of them.
CREATE TABLE IF NOT EXISTS cloud_accounts (
    account_id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id             UUID NOT NULL REFERENCES clients(client_id) ON DELETE CASCADE,
    display_name          VARCHAR(255) NOT NULL,
    gcp_project_id        VARCHAR(255) NOT NULL,
    billing_account_id    VARCHAR(255),
    service_account_json  JSONB DEFAULT '{}',
    status                VARCHAR(50) NOT NULL DEFAULT 'active'
                          CHECK (status IN ('active','ingesting','error','disabled')),
    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (client_id, gcp_project_id)
);

CREATE INDEX IF NOT EXISTS idx_accounts_client ON cloud_accounts(client_id);

-- Three demo accounts so the multi-account selector is populated out of the box.
INSERT INTO cloud_accounts (account_id, client_id, display_name, gcp_project_id, billing_account_id, status)
VALUES
    ('00000000-0000-0000-0000-0000000000a1', '00000000-0000-0000-0000-000000000001',
     'ScaleTech Prod',    'scaletech-prod',    '01A2B3-SCALETECH', 'active'),
    ('00000000-0000-0000-0000-0000000000a2', '00000000-0000-0000-0000-000000000001',
     'ScaleTech Staging', 'scaletech-staging', '01A2B3-SCALESTG',  'active'),
    ('00000000-0000-0000-0000-0000000000a3', '00000000-0000-0000-0000-000000000001',
     'NovaForge Prod',    'novaforge-prod',    '01A2B3-NOVAFORGE', 'active')
ON CONFLICT DO NOTHING;

-- ─── Resources ───────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS resources (
    resource_id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id           UUID NOT NULL REFERENCES clients(client_id) ON DELETE CASCADE,
    account_id          UUID REFERENCES cloud_accounts(account_id) ON DELETE CASCADE,
    resource_type       VARCHAR(100) NOT NULL,  -- compute.instance, gke.cluster, sql.instance, etc.
    resource_name       VARCHAR(255) NOT NULL,
    region              VARCHAR(100),
    tags_json           JSONB        DEFAULT '{}',
    raw_metadata_json   JSONB        DEFAULT '{}',
    status              VARCHAR(50)  DEFAULT 'RUNNING',
    last_ingest_ts      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_resources_client   ON resources(client_id);
CREATE INDEX IF NOT EXISTS idx_resources_type     ON resources(resource_type);
CREATE INDEX IF NOT EXISTS idx_resources_region   ON resources(region);

-- ─── Billing Data ────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS billing_data (
    billing_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id       UUID NOT NULL REFERENCES clients(client_id) ON DELETE CASCADE,
    account_id      UUID REFERENCES cloud_accounts(account_id) ON DELETE CASCADE,
    date_day        DATE NOT NULL,
    total_cost      NUMERIC(12,4) NOT NULL DEFAULT 0,
    cost_type       VARCHAR(100) NOT NULL,  -- compute, network, storage, gpu, database
    resource_id     UUID REFERENCES resources(resource_id) ON DELETE SET NULL,
    region          VARCHAR(100),
    game_title      VARCHAR(255),
    currency        CHAR(3) DEFAULT 'USD',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_billing_client_date ON billing_data(client_id, date_day);
CREATE INDEX IF NOT EXISTS idx_billing_cost_type   ON billing_data(cost_type);

-- ─── Recommendations ────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS recommendations (
    rec_id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id           UUID NOT NULL REFERENCES clients(client_id) ON DELETE CASCADE,
    account_id          UUID REFERENCES cloud_accounts(account_id) ON DELETE CASCADE,
    resource_id         UUID REFERENCES resources(resource_id) ON DELETE SET NULL,
    agent_source        VARCHAR(50) NOT NULL CHECK (agent_source IN ('CCOA','SCA','IIAA','LMAA')),
    persona             VARCHAR(50) NOT NULL CHECK (persona IN ('executive','techlead','devops','all')),
    severity            VARCHAR(20) NOT NULL DEFAULT 'medium'
                        CHECK (severity IN ('critical','high','medium','low','info')),
    category            VARCHAR(50) NOT NULL DEFAULT 'other'
                        CHECK (category IN (
                            'managed_scaling','instance_optimization','storage_management',
                            'network_optimization','commitment','automation',
                            'observability','security','other')),
    subcategory         VARCHAR(100),
    title               VARCHAR(500) NOT NULL,
    description_md      TEXT,
    remediation_steps_json JSONB DEFAULT '[]',
    potential_savings   NUMERIC(12,4) DEFAULT 0,
    status              VARCHAR(20) NOT NULL DEFAULT 'new'
                        CHECK (status IN ('new','in_progress','deferred','implemented','dismissed')),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_rec_client    ON recommendations(client_id);
CREATE INDEX IF NOT EXISTS idx_rec_persona   ON recommendations(persona);
CREATE INDEX IF NOT EXISTS idx_rec_status    ON recommendations(status);
CREATE INDEX IF NOT EXISTS idx_rec_severity  ON recommendations(severity);
CREATE INDEX IF NOT EXISTS idx_rec_category  ON recommendations(client_id, category);

-- ─── Security Checks ────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS security_checks (
    check_id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id           UUID NOT NULL REFERENCES clients(client_id) ON DELETE CASCADE,
    account_id          UUID REFERENCES cloud_accounts(account_id) ON DELETE CASCADE,
    resource_id         UUID REFERENCES resources(resource_id) ON DELETE CASCADE,
    check_standard      VARCHAR(100) NOT NULL DEFAULT 'CIS',
    check_id_external   VARCHAR(100),  -- e.g. CIS-GCP-1.1
    check_title         VARCHAR(500),
    status              VARCHAR(10) NOT NULL DEFAULT 'FAIL'
                        CHECK (status IN ('PASS','FAIL','WARN')),
    severity            VARCHAR(20) NOT NULL DEFAULT 'medium',
    finding_details     TEXT,
    remediation_link    VARCHAR(1000),
    checked_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_sec_client ON security_checks(client_id);
CREATE INDEX IF NOT EXISTS idx_sec_status ON security_checks(status);

-- ─── Queries (Chat History) ──────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS queries (
    query_id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id           UUID NOT NULL REFERENCES clients(client_id) ON DELETE CASCADE,
    user_persona        VARCHAR(50) NOT NULL,
    query_text          TEXT NOT NULL,
    ai_response_text    TEXT,
    response_data_json  JSONB DEFAULT '{}',
    status              VARCHAR(20) NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending','processing','complete','error')),
    error_message       TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at        TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_query_client ON queries(client_id);
CREATE INDEX IF NOT EXISTS idx_query_status ON queries(status);

-- ─── Ingestion Log ────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS ingestion_log (
    log_id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id       UUID NOT NULL REFERENCES clients(client_id) ON DELETE CASCADE,
    account_id      UUID REFERENCES cloud_accounts(account_id) ON DELETE CASCADE,
    task_type       VARCHAR(100) NOT NULL,
    status          VARCHAR(20)  NOT NULL DEFAULT 'running',
    records_fetched INTEGER DEFAULT 0,
    error_message   TEXT,
    started_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at     TIMESTAMPTZ
);

-- ─── Monitoring Metrics (time-series cache) ───────────────────────────────────
CREATE TABLE IF NOT EXISTS monitoring_metrics (
    metric_id       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id       UUID NOT NULL REFERENCES clients(client_id) ON DELETE CASCADE,
    resource_id     UUID REFERENCES resources(resource_id) ON DELETE CASCADE,
    metric_type     VARCHAR(100) NOT NULL,  -- cpu_utilization, memory_utilization, gpu_utilization
    value           NUMERIC(10,4),
    unit            VARCHAR(50),
    recorded_at     TIMESTAMPTZ NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_metrics_resource_type ON monitoring_metrics(resource_id, metric_type);
CREATE INDEX IF NOT EXISTS idx_metrics_time ON monitoring_metrics(recorded_at DESC);

-- ─── Updated_at triggers ──────────────────────────────────────────────────────
CREATE OR REPLACE FUNCTION update_updated_at()
RETURNS TRIGGER AS $$
BEGIN NEW.updated_at = NOW(); RETURN NEW; END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_clients_updated
    BEFORE UPDATE ON clients
    FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE TRIGGER trg_recommendations_updated
    BEFORE UPDATE ON recommendations
    FOR EACH ROW EXECUTE FUNCTION update_updated_at();

-- ─── Users ───────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS users (
    user_id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id       UUID NOT NULL REFERENCES clients(client_id) ON DELETE CASCADE,
    email           VARCHAR(255) NOT NULL,
    password_hash   VARCHAR(512) NOT NULL,
    full_name       VARCHAR(255) NOT NULL,
    role            VARCHAR(20) NOT NULL DEFAULT 'devops'
                    CHECK (role IN ('admin','executive','techlead','devops')),
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    invited_by      UUID REFERENCES users(user_id) ON DELETE SET NULL,
    invite_token    VARCHAR(128),
    invite_expires  TIMESTAMPTZ,
    last_login      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(email)
);

CREATE INDEX IF NOT EXISTS idx_users_client ON users(client_id);
CREATE INDEX IF NOT EXISTS idx_users_email  ON users(email);

-- ─── Tasks ────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS tasks (
    task_id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id               UUID NOT NULL REFERENCES clients(client_id) ON DELETE CASCADE,
    title                   VARCHAR(500) NOT NULL,
    description             TEXT,
    status                  VARCHAR(20) NOT NULL DEFAULT 'todo'
                            CHECK (status IN ('todo','in_progress','blocked','done','cancelled')),
    priority                VARCHAR(20) NOT NULL DEFAULT 'medium'
                            CHECK (priority IN ('critical','high','medium','low')),
    created_by              UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    assigned_to             UUID REFERENCES users(user_id) ON DELETE SET NULL,
    due_date                DATE,
    related_resource_id     UUID REFERENCES resources(resource_id) ON DELETE SET NULL,
    related_recommendation_id UUID REFERENCES recommendations(rec_id) ON DELETE SET NULL,
    notes_json              JSONB NOT NULL DEFAULT '[]',
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_tasks_client      ON tasks(client_id);
CREATE INDEX IF NOT EXISTS idx_tasks_assigned_to ON tasks(assigned_to);
CREATE INDEX IF NOT EXISTS idx_tasks_status      ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_tasks_created_by  ON tasks(created_by);

CREATE TRIGGER trg_users_updated
    BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE TRIGGER trg_tasks_updated
    BEFORE UPDATE ON tasks
    FOR EACH ROW EXECUTE FUNCTION update_updated_at();

-- ─── In-place upgrade for existing deployments ────────────────────────────────
-- Postgres initdb only runs /docker-entrypoint-initdb.d/*.sql when the data
-- volume is EMPTY. For existing volumes we add category/subcategory here so
-- a `docker compose up` without `-v` still picks up the new schema.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'recommendations' AND column_name = 'category'
    ) THEN
        ALTER TABLE recommendations
            ADD COLUMN category    VARCHAR(50) NOT NULL DEFAULT 'other',
            ADD COLUMN subcategory VARCHAR(100);
        CREATE INDEX IF NOT EXISTS idx_rec_category
            ON recommendations(client_id, category);
    END IF;

    -- Multi-account: add account_id to every data-bearing table on existing volumes.
    ALTER TABLE resources           ADD COLUMN IF NOT EXISTS account_id UUID REFERENCES cloud_accounts(account_id) ON DELETE CASCADE;
    ALTER TABLE billing_data        ADD COLUMN IF NOT EXISTS account_id UUID REFERENCES cloud_accounts(account_id) ON DELETE CASCADE;
    ALTER TABLE recommendations     ADD COLUMN IF NOT EXISTS account_id UUID REFERENCES cloud_accounts(account_id) ON DELETE CASCADE;
    ALTER TABLE security_checks     ADD COLUMN IF NOT EXISTS account_id UUID REFERENCES cloud_accounts(account_id) ON DELETE CASCADE;
    ALTER TABLE ingestion_log       ADD COLUMN IF NOT EXISTS account_id UUID REFERENCES cloud_accounts(account_id) ON DELETE CASCADE;
    -- optimization_events is created by SQLAlchemy create_all(); guard for its absence.
    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'optimization_events') THEN
        ALTER TABLE optimization_events ADD COLUMN IF NOT EXISTS account_id UUID REFERENCES cloud_accounts(account_id) ON DELETE CASCADE;
    END IF;
END$$;
