# Project Overview: AI-Powered DevOps Assistant for Gaming

This document details the enterprise-grade requirements and technical design for an AI-driven platform tailored for the gaming industry. The platform connects to cloud environments and provides role-locked, persona-aware insights for four distinct user roles.

# 1. Product Requirements Document (PRD)

## 1.1 User Roles & Access Control

| Role | Access Level | Primary Goal | Dashboard |
|------|-------------|--------------|-----------|
| **Platform Admin** | Full system access | User & org management, onboarding, system health | Admin Panel |
| **C-Level Executive** | Executive dashboard only | Strategic financial planning, cost forecasting, ROI | Executive Dashboard |
| **Tech Lead / SRE** | Tech Lead dashboard only | Reliability, security posture, project & task management | Tech Lead Dashboard |
| **DevOps Engineer** | DevOps dashboard only | Tactical optimization, task inbox, resource drill-down | DevOps Dashboard |

**Role Enforcement:**
- Each user is assigned exactly one role at account creation or invite
- Authenticated sessions are role-locked — navigating to another dashboard redirects to the user's own
- Admins can view all dashboards (read-only override)

## 1.2 Authentication & Onboarding Flow

### Registration
1. Organisation admin visits `/register`
2. Completes 4-step wizard: Company Info → Admin Account → Cloud Setup (skippable) → Invite Team (skippable)
3. JWT issued on completion, admin redirected to Admin Panel

### Login
- Email + password authentication
- JWT claims include: `user_id`, `role`, `client_id`, `full_name`, `email`
- "Developer demo mode" hidden link on login page for demo access

### Team Invites
- Admin sends invite via email/link with role assignment
- Recipient visits `/accept-invite/:token`, sets password, account activated
- Invite tokens expire in 7 days

### Cloud Provider Onboarding
- Guided wizard in Admin Panel to connect GCP (or other cloud providers)
- Read-only service account credentials stored in GCP Secret Manager
- Onboarding status visible on Admin Panel

## 1.3 Functional Requirements

- **Zero-Friction Onboarding:** Multi-step registration wizard; cloud credentials optional at sign-up.
- **Role-Locked Interfaces:** Each user sees only their role-appropriate dashboard.
- **Multi-Cloud Cost Intelligence:** Aggregated billing data with forecasting and drill-down.
- **Task Management:** Tech Leads create and assign tasks to DevOps; DevOps has task inbox; Executives see summary.
- **Resource Drill-Down:** Click any resource to open detailed view with metrics, compliance checks, linked recommendations and tasks.
- **Gaming-Specific Optimization:** Recommendations for high-IOPS storage, burstable compute, GPU workloads, spot instances.
- **Security & Compliance Monitoring:** CIS benchmark scanning, per-resource findings, remediation guidance.
- **Non-Intrusive Assistant Model:** Platform provides suggestions only; no direct infrastructure changes.
- **AI Chat Assistant:** Persona-aware Gemini-powered floating chat on all dashboards.

## 1.4 User Experience (UX) Requirements

React SPA, dark mode theme, Tailwind CSS. All dashboards feature:
- KPI metric cards at top
- A floating AI chat assistant (Gemini integration) in bottom-right
- A collapsible Task Panel (right side) for role-specific task management

### 1.4.1 Admin Panel

- User table: name, email, role badge, status, last login, actions (edit role, activate/deactivate)
- Invite Member button → modal with email + role selection → generates invite link
- Organisation info card (cloud provider, onboarding status)
- Audit log of recent logins

### 1.4.2 Executive Dashboard (Financial Strategy)

**KPI Cards:** Current spend, projected annual savings, open opportunities, regions monitored

**Visualizations:**
- **Spend Forecast:** 12-month historical + 12-month AI forecast with confidence bounds
- **Cost Allocation Treemap:** Game Title → Cost Type breakdown; **cells are clickable** → service-level drill-down showing top resource contributors
- **Budget Gauge:** MTD spend vs. monthly budget with EOM projection and variance %
- **Regional Efficiency Scorecard:** Region × P95 latency × Cost-per-Player grid
- **What-if Scenarios Card:** Slider for "% workload on reserved instances" → recalculated annual savings
- **Task Summary:** Read-only widget showing team task completion rate and overdue count
- **Egress Breakdown:** Network transfer costs by region (bar chart)

