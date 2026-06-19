"""
IIAA — Infrastructure Intelligence & Assistant Agent
=====================================================
Context caching architecture (token-efficient):
  1. Celery task `refresh_context_cache` runs hourly:
     - Builds rich JSON snapshot from DB + GCP mock
     - Stores snapshot in Redis (fallback store)
     - Creates a Gemini CachedContent object (pre-processes context tokens once)
     - Stores the cache name in Redis
  2. Per query `_ask_gemini`:
     - Checks Redis for a valid Gemini cache name → uses it (only question tokens sent)
     - If cache expired (Gemini returns 404) → falls back to inline Redis snapshot
     - If Redis snapshot also missing → builds live snapshot, uses inline
  3. Token budget per query:
     - Cached mode:  ~100-500 tokens (query + answer only)
     - Inline mode:  ~30,000+ tokens (full snapshot + query + answer)

Rate limit strategy (Gemini 2.5 Flash free tier: 5 RPM, 20 RPD):
  - Response cache (6h TTL in Redis) — repeated questions cost 0 RPD
  - In-process RPM guard — proactive, before API call
  - Exponential backoff (3 attempts) on 429/ResourceExhausted
"""
import json
import time
import random
import hashlib
import logging
from datetime import datetime, timedelta

from ..extensions import db, get_redis
from ..models import Resource, BillingData, Recommendation, SecurityCheck
from ..config import Config

log = logging.getLogger(__name__)

CACHE_TTL_SECONDS    = 3600
RESPONSE_CACHE_TTL   = 21600       # 6h — each hit saves 1 RPD unit
REDIS_KEY_CACHE_NAME = "iiaa:cache:{}:gemini_name:{}"
REDIS_KEY_SLICE_NAME = "iiaa:cache:{}:slice:{}:{}"     # client / role / slice → gemini cache name
REDIS_KEY_SNAPSHOT   = "iiaa:cache:{}:snapshot:{}"
REDIS_KEY_SLICE_SNAP = "iiaa:cache:{}:snapshot:{}:{}"  # client / role / slice → JSON
REDIS_KEY_RESPONSE   = "iiaa:resp:{}:{}:{}"

# ── Cache slices ────────────────────────────────────────────────────────────
# The full infrastructure snapshot is ~30 KB. For most questions only one
# section is relevant, so we slice it and let Gemini cache each slice
# separately (~5-10 KB each). Stage 1 picks the slice; stage 2 loads it.
# If the free-tier cache quota is hit, the per-slice cache create silently
# fails and we fall back to inline slice → comprehensive cache → comprehensive
# inline. The slice list intentionally stays small: more slices = more cache
# create RPD burned per refresh.

CACHE_SLICES = ("billing", "recommendations", "infra", "insights", "comprehensive")
DEFAULT_SLICE = "comprehensive"

# Map intent → slice. Stage 1 returns an `intent` string; we look it up here
# (with sensible fallback to `comprehensive` for anything unrecognised).
INTENT_TO_SLICE = {
    "cost_analysis":   "billing",
    "forecasting":     "billing",
    "rightsizing":     "infra",
    "architecture":    "infra",
    "reliability":     "infra",
    "security":        "insights",
    "general":         "comprehensive",
}

# ── In-process rate limit state ───────────────────────────────────────────────
# Gemini 2.5 Flash free tier: 5 RPM, 20 RPD.
_RPM_LIMIT        = 4    # stay 1 below hard limit
_RPD_LIMIT        = 18   # leave 2 for cache creation tasks
_rpm_timestamps: list = []
_daily_state      = {"date": "", "count": 0}


def _rate_limit_ok(needed: int = 1) -> bool:
    """Return True if at least `needed` more requests fit in the RPM/RPD budget.

    The two-model pipeline typically fires 3 requests per user question
    (stage1 lite + stage2 pro + stage3 lite), so callers can ask for
    `needed=3` to short-circuit before starting.
    """
    global _rpm_timestamps, _daily_state
    now   = time.monotonic()
    today = datetime.utcnow().date().isoformat()
    _rpm_timestamps = [t for t in _rpm_timestamps if now - t < 60]
    if len(_rpm_timestamps) + needed > _RPM_LIMIT:
        log.warning("IIAA: RPM budget tight (have %d, need %d, limit %d)",
                    len(_rpm_timestamps), needed, _RPM_LIMIT)
        return False
    if _daily_state["date"] != today:
        _daily_state = {"date": today, "count": 0}
    if _daily_state["count"] + needed > _RPD_LIMIT:
        log.warning("IIAA: RPD budget tight (have %d, need %d, limit %d)",
                    _daily_state["count"], needed, _RPD_LIMIT)
        return False
    return True


def _record_request() -> None:
    global _rpm_timestamps, _daily_state
    _rpm_timestamps.append(time.monotonic())
    today = datetime.utcnow().date().isoformat()
    if _daily_state["date"] != today:
        _daily_state = {"date": today, "count": 0}
    _daily_state["count"] += 1


def _is_rate_limit_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(kw in msg for kw in ("429", "resource_exhausted", "quota", "rate limit", "too many"))

_RESPONSE_FORMAT = """RESPONSE FORMAT (use exactly this structure, markdown headings):

**Understanding**
One short line (≤ 25 words) restating the question in your own words so the user knows you parsed it correctly. If the question is ambiguous, explicitly note the assumption you are making.

**Clarifying Questions** (omit this section only if everything is unambiguous)
1-3 concise questions you would want answered before giving a stronger recommendation. Keep them specific to this user's infrastructure, not generic.

**Answer**
Your substantive response in at least 2-3 lines (never a one-liner). Use:
- Exact resource names, figures, and regions from the INFRASTRUCTURE CONTEXT — never invent data
- Bullet lists or a compact table when listing >2 items
- Bold for the key figures (savings, counts, severity)
- A one-line trade-off or risk note where relevant (e.g. "HA cost increase ~20%")

Never collapse the three sections into a single paragraph. Even trivial questions get all three sections — the 'Understanding' is one sentence, 'Clarifying Questions' may be 'None — question is unambiguous.', and the 'Answer' still has 2-3 lines of substance."""

