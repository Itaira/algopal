"""Backtest study for the dual_momentum rotator (Approach A of
docs/superpowers/specs/2026-09-19-dual-momentum-rotator-design.md).

Same engine, costs and T-bill cash interest as the official table, bars from the local cache only (pinned window,
no network), SPY buy-and-hold and 60/40 SPY/AGG on exactly the same dates. Three questions:
1. Does the default beat SPY on Sharpe, drawdown and return per drawdown (5-year and 8-year windows)?
2. Robustness map: every combination of the grid below; a two-knob system should not be fragile.
3. Walk-forward (3 years train, 1 year test): pick the best train Sharpe, measure the next year; vs the default.

Run on a COPY of the database that has EFA, AGG, IEF and ^IRX backfilled for 8+ years:

    DATA_DIR=/path/to/copy uv run python research/dual_momentum_study.py
Output: reports/dual_momentum_study.json and a printed summary.
"""
from __future__ import annotations

import itertools
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

from auto_invest.backtest import benchmark, optimize, walk_forward
from auto_invest.backtest.engine import BacktestEngine
from auto_invest.config import get_settings
from auto_invest.risk.profile import RiskProfile
from auto_invest.store.repo import Repo
from auto_invest.strategies.registry import get_strategy
from research.optimizer_rerun import PinnedProvider, _seg

KEY = "dual_momentum"
OUT = Path("reports/dual_momentum_study.json")
GRID = dict(lookback=[126, 189, 252], skip=[0, 21], tbill_annual=[0.0, 0.02, 0.045], defensive_gate=[True, False],
            stop_atr=[3.0, 6.0, 10.0, 20.0], target_vol=[0.15, 0.40])
EXTRA = [dict(defensive=["IEF"]), dict(defensive=["IEF"], defensive_gate=False), dict(risky=["SPY"]),
         dict(risky=["SPY", "EFA", "QQQ"])]
EARLY = pd.Timestamp("1900-01-01", tz="UTC")
_W: dict = {}


def _init(cfg: dict) -> None:
    _W.update(cfg)


def _run(params: dict):
    rep = BacktestEngine(get_strategy(KEY, **params), _W["bars"], _W["profile"], slippage=_W["slippage"],
                         commission=_W["commission"], min_commission=_W["min_commission"],
                         cash_yield=_W["cash_yield"]).run()
    return params, rep.equity, rep.trades, rep.rf


def _bench(bars: dict, index: pd.DatetimeIndex, rf, lo, hi) -> dict:
    idx = index[(index >= lo) & (index <= hi)]
    prev = index[index < lo]
    if len(prev):
        idx = prev[-1:].append(idx)
    curves = dict(spy=benchmark.buy_and_hold(bars["SPY"]["close"], idx, 100_000.0),
                  sixty_forty=benchmark.sixty_forty(bars["SPY"]["close"], bars["AGG"]["close"], idx, 100_000.0))
    return {k: benchmark.summary(v, rf=rf) for k, v in curves.items()}


def _held_days(trades: pd.DataFrame, lo) -> dict:
    if not len(trades):
        return {}
    t = trades[(pd.to_datetime(trades["closed"]) >= lo)]
    return {s: int(g["bars_held"].sum()) for s, g in t.groupby("symbol")}


