"""CLI: python -m auto_invest.backtest run --strategy rsi2_reversion [--years 5] [--provider yf|fake]
Writes reports/backtests/<strategy>.json and stores the result for the dashboard."""
from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import pandas as pd

from ..anomaly.veto import AnomalyVeto
from ..config import get_settings
from ..risk.protections import ProtectionConfig, Protections
from ..data.fake_provider import FakeProvider
from ..data.universe import load_universe, representative_sample
from ..risk.profile import RiskProfile
from ..store.repo import Repo
from ..strategies.registry import all_strategies, get_strategy
from . import benchmark, cash, monte_carlo, walk_forward
from .engine import BacktestEngine, default_window

log = logging.getLogger("backtest")


def regime_series(spy: pd.DataFrame) -> pd.Series:
    """The live orchestrator's risk-on flag (strategies/regime_etf.py): SPY above its 200-day SMA and its 12-month
    return above the T-bill hurdle. Before 2026-09-13 backtests used a 0% hurdle while the live engine used 4.5%."""
    from ..strategies.regime_etf import regime_series as live_regime

    return live_regime(spy)


def parse_params(text: str | None) -> dict:
    """--params "k=v,k2=v2" with numeric/bool coercion."""
    out: dict = {}
    for part in (text or "").split(","):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        v = v.strip()
        if v.lower() in ("true", "false"):
            out[k.strip()] = v.lower() == "true"
        else:
            try:
                out[k.strip()] = int(v) if v.lstrip("-").isdigit() else float(v)
            except ValueError:
                out[k.strip()] = v
    return out


def run_one(key: str, provider, repo: Repo, years: int, symbols: list[str] | None, profile: RiskProfile,
            out_dir: Path, walk: bool = True, interval: str | None = None, params: dict | None = None,
            tag: str = "", anomaly_veto: float | None = None, protections: str | None = None,
            intraday_days: int | None = None) -> dict:
    strat = get_strategy(key, **(params or {}))
    settings = get_settings()
    if symbols is None:
        uni = load_universe(get_settings().data_dir)
        symbols = representative_sample(strat.universe([u["symbol"] for u in uni]), 80)
    if strat.timeframe == "daily":
        bars = provider.get_daily(sorted(set(symbols) | {"SPY"}), years=years)
    else:
        iv = interval or strat.timeframe
        default_days = 7 if iv == "1m" else 59
        bars = provider.get_intraday(sorted(set(symbols) | {"SPY"}), interval=iv,
                                     days=intraday_days if intraday_days is not None else default_days)
    spy = bars.get("SPY")
    regime = regime_series(spy) if spy is not None and strat.timeframe == "daily" else None
    trade_bars = {s: df for s, df in bars.items() if s in symbols}
    rates = cash.cash_yield_for(provider, years if strat.timeframe == "daily" else 1, settings.cash_yield,
                                history=settings.cash_yield_history and not isinstance(provider, FakeProvider))
    veto = AnomalyVeto(anomaly_veto) if anomaly_veto is not None and strat.timeframe == "daily" else None
    pcfg = ProtectionConfig.from_spec(protections)
    prot = Protections(pcfg) if pcfg.active else None
    rep = BacktestEngine(strat, trade_bars, profile, regime=regime, slippage=settings.slippage_pct,
                         commission=settings.commission_per_share, min_commission=settings.min_commission,
                         entry_filter=veto, protections=prot, cash_yield=rates).run()
    payload = rep.to_dict()
    try:
        bar = None if strat.timeframe == "daily" else pd.Timedelta(minutes=int((interval or strat.timeframe).rstrip("m")))
        bench, curves = benchmark.for_backtest(rep.equity, provider, years if bar is None else 1, bar, rf=rep.rf)
        payload["benchmarks"] = bench
        payload["metrics"]["return_per_dd"] = bench["bot"]["return_per_dd"]
        payload["benchmark_equity"] = {k: rep.points(v) for k, v in curves.items()}
    except Exception as e:  # noqa: BLE001
        log.warning("%s: benchmarks unavailable: %s", key, e)
    if veto is not None:
        payload["anomaly_veto"] = veto.summary()
    if prot is not None:
        payload["protections"] = prot.summary()
    payload["monte_carlo"] = monte_carlo.trade_bootstrap(rep.trades["ret"].tolist() if len(rep.trades) else [])
    if walk and strat.timeframe == "daily" and len(rep.equity) > 252 * 4:
        folds = walk_forward.split(rep.equity.index)
        payload["walk_forward"] = [
            dict(test_start=str(rep.equity.index[te.start].date()), test_end=str(rep.equity.index[te.stop - 1].date()),
                 oos_return=float(rep.equity.iloc[te.stop - 1] / rep.equity.iloc[te.start] - 1))
            for _, te in folds if te.stop - 1 < len(rep.equity)]
    payload["note"] = (f"Universe is today's constituents (survivorship bias). Costs: {settings.slippage_pct:.2%} slippage "
                       f"+ ${settings.commission_per_share}/share (min ${settings.min_commission}). Idle cash earns "
                       f"interest ({cash.describe(rates)}; {rep.metrics['interest_earned']:,.0f} in total). "
                       f"Descriptive, not a forecast.")
    if strat.timeframe != "daily":
        trades = rep.trades
        if len(trades):
            days = pd.to_datetime(trades["closed"]).dt.date
            daily = trades.groupby(days)["pnl"].sum()
            payload["intraday"] = dict(sessions=int(daily.shape[0]), profitable_days=int((daily > 0).sum()),
                                       avg_day_pnl=float(daily.mean()), worst_day=float(daily.min()),
                                       best_day=float(daily.max()), trades_per_day=float(len(trades) / max(1, daily.shape[0])))
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"{key}{('__' + tag) if tag else ''}"
    (out_dir / f"{name}.json").write_text(json.dumps(payload, default=str))
    repo.save_backtest(name, payload)
    log.info("%s: %s", key, {k: round(v, 3) if isinstance(v, float) else v for k, v in rep.metrics.items()})
    return payload


