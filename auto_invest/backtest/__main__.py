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
from ..data.fake_provider import FakeProvider
from ..data.universe import load_universe, representative_sample
from ..risk.profile import RiskProfile
from ..store.repo import Repo
from ..strategies.registry import all_strategies, get_strategy
from . import monte_carlo, walk_forward
from .engine import BacktestEngine

log = logging.getLogger("backtest")


def regime_series(spy: pd.DataFrame) -> pd.Series:
    from ..data.indicators import sma

    return (spy["close"] > sma(spy["close"], 200)) & (spy["close"].pct_change(252) > 0)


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
            tag: str = "", anomaly_veto: float | None = None) -> dict:
    strat = get_strategy(key, **(params or {}))
    settings = get_settings()
    if symbols is None:
        uni = load_universe(get_settings().data_dir)
        symbols = representative_sample(strat.universe([u["symbol"] for u in uni]), 80)
    if strat.timeframe == "daily":
        bars = provider.get_daily(sorted(set(symbols) | {"SPY"}), years=years)
    else:
        iv = interval or strat.timeframe
        bars = provider.get_intraday(sorted(set(symbols) | {"SPY"}), interval=iv, days=7 if iv == "1m" else 59)
    spy = bars.get("SPY")
    regime = regime_series(spy) if spy is not None and strat.timeframe == "daily" else None
    trade_bars = {s: df for s, df in bars.items() if s in symbols}
    veto = AnomalyVeto(anomaly_veto) if anomaly_veto is not None and strat.timeframe == "daily" else None
    rep = BacktestEngine(strat, trade_bars, profile, regime=regime, slippage=settings.slippage_pct,
                         commission=settings.commission_per_share, min_commission=settings.min_commission,
                         entry_filter=veto).run()
    payload = rep.to_dict()
    if veto is not None:
        payload["anomaly_veto"] = veto.summary()
    payload["monte_carlo"] = monte_carlo.trade_bootstrap(rep.trades["ret"].tolist() if len(rep.trades) else [])
    if walk and strat.timeframe == "daily" and len(rep.equity) > 252 * 4:
        folds = walk_forward.split(rep.equity.index)
        payload["walk_forward"] = [
            dict(test_start=str(rep.equity.index[te.start].date()), test_end=str(rep.equity.index[te.stop - 1].date()),
                 oos_return=float(rep.equity.iloc[te.stop - 1] / rep.equity.iloc[te.start] - 1))
            for _, te in folds if te.stop - 1 < len(rep.equity)]
    payload["note"] = (f"Universe is today's constituents (survivorship bias). Costs: {settings.slippage_pct:.2%} slippage "
                       f"+ ${settings.commission_per_share}/share (min ${settings.min_commission}). Descriptive, not a forecast.")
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


def main(argv=None):
    ap = argparse.ArgumentParser(prog="auto_invest.backtest")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--strategy", default="all")
    r.add_argument("--years", type=int, default=5)
    r.add_argument("--provider", choices=["yf", "fake"], default=None)
    r.add_argument("--symbols", default=None, help="comma list; default = strategy universe (first 80)")
    r.add_argument("--profile", default=None)
    r.add_argument("--out", default="reports/backtests")
    r.add_argument("--interval", default=None, help="intraday bar size for 1m/5m strategies (1m: 7 days, 5m: 59 days)")
    r.add_argument("--params", default=None, help='strategy parameter overrides, e.g. "stop_mode=or_low,stop_atr_mult=1.0"')
    r.add_argument("--tag", default="", help="suffix for the report name when testing variants")
    r.add_argument("--anomaly-veto", type=float, default=None,
                   help="skip entries whose stock's anomaly risk is at least this value (daily bots), e.g. 0.6")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    repo = Repo.from_path(settings.db_path)
    prov_name = args.provider or settings.data_provider
    if prov_name == "fake":
        provider = FakeProvider()
    else:
        from ..data.yfinance_provider import YFinanceProvider

        provider = YFinanceProvider(repo)
    profile = RiskProfile.from_name(args.profile or settings.risk_profile)
    symbols = args.symbols.split(",") if args.symbols else None
    keys = list(all_strategies()) if args.strategy == "all" else [args.strategy]
    for k in keys:
        try:
            run_one(k, provider, repo, args.years, symbols, profile, Path(args.out), interval=args.interval,
                    params=parse_params(args.params), tag=args.tag, anomaly_veto=args.anomaly_veto)
        except Exception as e:
            log.exception("backtest %s failed", k)


if __name__ == "__main__":
    main()
