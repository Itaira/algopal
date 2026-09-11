"""Volatility forecasting with GARCH(1,1) via the `arch` package (research.md section 9: volatility is
forecastable, returns are not)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def forecast_vol(close: pd.Series, horizon: int = 10, lookback: int = 750) -> dict:
    """Return annualized vol forecasts for 1..horizon days plus the current realized vol."""
    rets = 100 * close.pct_change().dropna().iloc[-lookback:]
    realized = float(rets.iloc[-20:].std() * np.sqrt(252) / 100) if len(rets) >= 20 else 0.0
    out = {"horizon": horizon, "realized_20d": realized, "daily_pct": [], "annualized": [], "method": "garch11"}
    if len(rets) < 100:
        out.update(method="realized_fallback", daily_pct=[realized / np.sqrt(252) * 100] * horizon,
                   annualized=[realized] * horizon)
        return out
    try:
        from arch import arch_model

        am = arch_model(rets, vol="GARCH", p=1, q=1, dist="normal", mean="Constant")
        res = am.fit(disp="off", show_warning=False)
        f = res.forecast(horizon=horizon, reindex=False)
        var = f.variance.values[-1]
        daily = np.sqrt(var)
        out["daily_pct"] = [float(x) for x in daily]
        out["annualized"] = [float(x * np.sqrt(252) / 100) for x in daily]
        out["persistence"] = float(res.params.get("alpha[1]", 0) + res.params.get("beta[1]", 0))
    except Exception as e:  # noqa: BLE001
        out.update(method=f"realized_fallback ({type(e).__name__})", daily_pct=[realized / np.sqrt(252) * 100] * horizon,
                   annualized=[realized] * horizon)
    return out
