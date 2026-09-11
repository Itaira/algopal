"""ForecastAgent: GARCH volatility + Monte Carlo fan for the dashboard (descriptive, not predictive)."""
from __future__ import annotations

from ..forecast.garch import forecast_vol
from ..forecast.monte_carlo import fan
from .base import BaseAgent


class ForecastAgent(BaseAgent):
    def __init__(self, repo, provider, settings, interval_s: float = 6 * 3600, top_n: int = 20):
        super().__init__("forecast", interval_s, repo)
        self.provider = provider
        self.settings = settings
        self.top_n = top_n

    async def run_once(self) -> str:
        wl = [w["symbol"] for w in self.repo.get_watchlist()][: self.top_n]
        held = [p["symbol"] for p in self.repo.open_positions()]
        syms = ["SPY", "QQQ"] + [s for s in held + wl if s not in ("SPY", "QQQ")]
        syms = list(dict.fromkeys(syms))
        bars = self.provider.get_daily(syms, years=4)
        n = 0
        for s, df in bars.items():
            if df is None or len(df) < 60:
                continue
            g = forecast_vol(df["close"])
            self.repo.save_forecast(s, "garch", g)
            mc = fan(df["close"], days=30, n_paths=1000, vol_scale=(g["annualized"][0] / g["realized_20d"])
                     if g.get("annualized") and g["realized_20d"] > 0 else None)
            self.repo.save_forecast(s, "fan", mc)
            n += 1
        self.log(f"forecasts updated for {n} symbols")
        return f"{n} symbols"
