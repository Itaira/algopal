"""Phase 1 capital allocation study for the daily bots (2026-09-15), a recommendation for the user to decide.

    uv run python research/allocation_study.py '{"xs_momentum": {...params...}, ...}'  [OUT.json]

Each bot is backtested alone on the whole account (research/optimizer_rerun.py window and samples). Live, a bot sizes
trades on total equity (1% risk per trade, 7.5% max per name) and its allocation only caps its open notional, so a
bot whose slice is at least its peak exposure trades exactly as in its backtest. The study therefore measures each
bot's exposure (open notional / equity), and models a portfolio of bots as the sum of their trading returns above
T-bills, each scaled by min(1, slice / p95 exposure), plus T-bill interest on the whole account. Not modelled: the
moderate profile's 10-position cap is global live (all bots share it), sector / correlation caps, the circuit breaker.

Weighting schemes (weights sum to 1, slices = weight x 90% budget, 10% cash reserve):
  need     each bot gets its p95 exposure (scaled down together if the total exceeds the budget)
  inv_vol  inverse volatility of each bot's return per unit of exposure (a fully invested sleeve)
  oos      out-of-sample Sharpe above T-bills on sample A (last 30%), negative -> 0
  suggested  slices given as the third argument, used as they are:
    uv run python research/allocation_study.py '{...settings...}' OUT.json '{"xs_momentum": 0.25, ...}'
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from auto_invest.backtest import benchmark, optimize
from auto_invest.config import get_settings
from auto_invest.risk.profile import RiskProfile
from auto_invest.store.repo import Repo
from auto_invest.strategies.registry import get_strategy
from research.optimizer_rerun import PinnedProvider, YEARS, samples

BUDGET = 0.90


def exposure(trades: pd.DataFrame, equity: pd.Series, bars: dict) -> pd.Series:
    """Open notional marked at each day's close / equity."""
    out = pd.Series(0.0, index=equity.index)
    if not len(trades):
        return out
    for t in trades.itertuples():
        px = bars[t.symbol]["close"]
        span = px[(px.index >= t.opened) & (px.index < t.closed)]
        out.loc[span.index] += t.qty * span.to_numpy()
    return out / equity


def run_bot(key: str, params: dict, sample: str) -> dict | None:
    s = get_settings()
    prov = PinnedProvider(Repo.from_path(s.db_path))
    a, b = samples(key)
    syms = a if sample == "A" else b
    if not syms:
        return None
    data = optimize.prepare(key, prov, syms, YEARS, s.cash_yield, s.cash_yield_history)
    from auto_invest.backtest.engine import BacktestEngine

    rep = BacktestEngine(get_strategy(key, **params), data["bars"], RiskProfile.from_name(s.risk_profile),
                         regime=data["regime"], slippage=s.slippage_pct, commission=s.commission_per_share,
                         min_commission=s.min_commission, cash_yield=data["cash_yield"]).run()
    exp = exposure(rep.trades, rep.equity, data["bars"])
    oos = optimize.split_metrics(rep.equity, rep.trades, data["split"], rep.rf)["oos"]
    return dict(equity=rep.equity, rf=rep.rf, exposure=exp, start=data["start"], split=data["split"],
                oos_sharpe=oos["sharpe"], sharpe=rep.metrics["sharpe"])


def portfolio(streams: dict, scale: dict, rf: pd.Series) -> pd.Series:
    """Account equity of the sum of the bots' trading returns above T-bills (scaled) plus T-bill interest."""
    idx = rf.index
    x = sum(scale[k] * (v["equity"].pct_change().reindex(idx).fillna(0.0) - rf) for k, v in streams.items())
    return 100_000.0 * (1 + x + rf).cumprod()


