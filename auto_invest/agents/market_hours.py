"""NYSE regular-session helpers on the exchange calendar (market_calendar.py): holidays have no session and early
closes end at 13:00 ET, so "minutes to close" and the intraday flatten follow the real close."""
from __future__ import annotations

from datetime import datetime, time

from .. import clock
from ..market_calendar import ET, is_early_close, next_trading_day, session_hours

OPEN = time(9, 30)
CLOSE = time(16, 0)


def now_et(now: datetime | None = None) -> datetime:
    now = now or clock.now()
    return now.astimezone(ET) if now.tzinfo else now.replace(tzinfo=ET)


def _hours(n: datetime) -> tuple[datetime, datetime] | None:
    return session_hours(n.date())


def is_market_open(now: datetime | None = None) -> bool:
    n = now_et(now)
    h = _hours(n)
    return h is not None and h[0] <= n < h[1]


def _open_of(n: datetime) -> datetime:
    h = _hours(n)
    return h[0] if h else n.replace(hour=OPEN.hour, minute=OPEN.minute, second=0, microsecond=0)


def _close_of(n: datetime) -> datetime:
    h = _hours(n)
    return h[1] if h else n.replace(hour=CLOSE.hour, minute=CLOSE.minute, second=0, microsecond=0)


def minutes_since_open(now: datetime | None = None) -> float:
    n = now_et(now)
    return (n - _open_of(n)).total_seconds() / 60


def minutes_to_close(now: datetime | None = None) -> float:
    """Minutes until today's close: 16:00 ET, or 13:00 on an early-close day."""
    n = now_et(now)
    return (_close_of(n) - n).total_seconds() / 60


def is_after_close(now: datetime | None = None) -> bool:
    """True after the close of a trading day (never on weekends or holidays, which have no session)."""
    n = now_et(now)
    h = _hours(n)
    return h is not None and n >= h[1]


def session_date(now: datetime | None = None):
    return now_et(now).date()


def next_open(now: datetime | None = None) -> datetime:
    n = now_et(now)
    h = _hours(n)
    if h is not None and n < h[0]:
        return h[0]
    return session_hours(next_trading_day(n.date()))[0]


def market_clock(now: datetime | None = None) -> dict:
    """Snapshot for the dashboard clock: open flag, next open, today's close (while open), holiday and early-close
    flags."""
    n = now_et(now)
    is_open = is_market_open(n)
    h = _hours(n)
    early = h is not None and is_early_close(n.date())
    return dict(open=is_open, now_et=n.isoformat(), next_open=next_open(n).isoformat(),
                close_et=h[1].isoformat() if is_open and h else None,
                minutes_to_close=round(minutes_to_close(n), 1) if is_open else None,
                holiday=h is None and n.weekday() < 5, early_close=early,
                note="NYSE calendar: holidays closed, early closes at 13:00 ET" + (" (today)" if early else "") + ".")
