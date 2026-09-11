"""NYSE regular-session helpers (weekday 9:30-16:00 ET; holidays not modeled in v1)."""
from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
OPEN = time(9, 30)
CLOSE = time(16, 0)


def now_et(now: datetime | None = None) -> datetime:
    now = now or datetime.now(tz=ET)
    return now.astimezone(ET) if now.tzinfo else now.replace(tzinfo=ET)


def is_market_open(now: datetime | None = None) -> bool:
    n = now_et(now)
    return n.weekday() < 5 and OPEN <= n.time() < CLOSE


def minutes_since_open(now: datetime | None = None) -> float:
    n = now_et(now)
    return (n - n.replace(hour=9, minute=30, second=0, microsecond=0)).total_seconds() / 60


def minutes_to_close(now: datetime | None = None) -> float:
    n = now_et(now)
    return (n.replace(hour=16, minute=0, second=0, microsecond=0) - n).total_seconds() / 60


def is_after_close(now: datetime | None = None) -> bool:
    n = now_et(now)
    return n.weekday() < 5 and n.time() >= CLOSE


def session_date(now: datetime | None = None):
    return now_et(now).date()


def next_open(now: datetime | None = None) -> datetime:
    n = now_et(now)
    cand = n.replace(hour=9, minute=30, second=0, microsecond=0)
    if n.time() >= OPEN:
        cand += timedelta(days=1)
    while cand.weekday() >= 5:
        cand += timedelta(days=1)
    return cand
