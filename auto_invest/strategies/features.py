"""Indicator access for strategies, with a per-symbol cache for the backtester.

Strategies ask `last(df, "atr", 14)` or `series(df, "sma", "close", 200)` instead of computing the indicator on the
bars they were given. Live, that is exactly `atr(df, 14).iloc[-1]` on the agent's window. In a backtest the engine
binds every window it hands out (`bind`) to its symbol's `SymbolFeatures`, which computes each indicator once over
the whole history (vectorized) and answers every later bar by position, instead of recomputing it on a 504-bar
window 1,250 times.

Only indicators whose value at a bar does not depend on where the window starts are cached: rolling windows
(SMA, rolling max/min/mean, Bollinger, Donchian, linear regression), bar patterns, and Wilder/EMA smoothings with
short periods, whose memory of the window start is below 1e-10 after the 504-bar window (e.g. (13/14)^490 for ATR 14).
Long EMAs (e.g. EMA 200) are not in the table; strategies compute them on the window directly. The acceptance test
(tests/test_features.py) requires identical backtests with and without the cache."""
from __future__ import annotations

import math
from collections.abc import Callable

import numpy as np
import pandas as pd

from ..data import indicators as ind
from ..data import patterns as pat

# ---------------------------------------------------------------- feature table: name -> f(df, *args) -> Series


def _adv(df, n):
    return (df["close"] * df["volume"]).rolling(n, min_periods=n).mean()


def _rolling(fn):
    def f(df, col, n, shift=0):
        r = getattr(df[col].rolling(n, min_periods=n), fn)()
        return r.shift(shift) if shift else r
    return f


def _squeeze(df, bb_len, bb_k, kc_len, kc_k):
    bb = ind.bollinger(df["close"], bb_len, bb_k)
    kc = ind.keltner(df, kc_len, kc_k)
    return ((bb["upper"] < kc["upper"]) & (bb["lower"] > kc["lower"])).fillna(False).astype(float)


def _run_length(flags: pd.Series) -> pd.Series:
    """Number of consecutive truthy values ending at each bar."""
    a = flags.to_numpy(dtype=float) > 0
    out = np.zeros(len(a))
    run = 0
    for i, v in enumerate(a):
        run = run + 1 if v else 0
        out[i] = run
    return pd.Series(out, index=flags.index)


def _ttm_momentum(df, n):
    close = df["close"]
    basis = (ind.donchian(df, n)["mid"] + ind.sma(close, n)) / 2.0
    return ind.linreg_value(close - basis, n)


def _regime(df, sma_len, mom_lookback, hurdle):
    from .regime_etf import regime_series

    return regime_series(df, sma_len, mom_lookback, hurdle).astype(float)


FEATURES: dict[str, Callable[..., pd.Series]] = {
    "sma": lambda df, col, n: ind.sma(df[col], n),
    "atr": lambda df, n: ind.atr(df, n),
    "rsi": lambda df, n: ind.rsi(df["close"], n),
    "adx": lambda df, n: ind.adx(df, n),
    "adv": _adv,
    "rolling_mean": _rolling("mean"),
    "rolling_min": _rolling("min"),
    "rolling_max": _rolling("max"),
    "donchian_upper": lambda df, n: ind.donchian(df, n)["upper"],
    "donchian_lower": lambda df, n: ind.donchian(df, n)["lower"],
    "realized_vol": lambda df, n: ind.realized_vol(df["close"].astype(float), n),
    "pattern_score": lambda df: pat.pattern_score(df),
    "inside_bar": lambda df: pat.inside_bar(df).astype(float),
    "squeeze_on": _squeeze,
    "squeeze_run": lambda df, *a: _run_length(_squeeze(df, *a)),
    "ttm_momentum": _ttm_momentum,
    "regime": _regime,
}
# computed live on a short tail of the window (the pattern detectors look back at most two bars)
TAIL: dict[str, int] = {"pattern_score": 6, "inside_bar": 6}


class SymbolFeatures:
    """Full-history indicators of one symbol's bars, each computed once."""

    def __init__(self, df: pd.DataFrame):
        self.df = df
        self._cache: dict[tuple, np.ndarray] = {}

    def full(self, name: str, args: tuple) -> np.ndarray:
        key = (name, args)
        arr = self._cache.get(key)
        if arr is None:
            arr = np.asarray(FEATURES[name](self.df, *args), dtype=float)
            self._cache[key] = arr
        return arr


# id(window frame) -> (features of its symbol, start, end) for the frames the backtester is currently showing
_bound: dict[int, tuple[SymbolFeatures, int, int]] = {}


def bind(frame: pd.DataFrame, feats: SymbolFeatures, start: int, end: int) -> pd.DataFrame:
    _bound[id(frame)] = (feats, start, end)
    return frame


def unbind_all() -> None:
    _bound.clear()


def _direct(df: pd.DataFrame, name: str, args: tuple) -> pd.Series:
    tail = TAIL.get(name)
    return FEATURES[name](df.iloc[-tail:] if tail else df, *args)


def series(df: pd.DataFrame, name: str, *args) -> pd.Series:
    """The indicator over the frame's bars (aligned to df.index)."""
    b = _bound.get(id(df))
    if b is None:
        return _direct(df, name, args)
    feats, s, e = b
    return pd.Series(feats.full(name, args)[s:e], index=df.index)


def last(df: pd.DataFrame, name: str, *args, back: int = 0) -> float:
    """The indicator's value on the frame's last bar (or `back` bars earlier); NaN when unavailable."""
    b = _bound.get(id(df))
    if b is None:
        s = _direct(df, name, args)
        return float(s.iloc[-1 - back]) if len(s) > back else math.nan
    feats, s, e = b
    i = e - 1 - back
    return float(feats.full(name, args)[i]) if i >= s else math.nan