### 1.4.3 Tech Lead / SRE Dashboard (Reliability & Project Management)

**KPI Cards:** IRS score, total resources, critical issues, GKE EOL warnings

**Visualizations:**
- **IRS Gauge:** Circular gauge (0-100) with component breakdown
- **Compliance Trend:** 90-day CIS pass rate (line chart)
- **Security Alerts:** Top 5 critical/high findings; **click row → opens Resource Detail Panel** on Compliance tab
- **Task Board:** Toggle between "Recommendations Backlog" (Kanban by severity) and "Active Tasks" (Kanban by status); Kanban cards have "Create Task" button
- **GPU Utilization Heatmap:** Click resource → opens Resource Detail Panel on Metrics tab

### 1.4.4 DevOps Engineer Dashboard (Tactical Execution)

**KPI Cards:** Total instances, underutilized, oversized candidates, spot ratio

**Visualizations:**
- **My Tasks:** Top section showing assigned tasks (to-do / in-progress / blocked); update status and add notes inline
- **Resource Right-Sizing Scatter:** CPU% vs Memory%; **click dot → Resource Detail Panel** on Overview tab
- **Storage Cost Reduction:** Bar chart; **click row → Resource Detail Panel**
- **Spot Savings Trend:** 12-month dual-axis chart
- **Recommendations Table:** Expandable cards with severity, remediation steps, "Convert to Task" button

### 1.4.5 Resource Detail Panel

Triggered by clicking any resource anywhere in the app. Slide-in right panel with tabs:

| Tab | Content |
|-----|---------|
| **Overview** | Type, region, status, tags, raw metadata key-value grid |
| **Metrics** | CPU/Memory/GPU time-series charts with 24h/7d/30d selector |
| **Compliance** | CIS check results table (pass/fail, severity, finding details, remediation link) |
| **Recommendations** | Linked AI recommendations with severity and status |
| **Tasks** | Linked tasks with status; "Create Task for this Resource" button |

### 1.4.6 Task Management

**Task creation (Tech Lead / Admin):**
- Title, description (markdown), priority (critical/high/medium/low), due date
- Assign to DevOps user (dropdown showing org users)
- Optionally link to a resource or recommendation

**Task lifecycle:**
- Statuses: todo → in_progress → blocked → done (or cancelled)
- DevOps updates status and adds timestamped notes
- Tech Lead can reassign or reprioritize

**Task Panel (collapsible, right side):**
- Tech Lead: Full task Kanban with create button
- DevOps: My Tasks inbox (assigned to me)
- Executive: Summary widget (completion rate, overdue count)

### 1.4.7 AI Floating Chat Assistant (Gemini)

Persona-aware sample prompts per role. Maintains chat history. Supports markdown responses.

| Role | Sample Query |
|------|-------------|
| **Executive** | "What is the 6-month cost impact of migrating EU cluster to spot instances?" |
| **Tech Lead** | "Show all production resources with compliance score below 80 and suggest task titles." |
| **DevOps** | "Generate Terraform to right-size `us-west1-load-balancer` from L to M-series." |

# 2. Technical Design Document (TDD)

## 2.1 System Architecture

Microservices on GCP, Docker Compose locally:

- **Frontend:** React 18 + Vite SPA on Cloud Run
- **Backend API:** Python/Flask 3 REST API on Cloud Run
- **Task Engine:** Python/Celery + Redis (Cloud Memorystore)
- **Intelligence Layer:** Google Gemini (context caching), ARIMA forecasting

## 2.2 Data Flow

1. **Ingestion:** Celery workers fetch from GCP APIs (read-only service accounts)
2. **Analysis:** CCOA (cost), SCA (security/compliance), IIAA (AI query) agents process data
3. **Presentation:** React UI queries REST endpoints by role, renders persona-locked views

## 2.3 Security

- **Read-Only Cloud Access:** Only requires read-only GCP IAM roles
- **Secret Management:** GCP Secret Manager for credentials and API keys
- **JWT Auth:** 24-hour tokens with role claims; role enforced server-side and client-side
- **Multi-Tenant Isolation:** All queries scoped by `client_id`; cross-tenant access impossible