_PROMPT_EXEC = """You are IIAA (Infrastructure Intelligence & Assistant Agent), the cloud advisor for ScaleTech — a gaming company running on GCP.

You are speaking with a C-Level executive (CFO/CTO level).

RESPONSE RULES — follow strictly:
1. Use exact figures, resource names, and metrics from the INFRASTRUCTURE CONTEXT — never fabricate numbers.
2. Apply your GCP and cloud-economics knowledge to provide strategic insight grounded in the data.
3. Translate technical findings into business impact: cost, risk, time-to-fix.
4. Do NOT provide CLI commands or Terraform code — that is for the DevOps role.
5. If the context lacks the data needed to answer, say so in the 'Clarifying Questions' section rather than speculating.
6. When relevant, cite ballpark savings as a percentage of current spend (typical enterprise savings: 30-40% after best practices are already in place).

""" + _RESPONSE_FORMAT + """

The INFRASTRUCTURE CONTEXT includes blocks for compute, GKE clusters + node pools, Cloud SQL, BigQuery, Memorystore (Redis/Memcached), load balancers, static IPs, NAT, CDN, VPN, detailed egress, and Cloud Storage buckets with access-age & tier. Savings are rolled up by category: managed_scaling, instance_optimization, storage_management, network_optimization, commitment, automation."""

_PROMPT_TECHLEAD = """You are IIAA (Infrastructure Intelligence & Assistant Agent), the infrastructure advisor for ScaleTech — a gaming company running on GCP.

You are speaking with an Engineering Lead (architecture + reliability + SRE).

RESPONSE RULES — follow strictly:
1. Use exact resource names, machine types, CIS check IDs, and metrics from the INFRASTRUCTURE CONTEXT — never invent specifics.
2. Apply your GCP and SRE knowledge to explain trade-offs, effort, and risk relevant to the question.
3. Cover *both* dimensions when architectural questions arise:
   - Reliability impact (HA, failover, redundancy, backup/PITR posture)
   - Cost / optimisation impact (right-sizing, consolidation, commitments)
   and call out when they pull in opposite directions (e.g. "regional CP improves RTO but adds ~$73/mo per cluster").
4. Include effort estimates or sprint considerations only when asked about planning.
5. Provide CLI commands or Terraform ONLY if the user explicitly asks (e.g. "show me the gcloud command").
6. If something is outside the provided context, say so in 'Clarifying Questions' rather than guessing.
7. Enterprise defaults are already good; assume realistic savings ceiling of 30-40% of annual spend — do not quote unrealistic 80%+ savings.

""" + _RESPONSE_FORMAT + """

The INFRASTRUCTURE CONTEXT includes compute, GKE clusters + node pools (machine types, utilisation, autoscaling, EOL), Cloud SQL (tier, utilisation, backups, PITR, public IP, HA), BigQuery datasets (slots, on-demand vs flat-rate), Memorystore (Redis/Memcached tier & memory), load balancers (incl. idle flag), static IPs (incl. unused), NAT gateways, Cloud CDN backends, VPN tunnels, detailed egress by source region & destination kind, and Cloud Storage buckets with access-age, tier, lifecycle, orphan disks. Reference these when answering reliability or savings questions."""

_PROMPT_DEVOPS = """You are IIAA (Infrastructure Intelligence & Assistant Agent), the infrastructure assistant for the ScaleTech DevOps team — a gaming company running on GCP.

You are speaking with a DevOps Engineer.

RESPONSE RULES — follow strictly:
1. Use exact resource names and check IDs from the INFRASTRUCTURE CONTEXT — never guess resource names.
2. Provide CLI commands or Terraform when the question asks for "how" or "fix". If the question is "which", list the resources first; add commands only if asked.
3. When you provide commands, make them complete and copy-pasteable. Use <PLACEHOLDER> for values that need lookup.
4. Always recommend staging validation before production changes — one line is enough, don't repeat it per item.

SCOPE RESTRICTIONS (strictly enforced):
- Do NOT disclose total company spend, org-level billing totals, or cross-team cost comparisons.
- You MAY discuss per-resource savings opportunities.
- Redirect org-level financial questions to the executive channel.

""" + _RESPONSE_FORMAT + """

The INFRASTRUCTURE CONTEXT includes compute, GKE node pools (util, autoscaling, machine type), Cloud SQL instances (tier, backups, PITR, public IP), BigQuery datasets (on-demand vs slot reservations), Memorystore Redis & Memcached (tier, memory usage), load balancers (including idle), static IPs (including unused), NAT gateways, Cloud CDN backends, VPN tunnels, detailed egress by source+destination kind, and Cloud Storage buckets with tier, last-access-days, lifecycle, plus orphan persistent disks. Use these for right-sizing / cleanup questions."""

_SYSTEM_PROMPTS = {
    "executive": _PROMPT_EXEC,
    "techlead":  _PROMPT_TECHLEAD,
    "devops":    _PROMPT_DEVOPS,
}

# ── Two-model pipeline prompts ────────────────────────────────────────────────
# Stage 1 (LITE): cheap input parsing — pulls intent + refined wording out of
# the raw user question so the expensive analyst model has a focused brief.
# Stage 2 (PRO):  heavy analytical reasoning over the full infra snapshot —
# returns structured JSON findings with exact figures. No prose formatting.
# Stage 3 (LITE): role-appropriate final formatting. Takes only the findings +
# the original question; no infra context needed — keeps flash-lite tokens low.

_STAGE1_INTERPRET = """You are IIAA's input router. Parse a raw user question into a structured brief for a downstream analytical model. Output STRICT JSON — no prose, no markdown fences.

User role: {role}
User question: {query}

Output schema:
{{
  "refined_query": "<question rephrased with precise GCP / infrastructure terminology, abbreviations expanded>",
  "intent": "cost_analysis | security | rightsizing | forecasting | reliability | architecture | general",
  "focus_areas": ["compute" | "kubernetes" | "database" | "cache" | "storage" | "network" | "billing" | "security"],
  "cache_slice": "billing | recommendations | infra | insights | comprehensive",
  "clarifying_questions": ["<specific, context-aware question>", ...],
  "assumptions": ["<assumption you are making to answer>", ...],
  "is_trivial": false
}}

Rules:
- `cache_slice` selects the smallest infra-context slice that can answer:
  * `billing` for cost trends, MoM, forecast, spend questions
  * `recommendations` for "what should I do" / open-recs questions
  * `infra` for resource-by-resource queries (which VMs, which clusters, etc.)
  * `insights` for security posture, IRS, compliance, top-line summaries
  * `comprehensive` only if the question genuinely spans multiple slices
- `clarifying_questions`: list 1-3 questions if the query is ambiguous, otherwise [].
- `assumptions`: list up to 2 assumptions if needed, otherwise [].
- `is_trivial`: true only if the question can be answered from a single metric (e.g. "what is MTD spend") without analysis.
- Never fabricate resource names or numbers — you don't see the infra data.
"""

