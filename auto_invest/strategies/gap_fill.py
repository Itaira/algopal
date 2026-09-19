"""Small Gap Fill (long side: fade a small gap DOWN toward the prior close). See docs/research-intraday.md §5.

Evidence (tradingstats NQ 2015-2025): gaps < 0.3 x ATR fill ~78% of the time, 93% when the first 15-minute
candle already points toward the fill; earnings gaps rarely fill.

Rules (1-minute bars, long-only, one session = one ET calendar day of the UTC index):
- gap = open / prev_close - 1 must be NEGATIVE with |gap| >= min_gap_pct and
  |open - prev_close| <= max_gap_atr * ATR14_daily (ATR from completed sessions).
- No catalyst: not ctx.earnings_within(symbol, skip_earnings_days) and ctx.sentiment(symbol) > sentiment_veto.
- Liquidity: last close >= min_price and mean session volume over the prior sessions >= min_adv_shares.
- Confirmation: the first `confirm_minutes` bars of the session are complete and the close of the
  confirmation bar (bar confirm_minutes-1) is above the session open, i.e. the opening candle points at the fill.
- Emission: exactly once per (symbol, session). The signal is emitted when the last bar IS the confirmation bar
  (session_position == confirm_minutes - 1); if signals() was not called on that bar (live polling gap) the
  first bar after it (session_position == confirm_minutes) emits instead. Later bars never emit.
- Entry market at the close; target = prior session close (must be above entry); stop = entry -
  stop_atr_mult * ATR14_daily, at least 0.2% below entry; time stop at `time_stop_et`: hold_max_bars is the
  number of bars from the *fill bar* (the bar after the signal) to the time-stop minute; exit_at_close=True.
- strength = clip(0.3 / (|gap| / ATR), 0.5, 1.0): smaller gaps fill more often (with the default
  max_gap_atr=0.30 this is 1.0 for every accepted gap).

manage() returns None: target, stop, time stop and MOC are handled by the engine / live agent from the Signal.
"""
from __future__ import annotations

from datetime import time

import numpy as np
import pandas as pd

from .base import Context, ExitInstruction, PositionView, Signal, Strategy, last_ts
from .intraday_utils import (ET, current_session, daily_atr_from_intraday, gap_pct, prev_session_close,
                             prior_sessions, session_position)
from .registry import register

_KNOWN_ETFS = {"SPY", "QQQ", "IWM", "DIA", "XLF", "XLK", "XLE", "XLV", "XLY", "XLP", "XLI", "XLU", "XLB", "XLRE",
               "XLC", "GLD", "SLV", "TLT", "HYG", "LQD", "EEM", "EFA", "VTI", "VOO", "ARKK", "SMH", "TQQQ", "SQQQ"}


