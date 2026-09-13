"""One-time (resumable) backfill of ~2 years of 5-minute bars from Massive for the intraday universe.

Usage:
    uv run python -m auto_invest.data.massive_backfill [--years 2] [--symbols A,B,C] [--report path.json]

Symbol set defaults to the union of each of the 6 intraday strategies' `representative_sample(universe, 80)`
(the same sampling `auto_invest.backtest` uses), plus SPY. Free plan is 5 requests/minute and ~2 requests per
symbol, so ~80 symbols takes about 35 minutes; safe to interrupt and rerun (see MassiveProvider.backfill).
"""
from __future__ import annotations

import argparse
import json
import logging
import time
from pathlib import Path

from ..config import get_settings
from ..store.repo import Repo
from ..strategies.registry import get_strategy
from .massive_provider import MassiveProvider
from .universe import load_universe, representative_sample

log = logging.getLogger("massive_backfill")

INTRADAY_STRATEGIES = [
    "orb_v2", "noise_band_momentum", "last30_momentum", "gap_fill", "vwap_pullback", "intraday_reversal",
]


def intraday_symbols(data_dir) -> list[str]:
    """The exact symbol set the 6 intraday bots' backtests will request (see auto_invest.backtest.run_one)."""
    uni = load_universe(data_dir)
    all_syms = [u["symbol"] for u in uni]
    out: set[str] = set()
    for key in INTRADAY_STRATEGIES:
        strat = get_strategy(key)
        out |= set(representative_sample(strat.universe(all_syms), 80))
    out.add("SPY")
    return sorted(out)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="auto_invest.data.massive_backfill")
    ap.add_argument("--years", type=float, default=2.0)
    ap.add_argument("--symbols", default=None, help="comma list; default = the 6 intraday bots' universe")
    ap.add_argument("--report", default="reports/massive_backfill.json")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    settings = get_settings()
    if not settings.massive_api_key:
        raise SystemExit("MASSIVE_API_KEY is not set (.env)")
    repo = Repo.from_path(settings.db_path)
    symbols = args.symbols.split(",") if args.symbols else intraday_symbols(settings.data_dir)
    log.info("backfilling %d symbols, %.1f years: %s", len(symbols), args.years, symbols)

    provider = MassiveProvider(repo, settings.massive_api_key, base_url=settings.massive_base_url)
    t0 = time.time()
    stats = provider.backfill(symbols, years=args.years)
    elapsed = time.time() - t0

    out_path = Path(args.report)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(stats, indent=1, default=str))
    total_rows = sum(v["rows_written"] for v in stats.values())
    fetched = sum(1 for v in stats.values() if not v["skipped"])
    sessions = {v["sessions"] for v in stats.values()}
    log.info("done in %.0fs: %d symbols (%d fetched, %d already covered), %d rows written, sessions range %s-%s, "
              "report at %s", elapsed, len(symbols), fetched, len(symbols) - fetched, total_rows,
              min(sessions, default=0), max(sessions, default=0), out_path)


if __name__ == "__main__":
    main()
