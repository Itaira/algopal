"""Benchmarks for every backtest, over exactly the bot's window: SPY buy-and-hold and a 60/40 portfolio (SPY/AGG,
rebalanced at each new month). Both are frictionless and fully invested with dividends (adjusted closes). The
comparison reports excess return and return per unit of drawdown (CAGR / |max drawdown|, the Calmar ratio)."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from ..market_calendar import session_close_utc

SPY, BOND = "SPY", "AGG"
LABELS = {"spy": "SPY buy and hold", "sixty_forty": "60/40 SPY/AGG, monthly rebalance"}


def _align(close: pd.Series, index: pd.DatetimeIndex, bar: pd.Timedelta | None) -> pd.Series:
    """Benchmark price known at each point of the bot's equity curve. Daily curves: the same day's close.
    Intraday curves (bars stamped at their start): the latest daily close whose session had ended by the bar's end."""
    close = close.dropna().sort_index()
    if bar is None:
        return close.reindex(close.index.union(index)).ffill().reindex(index).bfill()
    closes_at = pd.DatetimeIndex([session_close_utc(t + pd.Timedelta(hours=12)) or t + pd.Timedelta(hours=20)
                                  for t in close.index])
    by_close = pd.Series(close.to_numpy(), index=closes_at)
    pos = by_close.index.searchsorted(index + bar, side="right") - 1
    vals = np.where(pos >= 0, by_close.to_numpy()[np.clip(pos, 0, None)], np.nan)
    return pd.Series(vals, index=index).bfill()


def buy_and_hold(close: pd.Series, index: pd.DatetimeIndex, cash: float, bar: pd.Timedelta | None = None) -> pd.Series:
    px = _align(close, index, bar)
    return cash * px / px.iloc[0]


def sixty_forty(stock: pd.Series, bond: pd.Series, index: pd.DatetimeIndex, cash: float,
                weights: tuple[float, float] = (0.6, 0.4), bar: pd.Timedelta | None = None) -> pd.Series:
    """Weights reset at the first point of every calendar month; they drift with prices in between."""
    s = _align(stock, index, bar).to_numpy(dtype=float)
    b = _align(bond, index, bar).to_numpy(dtype=float)
    months = index.year * 12 + index.month
    out = np.empty(len(index))
    units_s = cash * weights[0] / s[0]
    units_b = cash * weights[1] / b[0]
    for i in range(len(index)):
        value = units_s * s[i] + units_b * b[i]
        if i > 0 and months[i] != months[i - 1]:
            units_s, units_b = value * weights[0] / s[i], value * weights[1] / b[i]
        out[i] = value
    return pd.Series(out, index=index)


def _finite(x: float) -> float | None:
    return float(x) if x is not None and math.isfinite(x) else None


def summary(equity: pd.Series, periods_per_year: int = 252, rf: pd.Series | None = None) -> dict:
    """Total return, CAGR, Sharpe (on returns in excess of the risk-free rate rf), max drawdown, return per drawdown."""
    from .metrics import excess_returns

    eq = equity.dropna()
    if len(eq) < 2 or eq.iloc[0] <= 0:
        return dict(total_return=0.0, cagr=0.0, sharpe=0.0, max_drawdown=0.0, return_per_dd=None)
    total = eq.iloc[-1] / eq.iloc[0] - 1
    years = len(eq) / periods_per_year                      # same convention as metrics.compute
    cagr = (1 + total) ** (1 / years) - 1 if total > -1 else -1.0
    rets = excess_returns(eq, rf)
    sd = rets.std()
    sharpe = float(rets.mean() / sd * np.sqrt(periods_per_year)) if sd and sd > 1e-12 else 0.0
    mdd = float((eq / eq.cummax() - 1).min())
    return dict(total_return=float(total), cagr=float(cagr), sharpe=sharpe, max_drawdown=mdd,
                return_per_dd=_finite(cagr / abs(mdd)) if mdd < 0 else None)


def compare(bot: pd.Series, benchmarks: dict[str, pd.Series], periods_per_year: int = 252,
            rf: pd.Series | None = None) -> dict:
    """Metrics for the bot and each benchmark on the same curve dates, with the bot's excess over each."""
    out = {"bot": summary(bot, periods_per_year, rf)}
    for key, eq in benchmarks.items():
        s = summary(eq, periods_per_year, rf)
        s.update(label=LABELS.get(key, key), excess_return=out["bot"]["total_return"] - s["total_return"],
                 excess_cagr=out["bot"]["cagr"] - s["cagr"])
        out[key] = s
    return out


def for_backtest(equity: pd.Series, provider, years: int, intraday_bar: pd.Timedelta | None = None,
                 periods_per_year: int = 252, rf: pd.Series | None = None) -> tuple[dict, dict[str, pd.Series]]:
    """Load SPY and AGG daily closes and build both benchmark curves on the bot's equity dates."""
    bars = provider.get_daily([SPY, BOND], years=max(1, years))
    curves: dict[str, pd.Series] = {}
    spy, bond = bars.get(SPY), bars.get(BOND)
    cash = float(equity.iloc[0])
    if spy is not None and len(spy):
        curves["spy"] = buy_and_hold(spy["close"], equity.index, cash, intraday_bar)
        if bond is not None and len(bond):
            curves["sixty_forty"] = sixty_forty(spy["close"], bond["close"], equity.index, cash, bar=intraday_bar)
    if intraday_bar is None:
        return compare(equity, curves, periods_per_year, rf), curves
    # intraday bots: compare on end-of-day values so Sharpe and drawdown use the same daily clock as the benchmarks
    day = equity.index.tz_convert("America/New_York").date
    daily = {k: v.groupby(day).last() for k, v in curves.items()}
    bot = equity.groupby(day).last()
    for s_ in (bot, *daily.values()):
        s_.index = pd.DatetimeIndex(s_.index)
    rf_day = rf.groupby(day).sum() if rf is not None and len(rf) else None
    if rf_day is not None:
        rf_day.index = pd.DatetimeIndex(rf_day.index)
    return compare(bot, daily, 252, rf_day), curves
