"""Monte Carlo on the trade sequence: bootstrap trade returns to estimate drawdown distribution."""
from __future__ import annotations

import numpy as np


def trade_bootstrap(trade_returns: list[float] | np.ndarray, n: int = 5000, seed: int = 0,
                    start_equity: float = 1.0) -> dict:
    """trade_returns are fractional returns on equity per trade (pnl / equity_at_entry)."""
    r = np.asarray(trade_returns, dtype=float)
    if len(r) < 5:
        return dict(p5_dd=0.0, p50_dd=0.0, p95_dd=0.0, p5_final=start_equity, p50_final=start_equity,
                    p95_final=start_equity, n_trades=int(len(r)), n_paths=0)
    rng = np.random.default_rng(seed)
    samples = rng.choice(r, size=(n, len(r)), replace=True)
    paths = start_equity * np.cumprod(1 + samples, axis=1)
    peaks = np.maximum.accumulate(paths, axis=1)
    dds = (paths / peaks - 1).min(axis=1)
    finals = paths[:, -1]
    return dict(p5_dd=float(np.percentile(dds, 5)), p50_dd=float(np.percentile(dds, 50)),
                p95_dd=float(np.percentile(dds, 95)), worst_dd=float(dds.min()),
                p5_final=float(np.percentile(finals, 5)), p50_final=float(np.percentile(finals, 50)),
                p95_final=float(np.percentile(finals, 95)), n_trades=int(len(r)), n_paths=int(n))
