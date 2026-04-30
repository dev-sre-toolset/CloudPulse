"""
Mock GCP Services — extended resource builders & Flask blueprints.

Each module exposes:
  - `build_*()` builders: pre-compute deterministic datasets at import time
  - `bp`: a Flask Blueprint registered by server.py

Resources live alongside existing compute data and are wired into the
billing_ext widened cost categories.
"""
from .common import (
    GAME_TITLES, REGIONS, ZONES, PROJECT_ID, BILLING_ACCOUNT,
    game_slug, utc_iso_now,
)

from . import cloudsql
from . import memorystore
from . import bigquery
from . import gke_pools
from . import loadbalancers
from . import network_ext
from . import storage_ext
from . import billing_ext

BLUEPRINTS = [
    cloudsql.bp,
    memorystore.bp,
    bigquery.bp,
    gke_pools.bp,
    loadbalancers.bp,
    network_ext.bp,
    storage_ext.bp,
    billing_ext.bp,
]
