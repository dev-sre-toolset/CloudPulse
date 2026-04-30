"""Shared constants & helpers for the Mock GCP service modules."""
from datetime import datetime, timedelta, timezone

GAME_TITLES = ["Galaxy Siege", "RaceX Online", "Battle Royale Z", "Dungeon Crawlers", "Neon Drift"]
REGIONS = ["us-west1", "us-east1", "eu-west1", "asia-east1", "us-central1"]
ZONES = {
    "us-west1":    ["us-west1-a", "us-west1-b", "us-west1-c"],
    "us-east1":    ["us-east1-b", "us-east1-c", "us-east1-d"],
    "eu-west1":    ["eu-west1-b", "eu-west1-c", "eu-west1-d"],
    "asia-east1":  ["asia-east1-a", "asia-east1-b", "asia-east1-c"],
    "us-central1": ["us-central1-a", "us-central1-b", "us-central1-c"],
}

PROJECT_ID = "nexgen-studios-prod"
BILLING_ACCOUNT = "01A2B3-NEXGEN"


def game_slug(title: str) -> str:
    return title.lower().replace(" ", "-")


def utc_iso_now(days_ago: int = 0, hours_ago: int = 0) -> str:
    ts = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days_ago, hours=hours_ago)
    return ts.isoformat() + "Z"
