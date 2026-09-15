"""Phase 4 optimizer re-run for the 7 daily bots after the Phase 0 fixes (roadmap item 6, 2026-09-15).

Same engine, costs, cash interest and 70/30 in-sample / out-of-sample split as the dashboard optimizer
(auto_invest/backtest/optimize.py), but:
- every combination of an extended grid (the optimizer's `opt` values plus neighbours), so each setting's
  neighbours can be checked (robustness map); the dashboard's thorough-mode candidate set (24 incl. the baseline,
  seed 7) is a subset and is also scored exactly as the dashboard would;
- the window is pinned to the official backtest table (2021-09-15 to 2026-09-11; bars read from the cache, no
  network), so the defaults reproduce docs/strategies.md;
- every candidate is also run on sample B (seed 29 on the remaining names) and split into calendar halves of the
  active period, with SPY buy-and-hold and 60/40 SPY/AGG on exactly the same dates.
Selection only ever looks at sample A; B, the halves and the benchmarks are checks.

    uv run python research/optimizer_rerun.py run <bot> [A|B|L]      # one bot, one sample (4 worker processes)
    uv run python research/optimizer_rerun.py analyze                # tables + verdicts from the saved runs
Outputs: reports/optimizer_rerun/<bot>__<sample>.json (metrics) and .pkl (daily equity curves).
"""
from __future__ import annotations

import itertools
import json
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from auto_invest.backtest import benchmark, metrics, optimize
from auto_invest.config import get_settings
from auto_invest.data.universe import load_universe, representative_sample
from auto_invest.risk.profile import RiskProfile
from auto_invest.store.repo import Repo
from auto_invest.strategies.registry import get_strategy

OUT = Path("reports/optimizer_rerun")
NOW = datetime(2026, 9, 13, 12, 0, tzinfo=UTC)       # the official table's run date: window 2021-09-15 .. 2026-09-11
YEARS = 5
WORKERS = 4

BOTS = ["regime_etf", "xs_momentum", "rsi2_reversion", "donchian_breakout", "earnings_gap", "ttm_squeeze",
        "candle_confluence"]

# ordered values per parameter; neighbours are adjacent values of one parameter
GRIDS: dict[str, dict[str, list]] = {
    "regime_etf": dict(sma_len=[100, 150, 200, 250], mom_lookback=[126, 189, 252],
                       stop_atr=[1.5, 2.0, 2.5, 3.0, 4.0], trail_atr=[3.0, 4.0, 5.0]),
    "xs_momentum": dict(top_n=[10, 15, 20, 30], lookback=[126, 189, 252], stop_atr=[2.0, 2.5, 3.0, 4.0]),
    "rsi2_reversion": dict(entry_rsi=[5.0, 10.0, 15.0, 20.0], exit_rsi=[60.0, 70.0, 80.0],
                           disaster_atr=[2.5, 3.0, 4.0]),
    "donchian_breakout": dict(entry_len=[20, 30, 40, 55], exit_len=[10, 15, 20], stop_atr=[1.5, 2.0, 2.5, 3.0]),
    "earnings_gap": dict(min_gap=[0.03, 0.05, 0.08], vol_mult=[2.0, 3.0, 4.0], trail_atr=[2.0, 3.0, 4.0]),
    "ttm_squeeze": dict(kc_k=[1.25, 1.5, 1.75, 2.0], min_squeeze_bars=[4, 6, 8, 10], stop_atr=[1.0, 1.5, 2.0, 2.5]),
    "candle_confluence": dict(vol_mult=[1.2, 1.5, 2.0], target_r=[1.5, 2.0, 3.0],
                              min_pattern_score=[0.5, 0.6, 0.75]),
}
LIVE = {"xs_momentum": {"lookback": 126, "stop_atr": 2.0}}   # saved live overrides (settings.strategy_params)
# regime_etf trades only SPY/QQQ, so a stock sample B does not apply. Proxy checks instead:
#   B = the same rules on DIA and IWM (other US index ETFs), same window;
#   L = SPY/QQQ over 8 years (trading from 2019-09: the 2020 crash and the 2022 bear market).
SAMPLE_PARAMS = {("regime_etf", "B"): {"symbols": ["DIA", "IWM"]}}
SAMPLE_YEARS = {"L": 8}


