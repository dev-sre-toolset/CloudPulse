"""Network-optimisation checks — LBs, IPs, NAT, CDN, VPN, egress."""
from ...models import Resource
from ._helpers import add_rec


def check_idle_load_balancers(agent):
    for r in Resource.query.filter_by(
        client_id=agent.client_id, resource_type="network.loadbalancer"
    ).all():
        meta = r.raw_metadata_json or {}
        if not meta.get("idle"):
            continue
        monthly = meta.get("monthlyCost", 0)
        add_rec(
            agent, resource=r,
            category="network_optimization", subcategory="idle_lb",
            severity="medium" if monthly > 30 else "low", persona="devops",
            title=f"Idle load balancer: {r.resource_name}",
            description=(f"Load balancer **{r.resource_name}** ({meta.get('type')}) has served "
                         f"{meta.get('totalGb30d', 0):.1f} GB in the last 30 days — effectively idle. "
                         f"Delete to save ${monthly}/mo."),
            steps=[
                f"Confirm no DNS records still point to this LB",
                f"Delete forwarding rule(s) and backend service(s)",
                f"`gcloud compute forwarding-rules delete {r.resource_name}-fr-0`",
            ],
            annual_savings=monthly * 12,
        )


def check_unused_static_ips(agent):
    for r in Resource.query.filter_by(
        client_id=agent.client_id, resource_type="network.address"
    ).all():
        meta = r.raw_metadata_json or {}
        if meta.get("inUse"):
            continue
        monthly = meta.get("monthlyCost", 2.92)
        add_rec(
            agent, resource=r,
            category="network_optimization", subcategory="unused_ip",
            severity="low", persona="devops",
            title=f"Release unused static IP: {r.resource_name}",
            description=(f"Static external IP **{r.resource_name}** (address {meta.get('address')}) "
                         f"has been reserved but unused for {meta.get('reservedSinceDays', '?')} days. "
                         "Google charges $2.92/mo for idle reservations."),
            steps=[
                f"`gcloud compute addresses delete {r.resource_name} --region={r.region}`",
            ],
            annual_savings=monthly * 12,
        )


def check_egress_consolidation(agent):
    """Flag high cross-continent inter-region egress — pushes toward intra-region or
    CDN/Interconnect alternatives."""
    for r in Resource.query.filter_by(
        client_id=agent.client_id, resource_type="network.egress"
    ).all():
        meta = r.raw_metadata_json or {}
        rows = meta.get("rows", [])
        cross_cost = sum(row["monthlyCost"] for row in rows
                         if row["destKind"] == "inter_region_cross_continent")
        if cross_cost > 200:
            add_rec(
                agent, resource=r,
                category="network_optimization", subcategory="egress_consolidation",
                severity="high" if cross_cost > 800 else "medium", persona="techlead",
                title=f"Consolidate cross-continent egress from {r.region} (${cross_cost:.0f}/mo)",
                description=(f"Cross-continent inter-region egress out of **{r.region}** totals "
                             f"${cross_cost:.0f}/mo. Mirror hot data into the destination continent "
                             "or front with a CDN/regional cache."),
                steps=[
                    "Identify top flows via Network Analyzer",
                    "Add a regional read-replica in the destination continent",
                    "Evaluate Cloud CDN + regional caches to absorb repeated reads",
                ],
                annual_savings=cross_cost * 0.45 * 12,
            )