def run_bias(provider, strategy: str = "all", n_dates: int = 60) -> dict:
    """Look-ahead and warm-up checks for the indicators and every daily strategy (see backtest/bias_check.py)."""
    from . import bias_check

    spy = provider.get_daily(["SPY"], years=5)["SPY"]
    report: dict = {"indicator_lookahead": bias_check.indicator_lookahead(spy),
                    "indicator_warmup_320": bias_check.indicator_warmup(spy, 320), "strategies": {}}
    bad = {k: v for k, v in report["indicator_lookahead"].items() if v > 0}
    log.info("indicator look-ahead: %s", bad or "none")
    log.info("indicator warm-up (320 bars vs full history), worst relative difference: %s",
             {k: f"{v:.1e}" for k, v in report["indicator_warmup_320"].items()})
    uni = load_universe(get_settings().data_dir)
    keys = list(all_strategies()) if strategy == "all" else [strategy]
    regime = regime_series(spy)
    for k in keys:
        strat = get_strategy(k)
        if strat.timeframe != "daily":
            continue
        syms = representative_sample(strat.universe([u["symbol"] for u in uni]), 40)
        bars = provider.get_daily(sorted(set(syms)), years=5)
        short = default_window(strat)                                # the backtest engine's sliding window
        r = bias_check.signal_warmup(strat, bars, short=short, long=504, n_dates=n_dates, regime=regime)
        report["strategies"][k] = r
        log.info("%s: signals differ on %d of %d dates (short %d vs long 504 bars; %d vs %d signals) %s", k,
                 r["dates_differ"], r["dates"], short, r["signals_short"], r["signals_long"], r["examples"][:1])
    Path("reports").mkdir(exist_ok=True)
    Path("reports/bias.json").write_text(json.dumps(report, default=str, indent=1))
    return report


