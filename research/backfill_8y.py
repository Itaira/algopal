"""Backfill 8 years of daily bars for the optimizer re-run's samples A (the "L" check: 2018-09 to 2026-09).
Uses the normal yfinance provider (network) and writes to the bar cache of DATA_DIR.

Run it on a COPY of the database: re-downloading rewrites the existing 5 years with values that differ in the 5th
decimal, and that alone moved candle_confluence's 5-year Sharpe from 0.51 to 0.43 (see docs/strategies.md).

    DATA_DIR=/path/to/copy uv run python research/backfill_8y.py
    DATA_DIR=/path/to/copy uv run python research/optimizer_rerun.py run <bot> L
"""
from auto_invest.config import get_settings
from auto_invest.data.yfinance_provider import YFinanceProvider
from auto_invest.store.repo import Repo
from research.optimizer_rerun import BOTS, samples

syms: set[str] = set()
for k in BOTS:
    a, _ = samples(k)
    syms |= set(a)
syms |= {"SPY", "QQQ"}
prov = YFinanceProvider(Repo.from_path(get_settings().db_path))
bars = prov.get_daily(sorted(syms), years=8)
lens = sorted((len(df), s) for s, df in bars.items())
print(len(syms), "symbols; shortest:", lens[:10])
print("median bars:", lens[len(lens) // 2])