class PinnedProvider:
    """Daily bars from the local cache only, cut at NOW (no refresh, no network)."""

    def __init__(self, repo: Repo, now: datetime = NOW):
        self.repo, self.now = repo, now

    def get_daily(self, symbols, years: int = 5):
        start = self.now - timedelta(days=365 * years)
        out = {}
        for s in symbols:
            df = self.repo.get_bars(s, "1d", start=start)
            out[s] = df[df.index <= pd.Timestamp(self.now)]
        return out


def samples(key: str) -> tuple[list[str], list[str]]:
    uni = [u["symbol"] for u in load_universe(get_settings().data_dir)]
    pool = get_strategy(key).universe(uni)
    a = representative_sample(pool, 80)
    if key == "regime_etf":
        return a, []
    return a, representative_sample([x for x in pool if x not in a], 80, seed=29)


def grid(key: str) -> list[dict]:
    g = GRIDS[key]
    names = list(g)
    return [dict(zip(names, vals, strict=True)) for vals in itertools.product(*(g[n] for n in names))]


# ---------------- workers ----------------
_W: dict = {}


def _init(cfg: dict) -> None:
    _W.clear()
    _W.update(cfg)


def _run(key: str, params: dict):
    from auto_invest.backtest.engine import BacktestEngine

    rep = BacktestEngine(get_strategy(key, **params), _W["bars"], _W["profile"], regime=_W["regime"],
                         slippage=_W["slippage"], commission=_W["commission"], min_commission=_W["min_commission"],
                         cash_yield=_W["cash_yield"]).run()
    return rep.equity, rep.trades, rep.rf, rep.metrics


# ---------------- metrics ----------------
def _seg(eq: pd.Series, trades: pd.DataFrame, rf, lo, hi) -> dict:
    """Metrics on [lo, hi]: the curve starts from the last value before lo; trades by close time."""
    e = eq[(eq.index >= lo) & (eq.index <= hi)]
    prev = eq[eq.index < lo]
    if len(prev):
        e = pd.concat([prev.iloc[-1:], e])
    if len(trades):
        c = pd.to_datetime(trades["closed"])
        tr = trades[(c >= lo) & (c <= hi)]
    else:
        tr = trades
    return optimize._segment(e, tr, rf)


def bench_segments(provider, index: pd.DatetimeIndex, rf, bounds: dict) -> dict:
    bars = provider.get_daily(["SPY", "AGG"], years=10)
    out = {}
    for name, (lo, hi) in bounds.items():
        idx = index[(index >= lo) & (index <= hi)]
        prev = index[index < lo]
        if len(prev):
            idx = prev[-1:].append(idx)
        curves = {"spy": benchmark.buy_and_hold(bars["SPY"]["close"], idx, 100_000.0),
                  "sixty_forty": benchmark.sixty_forty(bars["SPY"]["close"], bars["AGG"]["close"], idx, 100_000.0)}
        out[name] = {k: benchmark.summary(v, rf=rf) for k, v in curves.items()}
    return out


