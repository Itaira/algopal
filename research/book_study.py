"""Combined-book study (2026-09-19): the whole account in one backtest, and whether a buy-and-hold core beats SPY.

1. Risk-off gap: each kept bot alone with and without the live circuit breaker's risk-off entry block.
2. The Phase 1 book (regime 15 / xs 25 / donchian 15 / rsi2 12 / candle 8) on shared cash and position slots
   (auto_invest/backtest/portfolio.py), with the global position limit at 10, 20 and 30.
3. Core and satellite: the same bots plus a core that invests the idle capital (SPY, 60/40, or regime_etf sized by
   weight), at several core sizes. SPY and 60/40 on exactly the same dates.
Stock sample A (seed 13) selects nothing here; sample B (seed 29) is run as a check. Bars from the cache only.

    DATA_DIR=/path/to/copy uv run python -m research.book_study          # copy with 8 years backfilled
Output: reports/book_study.json and a printed summary.
"""
from __future__ import annotations

import json
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import pandas as pd

from auto_invest.backtest import benchmark, cash
from auto_invest.backtest.__main__ import regime_series
from auto_invest.backtest.engine import BacktestEngine
from auto_invest.backtest.portfolio import Book
from auto_invest.config import get_settings
from auto_invest.data.universe import load_universe, representative_sample
from auto_invest.risk.profile import RiskProfile
from auto_invest.store.repo import Repo
from auto_invest.strategies.registry import get_strategy
from research.optimizer_rerun import PinnedProvider, _seg

OUT = Path("reports/book_study.json")
ETFS = ["SPY", "QQQ", "AGG"]
EARLY = pd.Timestamp("1900-01-01", tz="UTC")
PHASE1 = dict(regime_etf=0.15, xs_momentum=0.25, donchian_breakout=0.15, rsi2_reversion=0.12, candle_confluence=0.08)
SIXTY_FORTY = dict(symbols=["SPY", "AGG"], first_weight=0.6)


def scaled(total: float) -> dict:
    k = total / sum(PHASE1.values())
    return {b: round(w * k, 4) for b, w in PHASE1.items()}


# name -> (allocations, params per bot, max_positions, regime block on?)
def configs() -> dict:
    c: dict = {}
    for bot in PHASE1:
        c[f"solo {bot}"] = ({bot: 1.0}, {}, 10, True)
        c[f"solo {bot} (no risk-off block)"] = ({bot: 1.0}, {}, 10, False)
    for n in (10, 20, 30):
        c[f"book phase1, {n} slots"] = (PHASE1, {}, n, True)
    c["book phase1, 20 slots (no risk-off block)"] = (PHASE1, {}, 20, False)
    for core in (0.25, 0.40, 0.50, 0.60):
        bots = scaled(1.0 - core) if core > 0.25 else PHASE1
        c[f"SPY core {core:.0%} + bots {1 - core:.0%}"] = ({**bots, "core_holding": core}, {}, 20, True)
        c[f"60/40 core {core:.0%} + bots {1 - core:.0%}"] = ({**bots, "core_holding": core},
                                                            {"core_holding": SIXTY_FORTY}, 20, True)
    c["SPY core 50% + bots 75% (cash-limited)"] = ({**PHASE1, "core_holding": 0.50}, {}, 20, True)
    c["SPY core 100% (check: should equal SPY)"] = ({"core_holding": 1.0}, {}, 20, True)
    for core in (0.40, 0.60):   # regime_etf as the core: in SPY and QQQ while risk-on, in T-bills otherwise
        rest = {b: w for b, w in PHASE1.items() if b != "regime_etf"}
        bots = {b: round(w * (1 - core) / sum(rest.values()), 4) for b, w in rest.items()}
        c[f"timed core {core:.0%} (regime_etf by weight) + bots {1 - core:.0%}"] = (
            {**bots, "regime_etf": core}, {"regime_etf": dict(position_weight=0.5)}, 20, True)
        for n in (10, 30):      # is the result stable when the global position limit changes?
            c[f"timed core {core:.0%} + bots {1 - core:.0%}, {n} slots"] = (
                {**bots, "regime_etf": core}, {"regime_etf": dict(position_weight=0.5)}, n, True)
    c["timed core 100% (regime_etf by weight, no stock bots)"] = (
        {"regime_etf": 1.0}, {"regime_etf": dict(position_weight=0.5)}, 20, True)
    # fair yardsticks for the timed core: the same ETFs bought and held, and the timing rule on SPY alone
    c["check: SPY/QQQ 50/50 buy and hold"] = ({"core_holding": 1.0},
                                              {"core_holding": dict(symbols=["SPY", "QQQ"], first_weight=0.5)}, 20, True)
    c["check: timed core 100%, SPY only"] = ({"regime_etf": 1.0},
                                             {"regime_etf": dict(symbols=["SPY"], position_weight=1.0)}, 20, True)
    c["check: timed core 100%, stop 3x ATR (old default)"] = (
        {"regime_etf": 1.0}, {"regime_etf": dict(position_weight=0.5, stop_atr=3.0)}, 20, True)
    only = os.environ.get("BOOK_ONLY")
    return {k: v for k, v in c.items() if not only or only in k}


_W: dict = {}


