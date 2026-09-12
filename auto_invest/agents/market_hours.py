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


def market_clock(now: datetime | None = None) -> dict:
    """Snapshot for the dashboard clock: open flag, next open, minutes to close (while open)."""
    n = now_et(now)
    is_open = is_market_open(n)
    return dict(open=is_open, now_et=n.isoformat(), next_open=next_open(n).isoformat(),
                close_et=n.replace(hour=16, minute=0, second=0, microsecond=0).isoformat() if is_open else None,
                minutes_to_close=round(minutes_to_close(n), 1) if is_open else None,
                note="Regular session 09:30-16:00 ET, weekdays; exchange holidays are not modeled.")
