"""Pure-pandas technical indicators. All functions take a bars DataFrame (open/high/low/close/volume)
or a Series and return Series aligned to the input index. No lookahead: every value at t uses data <= t."""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def wilder(s: pd.Series, n: int) -> pd.Series:
    """Wilder smoothing: SMA of the first n valid values as seed, then a = a_prev + (x - a_prev)/n."""
    arr = s.to_numpy(dtype=float)
    out = np.full(arr.shape, np.nan)
    valid = ~np.isnan(arr)
    if valid.sum() < n:
        return pd.Series(out, index=s.index)
    first = int(np.argmax(valid))
    seed_end = first + n - 1
    if seed_end >= len(arr):
        return pd.Series(out, index=s.index)
    out[seed_end] = arr[first:seed_end + 1].mean()
    for i in range(seed_end + 1, len(arr)):
        x = arr[i] if not np.isnan(arr[i]) else 0.0
        out[i] = out[i - 1] + (x - out[i - 1]) / n
    return pd.Series(out, index=s.index)


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """Wilder RSI (SMA-seeded, matches textbook/StockCharts values)."""
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = wilder(gain, n)
    avg_loss = wilder(loss, n)
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    out = 100.0 - 100.0 / (1.0 + rs)
    out = out.where(avg_loss != 0.0, 100.0)
    out = out.where(~((avg_loss == 0.0) & (avg_gain == 0.0)), 50.0)
    return out


def true_range(df: pd.DataFrame) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - prev_close).abs(),
                    (df["low"] - prev_close).abs()], axis=1).max(axis=1)
    tr.iloc[0] = df["high"].iloc[0] - df["low"].iloc[0]
    return tr


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    """Wilder ATR (EMA of true range with alpha 1/n)."""
    return wilder(true_range(df), n)


def adx(df: pd.DataFrame, n: int = 14) -> pd.Series:
    up = df["high"].diff()
    down = -df["low"].diff()
    plus_dm = pd.Series(np.where((up > down) & (up > 0), up, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((down > up) & (down > 0), down, 0.0), index=df.index)
    tr = true_range(df)
    atr_n = wilder(tr, n)
    plus_di = 100 * wilder(plus_dm, n) / atr_n
    minus_di = 100 * wilder(minus_dm, n) / atr_n
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, np.nan)
    return wilder(dx, n)


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    mid = sma(close, n)
    sd = close.rolling(n, min_periods=n).std(ddof=0)
    return pd.DataFrame({"mid": mid, "upper": mid + k * sd, "lower": mid - k * sd})


def keltner(df: pd.DataFrame, n: int = 20, k: float = 1.5) -> pd.DataFrame:
    mid = ema(df["close"], n)
    a = atr(df, n)
    return pd.DataFrame({"mid": mid, "upper": mid + k * a, "lower": mid - k * a})


def donchian(df: pd.DataFrame, n: int) -> pd.DataFrame:
    """Channel of the PRIOR n bars (shifted by one so a breakout of today's high counts)."""
    upper = df["high"].rolling(n, min_periods=n).max().shift(1)
    lower = df["low"].rolling(n, min_periods=n).min().shift(1)
    return pd.DataFrame({"upper": upper, "lower": lower, "mid": (upper + lower) / 2})


def vwap(df: pd.DataFrame) -> pd.Series:
    """Session VWAP; resets each calendar day of the index."""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    day = df.index.normalize() if isinstance(df.index, pd.DatetimeIndex) else pd.Series(0, index=df.index)
    pv = (tp * df["volume"]).groupby(day).cumsum()
    v = df["volume"].groupby(day).cumsum()
    return pv / v.replace(0.0, np.nan)


def linreg_slope(s: pd.Series, n: int) -> pd.Series:
    """Slope of a least-squares line over the trailing n points."""
    x = np.arange(n)
    x_mean = x.mean()
    denom = ((x - x_mean) ** 2).sum()

    def _slope(w):
        return ((x - x_mean) * (w - w.mean())).sum() / denom

    return s.rolling(n, min_periods=n).apply(_slope, raw=True)


def linreg_value(s: pd.Series, n: int) -> pd.Series:
    """Value of the least-squares line at the last point of the window (TTM momentum style)."""
    x = np.arange(n)
    x_mean = x.mean()
    denom = ((x - x_mean) ** 2).sum()

    def _val(w):
        slope = ((x - x_mean) * (w - w.mean())).sum() / denom
        return w.mean() + slope * (n - 1 - x_mean)

    return s.rolling(n, min_periods=n).apply(_val, raw=True)


def rvol(volume: pd.Series, n: int = 20) -> pd.Series:
    """Relative volume: today's volume / mean of prior n days."""
    return volume / volume.rolling(n, min_periods=n).mean().shift(1)


def returns(close: pd.Series, n: int = 1) -> pd.Series:
    return close.pct_change(n)


def drawdown(equity: pd.Series) -> pd.Series:
    return equity / equity.cummax() - 1.0


def realized_vol(close: pd.Series, n: int = 20, annualize: int = 252) -> pd.Series:
    return close.pct_change().rolling(n, min_periods=n).std() * np.sqrt(annualize)
