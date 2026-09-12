"""Shared helpers for intraday (1-minute / 5-minute) strategies. Bars have a UTC DatetimeIndex; a session is
one calendar day of the index (regular hours only, 9:30-16:00 ET)."""
from __future__ import annotations

from datetime import time
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from ..data.indicators import true_range

ET = ZoneInfo("America/New_York")


def et_index(df: pd.DataFrame) -> pd.DatetimeIndex:
    return df.index.tz_convert(ET)


def session_key(df: pd.DataFrame) -> pd.Series:
    """Session date (ET) for every bar."""
    return pd.Series(et_index(df).date, index=df.index)


def minute_of_day(df: pd.DataFrame) -> pd.Series:
    idx = et_index(df)
    return pd.Series(idx.hour * 60 + idx.minute, index=df.index)


def bars_per_session(df: pd.DataFrame) -> int:
    return int(session_key(df).value_counts().median()) if len(df) else 0


def current_session(df: pd.DataFrame) -> pd.DataFrame:
    """Bars of the last (current) session."""
    if df.empty:
        return df
    key = session_key(df)
    return df[key == key.iloc[-1]]


def prior_sessions(df: pd.DataFrame, n: int) -> list[pd.DataFrame]:
    key = session_key(df)
    days = list(dict.fromkeys(key.tolist()))
    prev = days[:-1][-n:]
    return [df[key == d] for d in prev]


def session_ohlc(df: pd.DataFrame) -> pd.DataFrame:
    """Daily OHLCV built from intraday bars (one row per session, ET date index)."""
    key = session_key(df)
    g = df.groupby(key.values)
    out = pd.DataFrame({"open": g["open"].first(), "high": g["high"].max(), "low": g["low"].min(),
                        "close": g["close"].last(), "volume": g["volume"].sum()})
    out.index = pd.to_datetime(out.index)
    return out


def daily_atr_from_intraday(df: pd.DataFrame, n: int = 14, exclude_current: bool = True) -> float | None:
    """Wilder-style ATR of completed sessions (mean of true ranges over the last n sessions)."""
    d = session_ohlc(df)
    if exclude_current and len(d):
        d = d.iloc[:-1]
    if len(d) < 2:
        return None
    tr = true_range(d).iloc[-n:]
    return float(tr.mean()) if len(tr) else None


def session_vwap(df: pd.DataFrame) -> pd.DataFrame:
    """Session-anchored VWAP with 1σ/2σ volume-weighted bands. Columns: vwap, sd, upper1, lower1, upper2, lower2."""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    key = session_key(df).values
    v = df["volume"].replace(0, np.nan)
    pv = (tp * v).groupby(key).cumsum()
    cv = v.groupby(key).cumsum()
    vwap = pv / cv
    dev2 = ((tp - vwap) ** 2 * v).groupby(key).cumsum() / cv
    sd = np.sqrt(dev2)
    return pd.DataFrame({"vwap": vwap, "sd": sd, "upper1": vwap + sd, "lower1": vwap - sd,
                         "upper2": vwap + 2 * sd, "lower2": vwap - 2 * sd})


def opening_range(session: pd.DataFrame, minutes: int = 5) -> dict | None:
    """High/low/volume/direction of the first `minutes` of a session's bars."""
    if session.empty:
        return None
    start = et_index(session)[0]
    end = start + pd.Timedelta(minutes=minutes)
    orb = session[et_index(session) < end]
    if orb.empty:
        return None
    o, c = float(orb["open"].iloc[0]), float(orb["close"].iloc[-1])
    hi, lo = float(orb["high"].max()), float(orb["low"].min())
    return dict(high=hi, low=lo, open=o, close=c, volume=float(orb["volume"].sum()), bars=len(orb),
                direction=1 if c > o else -1 if c < o else 0, range=hi - lo, complete=len(orb) >= 1 and
                (et_index(session)[-1] >= end - pd.Timedelta(minutes=1)))


def rvol_opening(df: pd.DataFrame, minutes: int = 5, lookback_sessions: int = 14) -> float | None:
    """Today's opening-range volume divided by the mean over prior sessions."""
    cur = opening_range(current_session(df), minutes)
    prev = [opening_range(s, minutes) for s in prior_sessions(df, lookback_sessions)]
    prev = [p["volume"] for p in prev if p and p["volume"] > 0]
    if cur is None or not prev:
        return None
    return float(cur["volume"] / (sum(prev) / len(prev)))


def rvol_cumulative(df: pd.DataFrame, lookback_sessions: int = 14) -> float | None:
    """Time-of-day normalized relative volume: cumulative volume so far today vs the same elapsed time on prior days."""
    cur = current_session(df)
    if cur.empty:
        return None
    n = len(cur)
    prev = [s["volume"].iloc[:n].sum() for s in prior_sessions(df, lookback_sessions) if len(s) >= n]
    if not prev:
        return None
    base = sum(prev) / len(prev)
    return float(cur["volume"].sum() / base) if base > 0 else None


def prev_session_close(df: pd.DataFrame) -> float | None:
    prev = prior_sessions(df, 1)
    return float(prev[0]["close"].iloc[-1]) if prev else None


def gap_pct(df: pd.DataFrame) -> float | None:
    cur = current_session(df)
    pc = prev_session_close(df)
    if cur.empty or pc is None or pc <= 0:
        return None
    return float(cur["open"].iloc[0] / pc - 1)


def is_time_between(ts: pd.Timestamp, start: time, end: time) -> bool:
    t = ts.tz_convert(ET).time()
    return start <= t < end


def session_position(df: pd.DataFrame) -> int:
    """0-based index of the last bar within its session."""
    return len(current_session(df)) - 1


def trend_day_flag(df: pd.DataFrame, atr_daily: float | None) -> str:
    """Crude trend/range classification after the first 30 minutes (research-intraday §2)."""
    cur = current_session(df)
    if atr_daily is None or cur.empty or len(cur) < 2:
        return "unknown"
    idx = et_index(cur)
    first30 = cur[idx < idx[0] + pd.Timedelta(minutes=30)]
    if first30.empty:
        return "unknown"
    or30 = float(first30["high"].max() - first30["low"].min())
    g = abs(gap_pct(df) or 0.0)
    pc = prev_session_close(df) or float(cur["open"].iloc[0])
    if or30 >= 0.5 * atr_daily and (g >= 0.5 * atr_daily / pc or (rvol_cumulative(df) or 0) >= 2.0):
        return "trend"
    if or30 <= 0.3 * atr_daily and g < 0.25 * atr_daily / pc:
        return "range"
    return "mixed"
