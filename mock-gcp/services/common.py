"""Shared constants & helpers for the Mock GCP service modules."""
import zlib
from datetime import datetime, timedelta, timezone

import state_store

GAME_TITLES = ["Galaxy Siege", "RaceX Online", "Battle Royale Z", "Dungeon Crawlers", "Neon Drift"]
REGIONS = ["us-west1", "us-east1", "eu-west1", "asia-east1", "us-central1"]
ZONES = {
    "us-west1":    ["us-west1-a", "us-west1-b", "us-west1-c"],
    "us-east1":    ["us-east1-b", "us-east1-c", "us-east1-d"],
    "eu-west1":    ["eu-west1-b", "eu-west1-c", "eu-west1-d"],
    "asia-east1":  ["asia-east1-a", "asia-east1-b", "asia-east1-c"],
    "us-central1": ["us-central1-a", "us-central1-b", "us-central1-c"],
}

PROJECT_ID = "scaletech-prod"
BILLING_ACCOUNT = "01A2B3-SCALETECH"


def game_slug(title: str) -> str:
    return title.lower().replace(" ", "-")


def utc_iso_now(days_ago: int = 0, hours_ago: int = 0) -> str:
    ts = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days_ago, hours=hours_ago)
    return ts.isoformat() + "Z"


def seed_for(project: str, base_seed: int) -> int:
    """Deterministic per-project seed. The base project keeps its original seed
    so its data is byte-for-byte unchanged; others derive a stable, distinct seed
    from the project name (zlib.crc32 — process-independent, unlike hash())."""
    if not project or project == PROJECT_ID:
        return base_seed
    return (zlib.crc32(project.encode()) + base_seed) & 0x7FFFFFFF


def collection_for(project: str, key: str, base_seed: int, builder):
    """Per-project build-and-cache for an extended-service collection.

    The base project reuses its mirrored (and live-mutated) list under ``key`` so
    server.py's mutation wiring keeps working; every other project builds the same
    shape with a project-derived seed and is cached per-project in state_store.
    ``key`` must match the collection name server.py mirrors (e.g. "sql_instances").
    """
    if not project or project == PROJECT_ID:
        return state_store.load_or_build(key, lambda: builder(base_seed))
    return state_store.load_or_build(
        key, lambda: builder(seed_for(project, base_seed)), project=project
    )
