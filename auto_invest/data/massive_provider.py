"""Massive (formerly Polygon.io) intraday bar provider.

Free "Stocks Basic" plan: 5 requests/minute, 2 years of history, end-of-day (no real-time). Used to backfill
5-minute bars for the intraday universe so the fast-layer backtests can run on ~500 sessions instead of the
7-59 sessions yfinance's 60-day intraday window allows. See docs/data-sources.md.

Endpoint: GET {base}/v2/aggs/ticker/{symbol}/range/{multiplier}/{timespan}/{from}/{to}
Bearer auth, `adjusted=true`, `limit=50000`, paginated via `next_url`. Bars come back for the full trading
day (pre/post market included); we keep 09:30-16:00 America/New_York only, to match the existing yfinance
intraday convention. Bars are cached in the shared `Bar` table at interval "5m" (same key yfinance uses for
its 5-minute cache), so `Repo.get_bars` transparently returns the combined history and no schema change
is needed.
"""
from __future__ import annotations

import logging
import time
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from ..store.repo import Repo
from .base import DataProvider, empty_bars, normalize_bars

log = logging.getLogger(__name__)

MASSIVE_BASE_URL = "https://api.massive.com"
NY = ZoneInfo("America/New_York")
RTH_START_MIN = 9 * 60 + 30   # 09:30
RTH_END_MIN = 16 * 60         # 16:00, exclusive


def restrict_to_regular_hours(df: pd.DataFrame) -> pd.DataFrame:
    """Keep 09:30-16:00 America/New_York, Monday-Friday bars only."""
    if df.empty:
        return df
    local = df.index.tz_convert(NY)
    minute_of_day = local.hour * 60 + local.minute
    keep = (minute_of_day >= RTH_START_MIN) & (minute_of_day < RTH_END_MIN) & (local.weekday < 5)
    return df[keep]


class MassiveRateLimiter:
    """Enforces the free plan's 5 requests/minute cap with a rolling window."""

    def __init__(self, max_per_minute: int = 5, window_s: float = 60.0):
        self.max_per_minute = max_per_minute
        self.window_s = window_s
        self._calls: list[float] = []

    def wait(self) -> None:
        now = time.monotonic()
        self._calls = [t for t in self._calls if now - t < self.window_s]
        if len(self._calls) >= self.max_per_minute:
            sleep_for = self.window_s - (now - self._calls[0]) + 0.05
            if sleep_for > 0:
                log.info("massive rate limit: sleeping %.1fs", sleep_for)
                time.sleep(sleep_for)
            now = time.monotonic()
            self._calls = [t for t in self._calls if now - t < self.window_s]
        self._calls.append(now)


