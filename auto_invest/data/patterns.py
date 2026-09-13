"""Candlestick pattern detectors (pure pandas). Each returns a boolean Series aligned to df.index.
Definitions follow the common Bulkowski/Nison forms; see docs/research.md section 4 for the evidence
(patterns are confluence inputs, never standalone triggers)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def _body(df):
    return (df["close"] - df["open"]).abs()


def _range(df):
    return (df["high"] - df["low"]).replace(0.0, np.nan)


def _bull(df):
    return df["close"] > df["open"]


def _bear(df):
    return df["close"] < df["open"]


def bullish_engulfing(df: pd.DataFrame) -> pd.Series:
    prev = df.shift(1)
    return (_bear(prev) & _bull(df) & (df["open"] <= prev["close"]) & (df["close"] >= prev["open"])
            & (_body(df) > _body(prev))).fillna(False)


def bearish_engulfing(df: pd.DataFrame) -> pd.Series:
    prev = df.shift(1)
    return (_bull(prev) & _bear(df) & (df["open"] >= prev["close"]) & (df["close"] <= prev["open"])
            & (_body(df) > _body(prev))).fillna(False)


def hammer(df: pd.DataFrame) -> pd.Series:
    """Small body near the top, lower shadow >= 2x body, tiny upper shadow."""
    body = _body(df)
    rng = _range(df)
    lower = df[["open", "close"]].min(axis=1) - df["low"]
    upper = df["high"] - df[["open", "close"]].max(axis=1)
    return ((body <= 0.35 * rng) & (lower >= 2.0 * body) & (upper <= 0.15 * rng) & (body > 0)).fillna(False)


def shooting_star(df: pd.DataFrame) -> pd.Series:
    body = _body(df)
    rng = _range(df)
    lower = df[["open", "close"]].min(axis=1) - df["low"]
    upper = df["high"] - df[["open", "close"]].max(axis=1)
    return ((body <= 0.35 * rng) & (upper >= 2.0 * body) & (lower <= 0.15 * rng) & (body > 0)).fillna(False)


def doji(df: pd.DataFrame, max_body_frac: float = 0.1) -> pd.Series:
    return (_body(df) <= max_body_frac * _range(df)).fillna(False)


def morning_star(df: pd.DataFrame) -> pd.Series:
    """Big bear candle, small-bodied candle gapping/closing lower, then bull candle closing above midpoint of first."""
    c1, c2 = df.shift(2), df.shift(1)
    b1, b2 = _body(c1), _body(c2)
    mid1 = (c1["open"] + c1["close"]) / 2
    return (_bear(c1) & (b1 > 0.5 * _range(c1)) & (b2 < 0.5 * b1)
            & (c2[["open", "close"]].max(axis=1) < c1["close"])
            & _bull(df) & (df["close"] > mid1)).fillna(False)


def evening_star(df: pd.DataFrame) -> pd.Series:
    c1, c2 = df.shift(2), df.shift(1)
    b1, b2 = _body(c1), _body(c2)
    mid1 = (c1["open"] + c1["close"]) / 2
    return (_bull(c1) & (b1 > 0.5 * _range(c1)) & (b2 < 0.5 * b1)
            & (c2[["open", "close"]].min(axis=1) > c1["close"])
            & _bear(df) & (df["close"] < mid1)).fillna(False)


def three_white_soldiers(df: pd.DataFrame) -> pd.Series:
    c1, c2 = df.shift(2), df.shift(1)
    cond = _bull(c1) & _bull(c2) & _bull(df)
    cond &= (c2["close"] > c1["close"]) & (df["close"] > c2["close"])
    cond &= (c2["open"] > c1["open"]) & (c2["open"] < c1["close"])
    cond &= (df["open"] > c2["open"]) & (df["open"] < c2["close"])
    cond &= (_body(c1) > 0.5 * _range(c1)) & (_body(c2) > 0.5 * _range(c2)) & (_body(df) > 0.5 * _range(df))
    return cond.fillna(False)


def inside_bar(df: pd.DataFrame) -> pd.Series:
    prev = df.shift(1)
    return ((df["high"] < prev["high"]) & (df["low"] > prev["low"])).fillna(False)


BULLISH = {"bullish_engulfing": bullish_engulfing, "hammer": hammer, "morning_star": morning_star,
           "three_white_soldiers": three_white_soldiers}
BEARISH = {"bearish_engulfing": bearish_engulfing, "shooting_star": shooting_star, "evening_star": evening_star}

WEIGHTS = {"three_white_soldiers": 1.0, "morning_star": 0.9, "bullish_engulfing": 0.7, "hammer": 0.6,
           "evening_star": -0.9, "bearish_engulfing": -0.7, "shooting_star": -0.6}


def pattern_score(df: pd.DataFrame) -> pd.Series:
    """Net pattern score in [-1, 1] per bar (max bullish weight + min bearish weight, clipped)."""
    score = pd.Series(0.0, index=df.index)
    for name, fn in BULLISH.items():
        score = score.where(~fn(df), np.maximum(score, WEIGHTS[name]))
    for name, fn in BEARISH.items():
        score = score.where(~fn(df), np.minimum(score, WEIGHTS[name]))
    return score.clip(-1, 1)


def active_patterns(df: pd.DataFrame) -> list[str]:
    """Names of patterns present on the LAST bar."""
    out = []
    for name, fn in {**BULLISH, **BEARISH, "doji": doji, "inside_bar": inside_bar}.items():
        s = fn(df)
        if len(s) and bool(s.iloc[-1]):
            out.append(name)
    return out


# ---------- intraday / v2 additions ----------
def pin_bar(df: pd.DataFrame, tail_ratio: float = 0.66) -> pd.Series:
    """Bullish pin bar: lower wick >= tail_ratio of the range, close in the top third."""
    rng = _range(df)
    lower = df[["open", "close"]].min(axis=1) - df["low"]
    return ((lower >= tail_ratio * rng) & (df["close"] >= df["low"] + 0.66 * rng)).fillna(False)


def bearish_pin_bar(df: pd.DataFrame, tail_ratio: float = 0.66) -> pd.Series:
    rng = _range(df)
    upper = df["high"] - df[["open", "close"]].max(axis=1)
    return ((upper >= tail_ratio * rng) & (df["close"] <= df["high"] - 0.66 * rng)).fillna(False)


def two_bar_reversal(df: pd.DataFrame) -> pd.Series:
    """Bear bar followed by a bull bar that closes above the bear bar's open (a 'hook')."""
    prev = df.shift(1)
    return (_bear(prev) & _bull(df) & (df["close"] > prev["open"]) & (df["low"] <= prev["low"])).fillna(False)


