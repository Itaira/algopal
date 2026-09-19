"""Regime ETF trend: hold SPY/QQQ while close > SMA(200) and 12-month return beats T-bills.
Faber's 10-month SMA timing plus Antonacci's absolute-momentum hurdle. See docs/research.md section 1 and 3."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..data.indicators import sma
from ..risk.stops import chandelier_stop, initial_stop
from . import features as F
from .base import Context, ExitInstruction, PositionView, Signal, Strategy, is_month_start, last_ts
from .registry import register


def regime_series(spy_df: pd.DataFrame, sma_len: int = 200, mom_lookback: int = 252,
                  tbill_annual: float = 0.045) -> pd.Series:
    """Risk-on flag per bar: close > SMA(sma_len) AND trailing mom_lookback return > tbill_annual.
    NaN (warmup) rows are False."""
    close = spy_df["close"].astype(float)
    trend = close > sma(close, sma_len)
    mom = close / close.shift(mom_lookback) - 1.0
    absmom = mom > tbill_annual
    return (trend & absmom).fillna(False).astype(bool)


def regime_flag(spy_df: pd.DataFrame, sma_len: int = 200, mom_lookback: int = 252,
                tbill_annual: float = 0.045) -> bool:
    """Risk-on flag from the last bar (used by the orchestrator to gate long strategies)."""
    if spy_df is None or len(spy_df) <= max(sma_len, mom_lookback):
        return False
    return bool(regime_series(spy_df, sma_len, mom_lookback, tbill_annual).iloc[-1])


@register
class RegimeETF(Strategy):
    key = "regime_etf"
    name = "Regime ETF Trend"
    timeframe = "daily"
    default_weight = 0.15
    evidence = "strong"
    doc_ref = "docs/research.md#1-trend-following-ma-crossovers-200-day-filter-donchianturtle"
    warmup_bars = 260
    description = ("Long SPY/QQQ while price is above the 200-day SMA and the 12-month return exceeds the "
                   "T-bill hurdle; exit when either fails. Chandelier trail. Monthly-ish turnover.")

    @classmethod
    def default_params(cls) -> dict:
        return dict(symbols=["SPY", "QQQ"], sma_len=200, mom_lookback=252, atr_len=14, stop_atr=2.0,
                    trail_atr=4.0, tbill_annual=0.045, position_weight=None)

    def universe(self, symbols: list[str]) -> list[str]:
        present = set(symbols)
        return [s for s in self.params["symbols"] if s in present]

    def _flags(self, df: pd.DataFrame) -> pd.Series:
        p = self.params
        return regime_series(df, p["sma_len"], p["mom_lookback"], p["tbill_annual"])

    def signals(self, bars: dict[str, pd.DataFrame], ctx: Context) -> list[Signal]:
        p = self.params
        wanted = set(p["symbols"])
        out: list[Signal] = []
        for sym, df in bars.items():
            if sym not in wanted or sym in ctx.held or df is None:
                continue
            if len(df) <= max(p["sma_len"], p["mom_lookback"]) + 1:
                continue
            args = (p["sma_len"], p["mom_lookback"], p["tbill_annual"])
            on_now = F.last(df, "regime", *args) > 0
            on_prev = F.last(df, "regime", *args, back=1) > 0
            if not on_now:
                continue
            if not (is_month_start(df) or not on_prev):
                continue
            close = float(df["close"].iloc[-1])
            a = F.last(df, "atr", p["atr_len"])
            if not np.isfinite(a) or a <= 0:
                continue
            stop = initial_stop(close, float(a), k=p["stop_atr"])
            if stop >= close:
                continue
            out.append(Signal(strategy=self.key, symbol=sym, ts=last_ts(df), entry_price=close, stop=stop,
                              target=None, strength=1.0, target_weight=p["position_weight"],
                              meta={"regime": True}))
        return out

    def manage(self, pos: PositionView, df: pd.DataFrame, ctx: Context) -> ExitInstruction | None:
        p = self.params
        if df is None or len(df) <= max(p["sma_len"], p["mom_lookback"]):
            return None
        if not F.last(df, "regime", p["sma_len"], p["mom_lookback"], p["tbill_annual"]) > 0:
            return ExitInstruction("regime_off", exit=True)
        a = F.last(df, "atr", p["atr_len"])
        if not np.isfinite(a) or a <= 0:
            return None
        highest = max(float(pos.highest), float(df["high"].iloc[-1]))
        return ExitInstruction("trail", new_stop=chandelier_stop(highest, float(a), p["trail_atr"]))
