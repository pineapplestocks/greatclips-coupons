"""Parse scrape timestamps. Naive timestamps are written in America/Phoenix."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

MAX_AGE = timedelta(hours=12)
PHOENIX = ZoneInfo("America/Phoenix")


def parse_timestamp(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=PHOENIX)
    return dt.astimezone(timezone.utc)


def stale_reason(value, now=None):
    """Return a reason when data is missing, invalid, or more than 12 hours old."""
    now = now or datetime.now(timezone.utc)
    dt = parse_timestamp(value)
    if dt is None:
        return f"scrape timestamp is missing or invalid ({value!r})"
    age = now - dt
    if age > MAX_AGE:
        return f"data scraped at {dt.strftime('%Y-%m-%d %H:%M UTC')} is {age.total_seconds() / 3600:.1f} hours old"
    return None