def study(years: int) -> dict:
    s = get_settings()
    prov = PinnedProvider(Repo.from_path(s.db_path))
    symbols = ["SPY", "EFA", "AGG", "IEF", "QQQ"]
    data = optimize.prepare(KEY, prov, symbols, years, s.cash_yield, s.cash_yield_history)
    bars = {k: v for k, v in data["bars"].items() if k in symbols}
    start, end = pd.Timestamp(data["start"]), pd.Timestamp(data["end"])
    names = list(GRID)
    cands = [dict(zip(names, vals, strict=True)) for vals in itertools.product(*(GRID[n] for n in names))] + EXTRA
    cfg = dict(bars=bars, profile=RiskProfile.from_name(s.risk_profile), slippage=s.slippage_pct,
               commission=s.commission_per_share, min_commission=s.min_commission, cash_yield=data["cash_yield"])
    with ProcessPoolExecutor(max_workers=4, initializer=_init, initargs=(cfg,)) as ex:
        results = list(ex.map(_run, cands, chunksize=8))
    index = results[0][1].index
    rf = results[0][3]
    act = index[index >= start]
    folds = [(act[tr.start], act[tr.stop - 1], act[te.start], act[te.stop - 1])
             for tr, te in walk_forward.split(act) if te.stop - 1 < len(act)]
    rows = []
    for params, eq, trades, rf_ in results:
        row = dict(params=params, full=_seg(eq, trades, rf_, EARLY, end), active=_seg(eq, trades, rf_, start, end),
                   held_days=_held_days(trades, start),
                   folds=[dict(train=_seg(eq, trades, rf_, a, b)["sharpe"], test=_seg(eq, trades, rf_, c, d))
                          for a, b, c, d in folds])
        rows.append(row)
    default = get_strategy(KEY).params
    is_default = lambda p: all(default[k] == v for k, v in p.items())    # noqa: E731
    grid_rows = [r for r in rows if set(r["params"]) == set(names)]
    wf = []
    for i, (a, b, c, d) in enumerate(folds):
        best = max(grid_rows, key=lambda r: r["folds"][i]["train"] or -9)
        base = next(r for r in grid_rows if is_default(r["params"]))
        wf.append(dict(test=f"{c.date()}..{d.date()}", picked=best["params"], picked_test=best["folds"][i]["test"],
                       default_test=base["folds"][i]["test"], bench=_bench(prov.get_daily(["SPY", "AGG"], 10), index, rf, c, d)))
    allbars = prov.get_daily(["SPY", "AGG"], 10)
    return dict(years=years, start=str(start.date()), end=str(end.date()), rows=rows, walk_forward=wf,
                bench=dict(full=_bench(allbars, index, rf, EARLY, end), active=_bench(allbars, index, rf, start, end)))


def _fmt(m: dict) -> str:
    ret = m.get("ret", m.get("total_return"))
    dd = m.get("max_dd", m.get("max_drawdown"))
    cal = m.get("calmar", m.get("return_per_dd"))
    return f"ret {ret:+7.1%}  sharpe {m['sharpe']:5.2f}  dd {dd:6.1%}  ret/dd {cal if cal is None else round(cal, 2)}"


def main() -> None:
    out = {}
    for years in (5, 8):
        r = out[str(years)] = study(years)
        print(f"\n=== {years}-year window, trading from {r['start']} to {r['end']} ===")
        for seg in ("full", "active"):
            print(f"[{seg}] SPY    {_fmt(r['bench'][seg]['spy'])}")
            print(f"[{seg}] 60/40  {_fmt(r['bench'][seg]['sixty_forty'])}")
        default = get_strategy(KEY).params
        grid_rows = [x for x in r["rows"] if set(x["params"]) == set(GRID)]
        base = next(x for x in grid_rows if all(default[k] == v for k, v in x["params"].items()))
        print(f"[full]   default {_fmt(base['full'])}  trades {base['full']['trades']}")
        print(f"[active] default {_fmt(base['active'])}  held days {base['held_days']}")
        sh = pd.Series([x["active"]["sharpe"] for x in grid_rows])
        dd = pd.Series([x["active"]["max_dd"] for x in grid_rows])
        spy = r["bench"]["active"]["spy"]
        print(f"grid of {len(grid_rows)}: active Sharpe min {sh.min():.2f} / median {sh.median():.2f} / max {sh.max():.2f}; "
              f"beats SPY Sharpe in {(sh > spy['sharpe']).mean():.0%}; max DD median {dd.median():.1%}, worst {dd.min():.1%}")
        for name in GRID:
            by = {v: round(float(pd.Series([x["active"]["sharpe"] for x in grid_rows if x["params"][name] == v]).median()), 2)
                  for v in GRID[name]}
            print(f"  median active Sharpe by {name}: {by}")
        for x in r["rows"]:
            if set(x["params"]) != set(GRID):
                print(f"  extra {x['params']}: {_fmt(x['active'])}  held {x['held_days']}")
        for f in r["walk_forward"]:
            print(f"  WF {f['test']}: picked {_fmt(f['picked_test'])} | default {_fmt(f['default_test'])} | "
                  f"SPY {_fmt(f['bench']['spy'])}")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(out, default=str))


if __name__ == "__main__":
    main()
