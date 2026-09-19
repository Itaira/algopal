"""Intraday noise-band momentum on SPY/QQQ, 1-minute bars (Zarattini, Aziz & Barbon "Beat the Market").
See docs/research-intraday.md section 2 ("noise area") and section 7 (VWAP trail).

Rules (long-only, one session = one ET calendar day of the UTC index):
- Noise area. For every minute-of-day position m (0 = the 09:30 bar), sigma_m = mean over the prior
  `lookback_sessions` sessions of |close_m / session_open - 1|, aligned by bar position within the session
  (only prior sessions that start at the regular open and have a bar at position m are used; at least
  `min_sessions` of them are required).
  upper_m = max(open_today, prev_close) * (1 + band_mult * sigma_m)
  lower_m = min(open_today, prev_close) * (1 - band_mult * sigma_m)
- Entry: on check bars only (session_position % check_every_bars == 0, i.e. every 5 minutes), inside the
  [entry_from, entry_until) ET window, when the last close is above upper_m and the symbol is not held.
  Market order at the close (executed by the engine on the next bar's open).
- Stop: max(session VWAP, lower_m), forced to be at least stop_pct_floor below the entry.
- Size: strength = clip(target_daily_vol / realized_daily_vol_14, 0.25, 1.0) with the realized vol taken
  from completed session closes (vol-target sizing per the paper; 1.0 if the vol cannot be estimated).
- Exit (manage): close < max(VWAP, upper_m) -> exit "reentered_noise"; otherwise the stop trails the
  session VWAP (only ever upward). Flat at the close (exit_at_close=True).

History. warmup_bars = 5 sessions. The backtest engine passes a window of warmup_bars + 60 bars, which holds
only 4 complete prior sessions once the current session is more than 60 minutes old, hence min_sessions
defaults to 4 (the research prefers 14-90 sessions: give the live agent more history when available).
"""
from __future__ import annotations

from datetime import time

import numpy as np
import pandas as pd

from .base import Context, ExitInstruction, PositionView, Signal, Strategy, last_ts
from .intraday_utils import (current_session, is_time_between, minute_of_day, prev_session_close,
                             prior_sessions, session_ohlc, session_vwap)
from .registry import register

SESSION_OPEN_MIN = 9 * 60 + 30


def _hhmm(s: str) -> time:
    h, m = str(s).split(":")
    return time(int(h), int(m))


