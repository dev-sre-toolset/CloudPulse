"""CCOA check modules.

Each module defines one or more `check_*` functions that take a `CCOAAgent`
instance and add Recommendation rows to the session. The orchestrator in
`agents/ccoa.py` imports the registry and runs every check.

All recommendations MUST set `category` and `subcategory` explicitly.
"""
from . import compute, storage, database, cache, kubernetes, network, commitment, automation

CATEGORIES = {
    "managed_scaling":      ["gke_pool", "gke_control_plane", "sql_scaling", "cache_scaling", "bigquery_slots"],
    "instance_optimization":["resize", "shutdown", "autoscale", "upgrade", "spot", "gpu", "iops"],
    "storage_management":   ["bucket_tier", "lifecycle", "orphan_disk", "snapshot_retention", "object_versioning"],
    "network_optimization": ["egress_consolidation", "idle_lb", "unused_ip", "nat_rightsize", "cdn_gap", "vpn_interconnect"],
    "commitment":           ["compute_cud", "sql_commit", "bigquery_slots"],
    "automation":           ["non_prod_pause", "off_hours_shutdown"],
    "observability":        ["log_retention", "metric_cardinality"],
}

# Registry — order matters only for debug logging
ALL_CHECKS = [
    compute.check_idle_instances,
    compute.check_oversized_instances,
    compute.check_spot_opportunities,
    compute.check_iops,
    compute.check_gpu_underutilization,
    compute.check_n1_modernization,
    storage.check_bucket_tier,
    storage.check_lifecycle_rules,
    storage.check_orphan_disks,
    storage.check_snapshot_retention,
    storage.check_versioned_objects,
    database.check_sql_rightsize,
    database.check_sql_backup_retention,
    database.check_sql_pitr_nonprod,
    database.check_sql_public_ip,
    database.check_bq_slot_reservations,
    database.check_bq_partition_expiration,
    cache.check_redis_tier_downgrade,
    cache.check_redis_memory_rightsize,
    cache.check_memcached_idle,
    kubernetes.check_nodepool_rightsize,
    kubernetes.check_autoscaling_missing,
    kubernetes.check_regional_cp_nonprod,
    kubernetes.check_eol_upgrade,
    kubernetes.check_autopilot_candidate,
    network.check_idle_load_balancers,
    network.check_unused_static_ips,
    network.check_egress_consolidation,
    network.check_cdn_gap,
    network.check_nat_rightsize,
    network.check_vpn_to_interconnect,
    commitment.check_compute_cud,
    commitment.check_sql_commit,
    automation.check_nonprod_off_hours,
]
