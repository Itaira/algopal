"""Monte Carlo price fan: bootstrap historical daily returns (optionally scaled by a vol forecast).
Descriptive, not predictive — the dashboard labels it as such."""
from __future__ import annotations

import numpy as np
import pandas as pd


def fan(close: pd.Series, days: int = 30, n_paths: int = 1000, seed: int = 0, lookback: int = 500,
        vol_scale: float | None = None) -> dict:
    rets = close.pct_change().dropna().iloc[-lookback:].to_numpy()
    last = float(close.iloc[-1])
    if len(rets) < 30:
        return {"days": days, "last": last, "percentiles": {}, "n_paths": 0}
    if vol_scale:
        rets = (rets - rets.mean()) * vol_scale + rets.mean()
    rng = np.random.default_rng(seed)
    samples = rng.choice(rets, size=(n_paths, days), replace=True)
    paths = last * np.cumprod(1 + samples, axis=1)
    pct = {p: [float(x) for x in np.percentile(paths, p, axis=0)] for p in (5, 25, 50, 75, 95)}
    return {"days": days, "last": last, "n_paths": n_paths,
            "percentiles": {str(k): v for k, v in pct.items()},
            "prob_up": float((paths[:, -1] > last).mean()),
            "expected_move_pct": float(np.median(paths[:, -1]) / last - 1)}
