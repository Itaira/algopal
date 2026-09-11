"""ScannerAgent: ranks the universe into a watchlist by liquidity, volatility, momentum and relative volume."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..data.indicators import atr, rvol
from ..data.universe import load_universe
from .base import BaseAgent
from .market_hours import is_market_open


class ScannerAgent(BaseAgent):
    def __init__(self, repo, provider, settings, orchestrator=None, interval_s: float = 900):
        super().__init__("scanner", interval_s, repo)
        self.provider = provider
        self.settings = settings
        self.orch = orchestrator
        self.universe: list[dict] = []
        self.sector: dict[str, str] = {}

    def load_universe(self) -> list[dict]:
        self.universe = load_universe(self.settings.data_dir)
        self.sector = {m["symbol"]: m.get("sector", "") for m in self.universe}
        self.repo.set_universe(self.universe)
        return self.universe

    async def run_once(self) -> str:
        if not self.universe:
            self.load_universe()
        if not is_market_open() and self.runs > 0 and self.interval_s < 3600:
            # outside market hours the ranking barely changes; still refresh hourly
            pass
        symbols = [m["symbol"] for m in self.universe]
        bars = self.provider.get_daily(symbols, years=1)
        rows = []
        for sym, df in bars.items():
            if df is None or len(df) < 130:
                continue
            close = df["close"]
            adv = float((close * df["volume"]).iloc[-20:].mean())
            a = atr(df, 14).iloc[-1]
            atr_pct = float(a / close.iloc[-1]) if close.iloc[-1] > 0 and not np.isnan(a) else 0.0
            mom = float(close.iloc[-1] / close.iloc[-64] - 1) if len(close) > 64 else 0.0
            rv = rvol(df["volume"], 20).iloc[-1]
            rv = float(rv) if not np.isnan(rv) else 1.0
            rows.append(dict(symbol=sym, adv=adv, atr_pct=atr_pct, momentum=mom, rvol=rv,
                             is_etf=any(m["symbol"] == sym and m.get("is_etf") for m in self.universe)))
        if not rows:
            return "no data"
        df = pd.DataFrame(rows)
        df = df[df["adv"] >= 5_000_000]
        # composite: liquidity rank + volatility rank + |momentum| rank + rvol rank
        for col in ("adv", "atr_pct", "rvol"):
            df[f"r_{col}"] = df[col].rank(pct=True)
        df["r_mom"] = df["momentum"].abs().rank(pct=True)
        df["score"] = 0.25 * df["r_adv"] + 0.25 * df["r_atr_pct"] + 0.3 * df["r_mom"] + 0.2 * df["r_rvol"]
        df = df.sort_values("score", ascending=False)
        held = {p["symbol"] for p in self.repo.open_positions()}
        keep = df[df["is_etf"] | df["symbol"].isin(held)]
        top = df[~df["symbol"].isin(keep["symbol"])].head(self.settings.universe_size)
        out = pd.concat([top, keep]).drop_duplicates("symbol")
        items = [dict(symbol=r.symbol, rank=i + 1, score=float(r.score), adv=float(r.adv), atr_pct=float(r.atr_pct),
                      momentum=float(r.momentum), rvol=float(r.rvol)) for i, r in enumerate(out.itertuples())]
        self.repo.set_watchlist(items)
        self.log(f"watchlist refreshed: {len(items)} symbols (top: {', '.join(out['symbol'].head(5))})")
        return f"{len(items)} symbols"
