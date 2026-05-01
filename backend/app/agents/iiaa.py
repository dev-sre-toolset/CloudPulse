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
REDIS_KEY_SNAPSHOT   = "iiaa:cache:{}:snapshot:{}"
REDIS_KEY_RESPONSE   = "iiaa:resp:{}:{}:{}"

# ── In-process rate limit state ───────────────────────────────────────────────
# Gemini 2.5 Flash free tier: 5 RPM, 20 RPD.
_RPM_LIMIT        = 4    # stay 1 below hard limit
_RPD_LIMIT        = 18   # leave 2 for cache creation tasks
_rpm_timestamps: list = []
_daily_state      = {"date": "", "count": 0}


def _rate_limit_ok() -> bool:
    global _rpm_timestamps, _daily_state
    now   = time.monotonic()
    today = datetime.utcnow().date().isoformat()
    _rpm_timestamps = [t for t in _rpm_timestamps if now - t < 60]
    if len(_rpm_timestamps) >= _RPM_LIMIT:
        log.warning("IIAA: RPM limit reached (%d/min)", _RPM_LIMIT)
        return False
    if _daily_state["date"] != today:
        _daily_state = {"date": today, "count": 0}
    if _daily_state["count"] >= _RPD_LIMIT:
        log.warning("IIAA: RPD limit reached (%d/day)", _RPD_LIMIT)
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
    def __init__(self, client_id: str):
        self.client_id = client_id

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
        agent_c = _ccoa_mod.CCOAAgent(self.client_id)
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
        irs = SCAAgent(self.client_id).compute_irs()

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

    # ── Celery: build and cache snapshots per role ────────────────────────────

    def build_and_store_cache(self):
        """
        Hourly Celery task:
          1. Build fresh snapshot from DB + GCP mock → store in Redis (always)
          2. Create/refresh Gemini CachedContent → context pre-processed once by Gemini
             Subsequent queries reference the cache name: only question tokens are sent.
          3. Store cache name in Redis so Flask workers can use it.
        """
        r    = get_redis()
        genai = _get_gemini_client()

        for role in ("executive", "techlead", "devops"):
            snapshot = self._build_context_snapshot(role=role)
            r.setex(
                REDIS_KEY_SNAPSHOT.format(self.client_id, role),
                CACHE_TTL_SECONDS + 600,
                snapshot,
            )
            log.info("IIAA: snapshot stored in Redis for role=%s (%d bytes)", role, len(snapshot))

            if not genai:
                continue

            # Respect RPD budget — cache creation costs 1 RPD per role
            if not _rate_limit_ok():
                log.warning("IIAA: RPD/RPM budget tight, skipping cache creation for role=%s", role)
                continue

            system_prompt   = _SYSTEM_PROMPTS[role]
            system_content  = (
                f"{system_prompt}\n\n"
                f"INFRASTRUCTURE CONTEXT (live data as of {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC):\n"
                f"{snapshot[:30000]}"
            )

            # Delete stale Gemini cache before creating a fresh one
            old_name = r.get(REDIS_KEY_CACHE_NAME.format(self.client_id, role))
            if old_name:
                try:
                    stale = genai.caching.CachedContent.get(old_name)
                    stale.delete()
                    log.info("IIAA: deleted stale Gemini cache for role=%s", role)
                except Exception:
                    pass  # already expired or never existed

            try:
                _record_request()
                cache = genai.caching.CachedContent.create(
                    model=f"models/{Config.GEMINI_MODEL}",
                    display_name=f"cco-{role}-{self.client_id[:8]}",
                    system_instruction=system_content,
                    ttl=timedelta(seconds=CACHE_TTL_SECONDS),
                )
                # Store with slightly shorter TTL so we rebuild before Gemini expires it
                r.setex(
                    REDIS_KEY_CACHE_NAME.format(self.client_id, role),
                    CACHE_TTL_SECONDS - 120,
                    cache.name,
                )
                log.info("IIAA: Gemini context cache created for role=%s → %s", role, cache.name)
            except Exception as e:
                log.info(
                    "IIAA: Gemini context caching unavailable for role=%s (%s) — inline mode active",
                    role, e,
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
                    data["forecast"] = CCOAAgent(self.client_id).build_forecast(months_ahead=6)
                except Exception:
                    pass
            if any(kw in q for kw in ("security", "compliance", "irs", "cis")):
                try:
                    from .sca import SCAAgent
                    data["irs"] = SCAAgent(self.client_id).compute_irs()
                except Exception:
                    pass

        return response, data

    def _ask_gemini(self, query: str, persona: str) -> str | None:
        genai = _get_gemini_client()
        if not genai:
            return None

        redis = get_redis()

        # ── 1. Response cache — free hit, costs 0 RPD ─────────────────────
        q_hash    = hashlib.md5(f"{persona}:{query.lower().strip()}".encode()).hexdigest()[:16]
        resp_key  = REDIS_KEY_RESPONSE.format(self.client_id, persona, q_hash)
        cached    = redis.get(resp_key)
        if cached:
            log.info("IIAA: response cache hit (persona=%s)", persona)
            return cached

        # ── 2. Proactive rate limit guard ─────────────────────────────────
        if not _rate_limit_ok():
            return (
                "⚠️ The AI assistant is temporarily rate-limited "
                "(Gemini 2.5 Flash free tier: 5 RPM / 20 RPD). "
                "Please wait ~60 seconds and try again."
            )

        # ── 3. Resolve model — prefer Gemini cache, fall back to inline ───
        cache_name = redis.get(REDIS_KEY_CACHE_NAME.format(self.client_id, persona))

        # Inline fallback: Redis snapshot → live build
        def _inline_model(model_name: str):
            snapshot = redis.get(REDIS_KEY_SNAPSHOT.format(self.client_id, persona))
            if not snapshot:
                log.info("IIAA: building live snapshot for persona=%s", persona)
                snapshot = self._build_context_snapshot(role=persona)
            system_prompt = _SYSTEM_PROMPTS.get(persona, _PROMPT_TECHLEAD)
            return genai.GenerativeModel(
                model_name=model_name,
                system_instruction=(
                    f"{system_prompt}\n\n"
                    f"INFRASTRUCTURE CONTEXT (use these exact figures for all factual claims):\n"
                    f"{snapshot[:30000]}"
                ),
            )

        # ── 4. Generate with model fallback + retry on rate limits ────────
        model_candidates = list(dict.fromkeys([
            Config.GEMINI_MODEL,
            "gemini-2.5-flash",
            "gemini-2.5-flash-preview-05-20",
        ]))

        for model_name in model_candidates:
            use_cache = bool(cache_name)

            for attempt in range(3):
                try:
                    if use_cache:
                        model = genai.GenerativeModel.from_cached_content(
                            cached_content=cache_name
                        )
                        log.info("IIAA: using Gemini context cache (persona=%s)", persona)
                    else:
                        model = _inline_model(model_name)
                        log.info("IIAA: using inline context (persona=%s, model=%s)", persona, model_name)

                    _record_request()
                    result = model.generate_content(f"Question: {query}")
                    text   = result.text

                    # Persist response in Redis
                    redis.setex(resp_key, RESPONSE_CACHE_TTL, text)
                    return text

                except Exception as e:
                    err = str(e)

                    if use_cache and ("404" in err or "not found" in err.lower()):
                        # Gemini cache expired — fall back to inline for this request
                        log.info("IIAA: Gemini cache expired for persona=%s, switching to inline", persona)
                        redis.delete(REDIS_KEY_CACHE_NAME.format(self.client_id, persona))
                        use_cache  = False
                        cache_name = None
                        continue  # retry same model, now inline

                    if _is_rate_limit_error(e):
                        if attempt < 2:
                            wait = (2 ** attempt) + random.uniform(0.5, 1.5)
                            log.warning("IIAA: rate limited, retrying in %.1fs", wait)
                            time.sleep(wait)
                            continue
                        return (
                            "⚠️ Gemini rate limit hit after retries. "
                            "Please wait a minute and try again."
                        )

                    if "404" in err or "not found" in err.lower():
                        log.warning("IIAA: model %s not found, trying next", model_name)
                        break  # next model candidate

                    log.warning("IIAA: Gemini error (model=%s): %s", model_name, e)
                    break  # non-retriable, try next model

        log.warning("IIAA: all model candidates exhausted for persona=%s", persona)
        return None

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
