"""TTM Squeeze volatility breakout: Bollinger(20, 2) inside Keltner(20, 1.5xATR) for >= 6 bars, then the
bands re-emerge ("fire") with a positive momentum histogram. Rules: docs/research.md section 6. Long only."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from ..data.indicators import bollinger, donchian, keltner, linreg_value, sma
from ..risk.stops import chandelier_stop, initial_stop
from . import features as F
from .base import Context, ExitInstruction, PositionView, Signal, Strategy, last_ts
from .registry import register


def _adv(df: pd.DataFrame, n: int = 20) -> float:
    """Average daily dollar volume over the trailing n bars."""
    return float((df["close"] * df["volume"]).rolling(n, min_periods=n).mean().iloc[-1])


def squeeze_on(df: pd.DataFrame, bb_len: int, bb_k: float, kc_len: int, kc_k: float) -> pd.Series:
    """True where the Bollinger bands sit inside the Keltner channel."""
    bb = bollinger(df["close"], bb_len, bb_k)
    kc = keltner(df, kc_len, kc_k)
    return ((bb["upper"] < kc["upper"]) & (bb["lower"] > kc["lower"])).fillna(False)


def momentum_hist(df: pd.DataFrame, n: int, tail: int = 1) -> pd.Series:
    """TTM momentum: linear-regression value of close - avg(Donchian mid(n), SMA(n)) over n bars.
    Only the last `tail` values are computed (the rolling regression is the expensive part)."""
    close = df["close"]
    basis = (donchian(df, n)["mid"] + sma(close, n)) / 2.0
    diff = close - basis
    window = diff.iloc[-(n + tail - 1):]
    return linreg_value(window, n).iloc[-tail:]


def _consecutive_true_ending_at(s: pd.Series, pos: int) -> int:
    """Number of consecutive True values ending at integer position `pos` (inclusive)."""
    arr = s.to_numpy(dtype=bool)
    n = 0
    i = pos if pos >= 0 else len(arr) + pos
    while i >= 0 and arr[i]:
        n += 1
        i -= 1
    return n


@register
class TTMSqueeze(Strategy):
    key = "ttm_squeeze"
    name = "TTM Squeeze Volatility Breakout"
    timeframe = "daily"
    default_weight = 0.00  # Phase 1 (2026-09-19): no edge after costs, off until a test says otherwise
    evidence = "weak"
    doc_ref = "docs/research.md#6-volatility-breakout-ttm-squeeze-atr-channels"
    warmup_bars = 260
    description = ("Enter when a >= 6-bar Bollinger-inside-Keltner squeeze releases with positive momentum and "
                   "price above the 200-day SMA; stop 1.5xATR, chandelier trail 3xATR, exit when the momentum "
                   "histogram is negative for 2 bars.")

    @classmethod
    def default_params(cls) -> dict:
        return dict(bb_len=20, bb_k=2.0, kc_len=20, kc_k=1.5, min_squeeze_bars=6, mom_len=20, atr_len=20,
                    stop_atr=1.5, trail_atr=3.0, sma_trend=200, min_adv=5_000_000, flip_bars=2)

    def signals(self, bars: dict[str, pd.DataFrame], ctx: Context) -> list[Signal]:
        p = self.params
        out: list[Signal] = []
        need = max(p["sma_trend"], p["bb_len"], p["kc_len"], 2 * p["mom_len"], p["atr_len"]) + p["min_squeeze_bars"] + 2
        for sym, df in bars.items():
            if sym in ctx.held or df is None or len(df) < need:
                continue
            sq_args = (p["bb_len"], p["bb_k"], p["kc_len"], p["kc_k"])
            if F.last(df, "squeeze_on", *sq_args) > 0:
                continue  # still squeezed: no fire yet
            n_sq = int(F.last(df, "squeeze_run", *sq_args, back=1))
            if n_sq < p["min_squeeze_bars"]:
                continue
            c = float(df["close"].iloc[-1])
            trend = F.last(df, "sma", "close", p["sma_trend"])
            hist = F.last(df, "ttm_momentum", p["mom_len"])
            a = F.last(df, "atr", p["atr_len"])
            if any(not math.isfinite(float(v)) for v in (trend, hist, a)):
                continue
            if not (hist > 0 and c > trend):
                continue
            if not F.last(df, "adv", 20) >= p["min_adv"]:
                continue
            stop = initial_stop(c, float(a), k=p["stop_atr"])
            if not stop < c:
                continue
            out.append(Signal(strategy=self.key, symbol=sym, ts=last_ts(df), entry_price=c, stop=stop,
                              side="long", entry_type="market", target=None, strength=1.0,
                              meta={"squeeze_bars": int(n_sq), "momentum": float(hist), "atr": float(a)}))
        return out

    def manage(self, pos: PositionView, df: pd.DataFrame, ctx: Context) -> ExitInstruction | None:
        p = self.params
        if df is None or len(df) < 2 * p["mom_len"] + p["flip_bars"] + 2:
            return None
        hist = np.array([F.last(df, "ttm_momentum", p["mom_len"], back=k) for k in reversed(range(p["flip_bars"]))])
        a = F.last(df, "atr", p["atr_len"])
        new_stop = None
        if math.isfinite(float(a)):
            highest = max(float(pos.highest), float(df["close"].iloc[-1]))
            new_stop = chandelier_stop(highest, float(a), p["trail_atr"])
        flipped = len(hist) >= p["flip_bars"] and bool(np.all(np.isfinite(hist)) and np.all(hist < 0))
        if flipped:
            return ExitInstruction("momentum_flip", exit=True, new_stop=new_stop)
        if new_stop is not None and new_stop > pos.stop:
            return ExitInstruction("trail", new_stop=new_stop)
        return None
