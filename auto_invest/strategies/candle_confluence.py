"""Candlestick confluence. Patterns alone have no documented edge (Marshall, Young & Rose 2006); they are used
here only as a trigger inside a trend + pullback + volume + support context, per docs/research.md section 4.
Two setups, both long only, both entered with a buy-stop above the pattern bar on the next bar:
  (a) bullish reversal (engulfing / hammer / morning star / three white soldiers) with confluence;
  (b) inside-bar continuation breakout above the 200-day EMA."""
from __future__ import annotations

import math

import pandas as pd

from ..data.indicators import atr, ema, rsi, sma
from ..data.patterns import active_patterns, inside_bar, pattern_score
from ..risk.stops import breakeven_stop, chandelier_stop, initial_stop
from .base import Context, ExitInstruction, PositionView, Signal, Strategy, last_ts
from .registry import register

TICK = 0.01
PATTERN_TAIL = 6  # the detectors look back <= 2 bars; scoring a short tail gives the same last-bar value, faster


def _adv(df: pd.DataFrame, n: int = 20) -> float:
    """Average daily dollar volume over the trailing n bars."""
    return float((df["close"] * df["volume"]).rolling(n, min_periods=n).mean().iloc[-1])


def _structure_stop(entry: float, structure_low: float) -> float:
    """Stop just below a structure low, clamped to initial_stop's [min_pct, max_pct] distance below entry.
    k=0 makes the ATR candidate equal to entry, so the structure low is what survives the min()."""
    return initial_stop(entry, 0.0, structure_low=structure_low, k=0.0)


def _is_inside_bar_position(pos: PositionView) -> bool:
    pats = list(pos.meta.get("patterns") or [])
    return bool(pats) and set(pats) <= {"inside_bar"}


@register
class CandleConfluence(Strategy):
    key = "candle_confluence"
    name = "Candlestick Confluence"
    timeframe = "daily"
    default_weight = 0.05
    evidence = "weak"
    doc_ref = "docs/research.md#4-candlestick-patterns"
    warmup_bars = 260
    description = ("Candlestick patterns are never traded standalone: a bullish reversal pattern only counts when "
                   "price is pulling back below the 20-day SMA inside a 200-day uptrend, the pattern bar has "
                   ">= 1.5x average volume, and the low sits within 1 ATR of the 20-day low. Entry is a buy-stop "
                   "above the pattern high, stop below the pattern low, 2R target or RSI(2) > 70 exit, 10-bar "
                   "time stop. Inside-bar breakouts above the 200-day EMA use a chandelier trail.")

    @classmethod
    def default_params(cls) -> dict:
        return dict(sma_short=20, sma_trend=200, vol_mult=1.5, vol_len=20, support_len=20, support_atr=1.0,
                    atr_len=14, target_r=2.0, exit_rsi=70.0, max_hold_bars=10, min_pattern_score=0.6,
                    min_adv=5_000_000, inside_bar_enabled=True)

    # ---- setups ----
    def _reversal_signal(self, sym: str, df: pd.DataFrame) -> Signal | None:
        p = self.params
        tail = df.iloc[-PATTERN_TAIL:]
        score = float(pattern_score(tail).iloc[-1])
        if score < p["min_pattern_score"]:
            return None
        close = df["close"]
        c = float(close.iloc[-1])
        s_short = sma(close, p["sma_short"]).iloc[-1]
        s_trend = sma(close, p["sma_trend"]).iloc[-1]
        avg_vol = df["volume"].rolling(p["vol_len"], min_periods=p["vol_len"]).mean().shift(1).iloc[-1]
        support = df["low"].rolling(p["support_len"], min_periods=p["support_len"]).min().shift(1).iloc[-1]
        a = atr(df, p["atr_len"]).iloc[-1]
        if any(not math.isfinite(float(v)) for v in (s_short, s_trend, avg_vol, support, a)):
            return None
        bar = df.iloc[-1]
        if not (c < s_short and c > s_trend):
            return None
        if not float(bar["volume"]) > p["vol_mult"] * avg_vol:
            return None
        if not float(bar["low"]) <= support + p["support_atr"] * a:
            return None
        entry = float(bar["high"]) + TICK
        stop = _structure_stop(entry, float(bar["low"]) - TICK)
        if not stop < entry:
            return None
        target = entry + p["target_r"] * (entry - stop)
        return Signal(strategy=self.key, symbol=sym, ts=last_ts(df), entry_price=entry, stop=stop, side="long",
                      entry_type="stop", target=target, strength=min(1.0, score),
                      hold_max_bars=p["max_hold_bars"],
                      meta={"patterns": active_patterns(tail), "setup": "reversal", "pattern_score": score})

    def _inside_bar_signal(self, sym: str, df: pd.DataFrame) -> Signal | None:
        p = self.params
        if not bool(inside_bar(df.iloc[-PATTERN_TAIL:]).iloc[-1]):
            return None
        close = df["close"]
        c = float(close.iloc[-1])
        e_trend = ema(close, p["sma_trend"]).iloc[-1]
        if not math.isfinite(float(e_trend)) or not c > e_trend:
            return None
        mother = df.iloc[-2]
        entry = float(mother["high"]) + TICK
        stop = _structure_stop(entry, float(mother["low"]) - TICK)
        if not stop < entry:
            return None
        return Signal(strategy=self.key, symbol=sym, ts=last_ts(df), entry_price=entry, stop=stop, side="long",
                      entry_type="stop", target=None, strength=0.6, hold_max_bars=20,
                      meta={"patterns": ["inside_bar"], "setup": "inside_bar"})

    def signals(self, bars: dict[str, pd.DataFrame], ctx: Context) -> list[Signal]:
        p = self.params
        out: list[Signal] = []
        need = max(p["sma_trend"], p["vol_len"], p["support_len"], p["atr_len"]) + 3
        for sym, df in bars.items():
            if sym in ctx.held or df is None or len(df) < need:
                continue
            if _adv(df) < p["min_adv"]:
                continue
            sig = self._reversal_signal(sym, df)
            if sig is None and p["inside_bar_enabled"]:
                sig = self._inside_bar_signal(sym, df)
            if sig is not None:
                out.append(sig)
        return out

    # ---- management ----
    def manage(self, pos: PositionView, df: pd.DataFrame, ctx: Context) -> ExitInstruction | None:
        p = self.params
        if df is None or len(df) < p["atr_len"] + 3:
            return None
        close = float(df["close"].iloc[-1])
        if _is_inside_bar_position(pos):
            a = atr(df, p["atr_len"]).iloc[-1]
            if not math.isfinite(float(a)):
                return None
            highest = max(float(pos.highest), close)
            new_stop = chandelier_stop(highest, float(a), 3.0)
            if new_stop > pos.stop:
                return ExitInstruction("trail", new_stop=new_stop)
            return None
        # reversal setup: RSI(2) exit, breakeven after +1R
        r = rsi(df["close"], 2).iloc[-1]
        risk = pos.initial_risk
        be = breakeven_stop(pos.avg_price, pos.avg_price - risk, close, r_multiple=1.0)
        new_stop = max(float(pos.stop), be) if be > pos.stop else None
        if math.isfinite(float(r)) and r > p["exit_rsi"]:
            return ExitInstruction("rsi_exit", exit=True, new_stop=new_stop)
        if new_stop is not None:
            return ExitInstruction("breakeven", new_stop=new_stop)
        return None
