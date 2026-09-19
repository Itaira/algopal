"""Intraday reversal at the lower VWAP band on range days. See docs/research-intraday.md §1 (reversal context:
patterns are triggers inside a context filter) and §2 (band reversion on range days, 10:00-15:30).

Rules (1-minute bars, long-only, one session = one ET calendar day of the UTC index):
- Context: trend_day_flag(df, ATR14_daily) == "range" when require_range_day ("unknown"/"mixed"/"trend" are
  rejected; with require_range_day=False every classification is allowed); RVOL (cumulative, 14 sessions)
  <= max_rvol; time entry_from <= t < entry_until ET excluding lunch_skip.
- Location: the last bar's low <= vwap - band_sd * sd (session VWAP volume-weighted band) and its close is
  back above that band.
- Trigger: bullish_reversal_score on the last bar >= min_pattern_score, and bar volume >= vol_mult x the mean
  volume of the prior 20 session bars.
- Budget: at most max_trades_per_session signals per (symbol, session) (counted at emission).
- Entry market at the close; stop = min(last low, lower band) - stop_sd_beyond * sd, at least 0.2% below entry;
  target = VWAP ("vwap") or vwap - sd ("band1"), must be above entry; hold_max_bars time stop; flat at the close;
  strength = pattern score.

manage() returns None: target, stop, time stop and MOC are handled by the engine / live agent.
"""
from __future__ import annotations

from datetime import time

import numpy as np
import pandas as pd

from ..data.patterns import (bullish_engulfing, bullish_reversal_score, hammer, morning_star, pin_bar,
                             three_bar_reversal, two_bar_reversal)
from .base import Context, ExitInstruction, PositionView, Signal, Strategy, last_ts
from .intraday_utils import (ET, current_session, daily_atr_from_intraday, is_time_between, rvol_cumulative,
                             session_vwap, trend_day_flag)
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
class IntradayReversal(Strategy):
    key = "intraday_reversal"
    name = "Intraday Reversal at VWAP band (range days)"
    timeframe = "1m"
    default_weight = 0.00  # Phase 1 (2026-09-19): no edge after costs, off until a test says otherwise
    evidence = "weak"
    doc_ref = "docs/research-intraday.md#1-intraday-candlestick-patterns-with-confirmation"
    warmup_bars = 390 * 3
    description = ("Buy a bullish reversal candle with a volume spike at the -2 sigma VWAP band on range days; "
                   "stop 0.5 sigma beyond the low, target VWAP, 30-bar time stop, flat at the close.")

    @classmethod
    def default_params(cls) -> dict:
        return dict(band_sd=2.0, require_range_day=True, max_rvol=1.5, min_pattern_score=0.6, vol_mult=1.5,
                    entry_from="10:00", entry_until="15:15", lunch_skip=("11:30", "13:30"), stop_sd_beyond=0.5,
                    target="vwap", hold_max_bars=30, exit_at_close=True, max_trades_per_session=2, atr_len=14,
                    vol_lookback=20, min_stop_pct=0.002)

    def __init__(self, **params):
        super().__init__(**params)
        self._count: dict[tuple[str, object], int] = {}   # (symbol, session date) -> signals emitted

    # ---- helpers ----
    def _in_window(self, ts: pd.Timestamp) -> bool:
        p = self.params
        if not is_time_between(ts, _parse_hhmm(p["entry_from"]), _parse_hhmm(p["entry_until"])):
            return False
        lunch = p.get("lunch_skip")
        if lunch and is_time_between(ts, _parse_hhmm(lunch[0]), _parse_hhmm(lunch[1])):
            return False
        return True

    def _candidate(self, sym: str, df: pd.DataFrame, ctx: Context) -> Signal | None:
        p = self.params
        if not isinstance(df.index, pd.DatetimeIndex) or len(df) < 30:
            return None
        ts = last_ts(df)
        if not self._in_window(ts):
            return None
        key = (sym, ts.tz_convert(ET).date())
        if self._count.get(key, 0) >= int(p["max_trades_per_session"]):
            return None
        cur = current_session(df)
        look = int(p["vol_lookback"])
        if len(cur) < look + 1:
            return None

        # Cheap location/volume gates first, then the session-level context (ATR, trend flag, RVOL), then patterns.
        bands = session_vwap(cur).iloc[-1]
        vwap_now, sd = float(bands["vwap"]), float(bands["sd"])
        if not (np.isfinite(vwap_now) and np.isfinite(sd)) or sd <= 0:
            return None
        band = vwap_now - float(p["band_sd"]) * sd
        lo, close, vol = float(cur["low"].iloc[-1]), float(cur["close"].iloc[-1]), float(cur["volume"].iloc[-1])
        if lo > band or close <= band:
            return None
        base_vol = float(cur["volume"].iloc[-look - 1:-1].mean())
        if not base_vol > 0 or vol < float(p["vol_mult"]) * base_vol:
            return None
        d_atr = daily_atr_from_intraday(df, int(p["atr_len"]))
        if bool(p["require_range_day"]) and trend_day_flag(df, d_atr) != "range":
            return None
        rvol = rvol_cumulative(df)
        if rvol is None or rvol > float(p["max_rvol"]):
            return None
        score = float(bullish_reversal_score(cur).iloc[-1])
        if score < float(p["min_pattern_score"]):
            return None

        entry = close
        target = vwap_now if str(p["target"]) == "vwap" else vwap_now - sd
        if target <= entry:
            return None
        stop = min(lo, band) - float(p["stop_sd_beyond"]) * sd
        stop = round(min(stop, entry * (1 - float(p["min_stop_pct"]))), 4)
        if stop >= entry:
            return None
        self._count[key] = self._count.get(key, 0) + 1
        return Signal(self.key, sym, ts, entry_price=entry, stop=stop, entry_type="market", target=round(target, 4),
                      strength=score, hold_max_bars=int(p["hold_max_bars"]), exit_at_close=bool(p["exit_at_close"]),
                      meta={"patterns": _active_bullish(cur), "vwap": vwap_now, "sd": sd, "rvol": float(rvol),
                            "band": band, "pattern_score": score})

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
        return None
