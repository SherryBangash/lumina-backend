"""Shared UTC datetime helpers.

The current schema stores naive datetimes, so these helpers keep UTC semantics
without introducing timezone-aware values that would require a migration.
"""

from datetime import UTC, datetime


def utc_now() -> datetime:
    """Return the current UTC time as a naive datetime for schema compatibility."""
    return datetime.now(UTC).replace(tzinfo=None)


def utc_now_iso() -> str:
    """Return the current UTC time as an ISO 8601 string."""
    return utc_now().isoformat()
