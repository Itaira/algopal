"""Cross-asset dual momentum (Antonacci's GEM shape): monthly, hold the risky asset with the best 12-1 return if it
beats the T-bill hurdle, else the bond sleeve, else cash. Vol-targeted, never levered.
See docs/superpowers/specs/2026-09-19-dual-momentum-rotator-design.md and docs/research.md section 3."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import features as F
from ..risk.stops import initial_stop
from .base import Context, ExitInstruction, PositionView, Signal, Strategy, is_month_start, last_ts
from .registry import register


@register
class DualMomentum(Strategy):
    key = "dual_momentum"
    name = "Dual Momentum Rotator"
    timeframe = "daily"
    default_weight = 0.0             # probation: no capital until it passes the roadmap gate
    evidence = "strong"
    doc_ref = "docs/research.md#3-momentum-cross-sectional-12-1-dual-momentum"
    warmup_bars = 260
    respects_regime = False          # it rotates into bonds itself; the risk-off block would double-gate it
    description = ("Monthly: among SPY and EFA hold the one with the best 12-1 return if it beats the T-bill hurdle, "
                   "else AGG if AGG beats it, else cash. Sized to 15% volatility, at most 100% of the bot's capital. "
                   "The exit is the monthly rebalance; the stop is only a crash breaker.")

    @classmethod
    def default_params(cls) -> dict:
        return dict(risky=["SPY", "EFA"], defensive=["AGG"], skip=21, lookback=252, tbill_annual=0.045,
                    defensive_gate=True, vol_len=60, target_vol=0.15, stop_atr=3.0, atr_len=14, select_mode="top1")

    def universe(self, symbols: list[str]) -> list[str]:
        present = set(symbols)
        return [s for s in self.params["risky"] + self.params["defensive"] if s in present]

    # ---- helpers ----
    def _score(self, close: pd.Series) -> float:
        p = self.params
        if len(close) <= p["lookback"]:
            return float("nan")
        base = float(close.iloc[-1 - p["lookback"]])
        if base <= 0:
            return float("nan")
        return float(close.iloc[-1 - p["skip"]]) / base - 1.0

    def _best(self, symbols: list[str], get, gated: bool) -> tuple[str, float] | None:
        scored = []
        for sym in symbols:
            df = get(sym)
            if df is None:
                continue
            score = self._score(df["close"].astype(float))
            if np.isfinite(score) and (not gated or score > self.params["tbill_annual"]):
                scored.append((score, sym))
        if not scored:
            return None
        score, sym = max(scored)
        return sym, score

    def _pick(self, get) -> tuple[str, float] | None:
        """(symbol, score) to hold this month, or None for cash. `get(symbol)` returns bars up to now or None."""
        p = self.params
        return self._best(p["risky"], get, gated=True) or self._best(p["defensive"], get, gated=p["defensive_gate"])

    # ---- interface ----
    def signals(self, bars: dict[str, pd.DataFrame], ctx: Context) -> list[Signal]:
        p = self.params

        def get(sym: str) -> pd.DataFrame | None:
            df = bars.get(sym)
            return df if df is not None else ctx.history(sym)

        ref_df = next((df for df in map(get, self.universe(p["risky"] + p["defensive"])) if df is not None), None)
        if ref_df is None or not is_month_start(ref_df):
            return []
        pick = self._pick(get)
        if pick is None or pick[0] in ctx.held:
            return []
        sym, score = pick
        df = get(sym)
        close = float(df["close"].iloc[-1])
        a = F.last(df, "atr", p["atr_len"])
        if not np.isfinite(a) or a <= 0:
            return []
        stop = initial_stop(close, float(a), k=p["stop_atr"])
        if stop >= close:
            return []
        rv = F.last(df, "realized_vol", p["vol_len"])
        strength = 1.0 if not np.isfinite(rv) or rv <= 0 else float(np.clip(p["target_vol"] / rv, 0.2, 1.0))
        return [Signal(strategy=self.key, symbol=sym, ts=last_ts(df), entry_price=close, stop=stop, target=None,
                       strength=strength, target_weight=strength,
                       meta={"score": float(score), "rvol": float(rv) if np.isfinite(rv) else None})]

    def manage(self, pos: PositionView, df: pd.DataFrame, ctx: Context) -> ExitInstruction | None:
        if df is None or not is_month_start(df):
            return None
        pick = self._pick(lambda sym: df if sym == pos.symbol else ctx.history(sym))
        if pick is None or pick[0] != pos.symbol:
            return ExitInstruction("rotate", exit=True)
        return None
