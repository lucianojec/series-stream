from datetime import datetime, timezone


def utcnow() -> datetime:
    """Naive UTC 'now'.

    Times are stored naive-UTC so comparisons behave identically on PostgreSQL
    and SQLite (used in tests).
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)
