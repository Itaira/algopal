"""Leverage study (2026-09-19): how far does the regime-timed core go toward the user's 40%-a-year goal, and at what cost?

1. The timed core on SPY over its whole history (1993 →: 2000-02, 2008, 2020, 2022), against buy and hold.
2. The same rule on 2x and 3x exposure. Real leveraged ETFs only exist from 2006 (SSO, QLD), 2009 (UPRO) and 2010
   (TQQQ), so they miss 2000-02 (and the 3x funds miss 2008). A synthetic daily-reset 2x / 3x SPY and QQQ fills the gap:
   each day's open/high/low/close move is the index's times L, minus financing of the borrowed (L-1) at T-bills +
   SPREAD and the fund's expense ratio. The synthetic is checked against the real funds over their lives.
3. The timing signal is always read from the index (SPY or QQQ), not from the leveraged fund.
Same engine, slippage, commission and T-bill cash interest as every other study. Bars from the cache only.

    DATA_DIR=/path/to/copy uv run python -m research.leverage_study        # copy with 34 years backfilled
Output: reports/leverage_study.json and a printed summary.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from auto_invest.backtest import benchmark, cash
from auto_invest.backtest.engine import BacktestEngine
from auto_invest.config import get_settings
from auto_invest.risk.profile import RiskProfile
from auto_invest.store.repo import Repo
from auto_invest.strategies.registry import get_strategy
from research.optimizer_rerun import PinnedProvider

OUT = Path("reports/leverage_study.json")
NOW = datetime(2026, 9, 13, 12, 0, tzinfo=UTC)
YEARS = 34
SPREAD = 0.015          # financing cost of the borrowed part above T-bills (swap spread, roughly what the funds pay)
EXPENSE = 0.009         # leveraged ETF expense ratio
EPISODES = {"2000-02 bear": ("2000-03-24", "2002-10-09"), "2007-09 crisis": ("2007-10-09", "2009-03-09"),
            "2020 crash": ("2020-02-19", "2020-03-23"), "2022 bear": ("2022-01-03", "2022-10-12")}


def synthetic(index: pd.DataFrame, lev: float, rates: pd.Series) -> pd.DataFrame:
    """Daily-reset leveraged fund built from the index's bars (see the module docstring)."""
    rf = rates.reindex(index.index, method="ffill").fillna(0.0).to_numpy()
    days = np.r_[1, np.diff(index.index.asi8) / 86_400e9]                     # calendar days financed per bar
    drag = ((lev - 1) * (rf + SPREAD) + EXPENSE) * days / 365.0
    o, h, lo, c = (index[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close"))
    out = np.empty((len(index), 4))
    prev_idx, prev_syn = c[0], 100.0
    out[0] = [100.0 * o[0] / c[0], 100.0 * h[0] / c[0], 100.0 * lo[0] / c[0], 100.0]
    for i in range(1, len(index)):
        move = lambda px: max(prev_syn * (1 + lev * (px / prev_idx - 1)), 0.01)   # noqa: E731
        close = max(move(c[i]) - prev_syn * drag[i], 0.01)
        out[i] = [move(o[i]), max(move(h[i]), close), min(move(lo[i]), close), close]
        prev_idx, prev_syn = c[i], close
    df = pd.DataFrame(out, index=index.index, columns=["open", "high", "low", "close"])
    df["volume"] = index["volume"].to_numpy()
    return df


def stats(eq: pd.Series, rf: pd.Series | None, lo=None, hi=None) -> dict:
    e = eq if lo is None else eq[(eq.index >= lo) & (eq.index <= hi)]
    if len(e) < 3:
        return {}
    s = benchmark.summary(e, rf=rf)
    r = e.pct_change().dropna()
    yearly = e.groupby(e.index.year).last().pct_change().dropna()
    monthly = e.groupby([e.index.year, e.index.month]).last().pct_change().dropna()
    return dict(cagr=s["cagr"], total=s["total_return"], sharpe=s["sharpe"], max_dd=s["max_drawdown"],
                worst_day=float(r.min()), worst_month=float(monthly.min()) if len(monthly) else None,
                worst_year=float(yearly.min()) if len(yearly) else None,
                best_year=float(yearly.max()) if len(yearly) else None,
                years_40=float((yearly >= 0.40).mean()) if len(yearly) else None,
                years_neg=float((yearly < 0).mean()) if len(yearly) else None)


def run(strategy, bars: dict, cfg: dict):
    rep = BacktestEngine(strategy, bars, **cfg).run()
    return rep.equity, rep.trades, rep.rf


def timed(symbol: str, signal: str, **params):
    return get_strategy("regime_etf", symbols=[symbol], signal_symbol=signal, position_weight=1.0, **params)


def hold(symbol: str):
    return get_strategy("core_holding", symbols=[symbol], stop_pct=0.9)


def main() -> None:
    s = get_settings()
    prov = PinnedProvider(Repo.from_path(s.db_path), NOW)
    raw = prov.get_daily(["SPY", "QQQ", "SSO", "QLD", "UPRO", "TQQQ"], years=YEARS)
    rates = cash.tbill_rates(prov, YEARS + 1)
    bars = dict(raw)
    for idx_sym in ("SPY", "QQQ"):
        for lev in (2, 3):
            bars[f"{idx_sym}{lev}X"] = synthetic(raw[idx_sym], lev, rates)
    cfg = dict(profile=RiskProfile.from_name(s.risk_profile), slippage=s.slippage_pct,
               commission=s.commission_per_share, min_commission=s.min_commission, cash_yield=rates)
    out: dict = {"synthetic_check": {}, "runs": {}}

    # how close is the synthetic fund to the real one?
    print("Synthetic vs real leveraged ETF (buy and hold over the real fund's life):")
    for real, syn in (("SSO", "SPY2X"), ("UPRO", "SPY3X"), ("QLD", "QQQ2X"), ("TQQQ", "QQQ3X")):
        a, b = raw[real]["close"], bars[syn]["close"].reindex(raw[real].index)
        yrs = len(a) / 252
        ca, cb = (a.iloc[-1] / a.iloc[0]) ** (1 / yrs) - 1, (b.iloc[-1] / b.iloc[0]) ** (1 / yrs) - 1
        corr = float(a.pct_change().corr(b.pct_change()))
        out["synthetic_check"][real] = dict(real_cagr=float(ca), synthetic_cagr=float(cb), daily_corr=corr)
        print(f"  {real:5s} real CAGR {ca:6.1%}   synthetic {syn} {cb:6.1%}   daily return correlation {corr:.4f}")

    def report(name: str, strategy, symbols: list[str], since: str | None = None, start_at=None):
        use = {k: bars[k] for k in symbols}
        if since:
            use = {k: v[v.index >= pd.Timestamp(since, tz="UTC")] for k, v in use.items()}
        eq, trades, rf = run(strategy, use, cfg)
        start = start_at if start_at is not None else eq.index[min(260, len(eq) - 1)]
        row = dict(start=str(start.date()), all=stats(eq[eq.index >= start], rf), trades=int(len(trades)),
                   stops=int((trades["reason"] == "stop").sum()) if len(trades) else 0,
                   worst_trade=float(trades["ret"].min()) if len(trades) else None,
                   episodes={k: stats(eq, rf, pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC"))
                             for k, (a, b) in EPISODES.items()})
        out["runs"][name] = row
        m = row["all"]
        print(f"  {name:44s} CAGR {m['cagr']:6.1%}  Sharpe {m['sharpe']:4.2f}  maxDD {m['max_dd']:6.1%}  worst day "
              f"{m['worst_day']:6.1%}  worst yr {m['worst_year']:6.1%}  yrs>=40% {m['years_40']:4.0%}  trades {row['trades']}")

    print("\nS&P 500, full history (active from 1994):")
    report("SPY buy and hold", hold("SPY"), ["SPY"])
    report("SPY timed (the live core)", timed("SPY", "self"), ["SPY"])
    report("SPY timed, 3x ATR stop", timed("SPY", "self", stop_atr=3.0), ["SPY"])
    for lev in (2, 3):
        report(f"{lev}x SPY buy and hold (synthetic)", hold(f"SPY{lev}X"), [f"SPY{lev}X"])
        report(f"{lev}x SPY timed on SPY (synthetic)", timed(f"SPY{lev}X", "SPY"), [f"SPY{lev}X", "SPY"])
        report(f"{lev}x SPY timed, 3x ATR stop", timed(f"SPY{lev}X", "SPY", stop_atr=3.0), [f"SPY{lev}X", "SPY"])
    print("\nWhat the stop and the trail cost the SPY core (1994 on, then each half):")
    variants = {"live core (stop 2, trail 4, hurdle 4.5%)": {},
                "no trail": dict(trail_atr=50.0),
                "no trail, no stop": dict(trail_atr=50.0, stop_atr=20.0),
                "no trail, no stop, hurdle 0%": dict(trail_atr=50.0, stop_atr=20.0, tbill_annual=0.0),
                "200-day SMA only (no momentum hurdle)": dict(trail_atr=50.0, stop_atr=20.0, tbill_annual=-1.0)}
    halves = (("1994-02-01", "2009-12-31"), ("2010-01-01", "2026-12-31"))
    out["core_variants"] = {}
    for name, params in {"buy and hold": None, **variants}.items():
        eq, trades, rf = run(hold("SPY") if params is None else timed("SPY", "self", **params), {"SPY": bars["SPY"]}, cfg)
        full = stats(eq[eq.index >= eq.index[260]], rf)
        parts = [stats(eq, rf, pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC")) for a, b in halves]
        out["core_variants"][name] = dict(all=full, first_half=parts[0], second_half=parts[1], trades=int(len(trades)))
        print(f"  {name:44s} CAGR {full['cagr']:6.1%}  Sharpe {full['sharpe']:4.2f}  maxDD {full['max_dd']:6.1%}   "
              f"1994-2009 Sharpe {parts[0]['sharpe']:4.2f}   2010-2026 Sharpe {parts[1]['sharpe']:4.2f}   trades {len(trades)}")

    print("\nNasdaq-100, full history (active from 2000):")
    report("QQQ buy and hold", hold("QQQ"), ["QQQ"])
    report("QQQ timed on QQQ", timed("QQQ", "self"), ["QQQ"])
    for lev in (2, 3):
        report(f"{lev}x QQQ buy and hold (synthetic)", hold(f"QQQ{lev}X"), [f"QQQ{lev}X"])
        report(f"{lev}x QQQ timed on QQQ (synthetic)", timed(f"QQQ{lev}X", "QQQ"), [f"QQQ{lev}X", "QQQ"])
    print("\nReal leveraged ETFs over their own lives:")
    for real, idx_sym in (("SSO", "SPY"), ("UPRO", "SPY"), ("QLD", "QQQ"), ("TQQQ", "QQQ")):
        since = str(raw[real].index[0].date())
        report(f"{idx_sym} buy and hold since {since[:4]}", hold(idx_sym), [idx_sym], since)
        report(f"{real} buy and hold", hold(real), [real])
        # the index needs 253 bars before the fund's first bar for the signal, so give it its full history
        report(f"{real} timed on {idx_sym}", timed(real, idx_sym), [real, idx_sym], start_at=raw[real].index[260])

    print("\nBear markets and crashes (total return inside the episode):")
    names = ["SPY buy and hold", "SPY timed (the live core)", "2x SPY timed on SPY (synthetic)",
             "3x SPY buy and hold (synthetic)", "3x SPY timed on SPY (synthetic)", "3x QQQ timed on QQQ (synthetic)"]
    for ep in EPISODES:
        cells = "  ".join(f"{n.split(' (')[0][:22]:22s} {out['runs'][n]['episodes'][ep].get('total', float('nan')):7.1%}"
                          for n in names)
        print(f"  {ep:15s} {cells}")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(out, default=str))


if __name__ == "__main__":
    main()
