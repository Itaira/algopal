"""Stage 2, first look (2026-09-20): is momentum stronger in small and mid caps, and does a concentrated book pay?

FREE DATA, SURVIVORSHIP-BIASED: the universe is TODAY's S&P 600 + S&P 400 members (Wikipedia) with yfinance prices, so
every company that died or shrank out of the index is missing. No result from this script may be given capital
(docs/data-sources.md). What it can do: kill the idea if it fails even with the bias in its favour, show whether the
momentum spread is larger than in large caps, and measure the bias itself (equal-weight universe vs the real index
fund IJR).

Method: monthly. On the first trading day of a month, among stocks with >= 273 bars, price >= $5 and 20-day dollar
volume >= $2M, rank by 12-1 momentum and hold the top N equally weighted until the next month; weights are bought at
the NEXT day's close; 0.30% cost per side on turnover (small-cap spreads); idle cash in T-bills. Optional market
filter: hold stocks only while the core's rule is on (SPY above its 200-day average with a 3% band).
The fair yardstick is the equal-weight average of the SAME universe (it carries the same bias), not SPY.

    DATA_DIR=/path/to/copy uv run python -m research.smallcap_momentum_study
Output: reports/smallcap_momentum_study.json and a printed summary.
"""
from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from auto_invest.backtest import cash
from auto_invest.config import get_settings
from auto_invest.data.universe import load_universe
from auto_invest.store.repo import Repo
from auto_invest.strategies.trend_core import band_state
from research.optimizer_rerun import PinnedProvider

OUT = Path("reports/smallcap_momentum_study.json")
NOW = datetime(2026, 9, 13, 12, 0, tzinfo=UTC)
COST = 0.003
MIN_PRICE, MIN_ADV = 5.0, 2_000_000
START = "2001-06-01"
HALVES = {"all": (START, "2026-12-31"), "h1": (START, "2013-12-31"), "h2": ("2014-01-01", "2026-12-31")}


