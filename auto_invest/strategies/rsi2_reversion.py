"""Connors RSI(2) mean reversion: buy dips (RSI(2) < 10) above the 200-day SMA, exit on close > SMA(5)
or RSI(2) > 70, time stop after 7 bars, 3xATR disaster stop. See docs/research.md section 2."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..data.indicators import adx, atr, rsi, sma
from ..risk.stops import initial_stop
from .base import Context, ExitInstruction, PositionView, Signal, Strategy, last_ts
from .registry import register


@register
class RSI2Reversion(Strategy):
    key = "rsi2_reversion"
    name = "Connors RSI(2) Mean Reversion"
    timeframe = "daily"
    default_weight = 0.15
    evidence = "moderate"
    doc_ref = "docs/research.md#2-mean-reversion-connors-rsi2-bollinger-reversion"
    warmup_bars = 220
    description = ("Long when close > SMA(200), RSI(2) < 10, ADX(14) < 30 and no earnings this week; exit on "
                   "close > SMA(5) or RSI(2) > 70, 7-bar time stop, 3xATR disaster stop.")

    @classmethod
    def default_params(cls) -> dict:
        return dict(rsi_len=2, entry_rsi=10.0, exit_rsi=70.0, sma_trend=200, sma_exit=5, adx_len=14,
                    adx_max=30.0, disaster_atr=3.0, atr_len=14, max_hold_bars=7, earnings_days=5,
                    min_adv=5_000_000)

    @staticmethod
    def _adv(df: pd.DataFrame, n: int = 20) -> float:
        dv = (df["close"] * df["volume"]).astype(float)
        if len(dv) < n:
            return float("nan")
        return float(dv.iloc[-n:].mean())

    def signals(self, bars: dict[str, pd.DataFrame], ctx: Context) -> list[Signal]:
        p = self.params
        out: list[Signal] = []
        for sym, df in bars.items():
            if df is None or sym in ctx.held or len(df) <= p["sma_trend"]:
                continue
            close = df["close"].astype(float)
            px = float(close.iloc[-1])
            s200 = sma(close, p["sma_trend"]).iloc[-1]
            if not np.isfinite(s200) or px <= s200:
                continue
            r = rsi(close, p["rsi_len"]).iloc[-1]
            if not np.isfinite(r) or r >= p["entry_rsi"]:
                continue
            ax = adx(df, p["adx_len"]).iloc[-1]
            if not np.isfinite(ax) or ax >= p["adx_max"]:
                continue
            adv = self._adv(df)
            if not np.isfinite(adv) or adv < p["min_adv"]:
                continue
            if ctx.earnings_within(sym, int(p["earnings_days"])):
                continue
            a = atr(df, p["atr_len"]).iloc[-1]
            if not np.isfinite(a) or a <= 0:
                continue
            stop = initial_stop(px, float(a), k=p["disaster_atr"], max_pct=0.15)
            if stop >= px:
                continue
            strength = float(np.clip((p["entry_rsi"] - r) / p["entry_rsi"] + 0.5, 0.5, 1.0))
            out.append(Signal(strategy=self.key, symbol=sym, ts=last_ts(df), entry_price=px, stop=stop,
                              target=None, strength=strength, hold_max_bars=int(p["max_hold_bars"]),
                              meta={"rsi": float(r), "adx": float(ax)}))
        return out

    def manage(self, pos: PositionView, df: pd.DataFrame, ctx: Context) -> ExitInstruction | None:
        p = self.params
        if df is None or len(df) < p["sma_exit"]:
            return None
        close = df["close"].astype(float)
        px = float(close.iloc[-1])
        s5 = sma(close, p["sma_exit"]).iloc[-1]
        if np.isfinite(s5) and px > s5:
            return ExitInstruction("mean_reverted", exit=True)
        r = rsi(close, p["rsi_len"]).iloc[-1]
        if np.isfinite(r) and r > p["exit_rsi"]:
            return ExitInstruction("mean_reverted", exit=True)
        return None
