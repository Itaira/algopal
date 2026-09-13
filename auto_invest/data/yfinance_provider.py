"""yfinance-backed provider with a SQLite bar cache (incremental refresh)."""
from __future__ import annotations

import logging
import time
from datetime import UTC, date, datetime, timedelta

import pandas as pd

from ..store.repo import Repo
from .base import DataProvider, empty_bars, normalize_bars

log = logging.getLogger(__name__)


class YFinanceProvider(DataProvider):
    def __init__(self, repo: Repo, batch_size: int = 50, max_retries: int = 3, daily_ttl_hours: float = 6.0,
                 intraday_ttl_minutes: float = 4.0):
        self.repo = repo
        self.batch_size = batch_size
        self.max_retries = max_retries
        self.daily_ttl = timedelta(hours=daily_ttl_hours)
        self.intraday_ttl = timedelta(minutes=intraday_ttl_minutes)
        self._last_refresh: dict[tuple[str, str], datetime] = {}
        self._backfilled: dict[str, int] = {}   # symbol -> years of daily history already requested this process

    # -------- low level --------
    def _download(self, symbols: list[str], interval: str, start: datetime | None = None,
                  period: str | None = None) -> dict[str, pd.DataFrame]:
        import yfinance as yf

        out: dict[str, pd.DataFrame] = {}
        for attempt in range(self.max_retries):
            try:
                kwargs = dict(tickers=symbols, interval=interval, group_by="ticker", auto_adjust=True,
                              threads=True, progress=False)
                if period:
                    kwargs["period"] = period
                else:
                    kwargs["start"] = start
                raw = yf.download(**kwargs)
                break
            except Exception as e:  # noqa: BLE001
                log.warning("yfinance download failed (%s/%s): %s", attempt + 1, self.max_retries, e)
                time.sleep(2 ** attempt)
        else:
            return out
        if raw is None or raw.empty:
            return out
        if isinstance(raw.columns, pd.MultiIndex):
            for s in symbols:
                if s in raw.columns.get_level_values(0):
                    out[s] = normalize_bars(raw[s])
        else:
            out[symbols[0]] = normalize_bars(raw)
        return out

    def refresh(self, symbols: list[str], interval: str, years: int = 5, days: int = 30) -> None:
        now = datetime.now(UTC)
        ttl = self.daily_ttl if interval == "1d" else (timedelta(seconds=20) if interval == "1m" else self.intraday_ttl)
        todo = [s for s in symbols if now - self._last_refresh.get((s, interval), datetime.min.replace(tzinfo=UTC)) > ttl]
        if not todo:
            return
        for i in range(0, len(todo), self.batch_size):
            batch = todo[i:i + self.batch_size]
            if interval == "1d":
                starts = [self.repo.last_bar_ts(s, interval) for s in batch]
                missing = [s for s, t in zip(batch, starts) if t is None]
                cached = [t if t.tzinfo else t.replace(tzinfo=UTC) for t in starts if t is not None]
                want = now - timedelta(days=365 * years)
                short = [s for s in batch if s not in missing and self._backfilled.get(s, 0) < years
                         and self._starts_after(s, want)]
                if missing or short or not cached:
                    start = want  # full history for any uncached symbol or one cached with less history than asked
                    for s in batch:
                        self._backfilled[s] = max(self._backfilled.get(s, 0), years)
                else:
                    # incremental: from the oldest "last bar" minus a few days, at least the last 10 days
                    start = min(min(cached) - timedelta(days=5), now - timedelta(days=10))
                got = self._download(batch, interval, start=start.replace(tzinfo=None))
            else:
                max_days = 7 if interval == "1m" else 59  # Yahoo limits: 1m -> 7 days, other intraday -> 60 days
                got = self._download(batch, interval, period=f"{min(days, max_days)}d")
            for s, df in got.items():
                if not df.empty:
                    self.repo.upsert_bars(df, s, interval)
            for s in batch:
                self._last_refresh[(s, interval)] = now

    def _starts_after(self, symbol: str, want: datetime) -> bool:
        """True when the cache begins more than two weeks after the requested start (history too short)."""
        first = self.repo.first_bar_ts(symbol, "1d")
        if first is None:
            return True
        first = first if first.tzinfo else first.replace(tzinfo=UTC)
        return first > want + timedelta(days=14)

    # -------- DataProvider --------
    def get_daily(self, symbols, years: int = 5):
        self.refresh(symbols, "1d", years=years)
        start = datetime.now(UTC) - timedelta(days=365 * years)
        return {s: self.repo.get_bars(s, "1d", start=start) for s in symbols}

    def get_intraday(self, symbols, interval: str = "5m", days: int = 30):
        self.refresh(symbols, interval, days=days)
        start = datetime.now(UTC) - timedelta(days=days)
        return {s: self.repo.get_bars(s, interval, start=start) for s in symbols}

    def get_quotes(self, symbols):
        got = self._download(list(symbols), "1m", period="1d")
        quotes = {}
        for s in symbols:
            df = got.get(s)
            if df is not None and not df.empty:
                quotes[s] = float(df["close"].iloc[-1])
            else:
                cached = self.repo.get_bars(s, "1d", limit=1)
                if not cached.empty:
                    quotes[s] = float(cached["close"].iloc[-1])
        return quotes

    def get_news(self, symbol: str):
        import yfinance as yf

        items = []
        try:
            for n in yf.Ticker(symbol).news or []:
                c = n.get("content", n)
                title = c.get("title") or n.get("title")
                url = (c.get("canonicalUrl") or {}).get("url") or c.get("clickThroughUrl", {}).get("url") \
                    or n.get("link") or ""
                pub = c.get("pubDate") or n.get("providerPublishTime")
                if isinstance(pub, (int, float)):
                    pub = datetime.fromtimestamp(pub, tz=UTC)
                elif isinstance(pub, str):
                    pub = pd.Timestamp(pub).to_pydatetime()
                if title and url and pub is not None:
                    items.append({"symbol": symbol, "title": title, "url": url, "published": pub,
                                  "source": (c.get("provider") or {}).get("displayName", "yahoo")})
        except Exception as e:  # noqa: BLE001
            log.warning("news fetch failed for %s: %s", symbol, e)
        return items

    def get_earnings_date(self, symbol: str) -> date | None:
        import yfinance as yf

        try:
            cal = yf.Ticker(symbol).calendar or {}
            d = cal.get("Earnings Date")
            if isinstance(d, (list, tuple)) and d:
                d = d[0]
            if d is not None:
                return pd.Timestamp(d).date()
        except Exception as e:  # noqa: BLE001
            log.debug("earnings date failed for %s: %s", symbol, e)
        return None
