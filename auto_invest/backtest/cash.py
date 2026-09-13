"""Interest on idle cash. The bots keep most of the account in cash, which a broker sweep or T-bills would pay
interest on, so backtests credit the 13-week T-bill yield (Yahoo's ^IRX index, quoted in percent) day by day, and
fall back to a constant rate (settings.cash_yield) when the history is not available."""
from __future__ import annotations

import logging

import pandas as pd

log = logging.getLogger(__name__)

TBILL_SYMBOL = "^IRX"
MAX_SANE_RATE = 0.25        # anything above 25% a year is not a T-bill yield (e.g. synthetic data)


def tbill_rates(provider, years: int) -> pd.Series | None:
    """Daily annual T-bill yield as a fraction (0.039 = 3.9%), or None when unavailable or implausible."""
    try:
        df = provider.get_daily([TBILL_SYMBOL], years=years).get(TBILL_SYMBOL)
    except Exception as e:  # noqa: BLE001
        log.warning("T-bill history unavailable: %s", e)
        return None
    if df is None or len(df) < 20:
        return None
    r = (df["close"].astype(float) / 100.0).dropna()
    if r.empty or not r.between(-0.01, MAX_SANE_RATE).all():
        return None
    return r.clip(lower=0.0)


def latest_rate(provider) -> float | None:
    r = tbill_rates(provider, years=1)
    return float(r.iloc[-1]) if r is not None else None


def cash_yield_for(provider, years: int, constant: float, history: bool = True) -> float | pd.Series:
    """The rate schedule for a backtest: the ^IRX history when asked for and available, else the constant."""
    if history:
        r = tbill_rates(provider, years + 1)
        if r is not None:
            return r
    return float(constant)


def describe(rate: float | pd.Series) -> str:
    if isinstance(rate, pd.Series):
        return "13-week T-bill (^IRX) history"
    return f"constant {float(rate):.2%} a year"


def growth(rate: float, days: int) -> float:
    """Interest factor for `days` calendar days at an annual rate, compounded daily (actual/365)."""
    if days <= 0 or rate <= 0:
        return 0.0
    return (1.0 + rate / 365.0) ** days - 1.0
