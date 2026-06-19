"""
SCA — Security & Compliance Agent
====================================
Scans security check results, computes Infrastructure Reliability Score (IRS),
and generates security recommendations per CIS benchmark findings.
"""
import logging
from datetime import datetime

from sqlalchemy import select

from ..extensions import db
from ..models import SecurityCheck, Recommendation, Resource

log = logging.getLogger(__name__)

SEVERITY_WEIGHT = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}


class SCAAgent:
    def __init__(self, client_id: str, account_id: str | None = None):
        self.client_id = client_id
        # When set, compute_irs / compliance_trend scope to a single CloudAccount;
        # when None they aggregate across all of the org's accounts. The write
        # path stamps each rec with its source finding's account_id.
        self.account_id = account_id

    def _scope_account(self, query, model):
        if self.account_id:
            return query.filter(model.account_id == self.account_id)
        return query

    def run(self):
        log.info("SCA: running for client %s", self.client_id)
        try:
            self._clear_old_recommendations()
            self._generate_security_recommendations()
            db.session.commit()
            log.info("SCA: done")
        except Exception as e:
            db.session.rollback()
            log.error("SCA failed: %s", e)
            raise

    def _clear_old_recommendations(self):
        # Use synchronize_session=False + expire_all to avoid the SQLAlchemy
        # _indexes_for_keys NotImplementedError that can occur when a
        # bulk-delete's 'evaluate' mode is followed by another ORM SELECT in
        # the same session.
        Recommendation.query.filter_by(
            client_id=self.client_id, agent_source="SCA", status="new"
        ).delete(synchronize_session=False)
        db.session.flush()
        db.session.expire_all()

    def _generate_security_recommendations(self):
        # Use 2.x-style select() + scalars() to avoid legacy Query API cache
        # collisions that can surface after a bulk-delete in the same session.
        stmt = (
            select(SecurityCheck)
            .where(SecurityCheck.client_id == self.client_id)
            .where(SecurityCheck.status.in_(["FAIL", "WARN"]))
        )
        checks = db.session.execute(stmt).scalars().all()

        # Group by (account, check) so each recommendation belongs to exactly one
        # account and can be filtered per-account on the dashboards.
        grouped: dict[tuple, list] = {}
        for c in checks:
            key = (c.account_id, c.check_id_external or c.check_title or "unknown")
            grouped.setdefault(key, []).append(c)

        for (account_id, check_key), items in grouped.items():
            example = items[0]
            severity = example.severity or "medium"
            count = len(items)

            persona = "techlead" if severity in ("critical", "high") else "devops"
            rec = Recommendation(
                client_id=self.client_id,
                account_id=account_id,
                agent_source="SCA",
                persona=persona,
                severity=severity,
                category="security",
                subcategory=(example.check_id_external or "cis").lower(),
                title=f"[{example.check_id_external}] {example.check_title} — {count} resource(s) affected",
                description_md=(
                    f"**{count}** resource(s) failed check `{example.check_id_external}`: "
                    f"_{example.check_title}_.\n\n"
                    f"**Finding:** {example.finding_details}\n\n"
                    f"**Standard:** CIS GCP Benchmark"
                ),
                remediation_steps_json=[
                    f"Review all {count} affected resources in GCP Console",
                    f"Apply remediation: {example.remediation_link or 'See CIS GCP guide'}",
                    "Re-run compliance scan to verify fix",
                    "Update runbook with date of remediation",
                ],
                potential_savings=0,
            )
            db.session.add(rec)

        # Public database special alert
        resources = Resource.query.filter_by(client_id=self.client_id).all()
        for r in resources:
            meta = r.raw_metadata_json or {}
            if meta.get("publicAccessEnabled"):
                rec = Recommendation(
                    client_id=self.client_id,
                    account_id=r.account_id,
                    resource_id=r.resource_id,
                    agent_source="SCA",
                    persona="techlead",
                    severity="critical",
                    category="security",
                    subcategory="public_access",
                    title=f"CRITICAL: {r.resource_name} has PUBLIC network access enabled",
                    description_md=(
                        f"**{r.resource_name}** (type: `{r.resource_type}`, region: `{r.region}`) "
                        "is accessible from the public internet. This violates CIS-GCP-6.2 "
                        "and represents an immediate data breach risk."
                    ),
                    remediation_steps_json=[
                        f"Immediately revoke public IP from {r.resource_name}",
                        "Configure VPC Service Controls to restrict access",
                        "Enable Cloud Armor for any required external access",
                        "Notify Security team and file incident report",
                    ],
                    potential_savings=0,
                )
                db.session.add(rec)

    def compute_irs(self) -> dict:
        """
        Compute Infrastructure Reliability Score (IRS): 0–100.
        Combines security posture (60%), misconfiguration count (25%), compliance trend (15%).
        """
        checks = self._scope_account(
            SecurityCheck.query.filter_by(client_id=self.client_id), SecurityCheck
        ).all()
        if not checks:
            return {"score": 0, "components": {}}

        total = len(checks)
        passed = sum(1 for c in checks if c.status == "PASS")
        failed_by_sev = {}
        for c in checks:
            if c.status == "FAIL":
                failed_by_sev[c.severity] = failed_by_sev.get(c.severity, 0) + 1

        # Security posture component (60%)
        pass_rate = passed / total if total else 0
        security_score = pass_rate * 60

        # Misconfiguration penalty (25%)
        penalty = sum(
            count * SEVERITY_WEIGHT.get(sev, 1)
            for sev, count in failed_by_sev.items()
        )
        max_penalty = total * 4
        misconfig_score = max(0, 25 * (1 - penalty / max_penalty)) if max_penalty else 25

        # Compliance trend (15%) — approximate from recent checks
        recent_failed = sum(
            1 for c in checks if c.status == "FAIL" and c.severity in ("critical", "high")
        )
        trend_score = max(0, 15 * (1 - recent_failed / max(total * 0.2, 1)))

        irs = round(security_score + misconfig_score + trend_score, 1)

        return {
            "score": irs,
            "pass_rate": round(pass_rate * 100, 1),
            "total_checks": total,
            "passed": passed,
            "failed": total - passed,
            "critical_count": failed_by_sev.get("critical", 0),
            "high_count": failed_by_sev.get("high", 0),
            "medium_count": failed_by_sev.get("medium", 0),
            "components": {
                "security_posture": round(security_score, 1),
                "misconfig_penalty": round(misconfig_score, 1),
                "compliance_trend": round(trend_score, 1),
            },
        }

    def compliance_trend(self, days: int = 90) -> list:
        """Simulate 90-day compliance trend (pass rate over time)."""
        import random
        rng = random.Random(f"{self.client_id}:{self.account_id or 'all'}")
        irs = self.compute_irs()
        base_rate = irs.get("pass_rate", 60)

        trend = []
        from datetime import date, timedelta
        today = date.today()
        for i in range(days, 0, -1):
            d = today - timedelta(days=i)
            noise = rng.uniform(-2, 2)
            # Simulate gradual improvement with some dips
            offset = (days - i) * 0.05
            val = max(0, min(100, base_rate - 8 + offset + noise))
            trend.append({"date": d.isoformat(), "pass_rate": round(val, 1)})
        return trend
