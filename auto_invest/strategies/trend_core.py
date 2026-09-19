"""Trend core: the account's main holding. In the index while it is above its 200-day average, in T-bills while it is
below, with a band around the average so it does not flip on every touch (the whipsaw fix). Unlevered by default; a
2x fund as a second symbol adds leverage (1.25x already reaches a -29% drawdown since 1994, so it is off). See docs/drawdown-study.md."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .base import Context, ExitInstruction, PositionView, Signal, Strategy, last_ts
from .registry import register


def band_state(close: pd.Series, sma_len: int = 200, band: float = 0.03) -> pd.Series:
    """1 after a close above SMA x (1 + band), 0 after a close below SMA x (1 - band), unchanged in between.
    Before the first clear break the state is simply price > SMA."""
    sma = close.rolling(sma_len).mean()
    state = pd.Series(np.nan, index=close.index)
    state[close > sma * (1 + band)] = 1.0
    state[close < sma * (1 - band)] = 0.0
    first = sma.first_valid_index()
    if first is not None and np.isnan(state[first]):
        state[first] = float(close[first] > sma[first])
    return state.ffill().fillna(0.0)


@register
class TrendCore(Strategy):
    key = "trend_core"
    name = "Trend Core"
    timeframe = "daily"
    default_weight = 0.0             # set live by the user's allocation
    evidence = "strong"
    doc_ref = "docs/drawdown-study.md"
    warmup_bars = 260
    respects_regime = False          # it is the regime rule
    max_agent_drawdown = None        # the rule is the exit; the account-level breaker still applies
    description = ("Holds the S&P 500 while it is more than 3% above its 200-day average and keeps holding until it "
                   "is more than 3% below; T-bills otherwise. No trailing stop: the only other exit is a wide "
                   "crash stop.")

    @classmethod
    def default_params(cls) -> dict:
        return dict(signal_symbol="SPY", sma_len=200, band=0.03, symbols=["SPY"], first_weight=1.0,
                    stop_pct=0.25)

    def universe(self, symbols: list[str]) -> list[str]:
        present = set(symbols)
        return [s for s in self.params["symbols"] if s in present]

    def weights(self) -> dict[str, float]:
        """The first symbol gets `first_weight` of the slice, the others share the rest. With SPY and a 2x fund,
        0.75 means 1.25x exposure."""
        syms = list(self.params["symbols"])
        if len(syms) < 2:
            return dict.fromkeys(syms, 1.0)
        first = float(self.params["first_weight"])
        return {syms[0]: first, **dict.fromkeys(syms[1:], (1.0 - first) / (len(syms) - 1))}

    def _on(self, bars: dict[str, pd.DataFrame], ctx: Context) -> bool | None:
        p = self.params
        df = bars.get(p["signal_symbol"])
        df = df if df is not None else ctx.history(p["signal_symbol"])
        if df is None or len(df) <= p["sma_len"]:
            return None
        return bool(band_state(df["close"].astype(float), p["sma_len"], p["band"]).iloc[-1] > 0)

    def signals(self, bars: dict[str, pd.DataFrame], ctx: Context) -> list[Signal]:
        if not self._on(bars, ctx):
            return []
        out = []
        for sym, w in self.weights().items():
            df = bars.get(sym)
            if df is None or sym in ctx.held or w <= 0:
                continue
            close = float(df["close"].iloc[-1])
            out.append(Signal(strategy=self.key, symbol=sym, ts=last_ts(df), entry_price=close,
                              stop=close * (1.0 - self.params["stop_pct"]), target=None, target_weight=float(w)))
        return out

    def manage(self, pos: PositionView, df: pd.DataFrame, ctx: Context) -> ExitInstruction | None:
        on = self._on({pos.symbol: df}, ctx)
        if on is False:
            return ExitInstruction("trend_off", exit=True)
        return None
