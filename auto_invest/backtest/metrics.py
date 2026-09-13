"""Performance metrics for an equity curve and a trade list."""
from __future__ import annotations

import numpy as np
import pandas as pd


def excess_returns(equity: pd.Series, rf: pd.Series | None = None) -> pd.Series:
    """Per-bar returns minus the risk-free return earned over the same bar (the T-bill interest the backtest credits
    on cash). Sharpe and Sortino use these, so interest on idle cash does not count as skill."""
    rets = equity.pct_change().dropna()
    if rf is not None and len(rf):
        rets = rets - rf.reindex(rets.index).fillna(0.0)
    return rets


def compute(equity: pd.Series, trades: pd.DataFrame, periods_per_year: int = 252, rf: pd.Series | None = None) -> dict:
    eq = equity.dropna()
    out: dict = {"n_trades": len(trades)}
    if len(eq) < 2:
        return out | dict(cagr=0.0, sharpe=0.0, sortino=0.0, max_drawdown=0.0, total_return=0.0,
                          win_rate=0.0, profit_factor=0.0, expectancy=0.0, avg_hold_bars=0.0)
    rets = excess_returns(eq, rf)
    years = max(len(eq) / periods_per_year, 1e-9)
    total = eq.iloc[-1] / eq.iloc[0] - 1
    cagr = (eq.iloc[-1] / eq.iloc[0]) ** (1 / years) - 1 if eq.iloc[0] > 0 else 0.0
    sd = rets.std()
    sharpe = float(rets.mean() / sd * np.sqrt(periods_per_year)) if sd > 1e-12 else 0.0
    down = rets[rets < 0].std()
    sortino = float(rets.mean() / down * np.sqrt(periods_per_year)) if down and down > 1e-12 else 0.0
    dd = eq / eq.cummax() - 1
    out.update(total_return=float(total), cagr=float(cagr), sharpe=sharpe, sortino=sortino,
               max_drawdown=float(dd.min()), volatility=float(sd * np.sqrt(periods_per_year)) if sd else 0.0,
               start=str(eq.index[0].date()), end=str(eq.index[-1].date()), bars=len(eq))
    if len(trades):
        pnl = trades["pnl"]
        wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
        out.update(win_rate=float(len(wins) / len(pnl)),
                   profit_factor=float(wins.sum() / -losses.sum()) if losses.sum() < 0 else float("inf") if wins.sum() > 0 else 0.0,
                   expectancy=float(pnl.mean()),
                   avg_win=float(wins.mean()) if len(wins) else 0.0,
                   avg_loss=float(losses.mean()) if len(losses) else 0.0,
                   avg_hold_bars=float(trades["bars_held"].mean()) if "bars_held" in trades else 0.0,
                   avg_r=float(trades["r_multiple"].mean()) if "r_multiple" in trades else 0.0)
    else:
        out.update(win_rate=0.0, profit_factor=0.0, expectancy=0.0, avg_win=0.0, avg_loss=0.0,
                   avg_hold_bars=0.0, avg_r=0.0)
    return out
