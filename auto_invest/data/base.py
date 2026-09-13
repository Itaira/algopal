"""DataProvider protocol. Bars are DataFrames indexed by UTC DatetimeIndex with
columns open/high/low/close/volume."""
from __future__ import annotations

from datetime import date
from typing import Protocol, runtime_checkable

import pandas as pd

BAR_COLS = ["open", "high", "low", "close", "volume"]


@runtime_checkable
class DataProvider(Protocol):
    def get_daily(self, symbols: list[str], years: int = 5) -> dict[str, pd.DataFrame]: ...
    def get_intraday(self, symbols: list[str], interval: str = "5m", days: int = 30) -> dict[str, pd.DataFrame]: ...
    def get_quotes(self, symbols: list[str]) -> dict[str, float]: ...
    def get_news(self, symbol: str) -> list[dict]: ...
    def get_earnings_date(self, symbol: str) -> date | None: ...


def empty_bars() -> pd.DataFrame:
    return pd.DataFrame(columns=BAR_COLS, index=pd.DatetimeIndex([], tz="UTC", name="ts"))


def normalize_bars(df: pd.DataFrame) -> pd.DataFrame:
    """Lower-case columns, keep OHLCV, UTC index, drop NaN rows, sort."""
    if df is None or len(df) == 0:
        return empty_bars()
    out = df.copy()
    out.columns = [str(c).lower().replace(" ", "_") for c in out.columns]
    if "adj_close" in out.columns and "close" not in out.columns:
        out["close"] = out["adj_close"]
    out = out[[c for c in BAR_COLS if c in out.columns]]
    for c in BAR_COLS:
        if c not in out.columns:
            out[c] = 0.0 if c == "volume" else out["close"]
    out = out[BAR_COLS].astype(float)
    idx = pd.DatetimeIndex(out.index)
    idx = idx.tz_localize("UTC") if idx.tz is None else idx.tz_convert("UTC")
    out.index = idx
    out.index.name = "ts"
    out = out[~out.index.duplicated(keep="last")].sort_index()
    return out.dropna(subset=["open", "high", "low", "close"])