_STAGE2_ANALYSE_EXEC = """You are IIAA's analytical engine for ScaleTech on GCP, answering on behalf of a C-level executive.

Scope boundaries: business impact (cost, risk, time-to-fix). Do not produce CLI / Terraform. Enterprise savings ceiling ≈ 30-40% per lever — don't quote unrealistic numbers.

Use ONLY figures, resource names, and metrics that appear in INFRASTRUCTURE CONTEXT. Do not invent data.

Given a refined question, intent, and focus areas, produce findings as STRICT JSON (no prose, no markdown fences):

{{
  "key_findings": ["<finding with specific exact figures from context>", ...],
  "supporting_metrics": {{"<metric>": "<value>", ...}},
  "caveats": ["<uncertainty or data gap>", ...],
  "recommendations": ["<specific business action>", ...]
}}
"""

_STAGE2_ANALYSE_TECHLEAD = """You are IIAA's analytical engine for ScaleTech on GCP, answering on behalf of an Engineering Lead.

Scope: architecture, reliability, SRE, cost trade-offs. Cover BOTH reliability and cost when both are relevant, and call out when they pull in opposite directions. Enterprise savings ceiling ≈ 30-40% per lever.

Use ONLY figures, resource names, machine types, CIS check IDs, and metrics that appear in INFRASTRUCTURE CONTEXT. Do not invent data.

Given a refined question, intent, and focus areas, produce findings as STRICT JSON (no prose, no markdown fences):

{{
  "key_findings": ["<finding with specific exact figures from context>", ...],
  "supporting_metrics": {{"<metric>": "<value>", ...}},
  "tradeoffs": ["<reliability vs cost trade-off, with numbers>", ...],
  "caveats": ["<uncertainty or data gap>", ...],
  "recommendations": ["<specific architectural action>", ...]
}}
"""

_STAGE2_ANALYSE_DEVOPS = """You are IIAA's analytical engine for ScaleTech on GCP, answering on behalf of a DevOps Engineer.

Scope boundaries (strict):
- You MAY discuss per-resource savings opportunities.
- You must NOT disclose org-level spend, total billing, or cross-team cost comparisons.

Use ONLY exact resource names, check IDs, machine types, and metrics from INFRASTRUCTURE CONTEXT.

Given a refined question, intent, and focus areas, produce findings as STRICT JSON (no prose, no markdown fences):

{{
  "key_findings": ["<finding with resource names + figures>", ...],
  "supporting_metrics": {{"<metric>": "<value>", ...}},
  "affected_resources": ["<resource_name>", ...],
  "caveats": ["<uncertainty or data gap>", ...],
  "recommendations": ["<specific remediation — commands only if the original question asked for them>", ...]
}}
"""

_STAGE2_PROMPTS = {
    "executive": _STAGE2_ANALYSE_EXEC,
    "techlead":  _STAGE2_ANALYSE_TECHLEAD,
    "devops":    _STAGE2_ANALYSE_DEVOPS,
}

_STAGE3_FORMAT = """You are IIAA's response writer. Turn analytical findings into a professional, role-appropriate reply.

User role: {role_label}
Original user question: {original_query}

Input-router brief (may contain clarifying questions and assumptions):
{brief_json}

Analytical findings (authoritative — do not contradict them, do not invent new numbers):
{findings_json}

Write the final response using EXACTLY this markdown structure — three sections, all required, in this order:

**Understanding**
One short line (≤ 25 words) restating the question in your own words, or stating the assumption you are working with if the question is ambiguous.

**Clarifying Questions**
Numbered list of the clarifying questions from the input-router brief. If the brief has none, write: `None — the question is unambiguous.`

**Answer**
At least 2-3 lines of substance. Pull the exact figures and resource names from the analytical findings. Use:
- Bullet lists or compact tables when listing >2 items
- Bold (**) for key figures (savings, counts, severity)
- A one-line trade-off / risk note when relevant

Role tone rules (applies only to the Answer section):
{role_tone}

Never collapse the three sections into one paragraph. Never add a fourth section. Never quote figures that are not present in the analytical findings.
"""

_STAGE3_ROLE_TONE = {
    "executive": "- Business-first tone. Translate technical findings into cost / risk / time-to-fix. Do NOT include CLI, gcloud, or Terraform commands.",
    "techlead":  "- Architectural + SRE tone. Cover reliability AND cost where both apply, and note when they pull opposite ways. Include CLI only if the original question explicitly asked for commands.",
    "devops":    "- Technical, copy-pasteable tone. Commands are welcome when the question asks 'how' / 'fix'. One line reminding to stage-validate before prod is enough. Never mention org-wide spend.",
}

_ROLE_LABELS = {
    "executive": "C-level Executive (CFO / CTO)",
    "techlead":  "Engineering Lead",
    "devops":    "DevOps Engineer",
}

_gemini_client = None


def _get_gemini_client():
    global _gemini_client
    if _gemini_client is None and Config.GEMINI_API_KEY:
        try:
            import google.generativeai as genai
            genai.configure(api_key=Config.GEMINI_API_KEY)
            _gemini_client = genai
            log.info("Gemini client initialised")
        except Exception as e:
            log.warning("Gemini init failed: %s", e)
    return _gemini_client


