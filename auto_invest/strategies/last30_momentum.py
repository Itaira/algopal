"""Last-30-minute market momentum on SPY/QQQ, 1-minute bars (Gao, Han, Li & Zhou 2018, JFE).
See docs/research-intraday.md section 6.

Rules (long-only, one session = one ET calendar day of the UTC index):
- r1 = close at (or last bar before) `first_half_hour_end` (10:00 ET) / previous session close - 1.
- Optional confirmation (require_r12): r12 = close at 15:30 / close at 15:00 - 1 must be > 0.
- Threshold: skip if |r1| < min_r1_sigma_frac * sigma_daily / sqrt(13), where sigma_daily is the standard
  deviation of the last `vol_lookback` completed session-to-session close returns (13 = number of
  half-hours in a session, so sigma_daily / sqrt(13) is the typical half-hour move).
- Signal exactly once per session: on the first bar whose ET minute-of-day is >= `entry_time` (15:30),
  provided the previous bar of the same session was before it. Long if r1 > 0 and |r1| >= threshold.
- Market entry at the close (executed on the next bar's open, i.e. 15:31); stop = entry * (1 - stop_pct);
  no target; exit_at_close=True (MOC). strength = min(1, |r1| / (sigma_daily / sqrt(13))).
- Long-only: the paper's short leg (r1 < 0) is not traded.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .base import Context, ExitInstruction, PositionView, Signal, Strategy, last_ts
from .intraday_utils import current_session, minute_of_day, prev_session_close, session_ohlc
from .registry import register


def _hhmm_minutes(s: str) -> int:
    h, m = str(s).split(":")
    return int(h) * 60 + int(m)


@register
class Last30Momentum(Strategy):
    key = "last30_momentum"
    name = "Last-30-Minute Market Momentum (SPY/QQQ)"
    timeframe = "1m"
    default_weight = 0.00  # Phase 1 (2026-09-19): no edge after costs, off until a test says otherwise
    evidence = "moderate"
    doc_ref = "docs/research-intraday.md#6-time-of-day-effects"
    warmup_bars = 390 * 3
    description = ("At 15:30 go long SPY/QQQ when the first half-hour return (10:00 close vs previous close) "
                   "is positive and larger than half a typical half-hour move; MOC exit.")

    @classmethod
    def default_params(cls) -> dict:
        return dict(symbols=["SPY", "QQQ"], entry_time="15:30", first_half_hour_end="10:00", require_r12=False,
                    r12_start="15:00", min_r1_sigma_frac=0.5, vol_lookback=14, stop_pct=0.003,
                    exit_at_close=True)

    def universe(self, symbols: list[str]) -> list[str]:
        allowed = set(self.params["symbols"])
        return [s for s in symbols if s in allowed]

    # ---- helpers ----
    def _sigma_daily(self, df: pd.DataFrame) -> float | None:
        closes = session_ohlc(df)["close"].iloc[:-1]  # completed sessions only
        rets = closes.pct_change().dropna().iloc[-int(self.params["vol_lookback"]):]
        if len(rets) < 2:
            return None
        return float(rets.std())

    def _candidate(self, sym: str, df: pd.DataFrame) -> Signal | None:
        p = self.params
        if df is None or len(df) < 2 or not isinstance(df.index, pd.DatetimeIndex) or df.index.tz is None:
            return None
        sess = current_session(df)
        if len(sess) < 2:
            return None
        mod = minute_of_day(sess)
        entry_min = _hhmm_minutes(p["entry_time"])
        # exactly once per session: the first bar at/after entry_time, previous bar (same session) before it
        if int(mod.iloc[-1]) < entry_min or int(mod.iloc[-2]) >= entry_min:
            return None
        pc = prev_session_close(df)
        if pc is None or pc <= 0:
            return None
        first = sess[mod <= _hhmm_minutes(p["first_half_hour_end"])]
        if first.empty:
            return None
        r1 = float(first["close"].iloc[-1]) / pc - 1.0
        if not r1 > 0:
            return None
        close = float(sess["close"].iloc[-1])
        r12 = None
        if bool(p.get("require_r12")):
            mid = sess[mod <= _hhmm_minutes(p.get("r12_start", "15:00"))]
            if mid.empty:
                return None
            r12 = close / float(mid["close"].iloc[-1]) - 1.0
            if not r12 > 0:
                return None
        sigma = self._sigma_daily(df)
        if sigma is None or not np.isfinite(sigma):
            return None
        half_hour = sigma / math.sqrt(13.0)
        threshold = float(p["min_r1_sigma_frac"]) * half_hour
        if abs(r1) < threshold:
            return None
        strength = 1.0 if half_hour <= 0 else min(1.0, abs(r1) / half_hour)
        stop = round(close * (1 - float(p["stop_pct"])), 4)
        if stop >= close or stop <= 0:
            return None
        return Signal(self.key, sym, last_ts(df), entry_price=close, stop=stop, entry_type="market", target=None,
                      strength=strength, exit_at_close=bool(p["exit_at_close"]),
                      meta={"r1": r1, "r12": r12, "sigma_daily": sigma, "threshold": threshold, "prev_close": pc})

    # ---- Strategy API ----
    def signals(self, bars: dict[str, pd.DataFrame], ctx: Context) -> list[Signal]:
        allowed = set(self.params["symbols"])
        out = []
        for sym, df in bars.items():
            if sym not in allowed or sym in ctx.held:
                continue
            sig = self._candidate(sym, df)
            if sig is not None:
                out.append(sig)
        out.sort(key=lambda s: -s.strength)
        return out[: max(0, int(ctx.max_new))]

    def manage(self, pos: PositionView, df: pd.DataFrame, ctx: Context) -> ExitInstruction | None:
        """Stop and MOC are handled by the engine."""
        return None