def main(settings: dict, out: Path, custom: dict | None = None) -> None:
    jobs = [(k, p, smp) for k, p in settings.items() for smp in ("A", "B")]
    with ProcessPoolExecutor(max_workers=4) as pool:
        res = dict(zip([(k, smp) for k, _, smp in jobs], pool.map(run_bot, *zip(*jobs))))
    s = get_settings()
    prov = PinnedProvider(Repo.from_path(s.db_path))
    bars = prov.get_daily(["SPY", "AGG"], years=10)
    report: dict = {"bots": {}, "portfolios": {}}
    for smp in ("A", "B"):
        streams = {k: (res[(k, smp)] or res[(k, "A")]) for k in settings}   # regime_etf: SPY/QQQ on both samples
        ref = streams[next(iter(streams))]
        rf = ref["rf"].reindex(ref["equity"].index).fillna(0.0)
        start = max(v["start"] for v in streams.values())       # every bot past its warm-up
        act = rf.index >= start
        stats = {}
        for k, v in streams.items():
            e = v["exposure"].reindex(rf.index).fillna(0.0)
            x = v["equity"].pct_change().reindex(rf.index).fillna(0.0) - rf
            used = e[act]
            need = float(np.quantile(used, 0.95)) if len(used) else 0.0
            mean_e = float(used.mean())
            sleeve_vol = float(x[act].std() * np.sqrt(252) / max(mean_e, 1e-6))
            stats[k] = dict(mean_exposure=mean_e, p95_exposure=need, max_exposure=float(used.max()),
                            vol=float(x[act].std() * np.sqrt(252)), sleeve_vol=sleeve_vol, sharpe=v["sharpe"],
                            oos_sharpe=v["oos_sharpe"])
        xs = pd.DataFrame({k: v["equity"].pct_change().reindex(rf.index).fillna(0.0) - rf
                           for k, v in streams.items()})[act]
        spy_x = bars["SPY"]["close"].reindex(rf.index).ffill().pct_change().fillna(0.0)[act] - rf[act]
        corr = xs.corr().round(2)
        for k in stats:
            stats[k]["corr_spy"] = float(np.corrcoef(xs[k], spy_x)[0, 1])
        report["bots"][smp] = stats
        report[f"corr_{smp}"] = corr.to_dict()
        schemes = {
            "need": {k: stats[k]["p95_exposure"] for k in stats},
            "inv_vol": {k: 1 / stats[k]["sleeve_vol"] if stats[k]["sleeve_vol"] > 0 else 0 for k in stats},
            "oos": {k: max(0.0, res[(k, "A")]["oos_sharpe"] or 0.0) for k in stats},
        }
        if custom:
            schemes["suggested"] = custom
        report["portfolios"][smp] = {}
        for name, raw in schemes.items():
            tot = sum(raw.values())
            if name == "suggested":
                slices = dict(raw)
            elif name == "need":
                slices = {k: v * min(1.0, BUDGET / tot) for k, v in raw.items()}
            else:
                slices = {k: BUDGET * v / tot for k, v in raw.items()}
            scale = {k: min(1.0, slices[k] / stats[k]["p95_exposure"]) if stats[k]["p95_exposure"] > 0 else 0.0
                     for k in stats}
            eq = portfolio(streams, scale, rf)
            gross = sum(scale[k] * streams[k]["exposure"].reindex(rf.index).fillna(0.0) for k in stats)
            curves = {"spy": benchmark.buy_and_hold(bars["SPY"]["close"], eq.index, 100_000.0),
                      "sixty_forty": benchmark.sixty_forty(bars["SPY"]["close"], bars["AGG"]["close"], eq.index,
                                                           100_000.0)}
            cmp_full = benchmark.compare(eq, curves, rf=rf)
            e_act = eq[act]
            cmp_act = benchmark.compare(e_act, {k: v[act] for k, v in curves.items()}, rf=rf)
            report["portfolios"][smp][name] = dict(slices=slices, scale=scale, full=cmp_full, active=cmp_act,
                                                   gross_p95=float(np.quantile(gross[act], 0.95)),
                                                   gross_max=float(gross[act].max()))
    out.write_text(json.dumps(report, default=str, indent=1))
    for smp in ("A", "B"):
        print(f"\n== sample {smp}")
        for k, v in report["bots"][smp].items():
            print(f"  {k:18s} exposure mean {v['mean_exposure']:.0%} p95 {v['p95_exposure']:.0%} max "
                  f"{v['max_exposure']:.0%} | vol {v['vol']:.1%} sleeve vol {v['sleeve_vol']:.1%} | Sharpe "
                  f"{v['sharpe']:.2f} OOS {v['oos_sharpe']:.2f} | corr SPY {v['corr_spy']:.2f}")
        print(pd.DataFrame(report[f"corr_{smp}"]).to_string())
        for name, p in report["portfolios"][smp].items():
            f, a = p["full"], p["active"]
            print(f"  [{name}] slices " + ", ".join(f"{k} {v:.0%}" for k, v in p["slices"].items())
                  + f" (sum {sum(p['slices'].values()):.0%}); gross p95 {p['gross_p95']:.0%} max {p['gross_max']:.0%}")
            print(f"     full: ret {f['bot']['total_return']:+.1%} Sharpe {f['bot']['sharpe']:.2f} DD "
                  f"{f['bot']['max_drawdown']:.1%} ret/DD {f['bot']['return_per_dd'] or 0:.2f} | SPY "
                  f"{f['spy']['total_return']:+.1%} {f['spy']['sharpe']:.2f} | 60/40 {f['sixty_forty']['total_return']:+.1%} "
                  f"{f['sixty_forty']['sharpe']:.2f}")
            print(f"     active: ret {a['bot']['total_return']:+.1%} Sharpe {a['bot']['sharpe']:.2f} DD "
                  f"{a['bot']['max_drawdown']:.1%} | SPY {a['spy']['total_return']:+.1%} {a['spy']['sharpe']:.2f} DD "
                  f"{a['spy']['max_drawdown']:.1%} | 60/40 {a['sixty_forty']['total_return']:+.1%} "
                  f"{a['sixty_forty']['sharpe']:.2f}")


if __name__ == "__main__":
    main(json.loads(sys.argv[1]), Path(sys.argv[2] if len(sys.argv) > 2 else "reports/optimizer_rerun/allocation.json"),
         json.loads(sys.argv[3]) if len(sys.argv) > 3 else None)
