"""12-1 cross-sectional momentum: monthly rank of close[t-21]/close[t-252]-1, buy the top N,
inverse-vol sized, 200-SMA gated, chandelier trailed. See docs/research.md section 3."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..data.indicators import atr, realized_vol, sma
from ..data.universe import ETFS
from ..risk.stops import chandelier_stop, initial_stop
from .base import Context, ExitInstruction, PositionView, Signal, Strategy, is_month_start, last_ts
from .registry import register

_ETF_SYMBOLS = {s for s, _ in ETFS}


@register
class CrossSectionalMomentum(Strategy):
    key = "xs_momentum"
    name = "12-1 Cross-Sectional Momentum"
    timeframe = "daily"
    default_weight = 0.20
    evidence = "strong"
    doc_ref = "docs/research.md#3-momentum-cross-sectional-12-1-dual-momentum"
    warmup_bars = 260
    description = ("Monthly: score = close[t-21]/close[t-252]-1, buy the top-N positive scorers above their "
                   "200-day SMA, size by 15%/realized vol. Exit on monthly rebalance when the score turns "
                   "negative or price loses the 200-day SMA; chandelier trail meanwhile.")

    @classmethod
    def default_params(cls) -> dict:
        return dict(top_n=20, skip=21, lookback=252, vol_len=60, min_price=10.0, min_adv=10_000_000,
                    target_vol=0.15, stop_atr=3.0, atr_len=14, rebalance="monthly")

    def universe(self, symbols: list[str]) -> list[str]:
        return [s for s in symbols if s not in _ETF_SYMBOLS]

    # ---- helpers ----
    def _score(self, close: pd.Series) -> float:
        p = self.params
        if len(close) <= p["lookback"]:
            return float("nan")
        base = float(close.iloc[-1 - p["lookback"]])
        ref = float(close.iloc[-1 - p["skip"]])
        if base <= 0:
            return float("nan")
        return ref / base - 1.0

    @staticmethod
    def _adv(df: pd.DataFrame, n: int = 20) -> float:
        dv = (df["close"] * df["volume"]).astype(float)
        if len(dv) < n:
            return float("nan")
        return float(dv.iloc[-n:].mean())

    def _passes(self, df: pd.DataFrame) -> tuple[bool, float]:
        """(passes filters, score) on the last bar."""
        p = self.params
        close = df["close"].astype(float)
        score = self._score(close)
        if not np.isfinite(score) or score <= 0:
            return False, score
        px = float(close.iloc[-1])
        if px < p["min_price"]:
            return False, score
        adv = self._adv(df)
        if not np.isfinite(adv) or adv < p["min_adv"]:
            return False, score
        s200 = sma(close, 200).iloc[-1]
        if not np.isfinite(s200) or px <= s200:
            return False, score
        return True, score

    # ---- interface ----
    def signals(self, bars: dict[str, pd.DataFrame], ctx: Context) -> list[Signal]:
        if not bars:
            return []
        ref_df = next(iter(bars.values()))
        if ref_df is None or not is_month_start(ref_df):
            return []
        p = self.params
        ranked: list[tuple[float, str, pd.DataFrame]] = []
        for sym, df in bars.items():
            if df is None or sym in _ETF_SYMBOLS or sym in ctx.held:
                continue
            ok, score = self._passes(df)
            if ok:
                ranked.append((score, sym, df))
        ranked.sort(key=lambda t: -t[0])
        slots = max(0, int(p["top_n"]) - len(ctx.held))
        slots = min(slots, int(ctx.max_new))
        out: list[Signal] = []
        for score, sym, df in ranked[:slots]:
            close = float(df["close"].iloc[-1])
            a = atr(df, p["atr_len"]).iloc[-1]
            if not np.isfinite(a) or a <= 0:
                continue
            stop = initial_stop(close, float(a), k=p["stop_atr"])
            if stop >= close:
                continue
            rv = realized_vol(df["close"].astype(float), p["vol_len"]).iloc[-1]
            strength = 1.0 if not np.isfinite(rv) or rv <= 0 else float(np.clip(p["target_vol"] / rv, 0.2, 1.0))
            out.append(Signal(strategy=self.key, symbol=sym, ts=last_ts(df), entry_price=close, stop=stop,
                              target=None, strength=strength, meta={"score": float(score), "rvol": float(rv)
                                                                    if np.isfinite(rv) else None}))
        return out

    def manage(self, pos: PositionView, df: pd.DataFrame, ctx: Context) -> ExitInstruction | None:
        p = self.params
        if df is None or len(df) < 2:
            return None
        close = df["close"].astype(float)
        if pos.bars_held >= 20 and is_month_start(df):
            score = self._score(close)
            s200 = sma(close, 200).iloc[-1]
            below = np.isfinite(s200) and float(close.iloc[-1]) < s200
            if (np.isfinite(score) and score <= 0) or below:
                return ExitInstruction("rebalance", exit=True)
        a = atr(df, p["atr_len"]).iloc[-1]
        if not np.isfinite(a) or a <= 0:
            return None
        highest = max(float(pos.highest), float(df["high"].iloc[-1]))
        return ExitInstruction("trail", new_stop=chandelier_stop(highest, float(a), 4.0))
