"""NYSE trading calendar: which days trade and when each session opens and closes, including exchange holidays
and 13:00 early closes (day after Thanksgiving, Christmas Eve, some July 3rds). Backed by `exchange_calendars`
(XNYS). Dates outside the library's range fall back to weekdays 09:30-16:00 ET."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ET = ZoneInfo("America/New_York")
REGULAR_OPEN = time(9, 30)
REGULAR_CLOSE = time(16, 0)
_START = "1995-01-03"


@lru_cache(maxsize=1)
def _calendar():
    import exchange_calendars as xc

    return xc.get_calendar("XNYS", start=_START, end=f"{date.today().year + 2}-12-31")


def _in_range(d: date) -> bool:
    cal = _calendar()
    ts = pd.Timestamp(d)
    return cal.first_session <= ts <= cal.last_session


@lru_cache(maxsize=8192)
def session_hours(d: date) -> tuple[datetime, datetime] | None:
    """(open, close) as ET-aware datetimes for a trading day, None for weekends and holidays."""
    if not _in_range(d):
        if d.weekday() >= 5:
            return None
        return datetime.combine(d, REGULAR_OPEN, ET), datetime.combine(d, REGULAR_CLOSE, ET)
    cal = _calendar()
    ts = pd.Timestamp(d)
    if not cal.is_session(ts):
        return None
    return (cal.session_open(ts).tz_convert(ET).to_pydatetime(), cal.session_close(ts).tz_convert(ET).to_pydatetime())


def is_trading_day(d: date) -> bool:
    return session_hours(d) is not None


def is_early_close(d: date) -> bool:
    h = session_hours(d)
    return h is not None and h[1].time() < REGULAR_CLOSE


def next_trading_day(d: date) -> date:
    """First trading day strictly after d."""
    nxt = d + timedelta(days=1)
    while not is_trading_day(nxt):
        nxt += timedelta(days=1)
    return nxt


def regular_session_mask(index: pd.DatetimeIndex) -> np.ndarray:
    """True for intraday bar timestamps (bar start) inside a regular session: drops holidays, pre/post-market bars
    and bars after an early close."""
    if len(index) == 0:
        return np.zeros(0, dtype=bool)
    et_idx = index.tz_convert(ET) if index.tz is not None else index.tz_localize("UTC").tz_convert(ET)
    days = et_idx.normalize()
    opens = np.empty(len(index), dtype="datetime64[ns]")
    closes = np.empty(len(index), dtype="datetime64[ns]")
    for day in days.unique():
        sel = days == day
        h = session_hours(day.date())
        if h is None:
            opens[sel] = np.datetime64("NaT")
            closes[sel] = np.datetime64("NaT")
        else:
            opens[sel] = pd.Timestamp(h[0]).tz_convert("UTC").tz_localize(None).to_datetime64()
            closes[sel] = pd.Timestamp(h[1]).tz_convert("UTC").tz_localize(None).to_datetime64()
    t = et_idx.tz_convert("UTC").tz_localize(None).to_numpy()
    return ~np.isnat(opens) & (t >= opens) & (t < closes)


def session_close_utc(ts: pd.Timestamp) -> pd.Timestamp | None:
    """Close of the session that contains the (UTC) bar timestamp ts, or None on a non-trading day."""
    h = session_hours(ts.tz_convert(ET).date())
    return pd.Timestamp(h[1]).tz_convert("UTC") if h else None
