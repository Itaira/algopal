"""VWAP First Pullback on trend days with a candle trigger. See docs/research-intraday.md §1 (context gate),
§2 (pullback rules) and §4 (first pullback / RVOL).

Rules (1-minute bars, long-only, one session = one ET calendar day of the UTC index):
- Context: RVOL (time-of-day cumulative, 14 sessions) >= min_rvol; last close > session VWAP and VWAP higher
  than 10 bars ago; ADX(adx_len) on 1-minute bars (trailing 6 x adx_len bars) > min_adx. The trend-day
  classifier is NOT required (RVOL + rising VWAP + ADX do the same job with fewer misses).
- Pullback: within the last 5 session bars at least one bar low <= vwap + pullback_atr * ATR14_daily, all lows
  >= vwap - pullback_atr * ATR14_daily and no close below VWAP (the pullback held).
- Trigger: bullish_reversal_score on the last bar >= min_pattern_score (three-bar reversal, morning star,
  engulfing, two-bar reversal, pin bar, hammer). Skipped when require_candle is False.
- Time: entry_from <= t < entry_until ET, excluding the lunch_skip window.
- Entry: buy-stop at last high + 0.01; stop = min(last low - 0.01, entry - stop_atr * ATR14_daily), at least
  0.2% below entry; no target; partial at +1R (half), breakeven at +1R, no-progress exit (min_progress_r after
  progress_bars), flat at the close. strength = min(1, rvol / 4).
- Throttling: a NEW trigger is accepted at most once per 5 bars per (symbol, session). Because the engine keeps
  a pending buy-stop for one bar only, the unchanged signal is re-emitted on the following bars up to
  entry_valid_bars in total while the level has not been traded through and the close is still above VWAP;
  once the level has been exceeded without a fill the setup is spent.

manage(): once bars_held >= 5, exit ("lost_vwap") if the close has been below VWAP for 3 consecutive bars;
otherwise, if trail_to_vwap and VWAP is above the current stop, raise the stop to vwap - 0.05 * ATR14_daily
("trail_vwap"). Stops only move up (enforced by the engine).
"""
from __future__ import annotations

from datetime import time

import numpy as np
import pandas as pd

from ..data.indicators import adx as adx_ind
from ..data.patterns import (bullish_engulfing, bullish_reversal_score, hammer, morning_star, pin_bar,
                             three_bar_reversal, two_bar_reversal)
from .base import Context, ExitInstruction, PositionView, Signal, Strategy, last_ts
from .intraday_utils import (ET, current_session, daily_atr_from_intraday, is_time_between, rvol_cumulative,
                             session_position, session_vwap)
from .registry import register

_PATTERNS = {"three_bar_reversal": three_bar_reversal, "morning_star": morning_star,
             "bullish_engulfing": bullish_engulfing, "two_bar_reversal": two_bar_reversal, "pin_bar": pin_bar,
             "hammer": hammer}