@register
class NoiseBandMomentum(Strategy):
    key = "noise_band_momentum"
    name = "Intraday Noise-Band Momentum (SPY/QQQ)"
    timeframe = "1m"
    default_weight = 0.00  # Phase 1 (2026-09-19): no edge after costs, off until a test says otherwise
    evidence = "moderate"
    doc_ref = "docs/research-intraday.md#2-vwap-based-strategies"
    warmup_bars = 390 * 5
    description = ("Long SPY/QQQ when the close leaves the time-of-day noise band above the open/previous "
                   "close; stop at max(VWAP, lower band), trail to VWAP, exit on re-entry into the band, "
                   "flat at the close; vol-target sizing.")

    @classmethod
    def default_params(cls) -> dict:
        return dict(symbols=["SPY", "QQQ"], lookback_sessions=14, min_sessions=4, band_mult=1.0,
                    check_every_bars=5, stop_pct_floor=0.002, target_daily_vol=0.02, vol_lookback=14,
                    entry_from="09:35", entry_until="15:30", exit_at_close=True)

    def universe(self, symbols: list[str]) -> list[str]:
        allowed = set(self.params["symbols"])
        return [s for s in symbols if s in allowed]

    # ---- helpers ----
    def _sigma_at(self, df: pd.DataFrame, m: int) -> float | None:
        """Mean |close_m / open_0 - 1| over the prior sessions that start at the regular open."""
        p = self.params
        vals = []
        for s in prior_sessions(df, int(p["lookback_sessions"])):
            if len(s) <= m:
                continue
            if int(minute_of_day(s.iloc[:1]).iloc[0]) > SESSION_OPEN_MIN:
                continue  # truncated session: its open is unknown
            o = float(s["open"].iloc[0])
            if o > 0:
                vals.append(abs(float(s["close"].iloc[m]) / o - 1.0))
        if len(vals) < int(p["min_sessions"]):
            return None
        return float(np.mean(vals))

    def _bands(self, df: pd.DataFrame, sess: pd.DataFrame, m: int) -> tuple[float, float, float] | None:
        """(sigma_m, upper_m, lower_m) for the current session, or None if not computable."""
        if int(minute_of_day(sess.iloc[:1]).iloc[0]) > SESSION_OPEN_MIN:
            return None  # current session truncated at the start
        pc = prev_session_close(df)
        if pc is None or pc <= 0:
            return None
        sigma = self._sigma_at(df, m)
        if sigma is None:
            return None
        open_today = float(sess["open"].iloc[0])
        k = float(self.params["band_mult"]) * sigma
        return sigma, max(open_today, pc) * (1 + k), min(open_today, pc) * (1 - k)

    def _strength(self, df: pd.DataFrame) -> float:
        p = self.params
        d = session_ohlc(df)
        closes = d["close"].iloc[:-1]  # completed sessions only
        rets = closes.pct_change().dropna().iloc[-int(p["vol_lookback"]):]
        if len(rets) < 2:
            return 1.0
        vol = float(rets.std())
        if not vol > 0:
            return 1.0
        return float(np.clip(float(p["target_daily_vol"]) / vol, 0.25, 1.0))

    @staticmethod
    def _vwap_now(sess: pd.DataFrame) -> float | None:
        v = float(session_vwap(sess)["vwap"].iloc[-1])
        return v if v == v else None

    # ---- Strategy API ----
    def signals(self, bars: dict[str, pd.DataFrame], ctx: Context) -> list[Signal]:
        p = self.params
        allowed = set(p["symbols"])
        out: list[Signal] = []
        for sym, df in bars.items():
            if sym not in allowed or sym in ctx.held or df is None or len(df) < 2:
                continue
            if not isinstance(df.index, pd.DatetimeIndex) or df.index.tz is None:
                continue
            ts = last_ts(df)
            if not is_time_between(ts, _hhmm(p["entry_from"]), _hhmm(p["entry_until"])):
                continue
            sess = current_session(df)
            m = len(sess) - 1
            if m % int(p["check_every_bars"]) != 0:
                continue
            bands = self._bands(df, sess, m)
            if bands is None:
                continue
            sigma, upper, lower = bands
            close = float(sess["close"].iloc[-1])
            if not close > upper:
                continue
            vwap = self._vwap_now(sess)
            if vwap is None:
                continue
            stop = max(vwap, lower)
            stop = round(min(stop, close * (1 - float(p["stop_pct_floor"]))), 4)
            if stop >= close or stop <= 0:
                continue
            out.append(Signal(self.key, sym, ts, entry_price=close, stop=stop, entry_type="market", target=None,
                              strength=self._strength(df), exit_at_close=bool(p["exit_at_close"]),
                              meta={"sigma": sigma, "upper": upper, "lower": lower, "vwap": vwap,
                                    "session_pos": m}))
        out.sort(key=lambda s: -s.strength)
        return out[: max(0, int(ctx.max_new))]

    def manage(self, pos: PositionView, df: pd.DataFrame, ctx: Context) -> ExitInstruction | None:
        """Exit when the close falls back below max(VWAP, upper band); otherwise trail the stop to VWAP."""
        if df is None or len(df) < 2 or not isinstance(df.index, pd.DatetimeIndex) or df.index.tz is None:
            return None
        sess = current_session(df)
        m = len(sess) - 1
        vwap = self._vwap_now(sess)
        if vwap is None:
            return None
        bands = self._bands(df, sess, m)
        level = max(vwap, bands[1]) if bands is not None else vwap
        new_stop = round(vwap, 4) if vwap > pos.stop else None
        close = float(sess["close"].iloc[-1])
        if close < level:
            return ExitInstruction("reentered_noise", exit=True, new_stop=new_stop)
        if new_stop is not None:
            return ExitInstruction("trail_vwap", exit=False, new_stop=new_stop)
        return None
