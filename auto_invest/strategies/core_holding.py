"""Buy-and-hold core: puts the capital the trading bots leave idle into the market instead of T-bills.
Holds fixed weights (SPY, or 60/40 with symbols=[SPY, AGG] and first_weight=0.6) of its slice and never trades. See docs/portfolio-book.md."""
from __future__ import annotations

import pandas as pd

from .base import Context, Signal, Strategy, last_ts
from .registry import register


@register
class CoreHolding(Strategy):
    key = "core_holding"
    name = "Core Holding"
    timeframe = "daily"
    default_weight = 0.0             # off until the user decides on a core
    evidence = "strong"
    doc_ref = "docs/portfolio-book.md"
    warmup_bars = 20
    respects_regime = False          # buy and hold: not market timing
    description = ("Buys fixed weights of index ETFs with its slice and holds them. No signals, no exits: it is the "
                   "market return under the trading bots.")

    @classmethod
    def default_params(cls) -> dict:
        return dict(symbols=["SPY"], first_weight=1.0, stop_pct=0.6)

    def weights(self) -> dict[str, float]:
        """The first symbol gets `first_weight` of the slice, the others share the rest equally."""
        syms = list(self.params["symbols"])
        if len(syms) < 2:
            return dict.fromkeys(syms, 1.0)
        first = float(self.params["first_weight"])
        return {syms[0]: first, **dict.fromkeys(syms[1:], (1.0 - first) / (len(syms) - 1))}

    def universe(self, symbols: list[str]) -> list[str]:
        present = set(symbols)
        return [s for s in self.params["symbols"] if s in present]

    def signals(self, bars: dict[str, pd.DataFrame], ctx: Context) -> list[Signal]:
        out = []
        for sym, w in self.weights().items():
            df = bars.get(sym)
            if df is None or sym in ctx.held or w <= 0:
                continue
            close = float(df["close"].iloc[-1])
            # the Signal interface requires a stop; this one only exists for a collapse of the index itself
            out.append(Signal(strategy=self.key, symbol=sym, ts=last_ts(df), entry_price=close,
                              stop=close * (1.0 - self.params["stop_pct"]), target=None, target_weight=float(w)))
        return out
