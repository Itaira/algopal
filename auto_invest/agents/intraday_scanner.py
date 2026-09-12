"""IntradayScanner: picks the day's "stocks in play" from the daily watchlist at the open
(research-intraday.md section 10): opening relative volume, gap size vs ATR, price/liquidity filters and a
news-catalyst bonus. Always includes SPY and QQQ for the index strategies."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..data.indicators import atr
from ..strategies import intraday_utils as iu
from .base import BaseAgent
from .market_hours import is_market_open, minutes_since_open, now_et

INDEX_ETFS = ["SPY", "QQQ"]


class IntradayScanner(BaseAgent):
    def __init__(self, orch, interval_s: float = 300):
        super().__init__("intraday_scanner", interval_s, orch.repo)
        self.orch = orch
        self.last_session = None

    async def run_once(self) -> str:
        if not is_market_open():
            return "market closed"
        mins = minutes_since_open()
        session = now_et().date()
        if mins < 5:
            return "waiting for opening range"
        if mins > 90 and self.last_session == session and self.runs > 0:
            # after 11:00 keep the morning list; refresh at most hourly for liquidity changes
            if (self.runs % max(1, int(3600 / self.interval_s))) != 0:
                return "list frozen for the session"
        candidates = [w["symbol"] for w in self.repo.get_watchlist()]
        if not candidates:
            return "no daily watchlist yet"
        settings = self.orch.settings
        provider = self.orch.provider
        import asyncio

        loop = asyncio.get_event_loop()
        intraday = await loop.run_in_executor(None, lambda: provider.get_intraday(candidates, "1m", 5))
        daily = await loop.run_in_executor(None, lambda: provider.get_daily(candidates, 1))
        rows = []
        for sym in candidates:
            df, d = intraday.get(sym), daily.get(sym)
            if df is None or df.empty or d is None or len(d) < 20:
                continue
            price = float(df["close"].iloc[-1])
            adv_shares = float(d["volume"].iloc[-15:-1].mean())
            a = atr(d, 14).iloc[-1]
            if price < 5 or adv_shares < 1_000_000 or not (a == a) or a < 0.5:
                continue
            rv = iu.rvol_opening(df, 5, 14) or iu.rvol_cumulative(df, 14) or 0.0
            gap = iu.gap_pct(df) or 0.0
            catalyst = 1.0 if abs(self.orch.sentiment(sym)) >= 0.5 else 0.0
            rows.append(dict(symbol=sym, price=price, rvol=rv, gap=gap, gap_atr=abs(gap) * price / a, atr=float(a),
                             catalyst=catalyst, adv=adv_shares))
        if not rows:
            return "no candidates"
        t = pd.DataFrame(rows)
        z = lambda s: (s - s.mean()) / (s.std() if s.std() > 0 else 1.0)  # noqa: E731
        t["score"] = z(t["rvol"]) + 0.5 * z(t["gap_atr"]) + 0.5 * t["catalyst"]
        t = t[t["rvol"] >= 1.0].sort_values("score", ascending=False)
        top = t.head(settings.intraday_watchlist_size)
        syms = INDEX_ETFS + [s for s in top["symbol"].tolist() if s not in INDEX_ETFS]
        items = [dict(symbol=r.symbol, score=float(r.score), rvol=float(r.rvol), gap=float(r.gap), price=float(r.price),
                      catalyst=bool(r.catalyst)) for r in top.itertuples()]
        self.repo.set_setting("intraday_watchlist", dict(session=str(session), symbols=syms, items=items,
                                                        updated=pd.Timestamp.utcnow().isoformat()))
        self.orch.stream.subscribe(syms)
        stale = [s for s in list(self.orch.stream.subscribed) if s not in syms
                 and s not in {p["symbol"] for p in self.repo.open_positions()}]
        self.orch.stream.unsubscribe(stale)
        self.last_session = session
        self.log(f"stocks in play ({len(items)}): {', '.join(top['symbol'].head(8))}")
        return f"{len(syms)} symbols"
