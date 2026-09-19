"""Drawdown study (2026-09-19): which ways of cutting drawdown and raising return hold up, under the user's -30% limit?

Index-level rules on the longest history available, vectorized (one weight per asset per day), with the same cost
ideas as the engine: a weight decided on the close of day t is held from the close of day t+1 (one full day of
lag, slightly more conservative than the engine's next-open fill), 0.05% slippage on turnover, idle cash earns T-bills,
exposure above 100% pays T-bills + 1.5% on the borrowed part plus a 0.9% fund fee (what a 2x ETF blend costs).

Families (each is a documented technique, tested at its textbook setting and at neighbours, never tuned to a peak):
  trend      200-day SMA, daily / monthly check / +-2% band; 12-month momentum vs T-bills; both (our regime rule)
  ensemble   average of 9 trend signals (SMA 100/150/200/250/300, momentum 6/9/12 months, 50/200 cross): fractional
  voltarget  exposure = target volatility / recent realized volatility, capped (Moreira-Muir volatility management)
  ddcontrol  exposure cut linearly as the account's own drawdown deepens (a watchdog rule)
  riskoff    Treasuries (IEF) instead of T-bills while out of stocks
  multi      the ensemble on stocks, bonds, gold, international, real estate, commodities, inverse-volatility weighted
Selection: nothing is picked on the full sample. A family must help in BOTH halves (1994-2009, 2010-2026) to count.

    DATA_DIR=/path/to/copy uv run python -m research.drawdown_study
Output: reports/drawdown_study.json and a printed summary.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from auto_invest.backtest import cash
from auto_invest.config import get_settings
from auto_invest.store.repo import Repo
from research.optimizer_rerun import PinnedProvider

OUT = Path("reports/drawdown_study.json")
NOW = datetime(2026, 9, 13, 12, 0, tzinfo=UTC)
SLIP, SPREAD, FUND_FEE = 0.0005, 0.015, 0.009
HALVES = {"all": ("1994-02-01", "2026-12-31"), "h1": ("1994-02-01", "2009-12-31"), "h2": ("2010-01-01", "2026-12-31")}


# ---------------------------------------------------------------- signals (all use data up to and including day t)
def month_start(idx: pd.DatetimeIndex) -> pd.Series:
    m = pd.Series(idx.month, index=idx)
    return m != m.shift(1)


def hold_monthly(sig: pd.Series) -> pd.Series:
    """Evaluate a signal only on the first bar of each month and hold it in between."""
    return sig.where(month_start(sig.index)).ffill().fillna(0.0)


def sma_sig(px: pd.Series, n: int = 200) -> pd.Series:
    return (px > px.rolling(n).mean()).astype(float)


def band_sig(px: pd.Series, n: int = 200, band: float = 0.02) -> pd.Series:
    sma = px.rolling(n).mean()
    state = pd.Series(np.nan, index=px.index)
    state[px > sma * (1 + band)] = 1.0
    state[px < sma * (1 - band)] = 0.0
    return state.ffill().fillna(0.0)


def mom_sig(px: pd.Series, rf_annual: pd.Series, n: int = 252) -> pd.Series:
    return ((px / px.shift(n) - 1) > rf_annual * n / 252).astype(float)


def ensemble_sig(px: pd.Series, rf_annual: pd.Series) -> pd.Series:
    parts = [sma_sig(px, n) for n in (100, 150, 200, 250, 300)]
    parts += [mom_sig(px, rf_annual, n) for n in (126, 189, 252)]
    parts.append((px.rolling(50).mean() > px.rolling(200).mean()).astype(float))
    return pd.concat(parts, axis=1).mean(axis=1)


def vol_scale(ret: pd.Series, target: float, cap: float, n: int = 20) -> pd.Series:
    vol = ret.rolling(n).std() * np.sqrt(252)
    return (target / vol).clip(upper=cap).fillna(0.0)


# ---------------------------------------------------------------- portfolio arithmetic
def run(weights: pd.DataFrame, rets: pd.DataFrame, rf_daily: pd.Series, dd_control: float | None = None,
        rebalance_band: float = 0.0) -> pd.Series:
    """Daily account returns. `weights` are decided on the close of day t (columns = assets, may sum above 1)."""
    w = weights.shift(2).fillna(0.0)                       # decided at t, held from the close of t+1
    if rebalance_band:                                     # only trade when the target moved by more than the band
        held = w.copy()
        last = held.iloc[0].copy()
        for i in range(1, len(held)):
            tgt = w.iloc[i]
            if (tgt - last).abs().sum() > rebalance_band or ((tgt == 0) & (last != 0)).any():
                last = tgt.copy()
            held.iloc[i] = last
        w = held
    out = np.zeros(len(w))
    eq, peak = 1.0, 1.0
    wv, rv, rfv = w.to_numpy(), rets.reindex(w.index).fillna(0.0).to_numpy(), rf_daily.reindex(w.index).fillna(0.0).to_numpy()
    prev = np.zeros(wv.shape[1])
    for i in range(len(w)):
        k = 1.0 if dd_control is None else max(0.0, 1.0 - (1.0 - eq / peak) / dd_control)
        cur = wv[i] * k
        gross = cur.sum()
        r = (cur * rv[i]).sum() + (1.0 - min(gross, 1.0)) * rfv[i]
        r -= max(gross - 1.0, 0.0) * (rfv[i] + (SPREAD + FUND_FEE) / 252)
        r -= np.abs(cur - prev).sum() * SLIP
        out[i] = r
        eq *= 1 + r
        peak = max(peak, eq)
        prev = cur
    return pd.Series(out, index=w.index)


def stats(r: pd.Series, rf_daily: pd.Series, lo: str, hi: str) -> dict:
    r = r[lo:hi]
    if len(r) < 252:
        return {}
    eq = (1 + r).cumprod()
    ex = r - rf_daily.reindex(r.index).fillna(0.0)
    dd = eq / eq.cummax() - 1
    under = (dd < 0).astype(int)
    longest = int(under.groupby((under == 0).cumsum()).sum().max())
    yearly = eq.groupby(eq.index.year).last().pct_change().dropna()
    return dict(cagr=float(eq.iloc[-1] ** (252 / len(r)) - 1), sharpe=float(ex.mean() / ex.std() * np.sqrt(252)),
                max_dd=float(dd.min()), worst_year=float(yearly.min()) if len(yearly) else None,
                underwater_years=round(longest / 252, 1))


def line(name: str, res: dict) -> str:
    a, h1, h2 = res.get("all", {}), res.get("h1", {}), res.get("h2", {})
    if not a:
        return f"  {name:50s} (not enough history)"
    h = lambda d: f"{d['cagr']:5.1%}/{d['sharpe']:4.2f}/{d['max_dd']:4.0%}" if d else "      n/a      "   # noqa: E731
    flag = "  OK" if a["max_dd"] >= -0.25 else ("  ok30" if a["max_dd"] >= -0.30 else "")
    return (f"  {name:50s} CAGR {a['cagr']:5.1%}  Sharpe {a['sharpe']:4.2f}  maxDD {a['max_dd']:5.0%}  worst yr "
            f"{a['worst_year']:5.0%}  underwater {a['underwater_years']:4.1f}y | {h(h1)} | {h(h2)}{flag}")


def main() -> None:
    s = get_settings()
    prov = PinnedProvider(Repo.from_path(s.db_path), NOW)
    syms = ["SPY", "QQQ", "EFA", "IWM", "IEF", "TLT", "GLD", "VNQ", "DBC"]
    bars = prov.get_daily(syms, years=34)
    px = pd.DataFrame({k: v["close"] for k, v in bars.items()})
    px.index = pd.DatetimeIndex(px.index)
    rets = px.pct_change()
    rf_annual = cash.tbill_rates(prov, 35).reindex(px.index, method="ffill").fillna(0.0)
    rf_daily = rf_annual / 252
    spy, r_spy = px["SPY"], rets["SPY"]
    results: dict = {}

    def add(name: str, weights, dd_control=None, band=0.0, halves=HALVES):
        w = weights.to_frame("SPY") if isinstance(weights, pd.Series) else weights
        r = run(w, rets[w.columns], rf_daily, dd_control, band)
        results[name] = {k: stats(r, rf_daily, lo, hi) for k, (lo, hi) in halves.items()}
        print(line(name, results[name]))
        return r

    one = pd.Series(1.0, index=px.index)
    print("SPY, 1994 -> 2026-09.  columns after the bar: CAGR/Sharpe/maxDD for 1994-2009 | 2010-2026.  OK = maxDD within -25%\n")
    print("Baselines and single trend rules:")
    add("buy and hold", one)
    regime = (sma_sig(spy) * mom_sig(spy, rf_annual))
    add("our regime rule (SMA200 and 12m momentum), daily", regime)
    add("SMA200, checked daily", sma_sig(spy))
    add("SMA200, checked monthly (Faber)", hold_monthly(sma_sig(spy)))
    add("SMA200 with a 2% band", band_sig(spy, 200, 0.02))
    add("SMA200 with a 4% band", band_sig(spy, 200, 0.04))
    add("12-month momentum vs T-bills, monthly", hold_monthly(mom_sig(spy, rf_annual)))
    add("50/200 cross", (spy.rolling(50).mean() > spy.rolling(200).mean()).astype(float))
    print("\nEnsemble of 9 trend signals (fractional exposure):")
    ens = ensemble_sig(spy, rf_annual)
    add("ensemble, daily", ens, band=0.10)
    add("ensemble, monthly", hold_monthly(ens))
    print("\nVolatility targeting on buy and hold (no trend rule):")
    for tgt in (0.10, 0.12, 0.15):
        for cap in (1.0, 1.5, 2.0):
            add(f"vol target {tgt:.0%}, cap {cap:.1f}x", vol_scale(r_spy, tgt, cap), band=0.10)
    print("\nTrend and volatility targeting together:")
    for label, sig in (("SMA200 2% band", band_sig(spy, 200, 0.02)), ("ensemble", ens)):
        for tgt in (0.12, 0.15, 0.20):
            for cap in (1.0, 1.5, 2.0):
                add(f"{label} x vol target {tgt:.0%}, cap {cap:.1f}x", sig * vol_scale(r_spy, tgt, cap), band=0.10)
    print("\nVolatility window robustness (ensemble x vol target 15%, cap 1.5x):")
    for n in (10, 20, 40, 60):
        add(f"  realized-vol window {n} days", ens * vol_scale(r_spy, 0.15, 1.5, n), band=0.10)
    print("\nAccount-level drawdown control (exposure falls to zero as the account's own drawdown nears the limit):")
    add("buy and hold + drawdown control 25%", one, dd_control=0.25)
    add("ensemble x vol 15% cap 1.5x + drawdown control 25%", ens * vol_scale(r_spy, 0.15, 1.5), dd_control=0.25, band=0.10)
    add("ensemble x vol 15% cap 2.0x + drawdown control 25%", ens * vol_scale(r_spy, 0.15, 2.0), dd_control=0.25, band=0.10)

    later = {"all": ("2003-09-01", "2026-12-31"), "h1": ("2003-09-01", "2014-12-31"), "h2": ("2015-01-01", "2026-12-31")}
    print("\nFrom 2003-09 (bond ETFs exist).  halves: 2003-2014 | 2015-2026")
    add("buy and hold SPY", one, halves=later)
    add("60/40 SPY/IEF, held", pd.DataFrame({"SPY": 0.6 * one, "IEF": 0.4 * one}), halves=later)
    base = ens * vol_scale(r_spy, 0.15, 1.5)
    add("ensemble x vol 15% cap 1.5x (cash when out)", base, band=0.10, halves=later)
    add("same, IEF instead of cash when out", pd.DataFrame({"SPY": base, "IEF": (1 - base).clip(lower=0)}), band=0.10,
        halves=later)
    late2 = {"all": ("2007-03-01", "2026-12-31"), "h1": ("2007-03-01", "2016-12-31"), "h2": ("2017-01-01", "2026-12-31")}
    print("\nMulti-asset trend from 2007-03 (all 8 ETFs exist).  halves: 2007-2016 | 2017-2026")
    add("buy and hold SPY", one, halves=late2)
    assets = ["SPY", "EFA", "IWM", "IEF", "TLT", "GLD", "VNQ", "DBC"]
    sig = pd.DataFrame({a: ensemble_sig(px[a], rf_annual) for a in assets})
    inv = 1.0 / (rets[assets].rolling(60).std() * np.sqrt(252))
    raw = sig * inv
    wts = raw.div(inv.sum(axis=1), axis=0)                 # an asset out of trend leaves its share in cash
    for tgt, cap in ((0.10, 1.5), (0.12, 2.0), (0.15, 2.0)):
        pv = (wts * rets[assets]).sum(axis=1).rolling(60).std() * np.sqrt(252)
        k = (tgt / pv).clip(upper=cap / wts.sum(axis=1).clip(lower=1e-9)).fillna(0.0)
        add(f"8-asset trend, inverse-vol, vol target {tgt:.0%}, cap {cap:.1f}x", hold_monthly_df(wts.mul(k, axis=0)),
            halves=late2)
    add("SPY ensemble x vol 15% cap 1.5x (same dates)", base, band=0.10, halves=late2)
    print("\nNasdaq-100 from 2000-03 (includes the -83% bear).  halves: 2000-2012 | 2013-2026")
    qh = {"all": ("2000-03-10", "2026-12-31"), "h1": ("2000-03-10", "2012-12-31"), "h2": ("2013-01-01", "2026-12-31")}
    add("buy and hold QQQ", pd.Series(1.0, index=px.index).to_frame("QQQ"), halves=qh)
    qens = ensemble_sig(px["QQQ"], rf_annual)
    for tgt, cap in ((0.15, 1.5), (0.20, 1.5), (0.20, 2.0)):
        add(f"QQQ ensemble x vol target {tgt:.0%}, cap {cap:.1f}x", (qens * vol_scale(rets["QQQ"], tgt, cap)).to_frame("QQQ"),
            band=0.10, halves=qh)
    half = 0.5 * ens * vol_scale(r_spy, 0.15, 1.5)
    add("50/50 SPY and QQQ, each ensemble x vol 15% cap 1.5x",
        pd.DataFrame({"SPY": half, "QQQ": 0.5 * qens * vol_scale(rets["QQQ"], 0.15, 1.5)}), band=0.10, halves=qh)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(results, default=str))


def hold_monthly_df(w: pd.DataFrame) -> pd.DataFrame:
    return w.where(month_start(w.index), other=np.nan).ffill().fillna(0.0)


if __name__ == "__main__":
    main()
