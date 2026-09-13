"""Bias checks, after freqtrade's lookahead-analysis and recursive-analysis (methods reimplemented, no code copied).

1. Indicator look-ahead: every indicator is computed on the full history and again on history cut at bar t; the
   value at t must match. A difference means the formula used bars after t.
2. Warm-up (recursive) bias: a strategy's signals on the same date are computed from a short history (the
   backtest's sliding window) and a long one (what the live agent loads, 2 years). Different signals mean an
   indicator depends on where its history starts (EMA/Wilder smoothing, too-short warm-up), so live trading will
   not match the backtest."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..data import indicators as ind
from ..strategies.base import Context


def _indicator_funcs() -> dict:
    return {
        "sma20": lambda d: ind.sma(d["close"], 20), "ema20": lambda d: ind.ema(d["close"], 20),
        "rsi2": lambda d: ind.rsi(d["close"], 2), "rsi14": lambda d: ind.rsi(d["close"], 14),
        "atr14": lambda d: ind.atr(d, 14), "adx14": lambda d: ind.adx(d, 14),
        "bb_lower": lambda d: ind.bollinger(d["close"]).iloc[:, 0], "keltner_upper": lambda d: ind.keltner(d).iloc[:, -1],
        "donchian_high": lambda d: ind.donchian(d, 20).iloc[:, 0], "linreg_slope": lambda d: ind.linreg_slope(d["close"], 20),
        "rvol": lambda d: ind.rvol(d["volume"]), "realized_vol": lambda d: ind.realized_vol(d["close"]),
    }


def indicator_lookahead(df: pd.DataFrame, n_samples: int = 30, tol: float = 1e-9) -> dict[str, float]:
    """Largest relative difference per indicator between full-history and cut-at-t values (0 = no look-ahead)."""
    out = {}
    ts = np.linspace(260, len(df) - 2, n_samples).astype(int)
    for name, f in _indicator_funcs().items():
        full = f(df)
        worst = 0.0
        for t in ts:
            a, b = float(full.iloc[t]), float(f(df.iloc[: t + 1]).iloc[-1])
            if np.isfinite(a) and np.isfinite(b):
                worst = max(worst, abs(a - b) / max(abs(a), 1e-12))
            elif np.isfinite(a) != np.isfinite(b):
                worst = max(worst, 1.0)
        out[name] = 0.0 if worst < tol else worst
    return out


def indicator_warmup(df: pd.DataFrame, short: int = 320, n_samples: int = 30) -> dict[str, float]:
    """Largest relative difference per indicator between a short and the full history at the same bar."""
    out = {}
    ts = np.linspace(max(short + 10, 300), len(df) - 1, n_samples).astype(int)
    for name, f in _indicator_funcs().items():
        worst = 0.0
        for t in ts:
            a = float(f(df.iloc[: t + 1]).iloc[-1])
            b = float(f(df.iloc[t + 1 - short: t + 1]).iloc[-1])
            if np.isfinite(a) and np.isfinite(b):
                worst = max(worst, abs(a - b) / max(abs(a), 1e-12))
        out[name] = worst
    return out


def signal_warmup(strategy, bars: dict[str, pd.DataFrame], short: int, long: int = 504, n_dates: int = 60,
                  regime: pd.Series | None = None) -> dict:
    """Share of sampled dates whose signal set differs between a `short` and a `long` history."""
    idx = sorted(set().union(*[df.index for df in bars.values()]))
    need = min(5, len(bars))
    idx = [t for t in idx if sum(t in df.index and df.index.get_loc(t) >= long for df in bars.values()) >= need]
    dates = [idx[i] for i in np.linspace(0, len(idx) - 1, min(n_dates, len(idx))).astype(int)] if idx else []
    diff, n_sig_s, n_sig_l, examples = 0, 0, 0, []
    for ts in dates:
        regime_on = True
        if regime is not None and len(regime):
            v = regime.asof(ts)
            regime_on = bool(v) if not pd.isna(v) else True
        views_s, views_l = {}, {}
        for sym, df in bars.items():
            if ts in df.index and (loc := df.index.get_loc(ts)) >= long:
                views_s[sym] = df.iloc[loc + 1 - short: loc + 1]
                views_l[sym] = df.iloc[loc + 1 - long: loc + 1]
        ctx = Context(regime_on=regime_on, now=pd.Timestamp(ts), max_new=999)
        s = {x.symbol for x in strategy.signals(views_s, ctx)}
        l_ = {x.symbol for x in strategy.signals(views_l, ctx)}
        n_sig_s += len(s)
        n_sig_l += len(l_)
        if s != l_:
            diff += 1
            if len(examples) < 3:
                examples.append(dict(date=str(pd.Timestamp(ts).date()), only_short=sorted(s - l_), only_long=sorted(l_ - s)))
    return dict(dates=len(dates), dates_differ=diff, signals_short=n_sig_s, signals_long=n_sig_l, examples=examples)