def run_parity(provider, strategy: str = "all", n_symbols: int = 20, years: int = 3) -> dict:
    """Replay the live StrategyAgent over real daily bars and compare its trades with the backtester's
    (backtest/replay.py). Costs, cash yield and profile as in `run`, with the live-only guards neutral."""
    import time as _time
    from dataclasses import replace

    from .replay import LiveReplay, compare

    settings = get_settings()
    uni = [u["symbol"] for u in load_universe(settings.data_dir)]
    keys = [k for k in all_strategies() if get_strategy(k).timeframe == "daily"] if strategy == "all" else [strategy]
    profile = replace(RiskProfile.from_name(settings.risk_profile), kelly_cap=False, sentiment_veto=False)
    spy = provider.get_daily(["SPY"], years=years)["SPY"]
    regime = regime_series(spy)
    costs = dict(slippage=settings.slippage_pct, commission=settings.commission_per_share,
                 min_commission=settings.min_commission, cash_yield=settings.cash_yield)
    out = {}
    for k in keys:
        syms = representative_sample(get_strategy(k).universe(uni), n_symbols)
        bars = provider.get_daily(syms, years=years)
        t0 = _time.time()
        eng = BacktestEngine(get_strategy(k), bars, profile, regime=regime, **costs).run()
        rep = LiveReplay(get_strategy(k), bars, profile, regime=regime, **costs)
        live = rep.run()
        diffs = compare(eng.trades, live, eng.trades, rep.open_positions())
        n = int((eng.trades["reason"] != "end").sum()) if len(eng.trades) else 0
        out[k] = dict(trades=n, live_trades=len(live), differences=diffs, seconds=round(_time.time() - t0, 1))
        log.info("%s: %d backtest trades, %d live trades, %d differences (%.0fs)%s", k, n, len(live), len(diffs),
                 _time.time() - t0, "".join(f"\n  {d}" for d in diffs[:10]))
    Path("reports").mkdir(exist_ok=True)
    Path("reports/parity.json").write_text(json.dumps(out, default=str, indent=1))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="auto_invest.backtest")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--strategy", default="all")
    r.add_argument("--years", type=int, default=5)
    r.add_argument("--provider", choices=["yf", "fake", "massive"], default=None,
                   help="massive: 5-minute bars backed by the Massive backfill cache, falls back to yfinance "
                        "for anything not cached (see auto_invest.data.massive_backfill)")
    r.add_argument("--symbols", default=None, help="comma list; default = strategy universe (first 80)")
    r.add_argument("--profile", default=None)
    r.add_argument("--out", default="reports/backtests")
    r.add_argument("--interval", default=None, help="intraday bar size for 1m/5m strategies (1m: 7 days, 5m: 59 days)")
    r.add_argument("--days", type=int, default=None,
                   help="intraday history window in days (default 7 for 1m, 59 for 5m; use a large value, "
                        "e.g. 730, with --provider massive to use the full cached history)")
    r.add_argument("--params", default=None, help='strategy parameter overrides, e.g. "stop_mode=or_low,stop_atr_mult=1.0"')
    r.add_argument("--tag", default="", help="suffix for the report name when testing variants")
    r.add_argument("--protections", default=None,
                   help='freqtrade-style protections: presets cooldown, slguard, lowprofit, all (join with +), '
                        'or overrides like "cooldown_bars=3,lp_limit=4"')
    r.add_argument("--anomaly-veto", type=float, default=None,
                   help="skip entries whose stock's anomaly risk is at least this value (daily bots), e.g. 0.6")
    b = sub.add_parser("bias", help="look-ahead and warm-up bias checks (after freqtrade's analysis tools)")
    b.add_argument("--strategy", default="all")
    b.add_argument("--dates", type=int, default=60)
    pp = sub.add_parser("parity", help="replay the live agent over real bars and compare trades with the backtester")
    pp.add_argument("--strategy", default="all")
    pp.add_argument("--symbols", type=int, default=20, help="size of the representative sample")
    pp.add_argument("--years", type=int, default=3)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    repo = Repo.from_path(settings.db_path)
    prov_name = getattr(args, "provider", None) or settings.data_provider
    if prov_name == "fake":
        provider = FakeProvider()
    elif prov_name == "massive":
        from ..data.massive_provider import MassiveProvider

        provider = MassiveProvider(repo, settings.massive_api_key, base_url=settings.massive_base_url)
    else:
        from ..data.yfinance_provider import YFinanceProvider

        provider = YFinanceProvider(repo)
    if args.cmd == "bias":
        run_bias(provider, args.strategy, args.dates)
        return
    if args.cmd == "parity":
        run_parity(provider, args.strategy, args.symbols, args.years)
        return
    profile = RiskProfile.from_name(args.profile or settings.risk_profile)
    symbols = args.symbols.split(",") if args.symbols else None
    keys = list(all_strategies()) if args.strategy == "all" else [args.strategy]
    for k in keys:
        try:
            run_one(k, provider, repo, args.years, symbols, profile, Path(args.out), interval=args.interval,
                    params=parse_params(args.params), tag=args.tag, anomaly_veto=args.anomaly_veto,
                    protections=args.protections, intraday_days=args.days)
        except Exception as e:
            log.exception("backtest %s failed", k)


if __name__ == "__main__":
    main()