def _parse_hhmm(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


def _active_bullish(df: pd.DataFrame) -> list[str]:
    return [name for name, fn in _PATTERNS.items() if len(df) and bool(fn(df).iloc[-1])]


@register
class VWAPPullback(Strategy):
    key = "vwap_pullback"
    name = "VWAP First Pullback (trend days, candle trigger)"
    timeframe = "1m"
    default_weight = 0.00  # Phase 1 (2026-09-19): no edge after costs, off until a test says otherwise
    evidence = "weak"
    doc_ref = "docs/research-intraday.md#2-vwap-based-strategies"
    warmup_bars = 390 * 3
    description = ("Buy-stop above a bullish reversal candle at the first pullback to a rising VWAP on high-RVOL, "
                   "high-ADX days; 0.3 x ATR stop, partial + breakeven at 1R, trail to VWAP, flat at the close.")

    @classmethod
    def default_params(cls) -> dict:
        return dict(min_rvol=2.0, ema_len=20, adx_len=14, min_adx=25.0, atr_len_daily=14, pullback_atr=0.10,
                    stop_atr=0.30, partial_at_r=1.0, partial_fraction=0.5, breakeven_at_r=1.0, trail_to_vwap=True,
                    entry_from="09:45", entry_until="15:15", lunch_skip=("11:30", "13:30"), entry_valid_bars=3,
                    min_pattern_score=0.6, require_candle=True, exit_at_close=True, min_progress_r=0.5,
                    progress_bars=30, pullback_bars=5, vwap_slope_bars=10, refire_bars=5, min_stop_pct=0.002)

    def __init__(self, **params):
        super().__init__(**params)
        # (symbol, session date) -> dict(pos=trigger session position, entry=..., stop=..., meta=..., strength=...)
        self._last: dict[tuple[str, object], dict] = {}

    # ---- helpers ----
    def _in_window(self, ts: pd.Timestamp) -> bool:
        p = self.params
        if not is_time_between(ts, _parse_hhmm(p["entry_from"]), _parse_hhmm(p["entry_until"])):
            return False
        lunch = p.get("lunch_skip")
        if lunch and is_time_between(ts, _parse_hhmm(lunch[0]), _parse_hhmm(lunch[1])):
            return False
        return True

    def _adx(self, df: pd.DataFrame) -> float:
        n = int(self.params["adx_len"])
        tail = df.iloc[-max(6 * n, 3 * n + 2):]
        v = adx_ind(tail, n).iloc[-1]
        return float(v) if v == v else float("nan")

    def _reemit(self, sym: str, df: pd.DataFrame, cur: pd.DataFrame, key, pos: int) -> Signal | None:
        """Re-emit the last trigger (unchanged) while it is still valid and unfilled."""
        last = self._last.get(key)
        if last is None:
            return None
        age = pos - int(last["pos"])
        if age <= 0 or age >= int(self.params["entry_valid_bars"]):
            return None
        since = cur.iloc[int(last["pos"]) + 1:]
        if len(since) and float(since["high"].max()) >= float(last["entry"]):
            return None  # traded through without us: spent
        if float(cur["close"].iloc[-1]) < float(last["vwap"]):
            return None
        return Signal(self.key, sym, last_ts(df), entry_price=last["entry"], stop=last["stop"], entry_type="stop",
                      target=None, strength=last["strength"], exit_at_close=bool(self.params["exit_at_close"]),
                      partial_at_r=self.params["partial_at_r"], partial_fraction=float(self.params["partial_fraction"]),
                      breakeven_at_r=self.params["breakeven_at_r"], min_progress_r=self.params["min_progress_r"],
                      progress_bars=self.params["progress_bars"], meta={**last["meta"], "reemit": True})

    def _candidate(self, sym: str, df: pd.DataFrame, ctx: Context) -> Signal | None:
        p = self.params
        if not isinstance(df.index, pd.DatetimeIndex) or len(df) < 30:
            return None
        ts = last_ts(df)
        if not self._in_window(ts):
            return None
        cur = current_session(df)
        pos = session_position(df)
        slope_bars = int(p["vwap_slope_bars"])
        if len(cur) < slope_bars + 1:
            return None
        key = (sym, ts.tz_convert(ET).date())
        last = self._last.get(key)
        if last is not None and pos - int(last["pos"]) < int(p["refire_bars"]):
            return self._reemit(sym, df, cur, key, pos)

        rvol = rvol_cumulative(df)
        if rvol is None or rvol < float(p["min_rvol"]):
            return None
        bands = session_vwap(cur)
        vw = bands["vwap"]
        vwap_now = float(vw.iloc[-1])
        close = float(cur["close"].iloc[-1])
        if not np.isfinite(vwap_now) or close <= vwap_now or vwap_now <= float(vw.iloc[-1 - slope_bars]):
            return None
        d_atr = daily_atr_from_intraday(df, int(p["atr_len_daily"]))
        if d_atr is None or not np.isfinite(d_atr) or d_atr <= 0:
            return None

        # Pullback to VWAP within the last `pullback_bars` bars that held above vwap - pullback_atr*ATR.
        nb = int(p["pullback_bars"])
        recent, rv = cur.iloc[-nb:], vw.iloc[-nb:]
        tol = float(p["pullback_atr"]) * d_atr
        touched = bool((recent["low"] <= rv + tol).any())
        held = bool((recent["low"] >= rv - tol).all() and (recent["close"] >= rv).all())
        if not (touched and held):
            return None

        patterns: list[str] = []
        score = 1.0
        if bool(p["require_candle"]):
            score = float(bullish_reversal_score(cur).iloc[-1])
            if score < float(p["min_pattern_score"]):
                return None
            patterns = _active_bullish(cur)

        adx_v = self._adx(df)
        if not np.isfinite(adx_v) or adx_v <= float(p["min_adx"]):
            return None

        hi, lo = float(cur["high"].iloc[-1]), float(cur["low"].iloc[-1])
        entry = round(hi + 0.01, 4)
        stop = min(lo - 0.01, entry - float(p["stop_atr"]) * d_atr, entry * (1 - float(p["min_stop_pct"])))
        stop = round(stop, 4)
        if stop >= entry:
            return None
        strength = float(min(1.0, rvol / 4.0))
        meta = {"patterns": patterns, "vwap": vwap_now, "rvol": float(rvol), "adx": adx_v, "atr": float(d_atr),
                "pattern_score": score, "session_pos": pos}
        self._last[key] = dict(pos=pos, entry=entry, stop=stop, strength=strength, vwap=vwap_now, meta=meta)
        return Signal(self.key, sym, ts, entry_price=entry, stop=stop, entry_type="stop", target=None,
                      strength=strength, exit_at_close=bool(p["exit_at_close"]), partial_at_r=p["partial_at_r"],
                      partial_fraction=float(p["partial_fraction"]), breakeven_at_r=p["breakeven_at_r"],
                      min_progress_r=p["min_progress_r"], progress_bars=p["progress_bars"], meta=meta)

    # ---- Strategy API ----
    def signals(self, bars: dict[str, pd.DataFrame], ctx: Context) -> list[Signal]:
        out = []
        for sym, df in bars.items():
            if sym in ctx.held or df is None or len(df) == 0:
                continue
            sig = self._candidate(sym, df, ctx)
            if sig is not None:
                out.append(sig)
        out.sort(key=lambda s: -s.strength)
        return out[: max(0, int(ctx.max_new))]

    def manage(self, pos: PositionView, df: pd.DataFrame, ctx: Context) -> ExitInstruction | None:
        if not isinstance(df.index, pd.DatetimeIndex) or len(df) < 3 or pos.bars_held < 5:
            return None
        cur = current_session(df)
        if len(cur) < 3:
            return None
        vw = session_vwap(cur)["vwap"]
        vwap_now = float(vw.iloc[-1])
        if not np.isfinite(vwap_now):
            return None
        below = (cur["close"].iloc[-3:].to_numpy() < vw.iloc[-3:].to_numpy())
        if len(below) == 3 and bool(below.all()):
            return ExitInstruction("lost_vwap", exit=True)
        if bool(self.params["trail_to_vwap"]) and vwap_now > pos.stop:
            d_atr = daily_atr_from_intraday(df, int(self.params["atr_len_daily"])) or 0.0
            new_stop = round(vwap_now - 0.05 * float(d_atr), 4)
            if new_stop > pos.stop:
                return ExitInstruction("trail_vwap", new_stop=new_stop)
        return None