def check_cdn_gap(agent):
    for r in Resource.query.filter_by(
        client_id=agent.client_id, resource_type="network.cdn"
    ).all():
        meta = r.raw_metadata_json or {}
        if meta.get("enabled"):
            # Still check for poor cache-hit rate
            hr = meta.get("cacheHitRatio", 100)
            if hr < 55:
                monthly = meta.get("monthlyCost", 0)
                add_rec(
                    agent, resource=r,
                    category="network_optimization", subcategory="cdn_gap",
                    severity="medium", persona="devops",
                    title=f"Improve cache hit ratio on {r.resource_name}: {hr:.0f}%",
                    description=(f"CDN **{r.resource_name}** has a low cache-hit ratio ({hr:.0f}%). "
                                 "Review Cache-Control headers and cache key configuration."),
                    steps=[
                        "Audit origin Cache-Control / Expires headers",
                        "Consider CACHE_ALL_STATIC mode if assets are immutable",
                    ],
                    annual_savings=monthly * 0.25 * 12,
                )
            continue
        # Disabled CDN backend — enabling it saves egress
        egress_gb = meta.get("originEgressGb30d", 0)
        if egress_gb < 200:
            continue
        savings_monthly = egress_gb * 0.08  # assume 80% hit after CDN enabled → save on egress
        add_rec(
            agent, resource=r,
            category="network_optimization", subcategory="cdn_gap",
            severity="medium", persona="devops",
            title=f"Enable Cloud CDN on {r.resource_name}",
            description=(f"Backend **{r.resource_name}** serves {egress_gb:.0f} GB of origin "
                         "egress per 30d with CDN disabled. Enabling CDN cuts egress cost significantly."),
            steps=[
                f"Enable Cloud CDN on the backend service: `gcloud compute backend-services update ... --enable-cdn`",
                "Tune cache key & TTL",
            ],
            annual_savings=savings_monthly * 12,
        )


def check_nat_rightsize(agent):
    for r in Resource.query.filter_by(
        client_id=agent.client_id, resource_type="network.nat"
    ).all():
        meta = r.raw_metadata_json or {}
        peak = meta.get("peakUtilizationPct", 0)
        provisioned = meta.get("natIpAllocatePort", 0)
        monthly = meta.get("monthlyCost", 0)
        if peak < 40 and provisioned >= 128:
            target = max(64, provisioned // 2)
            savings_monthly = monthly * 0.4
            add_rec(
                agent, resource=r,
                category="network_optimization", subcategory="nat_rightsize",
                severity="low", persona="devops",
                title=f"Right-size NAT gateway {r.resource_name}: {provisioned} → {target} ports",
                description=(f"NAT **{r.resource_name}** peaks at {peak:.0f}% of allocated ports "
                             f"({provisioned}). Halve allocation to save ~40%."),
                steps=[
                    f"Reduce min-ports-per-vm to {target}",
                ],
                annual_savings=savings_monthly * 12,
            )


def check_vpn_to_interconnect(agent):
    total_vpn_gb = 0
    total_monthly = 0
    vpns = []
    for r in Resource.query.filter_by(
        client_id=agent.client_id, resource_type="network.vpn"
    ).all():
        meta = r.raw_metadata_json or {}
        gb = meta.get("throughputGb30d", 0)
        total_vpn_gb += gb
        total_monthly += meta.get("monthlyCost", 0)
        vpns.append(r.resource_name)
    # Interconnect break-even is roughly >5 TB/mo sustained
    if total_vpn_gb > 5000 and vpns:
        savings_monthly = total_monthly * 0.35
        # attach to first VPN so the rec has a resource link
        first = Resource.query.filter_by(
            client_id=agent.client_id, resource_type="network.vpn"
        ).first()
        add_rec(
            agent, resource=first,
            category="network_optimization", subcategory="vpn_interconnect",
            severity="medium", persona="techlead",
            title=f"Consider Dedicated Interconnect — {total_vpn_gb:.0f} GB/mo on VPN tunnels",
            description=(f"Aggregate VPN throughput across {len(vpns)} tunnels is "
                         f"{total_vpn_gb:.0f} GB/mo at ${total_monthly:.0f}/mo. Dedicated "
                         "Interconnect breaks even around 5 TB/mo sustained and offers lower egress rates."),
            steps=[
                "Order 10 Gbps Interconnect attachment (or Partner Interconnect for smaller)",
                "Migrate top-throughput VPN tunnels first",
            ],
            annual_savings=savings_monthly * 12,
        )