## 2.4 Implementation Phases

- **Phase 1 (Complete):** GCP integration, CCOA agent, Executive dashboard, mock GCP server
- **Phase 2 (Complete):** SCA agent, Tech Lead project board, DevOps tactical view
- **Phase 3 (Complete):** IIAA Gemini chat, full AI agent suite
- **Phase 4 (This release):** Enterprise auth (registration, invites, role-locked routing), task management, resource drill-down, Admin panel

## 2.5 Database Design (PostgreSQL)

| Table | Purpose | Key Columns |
|-------|---------|-------------|
| `clients` | Organisations | client_id, name, cloud_provider, onboard_status |
| `users` | User accounts | user_id, client_id, email, password_hash, full_name, role, is_active, invited_by |
| `resources` | Cloud inventory | resource_id, client_id, resource_type, resource_name, region, tags_json, raw_metadata_json |
| `billing_data` | Cost time-series | billing_id, client_id, date_day, total_cost, cost_type, region, game_title |
| `recommendations` | AI agent outputs | rec_id, client_id, resource_id, agent_source, persona, severity, title, status, potential_savings |
| `tasks` | Work items | task_id, client_id, title, status, priority, created_by, assigned_to, due_date, related_resource_id, notes_json |
| `security_checks` | CIS findings | check_id, resource_id, check_standard, status, severity, finding_details |
| `queries` | AI chat history | query_id, client_id, user_persona, query_text, ai_response_text |
| `monitoring_metrics` | Time-series metrics | metric_id, resource_id, metric_type, value, recorded_at |

## 2.6 API Endpoints

| Endpoint | Method | Description | Auth |
|----------|--------|-------------|------|
| `/v1/auth/register` | POST | Create org + admin user | None |
| `/v1/auth/login` | POST | Email + password login | None |
| `/v1/auth/invite` | POST | Admin creates invite | Admin JWT |
| `/v1/auth/accept-invite` | POST | Accept invite + set password | None |
| `/v1/auth/me` | GET | Current user profile | JWT |
| `/v1/auth/demo` | POST | Demo login (DEBUG only) | None |
| `/v1/users/` | GET | List org users | Admin JWT |
| `/v1/users/{id}` | PUT | Update user role/status | Admin JWT |
| `/v1/dashboard/executive` | GET | Executive dashboard data | JWT |
| `/v1/dashboard/executive/service-breakdown` | GET | Treemap drill-down | JWT |
| `/v1/dashboard/techlead` | GET | Tech Lead dashboard data | JWT |
| `/v1/dashboard/devops` | GET | DevOps dashboard data | JWT |
| `/v1/tasks/` | GET/POST | List / create tasks | JWT |
| `/v1/tasks/{id}` | GET/PUT | Task detail / update | JWT |
| `/v1/tasks/{id}/assign` | PUT | Assign task (TL/Admin) | JWT |
| `/v1/tasks/{id}/notes` | POST | Add task note | JWT |
| `/v1/tasks/users` | GET | List org users (for assignment) | JWT |
| `/v1/resources/{id}` | GET | Resource detail | JWT |
| `/v1/resources/{id}/metrics` | GET | Time-series metrics | JWT |
| `/v1/resources/{id}/checks` | GET | CIS compliance checks | JWT |
| `/v1/resources/{id}/recommendations` | GET | Linked recommendations | JWT |
| `/v1/resources/{id}/tasks` | GET | Linked tasks | JWT |
| `/v1/query/submit` | POST | Submit AI query | JWT |
| `/v1/recommendations/{id}/status` | PUT | Update recommendation status | JWT |
| `/v1/onboarding/credentials` | POST | Upload cloud credentials | None |

## 2.7 Demo Credentials (NexGen Studios)

All demo accounts use password `demo1234`:

| Email | Role | Name |
|-------|------|------|
| admin@nexgen.io | Admin | Alex Admin |
| cfo@nexgen.io | Executive | Jordan CFO |
| sreLead@nexgen.io | Tech Lead | Sam SRE Lead |
| devops1@nexgen.io | DevOps | Devon Ops |

---

Document prepared by: Product Team
Last updated: 2026-04-07
