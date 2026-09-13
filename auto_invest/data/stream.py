"""Real-time 1-minute bar streams for the fast intraday layer.

BarStream keeps a rolling window of 1-minute bars per symbol and tells callers which symbols have a
newly *completed* bar since they last looked. Two implementations:
- PollingStream: polls a DataProvider for 1-minute bars (yfinance: ~1 min delay, 7 days history).
- IBKRStream: ib_async real-time 5-second bars aggregated into 1-minute bars, warmed up from historical
  1-minute data. Real-time when IB Gateway/TWS is connected (needs a US stock market-data subscription).
"""
from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

import pandas as pd

from .base import BAR_COLS, empty_bars, normalize_bars

log = logging.getLogger("stream")


class BarStream:
    interval = "1m"

    def __init__(self, max_bars: int = 2000):
        self.max_bars = max_bars
        self.bars: dict[str, pd.DataFrame] = {}
        self.subscribed: set[str] = set()
        self.last_update: datetime | None = None

    # ---- API used by agents ----
    def subscribe(self, symbols: list[str]) -> None:
        self.subscribed |= set(symbols)

    def unsubscribe(self, symbols: list[str]) -> None:
        self.subscribed -= set(symbols)

    async def update(self) -> None:  # pragma: no cover - abstract
        raise NotImplementedError

    def get(self, symbol: str) -> pd.DataFrame:
        return self.bars.get(symbol, empty_bars())

    def last_ts(self, symbol: str) -> pd.Timestamp | None:
        df = self.bars.get(symbol)
        return pd.Timestamp(df.index[-1]) if df is not None and len(df) else None

    def last_price(self, symbol: str) -> float | None:
        df = self.bars.get(symbol)
        return float(df["close"].iloc[-1]) if df is not None and len(df) else None

    def new_bars_since(self, marks: dict[str, pd.Timestamp]) -> list[str]:
        """Symbols whose last completed bar is newer than the caller's recorded mark."""
        out = []
        for s in self.subscribed:
            ts = self.last_ts(s)
            if ts is not None and (marks.get(s) is None or ts > marks[s]):
                out.append(s)
        return out

    def _merge(self, symbol: str, df: pd.DataFrame) -> None:
        df = normalize_bars(df)
        if df.empty:
            return
        cur = self.bars.get(symbol)
        merged = df if cur is None or cur.empty else pd.concat([cur, df])
        merged = merged[~merged.index.duplicated(keep="last")].sort_index()
        self.bars[symbol] = merged.iloc[-self.max_bars:]
        self.last_update = datetime.now(UTC)


class PollingStream(BarStream):
    def __init__(self, provider, days: int = 5, max_bars: int = 2000, drop_partial: bool = True):
        super().__init__(max_bars)
        self.provider = provider
        self.days = days
        self.drop_partial = drop_partial

    async def update(self) -> None:
        syms = sorted(self.subscribed)
        if not syms:
            return
        loop = asyncio.get_event_loop()
        try:
            got = await loop.run_in_executor(None, lambda: self.provider.get_intraday(syms, "1m", self.days))
        except Exception as e:  # noqa: BLE001
            log.warning("polling stream update failed: %s", e)
            return
        now = pd.Timestamp.now(tz="UTC").floor("1min")
        for s, df in got.items():
            if df is None or df.empty:
                continue
            if self.drop_partial:
                df = df[df.index < now]  # the bar for the current minute is still forming
            self._merge(s, df)


def aggregate_1m(bars_5s: pd.DataFrame) -> pd.DataFrame:
    """Aggregate sub-minute OHLCV bars into completed 1-minute bars (drops the forming minute)."""
    if bars_5s is None or bars_5s.empty:
        return empty_bars()
    df = normalize_bars(bars_5s)
    agg = df.resample("1min", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna(subset=["open"])
    last_minute = df.index[-1].floor("1min")
    return agg[agg.index < last_minute][BAR_COLS]


class IBKRStream(BarStream):
    """Real-time bars from ib_async. `ib` must be a connected IB (or a fake in tests)."""

    def __init__(self, ib, max_bars: int = 2000, warmup_days: int = 3):
        super().__init__(max_bars)
        self.ib = ib
        self.warmup_days = warmup_days
        self._rt: dict[str, object] = {}       # symbol -> RealTimeBarList
        self._warmed: set[str] = set()

    def _contract(self, symbol: str):
        from ib_async import Stock

        return Stock(symbol, "SMART", "USD")

    async def _warmup(self, symbol: str) -> None:
        try:
            bars = await self.ib.reqHistoricalDataAsync(
                self._contract(symbol), endDateTime="", durationStr=f"{self.warmup_days} D", barSizeSetting="1 min",
                whatToShow="TRADES", useRTH=True, formatDate=2)
            rows = [(pd.Timestamp(b.date), b.open, b.high, b.low, b.close, b.volume) for b in bars]
            if rows:
                df = pd.DataFrame(rows, columns=["ts", *BAR_COLS]).set_index("ts")
                self._merge(symbol, df)
        except Exception as e:  # noqa: BLE001
            log.warning("IBKR warmup failed for %s: %s", symbol, e)
        self._warmed.add(symbol)

    def _ensure_subscribed(self, symbol: str) -> None:
        if symbol in self._rt:
            return
        try:
            self._rt[symbol] = self.ib.reqRealTimeBars(self._contract(symbol), 5, "TRADES", useRTH=True)
        except Exception as e:  # noqa: BLE001
            log.warning("IBKR real-time bars failed for %s: %s", symbol, e)

    async def update(self) -> None:
        for s in sorted(self.subscribed):
            if s not in self._warmed:
                await self._warmup(s)
            self._ensure_subscribed(s)
            rt = self._rt.get(s)
            if not rt:
                continue
            rows = [(pd.Timestamp(b.time), b.open_, b.high, b.low, b.close, b.volume) for b in list(rt)]
            if not rows:
                continue
            df5 = pd.DataFrame(rows, columns=["ts", *BAR_COLS]).set_index("ts")
            self._merge(s, aggregate_1m(df5))
        for s in list(self._rt):
            if s not in self.subscribed:
                try:
                    self.ib.cancelRealTimeBars(self._rt.pop(s))
                except Exception:  # noqa: BLE001
                    pass