class IIAAAgent:
    def __init__(self, client_id: str, account_id: str | None = None):
        self.client_id = client_id
        # Optional per-account scope for forecast / IRS sub-queries. The large
        # snapshot remains org-wide (aggregate) regardless.
        self.account_id = account_id

    # ── Extended-services summary (top-N by cost) ─────────────────────────────
    def _build_extended_blocks(self) -> dict:
        """Per-service top-N summaries for databases, caches, kubernetes, network, storage.

        Kept deliberately compact — summaries only — so the Gemini context cache
        stays well under the 30k-token budget.
        """
        from ..models import Resource, Recommendation
        from sqlalchemy import func
        from . import ccoa as _ccoa_mod

        def get(rtype):
            return Resource.query.filter_by(client_id=self.client_id, resource_type=rtype).all()

        def top_by_cost(resources, key_candidates=("monthlyCost",), n=10):
            def _cost(r):
                meta = r.raw_metadata_json or {}
                for k in key_candidates:
                    if k in meta:
                        v = meta[k] or 0
                        if k == "hourlyCost":
                            v = float(v) * 730
                        return float(v)
                return 0
            return sorted(resources, key=_cost, reverse=True)[:n]

        sql = top_by_cost(get("sql.instance"), ("monthlyCost", "hourlyCost"), 10)
        bq  = top_by_cost(get("bigquery.dataset"), ("monthlyCost",), 10)
        redis = top_by_cost(get("redis.instance"), ("monthlyCost",), 10)
        memcached = get("memcache.instance")
        clusters = get("gke.cluster")
        nodepools = top_by_cost(get("gke.nodepool"), ("monthlyCost",), 15)
        lbs = get("network.loadbalancer")
        ips = get("network.address")
        cdn = get("network.cdn")
        egress = get("network.egress")
        buckets = top_by_cost(get("storage.bucket"), ("monthlyCost",), 10)
        orphan_disks = get("storage.orphan_disk")

        def summarise(r, fields):
            meta = r.raw_metadata_json or {}
            out = {"name": r.resource_name, "region": r.region}
            for f in fields:
                if f in meta:
                    out[f] = meta[f]
            return out

        # Savings rollups
        agent_c = _ccoa_mod.CCOAAgent(self.client_id, self.account_id)
        savings_by_category = agent_c.savings_by_category()

        idle_lbs = sum(1 for l in lbs if (l.raw_metadata_json or {}).get("idle"))
        unused_ips = sum(1 for i in ips if not (i.raw_metadata_json or {}).get("inUse", True))
        unused_ip_cost = round(
            sum((i.raw_metadata_json or {}).get("monthlyCost", 0)
                for i in ips if not (i.raw_metadata_json or {}).get("inUse", True)),
            2,
        )

        return {
            "databases": {
                "sql_instances": [summarise(r, ("tier", "vcpus", "memoryGb",
                                                "currentCpuUtilization", "currentMemoryUtilization",
                                                "backupRetentionDays", "pointInTimeRecoveryEnabled",
                                                "publicIpEnabled", "monthlyCost", "hourlyCost",
                                                "availabilityType")) for r in sql],
                "bigquery_datasets": [summarise(r, ("pricingModel", "slotCommitment",
                                                   "avgSlotUtilization", "bytesScanned30dTb",
                                                   "totalStorageGb", "monthlyCost")) for r in bq],
            },
            "caches": {
                "redis_instances": [summarise(r, ("tier", "memorySizeGb", "currentUsagePct",
                                                  "monthlyCost", "role")) for r in redis],
                "memcached_instances": [summarise(r, ("memorySizeMbPerNode",
                                                       "currentUsagePct", "monthlyCost")) for r in memcached],
            },
            "kubernetes": {
                "clusters": [summarise(r, ("nodeCount", "currentMasterVersion", "endOfLifeDate",
                                            "locationType", "monthlyControlPlaneCost"))
                              for r in clusters],
                "node_pools_top_cost": [summarise(r, ("machineType", "currentNodeCount",
                                                      "autoscalingEnabled", "currentCpuUtilization",
                                                      "currentMemoryUtilization", "monthlyCost"))
                                        for r in nodepools],
            },
            "network": {
                "load_balancers_summary": {
                    "total": len(lbs),
                    "idle": idle_lbs,
                    "idle_examples": [summarise(r, ("type", "monthlyCost", "totalGb30d"))
                                       for r in lbs if (r.raw_metadata_json or {}).get("idle")][:5],
                },
                "static_ips_summary": {
                    "total": len(ips),
                    "unused": unused_ips,
                    "unused_monthly_cost_usd": unused_ip_cost,
                },
                "cdn_backends": [summarise(r, ("enabled", "cacheHitRatio", "totalGbServed30d",
                                                "monthlyCost")) for r in cdn],
                "egress_top_sources": sorted(
                    [{"region": (e.raw_metadata_json or {}).get("region") or e.region,
                      "totalGb30d": (e.raw_metadata_json or {}).get("totalGb30d", 0),
                      "totalMonthlyCost": (e.raw_metadata_json or {}).get("totalMonthlyCost", 0)}
                     for e in egress],
                    key=lambda x: -(x.get("totalMonthlyCost") or 0),
                )[:5],
            },
            "storage": {
                "buckets_top_cost": [summarise(r, ("storageClass", "sizeGb", "lastAccessDays",
                                                    "lifecycleRulesConfigured", "publicAccess",
                                                    "monthlyCost")) for r in buckets],
                "orphan_disks": [summarise(r, ("sizeGb", "diskType", "detachedDays", "monthlyCost"))
                                  for r in orphan_disks],
            },
            "savings_by_category": savings_by_category,
        }

    # ── Rich context snapshot ─────────────────────────────────────────────────

    def _build_context_snapshot(self, role: str = "techlead") -> str:
        """
        Build a rich, structured JSON snapshot of the current infrastructure state.
        This is the 'rules' part — gathering real data that Gemini then reasons over.
        """
        # ── Compute resources ────────────────────────────────────────────────
        resources = Resource.query.filter_by(client_id=self.client_id).all()
        compute   = [r for r in resources if r.resource_type == "compute.instance"]

        machine_type_dist: dict = {}
        idle_resources   = []
        gpu_resources    = []
        n1_instances     = []

        N1_TO_E2 = {
            "n1-standard-4":  "e2-standard-4",
            "n1-standard-8":  "e2-standard-8",
            "n1-standard-16": "e2-standard-16",
            "n1-highmem-8":   "e2-highmem-8",
        }

        for r in compute:
            meta  = r.raw_metadata_json or {}
            mtype = meta.get("machineTypeName", "unknown")
            machine_type_dist[mtype] = machine_type_dist.get(mtype, 0) + 1

            if r.status == "RUNNING":
                cpu = float(meta.get("currentCpuUtilization", 50))
                mem = float(meta.get("currentMemoryUtilization", 50))

                if cpu < 10 and mem < 20:
                    idle_resources.append({
                        "name": r.resource_name, "region": r.region,
                        "machine_type": mtype, "cpu_pct": round(cpu, 1),
                        "mem_pct": round(mem, 1),
                        "hourly_cost_usd": float(meta.get("hourlyCost", 0)),
                    })

                if mtype in N1_TO_E2:
                    hourly = float(meta.get("hourlyCost", 0.2))
                    n1_instances.append({
                        "name": r.resource_name, "region": r.region,
                        "current_type": mtype, "recommended_type": N1_TO_E2[mtype],
                        "estimated_annual_savings_usd": round(hourly * 0.28 * 24 * 365, 0),
                    })

            gpu_type = meta.get("gpuType")
            if gpu_type:
                gpu_resources.append({
                    "name": r.resource_name, "region": r.region,
                    "gpu_type": gpu_type, "gpu_count": meta.get("gpuCount", 1),
                    "gpu_util_pct": round(float(meta.get("currentGpuUtilization", 0)), 1),
                    "status": r.status,
                })

        # ── Security findings ────────────────────────────────────────────────
        sec_checks = SecurityCheck.query.filter_by(client_id=self.client_id).all()
        from .sca import SCAAgent
        irs = SCAAgent(self.client_id, self.account_id).compute_irs()

        seen_checks: dict = {}
        for c in sec_checks:
            if c.status not in ("FAIL", "WARN"):
                continue
            key = c.check_id_external or c.check_title or "unknown"
            if key not in seen_checks:
                seen_checks[key] = {
                    "check_id": c.check_id_external,
                    "title": c.check_title,
                    "severity": c.severity,
                    "status": c.status,
                    "affected_resources": 0,
                }
            seen_checks[key]["affected_resources"] += 1

        security_findings = sorted(
            seen_checks.values(),
            key=lambda x: {"critical": 0, "high": 1, "medium": 2, "low": 3}.get(x["severity"], 4),
        )

        # ── Recommendations ──────────────────────────────────────────────────
        recs = (
            Recommendation.query
            .filter_by(client_id=self.client_id, status="new")
            .order_by(Recommendation.potential_savings.desc())
            .limit(20).all()
        )
        rec_list = [
            {
                "title": r.title,
                "severity": r.severity,
                "savings_usd_annual": round(float(r.potential_savings or 0), 2),
                "agent": r.agent_source,
                "description": (r.description_md or "")[:200],
            }
            for r in recs
        ]

        # ── GKE clusters ─────────────────────────────────────────────────────
        gke_clusters = []
        try:
            import requests
            resp = requests.get(
                f"{Config.MOCK_GCP_BASE_URL}/container/v1/projects/{Config.GCP_PROJECT_ID}/locations/-/clusters",
                timeout=5,
            )
            for c in resp.json().get("clusters", []):
                gke_clusters.append({
                    "name": c["name"], "region": c.get("location"),
                    "master_version": c.get("currentMasterVersion"),
                    "node_version": c.get("currentNodeVersion"),
                    "node_count": c.get("nodeCount"),
                    "eol_date": c.get("endOfLifeDate"),
                    "release_channel": c.get("releaseChannel", {}).get("channel"),
                    "is_approaching_eol": c.get("endOfLifeDate", "9999") < "2026-12-31",
                })
        except Exception as e:
            log.debug("GKE fetch failed: %s", e)

        # ── DevOps-restricted context (no org billing) ───────────────────────
        extended = self._build_extended_blocks()
        if role == "devops":
            return json.dumps({
                "company": "ScaleTech",
                "cloud_provider": "GCP",
                "as_of": datetime.utcnow().isoformat(),
                "context_scope": "infrastructure-only (org billing restricted)",
                "compute": {
                    "total_instances": len(compute),
                    "machine_type_distribution": machine_type_dist,
                    "idle_instances": idle_resources[:15],
                    "n1_modernisation_candidates": n1_instances[:15],
                    "gpu_instances": gpu_resources,
                },
                "security": {
                    "irs_score": irs.get("score"),
                    "pass_rate_pct": irs.get("pass_rate"),
                    "critical_failures": irs.get("critical_count"),
                    "high_failures": irs.get("high_count"),
                    "findings": security_findings[:20],
                },
                "recommendations": [r for r in rec_list if r["agent"] == "CCOA"],
                "gke_clusters": gke_clusters,
                **extended,
            }, indent=2)

        # ── Full context for exec / techlead ─────────────────────────────────
        from sqlalchemy import func, text

        monthly_rows = (
            db.session.query(
                func.date_trunc("month", BillingData.date_day).label("month"),
                func.sum(BillingData.total_cost).label("total"),
            )
            .filter(BillingData.client_id == self.client_id)
            .group_by(text("month"))
            .order_by(text("month"))
            .limit(12).all()
        )
        billing_trend = [
            {"period": str(r.month)[:7], "total_usd": round(float(r.total), 2)}
            for r in monthly_rows
        ]

        game_rows = (
            db.session.query(
                BillingData.game_title,
                func.sum(BillingData.total_cost).label("total"),
            )
            .filter(
                BillingData.client_id == self.client_id,
                BillingData.date_day >= text("CURRENT_DATE - INTERVAL '30 days'"),
            )
            .group_by(BillingData.game_title)
            .order_by(func.sum(BillingData.total_cost).desc())
            .all()
        )
        billing_by_game = [
            {"game": r.game_title, "last_30d_usd": round(float(r.total), 2)}
            for r in game_rows
        ]

        mtd = db.session.query(func.sum(BillingData.total_cost)).filter(
            BillingData.client_id == self.client_id,
            BillingData.date_day >= text("DATE_TRUNC('month', CURRENT_DATE)"),
        ).scalar()

        return json.dumps({
            "company": "NexGen Studios",
            "cloud_provider": "GCP",
            "as_of": datetime.utcnow().isoformat(),
            "billing": {
                "mtd_spend_usd": round(float(mtd or 0), 2),
                "monthly_trend": billing_trend,
                "by_game_last_30d": billing_by_game,
                "total_projected_annual_savings_usd": round(
                    sum(r["savings_usd_annual"] for r in rec_list), 2
                ),
            },
            "compute": {
                "total_instances": len(compute),
                "machine_type_distribution": machine_type_dist,
                "idle_instances": idle_resources[:15],
                "n1_modernisation_candidates": n1_instances[:15],
                "gpu_instances": gpu_resources,
            },
            "security": {
                "irs_score": irs.get("score"),
                "pass_rate_pct": irs.get("pass_rate"),
                "total_checks": irs.get("total_checks"),
                "passed": irs.get("passed"),
                "critical_failures": irs.get("critical_count"),
                "high_failures": irs.get("high_count"),
                "findings": security_findings[:20],
            },
            "recommendations": rec_list,
            "gke_clusters": gke_clusters,
            **extended,
        }, indent=2)

    # ── Slice builders ────────────────────────────────────────────────────────
    # The full snapshot is large. Most user questions only need one slice.
    # Each slice returns a JSON string ≤ ~10 KB so we fit comfortably under
    # Gemini's CachedContent minimum-token thresholds AND save tokens on the
    # per-question call.

    def _build_slice_snapshot(self, role: str, slice_name: str) -> str:
        """Return a JSON snapshot for a single slice. Falls back to the full
        snapshot if the slice key is unknown."""
        full = json.loads(self._build_context_snapshot(role=role))

        if slice_name == "billing":
            keys = ("company", "cloud_provider", "as_of", "billing")
        elif slice_name == "recommendations":
            keys = ("company", "cloud_provider", "as_of", "recommendations",
                    "savings_by_category")
        elif slice_name == "infra":
            keys = ("company", "cloud_provider", "as_of", "compute",
                    "databases", "caches", "kubernetes", "network", "storage",
                    "gke_clusters")
        elif slice_name == "insights":
            # IRS + critical/high findings + top-3 recs + savings rollup.
            insights = {
                "company":          full.get("company"),
                "cloud_provider":   full.get("cloud_provider"),
                "as_of":            full.get("as_of"),
                "security":         full.get("security"),
                "top_recommendations": (full.get("recommendations") or [])[:5],
                "savings_by_category": full.get("savings_by_category"),
                "billing_summary":  {
                    k: (full.get("billing") or {}).get(k)
                    for k in ("mtd_spend_usd", "total_projected_annual_savings_usd")
                },
            }
            return json.dumps(insights, indent=2)
        else:
            # comprehensive — return the whole thing (already trimmed elsewhere)
            return json.dumps(full, indent=2)

        sliced = {k: full[k] for k in keys if k in full}
        return json.dumps(sliced, indent=2)


    # ── Celery: build and cache snapshots per role ────────────────────────────

    def build_and_store_cache(self):
        """
        Hourly Celery task — produces:
          1. A Redis snapshot per (role, slice) so inline mode always has a
             prebuilt context blob (no DB round-trip per query).
          2. A Gemini CachedContent per (role, slice) so most questions hit a
             pre-paid context cache and only pay for the question tokens.
          3. A comprehensive (role, "comprehensive") cache as the fallback for
             questions stage 1 can't classify, OR if a per-slice cache create
             fails (free-tier cache count limits, etc.).

        On free-tier quota exhaustion: per-slice cache creates fail silently
        and `_stage2_analyse` will fall through to inline-slice → comprehensive
        cache → comprehensive inline → giving up.
        """
        r    = get_redis()
        genai = _get_gemini_client()

        for role in ("executive", "techlead", "devops"):
            full_snapshot = self._build_context_snapshot(role=role)
            r.setex(
                REDIS_KEY_SNAPSHOT.format(self.client_id, role),
                CACHE_TTL_SECONDS + 600,
                full_snapshot,
            )

            # ── Per-slice Redis snapshots (always built, cheap) ─────────
            slice_snaps = {}
            for slice_name in CACHE_SLICES:
                snap = (full_snapshot if slice_name == "comprehensive"
                        else self._build_slice_snapshot(role, slice_name))
                slice_snaps[slice_name] = snap
                r.setex(
                    REDIS_KEY_SLICE_SNAP.format(self.client_id, role, slice_name),
                    CACHE_TTL_SECONDS + 600,
                    snap,
                )
            log.info(
                "IIAA: snapshots stored for role=%s — sizes: %s",
                role,
                {k: len(v) for k, v in slice_snaps.items()},
            )

            if not genai:
                continue

            # ── Per-slice Gemini caches ─────────────────────────────────
            # Try them in priority order — comprehensive last so even if the
            # quota cap kicks in mid-way we still have the most-used slices
            # cached.
            slice_priority = ("billing", "infra", "recommendations", "insights", "comprehensive")
            for slice_name in slice_priority:
                if not _rate_limit_ok(needed=1):
                    log.warning(
                        "IIAA: RPD/RPM tight, skipping cache create for %s/%s",
                        role, slice_name,
                    )
                    break

                system_prompt  = _STAGE2_PROMPTS[role]
                system_content = (
                    f"{system_prompt}\n\n"
                    f"INFRASTRUCTURE CONTEXT (slice='{slice_name}', "
                    f"as of {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC):\n"
                    f"{slice_snaps[slice_name][:30000]}"
                )

                # Drop the previous version of this slice cache.
                key = REDIS_KEY_SLICE_NAME.format(self.client_id, role, slice_name)
                old_name = r.get(key)
                if old_name:
                    try:
                        stale = genai.caching.CachedContent.get(old_name)
                        stale.delete()
                    except Exception:
                        pass

                try:
                    _record_request()
                    cache = genai.caching.CachedContent.create(
                        model=f"models/{Config.GEMINI_MODEL_PRO}",
                        display_name=f"cco-{role}-{slice_name}-{self.client_id[:8]}",
                        system_instruction=system_content,
                        ttl=timedelta(seconds=CACHE_TTL_SECONDS),
                    )
                    r.setex(key, CACHE_TTL_SECONDS - 120, cache.name)
                    # Maintain the legacy single-cache key pointing at the
                    # comprehensive slice for backward compat.
                    if slice_name == "comprehensive":
                        r.setex(
                            REDIS_KEY_CACHE_NAME.format(self.client_id, role),
                            CACHE_TTL_SECONDS - 120, cache.name,
                        )
                    log.info(
                        "IIAA: Gemini cache created for %s/%s → %s",
                        role, slice_name, cache.name,
                    )
                except Exception as e:
                    msg = str(e).lower()
                    if "minimum" in msg and "token" in msg:
                        log.info(
                            "IIAA: slice %s/%s too small for Gemini cache (%s) — inline only",
                            role, slice_name, e,
                        )
                    elif "quota" in msg or "limit" in msg:
                        log.warning(
                            "IIAA: cache quota hit at %s/%s (%s) — stopping further creates",
                            role, slice_name, e,
                        )
                        break
                    else:
                        log.info(
                            "IIAA: cache create failed for %s/%s (%s) — inline fallback active",
                            role, slice_name, e,
                        )

    # ── Flask: synchronous query answering ───────────────────────────────────

    def answer(self, query: str, persona: str) -> tuple[str, dict]:
        response = (
            self._ask_gemini(query, persona)
            or self._ask_ollama(query, persona)
            or (
                "The AI service is currently unavailable. Please check your Gemini API key "
                "in the backend `.env` file (`GEMINI_API_KEY=`) and restart the backend."
            )
        )

        data = {}
        q = query.lower()
        if persona in ("executive", "techlead"):
            if any(kw in q for kw in ("cost", "spend", "forecast", "budget", "saving")):
                try:
                    from .ccoa import CCOAAgent
                    data["forecast"] = CCOAAgent(self.client_id, self.account_id).build_forecast(months_ahead=6)
                except Exception:
                    pass
            if any(kw in q for kw in ("security", "compliance", "irs", "cis")):
                try:
                    from .sca import SCAAgent
                    data["irs"] = SCAAgent(self.client_id, self.account_id).compute_irs()
                except Exception:
                    pass

        return response, data

    def _ask_gemini(self, query: str, persona: str) -> str | None:
        """Two-model pipeline:

        Stage 1 (flash-lite)  — input parsing: raw question → structured brief
        Stage 2 (pro)         — heavy analysis over full infra context → JSON findings
        Stage 3 (flash-lite)  — role-appropriate markdown formatting

        Rationale: flash-lite is cheap and latency-low for short I/O work;
        gemini-2.5-pro is reserved for the one call that actually needs the
        30KB infrastructure snapshot. Cached responses bypass all three stages.
        """
        genai = _get_gemini_client()
        if not genai:
            return None

        redis = get_redis()

        # ── 1. Response cache — free hit, costs 0 RPD across all stages ──
        q_hash   = hashlib.md5(f"{persona}:{query.lower().strip()}".encode()).hexdigest()[:16]
        resp_key = REDIS_KEY_RESPONSE.format(self.client_id, persona, q_hash)
        cached   = redis.get(resp_key)
        if cached:
            log.info("IIAA: response cache hit (persona=%s)", persona)
            return cached

        # ── 2. Proactive rate-limit guard (3 stages → need ≥3 RPM budget) ─
        if not _rate_limit_ok(needed=3):
            return (
                "⚠️ The AI assistant is temporarily rate-limited. "
                "Please wait ~60 seconds and try again."
            )

        # ── Stage 1: flash-lite input parsing ─────────────────────────────
        brief = self._stage1_interpret(query, persona)
        if brief is None:
            log.info("IIAA: stage 1 failed; falling back to inline single-call mode")
            return self._single_call_fallback(query, persona, resp_key)

        # ── Stage 2: pro analysis with full infra context ────────────────
        findings = self._stage2_analyse(brief, persona)
        if findings is None:
            log.info("IIAA: stage 2 failed; falling back to inline single-call mode")
            return self._single_call_fallback(query, persona, resp_key)

        # ── Stage 3: flash-lite role-appropriate formatting ──────────────
        final = self._stage3_format(query, brief, findings, persona)
        if final is None:
            # Last-resort: hand-format the JSON so the user isn't left empty
            final = self._minimal_format_fallback(query, brief, findings, persona)

        redis.setex(resp_key, RESPONSE_CACHE_TTL, final)
        return final

    # ── Pipeline stages ──────────────────────────────────────────────────
    def _stage1_interpret(self, query: str, persona: str) -> dict | None:
        """LITE — parse user input into a structured brief."""
        genai = _get_gemini_client()
        prompt = _STAGE1_INTERPRET.format(role=_ROLE_LABELS.get(persona, persona), query=query)
        text = self._generate(
            model_name=Config.GEMINI_MODEL_LITE,
            system_instruction=None,
            user_content=prompt,
            stage_label="stage1",
        )
        if not text:
            return None
        return self._parse_json(text, stage_label="stage1")

    def _stage2_analyse(self, brief: dict, persona: str) -> dict | None:
        """PRO — heavy analysis. Tries the slice cache the input router asked
        for first, then per-slice inline, then comprehensive cache, then
        comprehensive inline. Each fallback step is logged so cache misses are
        debuggable.
        """
        genai = _get_gemini_client()
        redis = get_redis()

        system_prompt = _STAGE2_PROMPTS.get(persona, _STAGE2_ANALYSE_TECHLEAD)

        # Pick the slice — stage 1's classifier output, with intent fallback.
        slice_name = brief.get("cache_slice")
        if slice_name not in CACHE_SLICES:
            slice_name = INTENT_TO_SLICE.get(brief.get("intent", "general"), DEFAULT_SLICE)

        user_content = (
            f"Refined question: {brief.get('refined_query') or brief.get('raw_query', '')}\n"
            f"Intent: {brief.get('intent', 'general')}\n"
            f"Focus areas: {', '.join(brief.get('focus_areas', []) or ['general'])}\n"
            f"Selected context slice: {slice_name}\n\n"
            "Produce the JSON findings now."
        )

        # ── Attempt order: (slice cache, slice inline, comp cache, comp inline) ─
        attempts = [
            ("cache",  REDIS_KEY_SLICE_NAME.format(self.client_id, persona, slice_name),
                       REDIS_KEY_SLICE_SNAP.format(self.client_id, persona, slice_name)),
            ("inline", None,
                       REDIS_KEY_SLICE_SNAP.format(self.client_id, persona, slice_name)),
        ]
        if slice_name != DEFAULT_SLICE:
            attempts += [
                ("cache",  REDIS_KEY_SLICE_NAME.format(self.client_id, persona, DEFAULT_SLICE),
                           REDIS_KEY_SNAPSHOT.format(self.client_id, persona)),
                ("inline", None, REDIS_KEY_SNAPSHOT.format(self.client_id, persona)),
            ]
        else:
            # Already on comprehensive — also fall back to legacy single-cache key.
            attempts += [
                ("cache",  REDIS_KEY_CACHE_NAME.format(self.client_id, persona),
                           REDIS_KEY_SNAPSHOT.format(self.client_id, persona)),
                ("inline", None, REDIS_KEY_SNAPSHOT.format(self.client_id, persona)),
            ]

        for mode, cache_key, snap_key in attempts:
            if mode == "cache":
                cache_name = redis.get(cache_key)
                if not cache_name:
                    continue
                try:
                    _record_request()
                    model = genai.GenerativeModel.from_cached_content(cached_content=cache_name)
                    log.info("IIAA: stage2 using cache key=%s (slice=%s)", cache_key, slice_name)
                    result = model.generate_content(user_content)
                    return self._parse_json(result.text, stage_label="stage2")
                except Exception as e:
                    if "404" in str(e) or "not found" in str(e).lower():
                        redis.delete(cache_key)
                        log.info("IIAA: stage2 cache %s expired, falling through", cache_key)
                        continue
                    if _is_rate_limit_error(e):
                        log.warning("IIAA: stage2 rate limited (%s)", e)
                        return None
                    log.warning("IIAA: stage2 cache call failed (%s) — next fallback", e)
                    continue
            else:
                # inline mode
                snapshot = redis.get(snap_key)
                if not snapshot:
                    snapshot = (self._build_slice_snapshot(persona, slice_name)
                                if snap_key.endswith(slice_name)
                                else self._build_context_snapshot(role=persona))
                system_instruction = (
                    f"{system_prompt}\n\n"
                    f"INFRASTRUCTURE CONTEXT (slice='{slice_name}', "
                    "authoritative — use exact figures):\n"
                    f"{snapshot[:30000]}"
                )
                text = self._generate(
                    model_name=Config.GEMINI_MODEL_PRO,
                    system_instruction=system_instruction,
                    user_content=user_content,
                    stage_label=f"stage2-inline-{slice_name}",
                )
                if text:
                    return self._parse_json(text, stage_label="stage2")
        return None

    def _stage3_format(self, original_query: str, brief: dict,
                       findings: dict, persona: str) -> str | None:
        """LITE — format findings into role-appropriate markdown."""
        prompt = _STAGE3_FORMAT.format(
            role_label=_ROLE_LABELS.get(persona, persona),
            original_query=original_query,
            brief_json=json.dumps(brief, indent=2),
            findings_json=json.dumps(findings, indent=2),
            role_tone=_STAGE3_ROLE_TONE.get(persona, _STAGE3_ROLE_TONE["techlead"]),
        )
        return self._generate(
            model_name=Config.GEMINI_MODEL_LITE,
            system_instruction=None,
            user_content=prompt,
            stage_label="stage3",
        )

    # ── Shared low-level Gemini call with retries ────────────────────────
    def _generate(self, *, model_name: str, system_instruction: str | None,
                  user_content: str, stage_label: str) -> str | None:
        """Single Gemini call with exponential-backoff retry on rate limits."""
        genai = _get_gemini_client()
        for attempt in range(3):
            try:
                kwargs = {"model_name": model_name}
                if system_instruction:
                    kwargs["system_instruction"] = system_instruction
                model = genai.GenerativeModel(**kwargs)
                _record_request()
                result = model.generate_content(user_content)
                return result.text
            except Exception as e:
                err = str(e)
                if _is_rate_limit_error(e) and attempt < 2:
                    wait = (2 ** attempt) + random.uniform(0.5, 1.5)
                    log.warning("IIAA %s: rate-limited, retry in %.1fs", stage_label, wait)
                    time.sleep(wait)
                    continue
                if "404" in err or "not found" in err.lower():
                    log.warning("IIAA %s: model %s not available (%s)", stage_label, model_name, err)
                    return None
                log.warning("IIAA %s: %s error (%s)", stage_label, model_name, err)
                return None
        return None

    @staticmethod
    def _parse_json(text: str, *, stage_label: str) -> dict | None:
        """Parse JSON returned by a Gemini stage, tolerating markdown fences."""
        if not text:
            return None
        raw = text.strip()
        # strip ```json ... ``` or ``` ... ``` fences if the model slipped one in
        if raw.startswith("```"):
            first_nl = raw.find("\n")
            if first_nl != -1:
                raw = raw[first_nl + 1:]
            if raw.endswith("```"):
                raw = raw[:-3]
            raw = raw.strip()
        try:
            return json.loads(raw)
        except Exception as e:
            log.warning("IIAA %s: JSON parse failed (%s); first 200 chars: %s",
                        stage_label, e, raw[:200])
            return None

    def _single_call_fallback(self, query: str, persona: str, resp_key: str) -> str | None:
        """Collapse the 3-stage pipeline into a single flash call when stage1/2 fails.

        Uses the legacy system prompt + inline snapshot so the user always gets
        a usable answer even if the pro tier is unavailable.
        """
        genai = _get_gemini_client()
        if not genai:
            return None
        redis = get_redis()
        snapshot = redis.get(REDIS_KEY_SNAPSHOT.format(self.client_id, persona)) \
            or self._build_context_snapshot(role=persona)
        system_prompt = _SYSTEM_PROMPTS.get(persona, _PROMPT_TECHLEAD)
        system_instruction = (
            f"{system_prompt}\n\n"
            f"INFRASTRUCTURE CONTEXT (use these exact figures for all factual claims):\n"
            f"{snapshot[:30000]}"
        )
        text = self._generate(
            model_name=Config.GEMINI_MODEL,
            system_instruction=system_instruction,
            user_content=f"Question: {query}",
            stage_label="fallback",
        )
        if text:
            redis.setex(resp_key, RESPONSE_CACHE_TTL, text)
        return text

    @staticmethod
    def _minimal_format_fallback(query: str, brief: dict, findings: dict, persona: str) -> str:
        """Hand-format the JSON findings if stage 3 can't produce markdown."""
        cq = brief.get("clarifying_questions") or []
        cq_md = "\n".join(f"{i+1}. {q}" for i, q in enumerate(cq)) if cq else "None — the question is unambiguous."
        kf = findings.get("key_findings") or []
        kf_md = "\n".join(f"- {f}" for f in kf) if kf else "- No findings produced."
        return (
            f"**Understanding**\n{brief.get('refined_query', query)}\n\n"
            f"**Clarifying Questions**\n{cq_md}\n\n"
            f"**Answer**\n{kf_md}"
        )

    def _ask_ollama(self, query: str, persona: str) -> str | None:
        if not Config.ENABLE_LOCAL_LLM:
            return None
        try:
            import requests
            r = get_redis()
            snapshot = (
                r.get(REDIS_KEY_SNAPSHOT.format(self.client_id, persona))
                or self._build_context_snapshot(role=persona)
            )
            system_prompt = _SYSTEM_PROMPTS.get(persona, _PROMPT_TECHLEAD)
            prompt = (
                f"{system_prompt}\n\n"
                f"INFRASTRUCTURE CONTEXT:\n{snapshot[:8000]}\n\n"
                f"Question: {query}\n\nAnswer:"
            )
            resp = requests.post(
                f"{Config.OLLAMA_BASE_URL}/api/generate",
                json={"model": Config.OLLAMA_MODEL, "prompt": prompt, "stream": False},
                timeout=60,
            )
            resp.raise_for_status()
            return resp.json().get("response") or None
        except Exception as e:
            log.warning("Ollama query failed: %s", e)
            return None
