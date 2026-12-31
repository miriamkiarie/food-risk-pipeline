"""Freshness: is a source recent enough to trust?"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta


def check_freshness(last_update: datetime | None, max_age: timedelta, now: datetime | None = None) -> dict:
    """Returns a dict with status 'fresh', 'stale' or 'unknown' (never loaded). Naive times are rejected."""
    now = now or datetime.now(UTC)
    if now.tzinfo is None or (last_update is not None and last_update.tzinfo is None):
        raise ValueError("timestamps must be timezone-aware")
    if last_update is None:
        return {"status": "unknown", "age_hours": None, "limit_hours": max_age.total_seconds() / 3600}
    age = now - last_update
    return {
        "status": "fresh" if age <= max_age else "stale",
        "age_hours": round(age.total_seconds() / 3600, 2),
        "limit_hours": max_age.total_seconds() / 3600,
    }