class MassiveProvider(DataProvider):
    """Backfills 5-minute bars from Massive into the shared bar cache, and serves `get_intraday` from that
    cache, falling back to yfinance for anything not cached (recent days, or when no Massive key is set).
    All other DataProvider methods (daily bars, quotes, news, earnings) delegate to yfinance."""

    def __init__(self, repo: Repo, api_key: str | None, base_url: str = MASSIVE_BASE_URL,
                 requests_per_minute: int = 5, max_retries: int = 6, session: requests.Session | None = None):
        self.repo = repo
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.max_retries = max_retries
        self.limiter = MassiveRateLimiter(requests_per_minute)
        self.session = session or requests.Session()
        from .yfinance_provider import YFinanceProvider  # local import: avoid a cycle at module load

        self._yf = YFinanceProvider(repo)

    # -------- HTTP --------
    def _get(self, url: str, params: dict | None) -> dict:
        if not self.api_key:
            raise RuntimeError("MASSIVE_API_KEY is not set")
        headers = {"Authorization": f"Bearer {self.api_key}"}
        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            self.limiter.wait()
            try:
                resp = self.session.get(url, headers=headers, params=params, timeout=30)
            except requests.RequestException as e:  # noqa: PERF203
                last_exc = e
                log.warning("massive request failed (%s/%s): %s", attempt + 1, self.max_retries, e)
                time.sleep(min(2 ** attempt, 30))
                continue
            if resp.status_code == 429:
                retry_after = float(resp.headers.get("Retry-After", 60))
                log.warning("massive 429 rate-limited, backing off %.0fs (attempt %s/%s)",
                            retry_after, attempt + 1, self.max_retries)
                time.sleep(retry_after)
                continue
            if resp.status_code >= 500:
                log.warning("massive %s (attempt %s/%s), retrying", resp.status_code, attempt + 1, self.max_retries)
                time.sleep(min(2 ** attempt, 30))
                continue
            resp.raise_for_status()
            return resp.json()
        raise RuntimeError(f"massive request failed after {self.max_retries} retries: {url}") from last_exc

    def fetch_range(self, symbol: str, start: date, end: date, multiplier: int = 5,
                     timespan: str = "minute") -> pd.DataFrame:
        """All bars in [start, end] (inclusive), regular trading hours only, tz-aware UTC index."""
        url = f"{self.base_url}/v2/aggs/ticker/{symbol}/range/{multiplier}/{timespan}/{start.isoformat()}/{end.isoformat()}"
        params: dict | None = {"adjusted": "true", "sort": "asc", "limit": 50000}
        rows: list[dict] = []
        pages = 0
        while url:
            data = self._get(url, params)
            status = data.get("status")
            if status not in ("OK", "DELAYED") and not data.get("results"):
                log.warning("massive %s %s-%s: status=%s message=%s", symbol, start, end, status,
                            data.get("error") or data.get("message"))
            rows.extend(data.get("results") or [])
            url = data.get("next_url")
            params = None  # next_url already carries the full query string (including cursor)
            pages += 1
            if pages > 25:
                log.warning("massive %s: stopping after 25 pages (unexpected volume of data)", symbol)
                break
        if not rows:
            return empty_bars()
        df = pd.DataFrame(rows)
        df["ts"] = pd.to_datetime(df["t"], unit="ms", utc=True)
        df = df.rename(columns={"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"})
        df = df.set_index("ts")[["open", "high", "low", "close", "volume"]]
        df = normalize_bars(df)
        return restrict_to_regular_hours(df)

    def _write_bars(self, df: pd.DataFrame, symbol: str, interval: str, chunk_size: int = 500) -> int:
        """Upsert in chunks: a full 2-year 5-minute range can be 30-90k rows, which blows past SQLite's
        default bound on bound parameters (SQLITE_MAX_VARIABLE_NUMBER) in a single multi-row statement."""
        written = 0
        for i in range(0, len(df), chunk_size):
            written += self.repo.upsert_bars(df.iloc[i:i + chunk_size], symbol, interval)
        return written

    # -------- backfill (resumable) --------
    def backfill(self, symbols: list[str], years: float = 2.0, coverage_days: int = 30,
                 multiplier: int = 5, timespan: str = "minute") -> dict[str, dict]:
        """For each symbol, fetch only the date ranges not already covered by the cache at interval "5m"
        (within `coverage_days` tolerance), so a rerun after an interruption never re-fetches what it has.
        Returns per-symbol stats: rows_written, sessions, first/last cached timestamp, skipped."""
        interval = f"{multiplier}m" if timespan == "minute" else f"{multiplier}{timespan[0]}"
        end = datetime.now(UTC).date()
        start_floor = end - timedelta(days=round(365 * years))
        stats: dict[str, dict] = {}
        for sym in symbols:
            first = self.repo.first_bar_ts(sym, interval)
            last = self.repo.last_bar_ts(sym, interval)
            chunks: list[tuple[date, date]] = []
            if first is None or last is None:
                chunks.append((start_floor, end))
            else:
                first_d = (first if first.tzinfo else first.replace(tzinfo=UTC)).astimezone(UTC).date()
                last_d = (last if last.tzinfo else last.replace(tzinfo=UTC)).astimezone(UTC).date()
                if (first_d - start_floor).days > coverage_days:
                    chunks.append((start_floor, first_d))
                if (end - last_d).days > coverage_days:
                    chunks.append((last_d, end))
            rows_written = 0
            for c_start, c_end in chunks:
                df = self.fetch_range(sym, c_start, c_end, multiplier=multiplier, timespan=timespan)
                rows_written += self._write_bars(df, sym, interval)
            cached = self.repo.get_bars(sym, interval, start=datetime.combine(start_floor, datetime.min.time(), UTC))
            sessions = int(pd.Series(cached.index.tz_convert(NY).date).nunique()) if not cached.empty else 0
            stats[sym] = dict(rows_written=rows_written, skipped=(not chunks), sessions=sessions,
                               first=str(self.repo.first_bar_ts(sym, interval)),
                               last=str(self.repo.last_bar_ts(sym, interval)))
            log.info("massive backfill %s: +%d rows, %d sessions cached (%s)", sym, rows_written, sessions,
                      "already covered" if not chunks else f"fetched {chunks}")
        return stats

    # -------- DataProvider --------
    def get_daily(self, symbols: list[str], years: int = 5) -> dict[str, pd.DataFrame]:
        return self._yf.get_daily(symbols, years=years)

    def get_intraday(self, symbols: list[str], interval: str = "5m", days: int = 30) -> dict[str, pd.DataFrame]:
        if interval != "5m":
            return self._yf.get_intraday(symbols, interval=interval, days=days)
        # Keep the most recent window fresh from yfinance (Massive is EOD, not real-time); this upserts into
        # the same "5m" bucket and is a no-op for anything Massive already covers more recently.
        self._yf.refresh(list(symbols), interval, days=days)
        start = datetime.now(UTC) - timedelta(days=days)
        return {s: self.repo.get_bars(s, interval, start=start) for s in symbols}

    def get_quotes(self, symbols: list[str]) -> dict[str, float]:
        return self._yf.get_quotes(symbols)

    def get_news(self, symbol: str) -> list[dict]:
        return self._yf.get_news(symbol)

    def get_earnings_date(self, symbol: str) -> date | None:
        return self._yf.get_earnings_date(symbol)