def _init(cfg: dict) -> None:
    _W.update(cfg)


def _run(job: tuple):
    name, (alloc, params, slots, block) = job
    book = Book({get_strategy(k, **params.get(k, {})): w for k, w in alloc.items()})
    symbols = set(book.universe(list(_W["bars"])))
    bars = {s: df for s, df in _W["bars"].items() if s in symbols}
    eng = BacktestEngine(book, bars, replace(_W["profile"], max_positions=slots), regime=_W["regime"] if block else None,
                         slippage=_W["slippage"], commission=_W["commission"], min_commission=_W["min_commission"],
                         cash_yield=_W["cash_yield"], max_new_per_bar=5 * len(alloc))
    rep = eng.run()
    return name, rep.equity, rep.trades, rep.rf


def _bench(bars: dict, index: pd.DatetimeIndex, rf, lo, hi) -> dict:
    idx = index[(index >= lo) & (index <= hi)]
    prev = index[index < lo]
    if len(prev):
        idx = prev[-1:].append(idx)
    curves = dict(spy=benchmark.buy_and_hold(bars["SPY"]["close"], idx, 100_000.0),
                  sixty_forty=benchmark.sixty_forty(bars["SPY"]["close"], bars["AGG"]["close"], idx, 100_000.0))
    return {k: benchmark.summary(v, rf=rf) for k, v in curves.items()}


def _exposure(eq: pd.Series, trades: pd.DataFrame, lo) -> float:
    """Mean open notional at entry prices / equity over the active period (rough: ignores price drift)."""
    if not len(trades):
        return 0.0
    days = eq.index[eq.index >= lo]
    held = pd.Series(0.0, index=days)
    for t in trades.itertuples():
        held[(days >= pd.Timestamp(t.opened)) & (days <= pd.Timestamp(t.closed))] += t.qty * t.entry
    return float((held / eq.reindex(days)).mean())


def study(years: int, sample: str) -> dict:
    s = get_settings()
    prov = PinnedProvider(Repo.from_path(s.db_path))
    uni = [u["symbol"] for u in load_universe(s.data_dir) if not u["is_etf"]]
    a = representative_sample(uni, 80)
    stocks = a if sample == "A" else representative_sample([x for x in uni if x not in a], 80, seed=29)
    bars = {k: v for k, v in prov.get_daily(sorted(set(stocks) | set(ETFS)), years=years).items() if len(v) > 260}
    idx = pd.DatetimeIndex(sorted(set().union(*[df.index for df in bars.values()])))
    start, end = idx[260], idx[-1]
    rates = cash.cash_yield_for(prov, years, s.cash_yield, history=s.cash_yield_history)
    cfg = dict(bars=bars, regime=regime_series(bars["SPY"]), profile=RiskProfile.from_name(s.risk_profile),
               slippage=s.slippage_pct, commission=s.commission_per_share, min_commission=s.min_commission,
               cash_yield=rates)
    with ProcessPoolExecutor(max_workers=4, initializer=_init, initargs=(cfg,)) as ex:
        results = list(ex.map(_run, list(configs().items())))
    index, rf = results[0][1].index, results[0][3]
    rows = {}
    for name, eq, trades, rf_ in results:
        by_bot = trades.groupby("strategy")["pnl"].sum().round(0).to_dict() if len(trades) else {}
        rows[name] = dict(full=_seg(eq, trades, rf_, EARLY, end), active=_seg(eq, trades, rf_, start, end),
                          exposure=_exposure(eq, trades, start), pnl_by_bot=by_bot)
    return dict(years=years, sample=sample, symbols=len(bars), start=str(start.date()), end=str(end.date()), rows=rows,
                bench=_bench(bars, index, rf, start, end))


def _fmt(m: dict) -> str:
    ret = m.get("ret", m.get("total_return"))
    dd = m.get("max_dd", m.get("max_drawdown"))
    cal = m.get("calmar", m.get("return_per_dd"))
    return f"ret {ret:+7.1%}  sharpe {m['sharpe']:5.2f}  dd {dd:6.1%}  ret/dd {cal if cal is None else round(cal, 2)}"


def main() -> None:
    out = {}
    for years, sample in ((8, "A"), (8, "B"), (5, "A")):
        r = out[f"{years}{sample}"] = study(years, sample)
        print(f"\n=== {years} years, sample {sample}: {r['symbols']} symbols, active {r['start']} to {r['end']} ===")
        print(f"{'SPY buy and hold':58s} {_fmt(r['bench']['spy'])}")
        print(f"{'60/40 SPY/AGG':58s} {_fmt(r['bench']['sixty_forty'])}")
        for name, row in r["rows"].items():
            print(f"{name:58s} {_fmt(row['active'])}  expo {row['exposure']:4.0%}  trades {row['active']['trades']}")
        if "book phase1, 20 slots" in r["rows"]:
            print("P&L by bot, phase1 20 slots:", r["rows"]["book phase1, 20 slots"]["pnl_by_bot"])
    OUT.parent.mkdir(exist_ok=True)
    (OUT.with_name("book_study_partial.json") if os.environ.get("BOOK_ONLY") else OUT).write_text(json.dumps(out, default=str))


if __name__ == "__main__":
    main()
