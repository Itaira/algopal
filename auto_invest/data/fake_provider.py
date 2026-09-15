"""Deterministic synthetic market data for tests and offline runs.
Geometric random walk with slow regime drift; SPY/QQQ always present."""
from __future__ import annotations

import zlib
from datetime import date, timedelta

import numpy as np
import pandas as pd

from .base import DataProvider, normalize_bars

DEFAULT_SYMBOLS = ["SPY", "QQQ", "AAPL", "MSFT", "NVDA", "AMZN", "META", "GOOGL", "JPM", "XOM",
                   "UNH", "HD", "PG", "COST", "AVGO", "LLY", "V", "MA", "CVX", "PEP"]


class FakeProvider(DataProvider):
    def __init__(self, seed: int = 7, symbols: list[str] | None = None, start_price: float = 100.0):
        self.seed = seed
        self.symbols = symbols or DEFAULT_SYMBOLS
        self.start_price = start_price
        self._cache: dict[tuple[str, str], pd.DataFrame] = {}

    def _rng(self, symbol: str, interval: str):
        # crc32, not hash(): str hashes change per process (PYTHONHASHSEED), which made the "seed" meaningless
        return np.random.default_rng([self.seed, zlib.crc32(f"{symbol}|{interval}".encode())])

    def _walk(self, symbol: str, interval: str, n: int, dt_years: float) -> pd.DataFrame:
        key = (symbol, interval)
        if key in self._cache and len(self._cache[key]) >= n:
            return self._cache[key].iloc[-n:]
        rng = self._rng(symbol, interval)
        regime = np.sign(np.sin(np.linspace(0, 6 * np.pi, n)))  # slow bull/bear cycles
        mu = (0.08 * regime + 0.03) * dt_years
        sigma = 0.25 * np.sqrt(dt_years) * (1 + 0.5 * (regime < 0))
        rets = rng.normal(mu, sigma)
        close = self.start_price * np.exp(np.cumsum(rets))
        open_ = np.concatenate([[close[0]], close[:-1]]) * (1 + rng.normal(0, sigma.mean() * 0.3, n))
        hi = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, sigma.mean() * 0.5, n)))
        lo = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, sigma.mean() * 0.5, n)))
        vol = rng.lognormal(15, 0.4, n)
        if interval == "1d":
            idx = pd.bdate_range(end=pd.Timestamp.utcnow().normalize(), periods=n, tz="UTC")
        else:
            # intraday sessions 9:30-16:00 ET expressed in UTC (approx 13:30 start); 78 x 5-min or 390 x 1-min bars
            per = 390 if interval == "1m" else 78
            freq = "1min" if interval == "1m" else "5min"
            days = int(np.ceil(n / per))
            sessions = pd.bdate_range(end=pd.Timestamp.utcnow().normalize(), periods=days)
            stamps = []
            for d in sessions:
                stamps.extend(pd.date_range(d + pd.Timedelta(hours=13, minutes=30), periods=per, freq=freq))
            idx = pd.DatetimeIndex(stamps[-n:], tz="UTC")
        df = normalize_bars(pd.DataFrame({"open": open_, "high": hi, "low": lo, "close": close, "volume": vol},
                                         index=idx))
        self._cache[key] = df
        return df

    def get_daily(self, symbols, years: int = 5):
        n = int(252 * years)
        return {s: self._walk(s, "1d", n, 1 / 252) for s in symbols}

    def get_intraday(self, symbols, interval: str = "5m", days: int = 30):
        per = 390 if interval == "1m" else 78
        n = per * days
        return {s: self._walk(s, interval, n, 1 / (252 * per)) for s in symbols}

    def get_quotes(self, symbols):
        return {s: float(self._walk(s, "1d", 252, 1 / 252)["close"].iloc[-1]) for s in symbols}

    def get_news(self, symbol: str):
        rng = self._rng(symbol, "news")
        heads = ["beats earnings expectations, raises guidance", "faces regulatory probe over practices",
                 "announces share buyback program", "downgraded by analyst on valuation concerns",
                 "unveils new product line to strong reviews", "misses revenue estimates, shares fall"]
        k = int(rng.integers(0, len(heads)))
        return [{"symbol": symbol, "title": f"{symbol} {heads[k]}", "url": f"https://example.com/{symbol}/{k}",
                 "published": pd.Timestamp.utcnow() - pd.Timedelta(hours=int(rng.integers(1, 48))),
                 "source": "fake"}]

    def get_earnings_date(self, symbol: str):
        rng = self._rng(symbol, "earn")
        return date.today() + timedelta(days=int(rng.integers(5, 80)))
