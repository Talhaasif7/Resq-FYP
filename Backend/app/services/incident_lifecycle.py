"""How long a verified crisis stays active, and how much road it blocks.

A verified community crisis is active for a category-specific period, after
which it leaves the feed and stops blocking routes unless a verified
volunteer or administrator extends it. Moderators can also mark it resolved.
"""
from datetime import datetime, timedelta, timezone

CATEGORIES = ("floods", "earthquakes", "security", "fire", "protest", "roadblock", "landslide", "smog", "heatwave",
              "other")

# Default active period after verification (hours).
ACTIVE_HOURS = {"floods": 48, "earthquakes": 72, "security": 12, "fire": 12, "protest": 12, "roadblock": 12,
                "landslide": 48, "smog": 72, "heatwave": 72, "other": 24}

# Default avoidance radius for routing (metres); moderators can change it on verification.
DEFAULT_RADIUS_M = {"floods": 500, "earthquakes": 1000, "security": 300, "fire": 200, "protest": 300,
                    "roadblock": 150, "landslide": 300, "smog": 50, "heatwave": 50, "other": 300}

# Regional air/temperature hazards: shown and alerted, but they do not close roads.
NON_ROAD_HAZARDS = frozenset({"smog", "heatwave"})

MAX_EXTENSION_HOURS = 72


def active_until(category: str, start: datetime | None = None) -> datetime:
    start = start or datetime.now(timezone.utc)
    return start + timedelta(hours=ACTIVE_HOURS.get(category, 24))


def default_radius(category: str) -> int:
    return DEFAULT_RADIUS_M.get(category, 300)
