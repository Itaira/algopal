"""Donchian 20/10 (Turtle System 1) breakout with a 200-day trend filter and a rising-ATR filter.
Rules: docs/research.md section 1. Long only; never short breakdowns."""
from __future__ import annotations

import math

import pandas as pd

from ..data.indicators import atr, donchian, sma
from ..risk.stops import chandelier_stop, initial_stop
from .base import Context, ExitInstruction, PositionView, Signal, Strategy, last_ts
from .registry import register


def _adv(df: pd.DataFrame, n: int = 20) -> float:
    """Average daily dollar volume over the trailing n bars."""
    return float((df["close"] * df["volume"]).rolling(n, min_periods=n).mean().iloc[-1])


@register
class DonchianBreakout(Strategy):
    key = "donchian_breakout"
    name = "Donchian 20/10 Breakout"
    timeframe = "daily"
    default_weight = 0.10
    evidence = "moderate"
    doc_ref = "docs/research.md#1-trend-following-ma-crossovers-200-day-filter-donchianturtle"
    warmup_bars = 260
    description = ("Buy a close above the prior 20-day high when price is above the 200-day SMA and ATR(20) is "
                   "rising; initial stop 2xATR, chandelier trail 3xATR, exit on a close below the 10-day low.")

    @classmethod
    def default_params(cls) -> dict:
        return dict(entry_len=20, exit_len=10, atr_len=20, stop_atr=2.0, trail_atr=3.0, sma_trend=200,
                    atr_rising_lookback=5, min_adv=5_000_000)

    def signals(self, bars: dict[str, pd.DataFrame], ctx: Context) -> list[Signal]:
        p = self.params
        out: list[Signal] = []
        need = max(p["sma_trend"], p["entry_len"], p["atr_len"] + p["atr_rising_lookback"]) + 2
        for sym, df in bars.items():
            if sym in ctx.held or df is None or len(df) < need:
                continue
            close = df["close"]
            c = float(close.iloc[-1])
            trend = sma(close, p["sma_trend"]).iloc[-1]
            channel_high = donchian(df, p["entry_len"])["upper"].iloc[-1]
            a = atr(df, p["atr_len"])
            a_now = a.iloc[-1]
            a_then = a.shift(p["atr_rising_lookback"]).iloc[-1]
            vals = (trend, channel_high, a_now, a_then)
            if any(not math.isfinite(float(v)) for v in vals):
                continue
            if not (c > trend and c > channel_high and a_now > a_then):
                continue
            if _adv(df) < p["min_adv"]:
                continue
            stop = initial_stop(c, float(a_now), k=p["stop_atr"])
            if not stop < c:
                continue
            out.append(Signal(strategy=self.key, symbol=sym, ts=last_ts(df), entry_price=c, stop=stop,
                              side="long", entry_type="market", target=None, strength=1.0,
                              meta={"channel_high": float(channel_high), "atr": float(a_now)}))
        return out

    def manage(self, pos: PositionView, df: pd.DataFrame, ctx: Context) -> ExitInstruction | None:
        p = self.params
        if df is None or len(df) < max(p["exit_len"], p["atr_len"]) + 2:
            return None
        close = float(df["close"].iloc[-1])
        channel_low = donchian(df, p["exit_len"])["lower"].iloc[-1]
        a = atr(df, p["atr_len"]).iloc[-1]
        new_stop = None
        if math.isfinite(float(a)):
            highest = max(float(pos.highest), close)
            new_stop = max(float(pos.stop), chandelier_stop(highest, float(a), p["trail_atr"]))
        if math.isfinite(float(channel_low)) and close < channel_low:
            return ExitInstruction("channel_exit", exit=True, new_stop=new_stop)
        if new_stop is not None and new_stop > pos.stop:
            return ExitInstruction("trail", new_stop=new_stop)
        return None