def run(key: str, sample: str) -> None:
    s = get_settings()
    repo = Repo.from_path(s.db_path)
    prov = PinnedProvider(repo)
    a, b = samples(key)
    extra_p = SAMPLE_PARAMS.get((key, sample), {})
    years = SAMPLE_YEARS.get(sample, YEARS)
    syms = extra_p.get("symbols") or (b if sample == "B" else a)
    if not syms:
        print(f"{key}: no sample {sample}")
        return
    t0 = time.time()
    data = optimize.prepare(key, prov, syms, years, s.cash_yield, s.cash_yield_history)
    short = [k for k, df in data["bars"].items() if len(df) < 1000]
    start, end, split = pd.Timestamp(data["start"]), pd.Timestamp(data["end"]), pd.Timestamp(data["split"])
    mid = start + (end - start) / 2
    bounds = dict(full=(pd.Timestamp("1900-01-01", tz="UTC"), end), active=(start, end), h1=(start, mid),
                  h2=(mid + pd.Timedelta(seconds=1), end), is_=(pd.Timestamp("1900-01-01", tz="UTC"), split),
                  oos=(split, end))
    cands = grid(key)
    base = {n: get_strategy(key).params[n] for n in GRIDS[key]}
    extra = [dict(base, **LIVE[key])] if key in LIVE else []
    for c in [base, *extra]:
        if c not in cands:
            cands.append(c)
    print(f"{key} sample {sample}: {len(data['bars'])} symbols ({len(short)} with < 1000 bars), "
          f"{len(cands)} candidates, start {start.date()} split {split.date()} mid {mid.date()} end {end.date()}",
          flush=True)
    profile = RiskProfile.from_name(s.risk_profile)
    cfg = dict(bars=data["bars"], regime=data["regime"], profile=profile, slippage=s.slippage_pct,
               commission=s.commission_per_share, min_commission=s.min_commission, cash_yield=data["cash_yield"])
    rows, curves = [None] * len(cands), {}
    OUT.mkdir(parents=True, exist_ok=True)
    stem = OUT / f"{key}__{sample}"
    bench = None
    with ProcessPoolExecutor(max_workers=WORKERS, initializer=_init, initargs=(cfg,)) as pool:
        futs = {pool.submit(_run, key, {**get_strategy(key).params, **extra_p, **c}): i
                for i, c in enumerate(cands)}
        for n, f in enumerate(as_completed(futs), 1):
            i = futs[f]
            try:
                eq, trades, rf, m = f.result()
            except Exception as e:  # noqa: BLE001
                rows[i] = dict(params=cands[i], error=str(e)[:300])
                continue
            if bench is None:
                bench = bench_segments(prov, eq.index, rf, {k: v for k, v in bounds.items() if k != "active"})
            r = dict(params=cands[i], error=None, **optimize.split_metrics(eq, trades, split, rf))
            r["full"] = dict(sharpe=m.get("sharpe"), ret=m.get("total_return"), max_dd=m.get("max_drawdown"),
                             cagr=m.get("cagr"), trades=int(m.get("n_trades", 0)), pf=m.get("profit_factor"),
                             win_rate=m.get("win_rate"), avg_r=m.get("avg_r"),
                             interest=m.get("interest_return"), ex_interest=m.get("total_return_ex_interest"),
                             calmar=(m["cagr"] / abs(m["max_drawdown"])) if m.get("max_drawdown", 0) < 0 else None,
                             vol=m.get("volatility"))
            for name in ("h1", "h2", "active"):
                r[name] = _seg(eq, trades, rf, *bounds[name])
            rows[i] = r
            curves[i] = (eq, rf)
            if n % 8 == 0 or n == len(cands):
                print(f"  {n}/{len(cands)} done, {time.time() - t0:.0f}s", flush=True)
                _save(stem, key, sample, syms, short, start, split, mid, end, rows, bench, curves, cands)
    _save(stem, key, sample, syms, short, start, split, mid, end, rows, bench, curves, cands)
    print(f"{key} sample {sample}: finished in {time.time() - t0:.0f}s", flush=True)


def _save(stem, key, sample, syms, short, start, split, mid, end, rows, bench, curves, cands):
    doc = dict(key=key, sample=sample, symbols=syms, short_history=short, start=str(start.date()),
               split=str(split.date()), mid=str(mid.date()), end=str(end.date()), grid=GRIDS[key],
               default={n: get_strategy(key).params[n] for n in GRIDS[key]}, live=LIVE.get(key),
               rows=[r for r in rows if r is not None], benchmarks=bench, n_candidates=len(cands),
               created=datetime.now(UTC).isoformat())
    stem.with_suffix(".json").write_text(json.dumps(doc, default=str, indent=1))
    with open(stem.with_suffix(".pkl"), "wb") as fh:
        pickle.dump({json.dumps(cands[i], sort_keys=True): v for i, v in curves.items()}, fh)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "run":
        run(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "A")
    elif cmd == "analyze":
        from research.optimizer_rerun_analyze import main as analyze  # noqa: F401

        analyze()
    else:
        raise SystemExit(__doc__)