def three_bar_reversal(df: pd.DataFrame) -> pd.Series:
    """Lower low on bar 2 vs bars 1 and 3, bar 3 closes above bar 2's high (Cooper-style)."""
    b1, b2 = df.shift(2), df.shift(1)
    return ((b2["low"] < b1["low"]) & (b2["low"] < df["low"]) & (df["close"] > b2["high"])).fillna(False)


def outside_bar(df: pd.DataFrame) -> pd.Series:
    prev = df.shift(1)
    return ((df["high"] > prev["high"]) & (df["low"] < prev["low"])).fillna(False)


def nr7(df: pd.DataFrame) -> pd.Series:
    """Narrowest range of the last 7 bars (volatility compression)."""
    rng = df["high"] - df["low"]
    return (rng < rng.shift(1).rolling(6, min_periods=6).min()).fillna(False)


def bullish_reversal_score(df: pd.DataFrame) -> pd.Series:
    """Union of bullish reversal candles on the last bars, weighted; [0, 1]."""
    score = pd.Series(0.0, index=df.index)
    for fn, w in ((three_bar_reversal, 0.9), (morning_star, 0.9), (bullish_engulfing, 0.75), (two_bar_reversal, 0.7),
                  (pin_bar, 0.65), (hammer, 0.6)):
        score = score.where(~fn(df), np.maximum(score, w))
    return score


def bearish_reversal_score(df: pd.DataFrame) -> pd.Series:
    score = pd.Series(0.0, index=df.index)
    for fn, w in ((evening_star, 0.9), (bearish_engulfing, 0.75), (bearish_pin_bar, 0.65), (shooting_star, 0.6)):
        score = score.where(~fn(df), np.maximum(score, w))
    return score


BULLISH.update({"pin_bar": pin_bar, "two_bar_reversal": two_bar_reversal, "three_bar_reversal": three_bar_reversal})
BEARISH.update({"bearish_pin_bar": bearish_pin_bar})
WEIGHTS.update({"pin_bar": 0.65, "two_bar_reversal": 0.7, "three_bar_reversal": 0.9, "bearish_pin_bar": -0.65})
