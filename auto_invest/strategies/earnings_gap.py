"""Earnings gap-and-go: treat a large gap on heavy volume that closes strong as a momentum trigger.
See docs/research.md section 7 ("Do not run PEAD ... long if gap > +5% on volume > 3x ADV and close in top
25% of range; stop at day low; hold <= 20 days") and section 8 for the chandelier trail.

Rules (daily bars, long-only):
- gap = open / prev_close - 1 >= min_gap
- volume >= vol_mult * mean(volume over the prior adv_len bars)
- (close - low) / (high - low) >= close_range_frac  (close in the top part of the day's range)
- price >= min_price, dollar ADV (prior adv_len bars) >= min_adv
- sentiment veto: skip if ctx.sentiment(symbol) <= sentiment_veto (when use_sentiment)
- Entry: market at close (engine fills next open); stop = day low - 0.01 clamped to [0.5%, 15%] below entry;
  no target; time stop after max_hold_bars bars.
- Management: chandelier trail (highest high - trail_atr * ATR(atr_len)); exit if the close falls below
  the entry-day low ("gap_failed").
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..risk.stops import chandelier_stop, initial_stop
from . import features as F
from .base import Context, ExitInstruction, PositionView, Signal, Strategy, last_ts
from .registry import register


@register
class EarningsGap(Strategy):
    key = "earnings_gap"
    name = "Earnings Gap-and-Go"
    timeframe = "daily"
    default_weight = 0.00  # Phase 1 (2026-09-19): no edge after costs, off until a test says otherwise
    evidence = "moderate"
    doc_ref = "docs/research.md#7-news--sentiment-pead-media-sentiment-llm-sentiment"
    warmup_bars = 60
    description = ("Long a >= 5% gap on >= 3x average volume that closes in the top quarter of its range; "
                   "stop at the gap-day low, chandelier trail, hold at most 20 days.")

    @classmethod
    def default_params(cls) -> dict:
        return dict(min_gap=0.05, vol_mult=3.0, adv_len=20, close_range_frac=0.75, max_hold_bars=20,
                    trail_atr=3.0, atr_len=14, min_price=10.0, min_adv=10_000_000, use_sentiment=True,
                    sentiment_veto=-0.5)

    def _candidate(self, sym: str, df: pd.DataFrame, ctx: Context) -> Signal | None:
        p = self.params
        adv_len = int(p["adv_len"])
        if len(df) < adv_len + 2:
            return None
        last = df.iloc[-1]
        prev_close = float(df["close"].iloc[-2])
        o, h, lo, c, v = (float(last[k]) for k in ("open", "high", "low", "close", "volume"))
        if prev_close <= 0 or h <= lo or c < float(p["min_price"]):
            return None
        gap = o / prev_close - 1.0
        if gap < float(p["min_gap"]):
            return None
        prior = df.iloc[-adv_len - 1:-1]
        avg_vol = float(prior["volume"].mean())
        if not avg_vol > 0:
            return None
        rvol = v / avg_vol
        if rvol < float(p["vol_mult"]):
            return None
        if (c - lo) / (h - lo) < float(p["close_range_frac"]):
            return None
        dollar_adv = float((prior["close"] * prior["volume"]).mean())
        if dollar_adv < float(p["min_adv"]):
            return None
        if p.get("use_sentiment", True) and ctx.sentiment(sym) <= float(p["sentiment_veto"]):
            return None

        # Stop at the gap-day low; initial_stop with k=0 just applies the [0.5%, 15%] clamps.
        stop = initial_stop(c, 0.0, structure_low=lo - 0.01, k=0.0)
        if stop >= c:
            return None
        atr_val = F.last(df, "atr", int(p["atr_len"]))
        return Signal(self.key, sym, last_ts(df), entry_price=c, stop=stop, entry_type="market", target=None,
                      strength=min(1.0, gap / 0.10), hold_max_bars=int(p["max_hold_bars"]),
                      meta={"gap": gap, "rvol": rvol, "day_low": lo,
                            "atr": float(atr_val) if np.isfinite(atr_val) else None})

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
        p = self.params
        new_stop = None
        a = F.last(df, "atr", int(p["atr_len"])) if len(df) >= int(p["atr_len"]) else np.nan
        if np.isfinite(a):
            new_stop = chandelier_stop(max(pos.highest, float(df["high"].iloc[-1])), float(a),
                                       float(p["trail_atr"]))
        day_low = pos.meta.get("day_low")
        if day_low is not None and float(df["close"].iloc[-1]) < float(day_low):
            return ExitInstruction("gap_failed", exit=True, new_stop=new_stop)
        if new_stop is not None:
            return ExitInstruction("trail", new_stop=new_stop)
        return None