def load(prov, symbols: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    close, dvol = {}, {}
    for i in range(0, len(symbols), 200):
        for s, df in prov.get_daily(symbols[i:i + 200], years=26).items():
            if df is not None and len(df) > 300:
                close[s] = df["close"].astype(float)
                dvol[s] = (df["close"] * df["volume"]).astype(float)
    return pd.DataFrame(close).sort_index(), pd.DataFrame(dvol).sort_index()


def rebalance_days(idx: pd.DatetimeIndex) -> list[int]:
    m = pd.Series(idx.month, index=idx)
    return [i for i in np.flatnonzero((m != m.shift(1)).to_numpy()) if i >= 273 and i + 1 < len(idx)]


def simulate(close: pd.DataFrame, picks: dict[int, list[str]], rf_daily: pd.Series, market_on: pd.Series | None,
             cost: float = COST) -> tuple[pd.Series, float]:
    """Daily returns of a monthly equal-weight book. picks[i] is decided on the close of bar i and bought at the close
    of bar i+1. Returns (daily returns, average one-way turnover per month)."""
    idx = close.index
    days = sorted(picks)
    out = pd.Series(rf_daily.reindex(idx).fillna(0.0).to_numpy(), index=idx)     # cash until the first purchase
    prev: set[str] = set()
    turns = []
    for k, i in enumerate(days):
        lo, hi = i + 1, (days[k + 1] + 1 if k + 1 < len(days) else len(idx) - 1)
        names = picks[i] if (market_on is None or bool(market_on.iloc[i])) else []
        turn = len(set(names) ^ prev) / max(len(set(names) | prev), 1) if (names or prev) else 0.0
        turns.append(turn)
        if names:
            seg = close[names].iloc[lo:hi + 1]
            growth = (seg / seg.iloc[0]).ffill().mean(axis=1)               # buy and hold inside the month
            out.iloc[lo + 1:hi + 1] = growth.pct_change().iloc[1:].to_numpy()
        # a name that is kept still pays no cost; names sold and bought pay one side each
        n_old, n_new = max(len(prev), 1), max(len(names), 1)
        traded = len(prev - set(names)) / n_old * bool(prev) + len(set(names) - prev) / n_new * bool(names)
        out.iloc[lo] -= traded * cost
        prev = set(names)
    return out, float(np.mean(turns)) if turns else 0.0


def stats(r: pd.Series, rf_daily: pd.Series, lo: str, hi: str) -> dict:
    r = r[lo:hi].dropna()
    if len(r) < 252:
        return {}
    eq = (1 + r).cumprod()
    ex = r - rf_daily.reindex(r.index).fillna(0.0)
    yearly = eq.groupby(eq.index.year).last().pct_change().dropna()
    return dict(cagr=float(eq.iloc[-1] ** (252 / len(r)) - 1), sharpe=float(ex.mean() / ex.std() * np.sqrt(252)),
                max_dd=float((eq / eq.cummax() - 1).min()), worst_year=float(yearly.min()) if len(yearly) else None)


def fmt(res: dict) -> str:
    def one(d):
        return f"{d['cagr']:6.1%} / {d['sharpe']:4.2f} / {d['max_dd']:5.0%}" if d else "        n/a        "
    return f"{one(res['all'])}   | {one(res['h1'])} | {one(res['h2'])}"


def study(name: str, symbols: list[str], prov, rf_daily, market_on, spy_index) -> dict:
    close, dvol = load(prov, symbols)
    close = close.reindex(spy_index)                                            # one calendar for everything
    dvol = dvol.reindex(spy_index)
    adv = dvol.rolling(20).mean()
    mom = close.shift(21) / close.shift(252) - 1
    vol = close.pct_change(fill_method=None).rolling(60).std() * np.sqrt(252)
    trend = close > close.rolling(200).mean()
    days = rebalance_days(close.index)
    days = [i for i in days if close.index[i] >= pd.Timestamp(START, tz="UTC")]
    elig = {i: [s for s in close.columns if close[s].iloc[i] >= MIN_PRICE and adv[s].iloc[i] >= MIN_ADV
                and np.isfinite(mom[s].iloc[i]) and np.isfinite(close[s].iloc[i + 1])] for i in days}
    print(f"\n=== {name}: {close.shape[1]} symbols with history, eligible per month: "
          f"{int(np.median([len(v) for v in elig.values()]))} median, {len(elig[days[0]])} at the start ===")
    print(f"{'':48s}   all: CAGR / Sharpe / maxDD   | {HALVES['h1'][0][:4]}-2013            | 2014-2026")
    rows: dict = {}

    def add(label: str, picks: dict, filt=None, cost=COST):
        r, turn = simulate(close, picks, rf_daily, filt, cost)
        rows[label] = {k: stats(r, rf_daily, lo, hi) for k, (lo, hi) in HALVES.items()}
        rows[label]["turnover"] = turn
        print(f"  {label:46s} {fmt(rows[label])}   turnover {turn:4.0%}/month")
        return r

    add("equal-weight universe (same bias, no cost)", elig, cost=0.0)
    def top(n, score, pool=None):
        return {i: list(score.iloc[i][pool[i] if pool else elig[i]].nlargest(n).index) for i in days}
    for n in (5, 10, 20, 50):
        add(f"top {n} by 12-1 momentum", top(n, mom))
    add("bottom 50 by 12-1 momentum (losers)", {i: list(mom.iloc[i][elig[i]].nsmallest(50).index) for i in days})
    uptrend = {i: [s for s in elig[i] if bool(trend[s].iloc[i])] for i in days}
    for n in (5, 10, 20):
        add(f"top {n}, stock above its own 200-day average", top(n, mom, uptrend))
    risk_adj = mom / vol
    for n in (10, 20):
        add(f"top {n} by momentum / volatility", top(n, risk_adj))
    for n in (5, 10, 20):
        add(f"top {n} + market filter (core's SPY rule)", top(n, mom), market_on)
    add("equal-weight universe + market filter", elig, market_on, cost=0.0)
    add("top 10 by mom/vol + market filter", top(10, risk_adj), market_on)
    return rows


def main() -> None:
    s = get_settings()
    prov = PinnedProvider(Repo.from_path(s.db_path), NOW)
    uni = json.loads((s.data_dir / "smallcap_universe.json").read_text())
    etf = prov.get_daily(["SPY", "IJR", "IWM", "MDY"], years=26)
    spy = etf["SPY"]["close"].astype(float)
    rf_daily = cash.tbill_rates(prov, 27).reindex(spy.index, method="ffill").fillna(0.0) / 252
    market_on = band_state(spy, 200, 0.03) > 0
    out: dict = {"benchmarks": {}}
    print("Real, investable funds (no survivorship bias):   all: CAGR / Sharpe / maxDD   | h1 | h2")
    for sym, label in (("SPY", "S&P 500"), ("MDY", "S&P 400 mid caps"), ("IJR", "S&P 600 small caps"), ("IWM", "Russell 2000")):
        r = etf[sym]["close"].astype(float).pct_change()
        out["benchmarks"][sym] = {k: stats(r, rf_daily, lo, hi) for k, (lo, hi) in HALVES.items()}
        print(f"  {sym} {label:42s} {fmt(out['benchmarks'][sym])}")
    large = [u["symbol"] for u in load_universe(s.data_dir) if not u["is_etf"]]
    # One universe for all sizes: a stock that grew from small to large stays in it the whole time, so the split
    # universes' "graduation" distortion (winners leave the small list and appear in the large one with their
    # small-cap past) is gone. Dead companies are still missing.
    out["all_sizes"] = study("all sizes (today's S&P 1500 members)", sorted(set(uni["sp600"]) | set(uni["sp400"]) | set(large)),
                             prov, rf_daily, market_on, spy.index)
    if os.environ.get("ONLY_ALL"):
        OUT.with_name("smallcap_momentum_all_sizes.json").write_text(json.dumps(out, default=str))
        return
    out["small_mid"] = study("small + mid caps (today's S&P 600 + 400 members)", sorted(set(uni["sp600"]) | set(uni["sp400"])),
                             prov, rf_daily, market_on, spy.index)
    out["small"] = study("small caps only (today's S&P 600 members)", uni["sp600"], prov, rf_daily, market_on, spy.index)
    out["large"] = study("large caps (today's S&P 500 members), same method", large, prov, rf_daily, market_on, spy.index)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(out, default=str))


if __name__ == "__main__":
    main()