def _parse_hhmm(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


def _minute_of(ts: pd.Timestamp) -> int:
    t = ts.tz_convert(ET)
    return t.hour * 60 + t.minute


@register
class GapFill(Strategy):
    key = "gap_fill"
    name = "Small Gap Fill"
    timeframe = "1m"
    default_weight = 0.00  # Phase 1 (2026-09-19): no edge after costs, off until a test says otherwise
    evidence = "moderate"
    doc_ref = "docs/research-intraday.md#5-intraday-mean-reversion-rsi2-bollinger-keltner-gap-fill"
    warmup_bars = 390 * 3
    description = ("Buy a small gap down (<= 0.3 x daily ATR, no earnings/news) once the first 15-minute candle "
                   "closes toward the fill; target the prior close, 0.6 x ATR stop, time stop 11:00 ET, flat at the close.")

    @classmethod
    def default_params(cls) -> dict:
        return dict(max_gap_atr=0.30, min_gap_pct=0.001, confirm_minutes=15, stop_atr_mult=0.60, time_stop_et="11:00",
                    min_price=10.0, allow_etfs=True, min_adv_shares=1_000_000, skip_earnings_days=1,
                    sentiment_veto=-0.5, atr_len=14, adv_sessions=20, min_stop_pct=0.002)

    def __init__(self, **params):
        super().__init__(**params)
        self._emitted: dict[tuple[str, object], int] = {}   # (symbol, session date) -> session position emitted at

    # ---- helpers ----
    def _adv(self, df: pd.DataFrame) -> float | None:
        prev = prior_sessions(df, int(self.params["adv_sessions"]))
        if not prev:
            return None
        return float(np.mean([float(s["volume"].sum()) for s in prev]))

    def _candidate(self, sym: str, df: pd.DataFrame, ctx: Context) -> Signal | None:
        p = self.params
        if not isinstance(df.index, pd.DatetimeIndex) or len(df) < 2:
            return None
        confirm = int(p["confirm_minutes"])
        pos = session_position(df)
        if pos not in (confirm - 1, confirm):
            return None
        cur = current_session(df)
        key = (sym, cur.index[-1].tz_convert(ET).date())
        if key in self._emitted:
            return None  # already emitted this session (on the confirmation bar or the bar after it)

        if not bool(p["allow_etfs"]) and sym.upper() in _KNOWN_ETFS:
            return None
        price = float(df["close"].iloc[-1])
        if price < float(p["min_price"]):
            return None
        adv = self._adv(df)
        if adv is None or adv < float(p["min_adv_shares"]):
            return None

        # No catalyst behind the gap.
        if ctx.earnings_within(sym, int(p["skip_earnings_days"])):
            return None
        if float(ctx.sentiment(sym)) <= float(p["sentiment_veto"]):
            return None

        g = gap_pct(df)
        pc = prev_session_close(df)
        d_atr = daily_atr_from_intraday(df, int(p["atr_len"]))
        if g is None or pc is None or d_atr is None or not np.isfinite(d_atr) or d_atr <= 0:
            return None
        if g >= 0 or abs(g) < float(p["min_gap_pct"]):
            return None
        session_open = float(cur["open"].iloc[0])
        gap_dollars = session_open - pc
        gap_atr = abs(gap_dollars) / d_atr
        if gap_atr > float(p["max_gap_atr"]):
            return None

        # Confirmation candle: first `confirm` minutes closed above the session open.
        if len(cur) < confirm:
            return None
        confirm_close = float(cur["close"].iloc[confirm - 1])
        if confirm_close <= session_open:
            return None

        entry = price
        target = float(pc)
        if target <= entry:
            return None  # already filled
        stop = min(entry - float(p["stop_atr_mult"]) * d_atr, entry * (1 - float(p["min_stop_pct"])))
        stop = round(stop, 4)
        if stop >= entry:
            return None

        # Time stop: bars from the fill bar (next bar) until time_stop_et.
        ts = last_ts(df)
        stop_t = _parse_hhmm(str(p["time_stop_et"]))
        remaining = (stop_t.hour * 60 + stop_t.minute) - _minute_of(ts) - 1
        if remaining < 1:
            return None
        strength = float(np.clip(0.3 / gap_atr, 0.5, 1.0)) if gap_atr > 0 else 1.0
        self._emitted[key] = pos
        return Signal(self.key, sym, ts, entry_price=entry, stop=stop, entry_type="market", target=target,
                      strength=strength, hold_max_bars=int(remaining), exit_at_close=True,
                      meta={"gap_pct": float(g), "gap_atr": float(gap_atr), "prev_close": float(pc),
                            "atr": float(d_atr), "session_pos": pos})

    # ---- Strategy API ----
    def signals(self, bars: dict[str, pd.DataFrame], ctx: Context) -> list[Signal]:
        out = []
        for sym, df in bars.items():
            if sym in ctx.held or df is None or len(df) == 0:
                continue
            sig = self._candidate(sym, df, ctx)
            if sig is not None:
                out.append(sig)
        out.sort(key=lambda s: (-s.strength, s.meta["gap_atr"]))
        return out[: max(0, int(ctx.max_new))]

    def manage(self, pos: PositionView, df: pd.DataFrame, ctx: Context) -> ExitInstruction | None:
        return None
