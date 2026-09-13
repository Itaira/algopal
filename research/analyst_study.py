"""Event study: do analyst rating changes (Yahoo `upgrades_downgrades`) predict excess returns over SPY?

    uv run python research/analyst_fetch.py all        # once: caches ratings, splits, bars (polite, resumable)
    uv run python research/analyst_study.py OUTDIR     # offline: reads only the caches, writes OUTDIR/report.txt

Method (same as research/event_study.py):
- Rating date = the calendar date of Yahoo's GradeDate as recorded (UTC; no timezone shift, so a note stamped late
  in the US evening falls on the next date, never an earlier one). Entry = the open of the first trading day strictly
  AFTER the rating date, so a pre-market note is entered a day late (conservative) and nothing uses future data.
- Excess return x_h = stock close h trading days later / entry open - 1, minus SPY over the same span; h = 1, 5, 20.
- Lift l_h = x_h minus the mean x_h of all universe stocks on the same date (today's S&P 500 members beat SPY on any
  random day: survivorship). m_h = x_h minus the mean of universe stocks in the same past-20-day-return quintile on
  that date (so short-term momentum/reversal can't pass for an analyst effect).
- Unit = stock-day per category (15 price-target raises on one stock after earnings count once); means are
  date-weighted (mean of per-date means); t-statistics clustered by date (t of the date means); t_nw = Newey-West on
  the date means with h lags, which also accounts for overlapping 5/20-day windows.
- Net = gross excess minus a round trip at the platform's costs: 0.05% slippage per side plus max($1, $0.005/share)
  per side on a $10,000 position, at the actual (unadjusted) share price.
- Price-target size = (new target - old target) / actual share price at the last close on/before the rating date
  (known at entry). Prices from yfinance are dividend-adjusted, so the actual price is rebuilt from the
  split-adjusted-only close.
- "Star" firms: every January, score firms on their past directional calls (upgrade, positive initiation, target
  raise = +1; downgrade, negative initiation, target cut = -1), using only calls whose 20-day window closed before
  that January, with at least NMIN calls; test the following year's calls of the top and bottom quintile out of
  sample. v1 score = mean signed 20-day excess vs SPY; v2 = mean lift after positive calls minus after negative calls.
- Samples: A = representative_sample(universe, 80) (seed 13), B = seed 29 on the rest, R = the rest of today's S&P 500
  (survivorship bias: all are today's members). Periods 2012-16, 2017-20, 2021+.
Result and plain-language write-up: docs/analyst-ratings.md (no edge). The pickles read here are this project's own local caches (trusted)."""
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from analyst_fetch import RAW, samples

from auto_invest.config import get_settings
from auto_invest.store.repo import Repo

H = (1, 5, 20)
POSITION, SLIP, COMM, MINC = 10_000.0, 0.0005, 0.005, 1.0
NMIN = 30
PERIODS = [(2012, 2016, "2012-16"), (2017, 2020, "2017-20"), (2021, 2026, "2021+")]
POS = {"buy", "strong buy", "overweight", "outperform", "positive", "market outperform", "sector outperform",
       "accumulate", "top pick", "outperformer", "long-term buy", "conviction buy", "above average", "add",
       "speculative buy", "trading buy"}
NEU = {"neutral", "hold", "equal-weight", "market perform", "sector perform", "in-line", "peer perform",
       "sector weight", "perform", "mixed", "fair value", "average", "market weight", "equal weight"}
NEG = {"sell", "underweight", "underperform", "reduce", "negative", "market underperform", "underperformer",
       "sector underperform", "strong sell"}
ALIAS = {"cowen & co.": "td cowen", "suntrust robinson humphrey": "truist securities", "isi group": "evercore isi group",
         "bofa securities": "b of a securities", "bank of america": "b of a securities", "leerink swann": "svb leerink",
         "jp morgan": "jpmorgan", "j.p. morgan": "jpmorgan"}


def gscore(g) -> float:
    g = str(g or "").strip().lower()
    return 1.0 if g in POS else -1.0 if g in NEG else 0.0 if g in NEU else np.nan


def load_events(syms: list[str]) -> pd.DataFrame:
    fr = []
    for s in syms:
        f = RAW / f"{s}.pkl"
        if not f.exists():
            continue
        ud = pickle.loads(f.read_bytes())["ud"]
        if ud is None or ud.empty:
            continue
        d = ud.reset_index().rename(columns={"GradeDate": "ts", "Firm": "firm", "ToGrade": "to", "FromGrade": "frm",
                                             "Action": "action", "priceTargetAction": "pta",
                                             "currentPriceTarget": "cur", "priorPriceTarget": "prior"})
        d["sym"] = s
        fr.append(d)
    ev = pd.concat(fr, ignore_index=True)
    ev["ts"] = pd.to_datetime(ev["ts"])
    ev = ev.drop_duplicates(["sym", "ts", "firm", "to", "frm", "action", "cur", "prior"])
    ev["date"] = ev["ts"].dt.normalize()
    ev["firm_n"] = ev["firm"].str.strip().str.lower().replace(ALIAS)
    ev["g_to"], ev["g_from"] = ev["to"].map(gscore), ev["frm"].map(gscore)
    for c in ("cur", "prior"):
        ev[c] = pd.to_numeric(ev[c], errors="coerce").fillna(0.0)
    return ev


def split_factor(splits: pd.Series, dates: np.ndarray) -> np.ndarray:
    """Multiply split-adjusted prices by this to get the price actually quoted on each date."""
    f = np.ones(len(dates))
    if splits is None or len(splits) == 0:
        return f
    sd = pd.DatetimeIndex(splits.index).tz_localize(None).normalize().values if splits.index.tz is not None \
        else pd.DatetimeIndex(splits.index).normalize().values
    for d, r in zip(sd, splits.values):
        if r and r > 0:
            f[dates < d] *= float(r)
    return f


def event_returns(ev: pd.DataFrame, bars: pd.DataFrame, spy: pd.DataFrame, cl_unadj: pd.Series | None,
                  splits: pd.Series | None) -> pd.DataFrame:
    """Per-event forward returns and diagnostics. Everything used for grouping is known by the entry open."""
    bars = bars.dropna()
    dates = bars.index.values
    n = len(dates)
    o, c = bars["open"].to_numpy(float), bars["close"].to_numpy(float)
    sp = spy.reindex(bars.index)
    so, sc = sp["open"].to_numpy(float), sp["close"].to_numpy(float)
    if cl_unadj is not None and len(cl_unadj):
        cu = cl_unadj.copy()
        cu.index = pd.DatetimeIndex(cu.index).tz_localize(None).normalize() if cu.index.tz is not None \
            else pd.DatetimeIndex(cu.index).normalize()
        raw = cu.reindex(bars.index).to_numpy(float) * split_factor(splits, dates)
    else:
        raw = np.full(n, np.nan)
    ed = ev["date"].values.astype("datetime64[ns]")
    t = np.searchsorted(dates, ed, side="right") - 1        # last trading day on/before the rating date
    ok = (t >= 21) & (t + 1 < n)
    t = np.where(ok, t, 0)
    out = pd.DataFrame(index=ev.index)
    out["ok"] = ok
    out["t_date"] = np.where(ok, dates[t], np.datetime64("NaT"))
    out["entry_date"] = np.where(ok, dates[np.minimum(t + 1, n - 1)], np.datetime64("NaT"))
    out["px_raw"] = np.where(ok, raw[t], np.nan)
    for h in H + (60,):
        e = t + h
        good = ok & (e < n)
        e = np.where(good, e, 0)
        r = c[e] / o[np.minimum(t + 1, n - 1)] - 1
        m = sc[e] / so[np.minimum(t + 1, n - 1)] - 1
        out[f"x{h}"] = np.where(good, r - m, np.nan)
        if h == 20:
            out["exit20_date"] = np.where(good, dates[e], np.datetime64("NaT"))
    def xs(a, b):   # excess return from index a to index b, close to close
        return (c[b] / c[a] - 1) - (sc[b] / sc[a] - 1)
    on_day = ok & (dates[t] == ed)                          # rating date is itself a trading day
    out["d0"] = np.where(on_day, xs(t - 1, t), np.nan)      # reaction on the rating date (not tradeable here)
    out["dm1"] = np.where(ok, np.where(on_day, xs(t - 2, t - 1), xs(t - 1, t)), np.nan)   # the day before
    out["gap"] = np.where(ok, (o[np.minimum(t + 1, n - 1)] / c[t] - 1) - (so[np.minimum(t + 1, n - 1)] / sc[t] - 1),
                          np.nan)                          # overnight into the entry open (not captured)
    out["pre20"] = np.where(ok, xs(np.maximum(t - 21, 0), np.maximum(t - 1, 0)), np.nan)
    # rating date open -> close: what a bot that saw a pre-market note could still earn that day (optimistic bound)
    out["oc0"] = np.where(on_day, (c[t] / o[t] - 1) - (sc[t] / so[t] - 1), np.nan)
    return out


def all_days(sym: str, bars: pd.DataFrame, spy: pd.DataFrame) -> pd.DataFrame:
    """Excess return from the next open for every trading day of one stock (the no-signal control)."""
    o, c = bars["open"].to_numpy(float), bars["close"].to_numpy(float)
    sp = spy.reindex(bars.index)
    so, sc = sp["open"].to_numpy(float), sp["close"].to_numpy(float)
    n = len(c)
    out = pd.DataFrame({"sym": sym, "t_date": bars.index.values})
    nxt, snxt = np.r_[o[1:], np.nan], np.r_[so[1:], np.nan]
    for h in H:
        fc, sfc = np.r_[c[h:], [np.nan] * h], np.r_[sc[h:], [np.nan] * h]
        out[f"x{h}"] = (fc / nxt - 1) - (sfc / snxt - 1)
    # past month's excess return up to this close (known at the next open): used to match on momentum/reversal
    c20, sc20 = np.r_[[np.nan] * 20, c[:-20]], np.r_[[np.nan] * 20, sc[:-20]]
    out["past20"] = (c / c20 - 1) - (sc / sc20 - 1)
    return out.iloc[21:n - 1]


def build(outdir: Path) -> pd.DataFrame:
    a, b, rest = samples()
    syms = a + b + rest
    ev = load_events(syms)
    repo = Repo.from_path(get_settings().db_path)
    cu_all = pickle.loads((RAW / "_close_unadj.pkl").read_bytes()) if (RAW / "_close_unadj.pkl").exists() else {}
    def getbars(s):
        df = repo.get_bars(s, "1d")
        df.index = pd.DatetimeIndex(df.index).tz_localize(None).normalize() if df.index.tz is not None \
            else pd.DatetimeIndex(df.index).normalize()
        return df[~df.index.duplicated()]
    spy = getbars("SPY")
    parts, allday = [], []
    groups = dict(tuple(ev.groupby("sym")))
    for s in syms:
        bars = getbars(s).dropna()
        if len(bars) < 100:
            continue
        allday.append(all_days(s, bars, spy))
        if s not in groups:
            continue
        splits = pickle.loads((RAW / f"{s}.pkl").read_bytes()).get("splits")
        g = groups[s]
        parts.append(pd.concat([g, event_returns(g, bars, spy, cu_all.get(s), splits)], axis=1))
    ev = pd.concat(parts)
    ev = ev[ev["ok"]].copy()
    # control: every stock-day of the universe. lift = event excess minus the universe's mean excess on that date,
    # which removes market-wide drift and the survivorship drift of today's S&P 500 members.
    days = pd.concat(allday, ignore_index=True)
    days["sample"] = np.where(days.sym.isin(a), "A", np.where(days.sym.isin(b), "B", "R"))
    base = days.groupby("t_date")[[f"x{h}" for h in H]].mean()
    for h in H:
        ev[f"l{h}"] = ev[f"x{h}"] - ev["t_date"].map(base[f"x{h}"])
    # stricter control: universe stocks on the same date in the same quintile of past-month return (a rating change
    # often follows a big move, and short-term reversal/momentum alone could explain what comes next)
    days["q"] = days.groupby("t_date")["past20"].rank(pct=True).mul(5).clip(upper=4.999).fillna(-1).astype(int)
    mbase = days[days.q >= 0].groupby(["t_date", "q"])[[f"x{h}" for h in H]].mean()
    ev["t_date"] = pd.to_datetime(ev["t_date"])
    ev = ev.merge(days[["sym", "t_date", "q"]], on=["sym", "t_date"], how="left")
    key = pd.MultiIndex.from_arrays([ev.t_date, ev.q.fillna(-1).astype(int)])
    for h in H:
        ev[f"m{h}"] = ev[f"x{h}"].to_numpy() - mbase[f"x{h}"].reindex(key).to_numpy()
    ev["sample"] = np.where(ev.sym.isin(a), "A", np.where(ev.sym.isin(b), "B", "R"))
    ev["year"] = ev["date"].dt.year
    ev["period"] = pd.cut(ev["year"], [2011, 2016, 2020, 2026], labels=[p[2] for p in PERIODS])
    # price target change
    valid_pt = (ev.cur > 0) & (ev.prior > 0) & (ev.cur / ev.prior).between(0.2, 5)
    ev["pt"] = np.where(valid_pt & (ev.cur > ev.prior), "raise", np.where(valid_pt & (ev.cur < ev.prior), "cut",
                        np.where(valid_pt, "same", "none")))
    ev["pt_rel"] = np.where(valid_pt, (ev.cur - ev.prior) / ev.px_raw, np.nan)
    ev["upside"] = np.where(ev.cur > 0, ev.cur / ev.px_raw - 1, np.nan)
    bad_scale = ev.upside.notna() & ~ev.upside.between(-0.8, 4)   # target on a different price scale: drop size
    ev.loc[bad_scale, "pt_rel"] = np.nan
    # category
    ev["cat"] = ev["action"].map({"up": "upgrade", "down": "downgrade", "reit": "reiterate", "main": "maintain"})
    ini = ev["action"] == "init"
    ev.loc[ini, "cat"] = np.select([ev.g_to[ini] > 0, ev.g_to[ini] < 0, ev.g_to[ini] == 0],
                                   ["init buy", "init sell", "init hold"], "init other")
    # direction of the call, for star ranking
    sgn = np.select([ev.action == "up", ev.action == "down", ini & (ev.g_to > 0), ini & (ev.g_to < 0),
                     ev.pt == "raise", ev.pt == "cut"], [1, -1, 1, -1, 1, -1], 0)
    ev["sign"] = sgn
    # how many firms acted on this stock that day (all known by the entry open)
    ev["crowd"] = ev.groupby(["sym", "date"])["firm_n"].transform("nunique")
    px = ev["px_raw"].where(ev["px_raw"] > 0)
    ev["cost"] = 2 * SLIP + 2 * np.maximum(MINC, COMM * POSITION / px.fillna(50.0)) / POSITION
    ev.to_pickle(outdir / "events.pkl")
    return ev, days


# ---------------- statistics ----------------
def nw_t(means: pd.Series, lags: int) -> float:
    m = means.sort_index().to_numpy(float)
    T = len(m)
    if T < 10:
        return np.nan
    u = m - m.mean()
    v = (u @ u) / T
    for k in range(1, min(lags, T - 1) + 1):
        v += 2 * (1 - k / (lags + 1)) * (u[k:] @ u[:-k]) / T
    return m.mean() / np.sqrt(v / T) if v > 0 else np.nan


def stat(g: pd.DataFrame, col: str, sign_col: str | None = None) -> dict:
    x = g[col] * (g[sign_col] if sign_col else 1)
    x = x.dropna()
    if len(x) < 5:
        return {"n": len(x)}
    by = x.groupby(g.loc[x.index, "date"]).mean()
    t = by.mean() / (by.std(ddof=1) / np.sqrt(len(by))) if len(by) > 2 else np.nan
    h = int(col[1:])
    return {"n": len(x), "days": len(by), "mean%": 100 * x.mean(), "med%": 100 * x.median(),
            "hit": (x > 0).mean(), "t": t, "t_nw": nw_t(by, h)}


def stockday(ev: pd.DataFrame) -> pd.DataFrame:
    return ev.drop_duplicates(["sym", "date"])


def calls_unit(ev: pd.DataFrame) -> pd.DataFrame:
    return ev


def dmean(g: pd.DataFrame, v: pd.Series) -> float:
    """Date-weighted mean: average of the per-date means (the quantity the clustered t-statistic tests)."""
    v = v.dropna()
    return float(v.groupby(g.loc[v.index, "date"]).mean().mean()) if len(v) else np.nan


def grid(ev, by: list[str], title: str, net=True, sign_col=None, unit=stockday, out=None):
    """Per group and horizon (all means date-weighted): xH = excess vs SPY, lH = lift vs the universe on the same
    dates, tH / nwH = date-clustered / Newey-West t of the lift; m20 / tm20 = lift vs universe stocks with a similar
    past month (same date, same quintile of past 20-day return) and its Newey-West t. x20net = x20 - round-trip cost (a long vs SPY);
    l20net = l20 - cost (a long vs buying the universe and holding it)."""
    rows = []
    for key, g in ev.groupby(by, observed=True):
        g = unit(g)
        key = key if isinstance(key, tuple) else (key,)
        r = dict(zip(by, key))
        r["n"] = len(g)
        if len(g) < 5:
            rows.append(r)
            continue
        sg = g[sign_col] if sign_col else 1
        for h in H:
            s = stat(g, f"l{h}", sign_col)
            r[f"x{h}%"] = round(100 * dmean(g, g[f"x{h}"] * sg), 3)
            r[f"l{h}%"] = round(100 * dmean(g, g[f"l{h}"] * sg), 3)
            r[f"t{h}"] = round(s.get("t", np.nan), 2)
            if h > 1:
                r[f"nw{h}"] = round(s.get("t_nw", np.nan), 2)
        sm = stat(g, "m20", sign_col)
        r["m20%"] = round(100 * dmean(g, g["m20"] * sg), 3)
        r["tm20"] = round(sm.get("t_nw", np.nan), 2)
        if net:
            r["x20net%"] = round(100 * dmean(g, g["x20"] * sg - g["cost"]), 3)
            r["l20net%"] = round(100 * dmean(g, g["l20"] * sg - g["cost"]), 3)
        rows.append(r)
    df = pd.DataFrame(rows)
    txt = f"\n== {title}\n" + df.to_string(index=False)
    print(txt, flush=True)
    if out is not None:
        out.append(txt)
    return df


def firm_scores(hist: pd.DataFrame, method: str) -> pd.Series:
    """Past-performance score per firm from calls whose 20-day window has already closed.
    v1 (the TipRanks idea, literal): mean of sign x 20-day excess vs SPY over all directional calls.
    v2 (directional skill only): mean 20-day lift after the firm's positive calls minus after its negative calls;
        a firm that simply covers stocks that went up scores zero here, a firm whose calls point the right way scores
        high."""
    if method == "v1":
        g = hist.assign(sx=hist.sign * hist.x20).groupby("firm_n")["sx"].agg(["count", "mean"])
        return g.loc[g["count"] >= NMIN, "mean"]
    pos = hist[hist.sign > 0].groupby("firm_n")["l20"].agg(["count", "mean"])
    neg = hist[hist.sign < 0].groupby("firm_n")["l20"].agg(["count", "mean"])
    j = pos.join(neg, lsuffix="_p", rsuffix="_n", how="inner")
    j = j[(j.count_p >= NMIN // 2) & (j.count_n >= NMIN // 2)]
    return j.mean_p - j.mean_n


def star(ev: pd.DataFrame, out: list, method: str = "v1") -> pd.DataFrame:
    calls = ev[(ev.sign != 0) & ev.x20.notna()].drop_duplicates(["sym", "date", "firm_n"]).copy()
    tested, persist = [], []
    for Y in range(2014, 2027):
        cut = np.datetime64(f"{Y}-01-01")
        score = firm_scores(calls[calls.exit20_date < cut], method)       # strictly earlier information
        if len(score) < 10:
            continue
        q80, q20 = score.quantile(0.8), score.quantile(0.2)
        tier = pd.Series(np.where(score >= q80, "top", np.where(score <= q20, "bottom", "middle")), index=score.index)
        test = calls[calls.year == Y].copy()
        test["tier"] = test.firm_n.map(tier).fillna("unranked")
        tested.append(test)
        # does a firm's past score predict its score this year? (rank correlation among firms scorable in both)
        cur = firm_scores(test, method).rename("now").to_frame().join(score.rename("past"), how="inner")
        if len(cur) >= 8:
            persist.append((Y, len(score), len(cur), round(cur["now"].corr(cur["past"], method="spearman"), 3)))
    st = pd.concat(tested)
    pers = pd.DataFrame(persist, columns=["year", "ranked", "scored", "rho"])
    txt = (f"\n== STAR FIRMS {method}: year, firms ranked, firms also scorable in that year, Spearman(past, this "
           f"year); mean rho {pers.rho.mean():.3f}\n") + pers.to_string(index=False)
    print(txt)
    out.append(txt)
    # call level (the firm's call is what is ranked), date-clustered
    grid(st, ["tier"], f"star {method}: SIGNED lift (sign x return) by firm tier", sign_col="sign",
         unit=calls_unit, net=False, out=out)
    grid(st, ["sample", "tier"], f"star {method}: signed lift by sample and tier", sign_col="sign",
         unit=calls_unit, net=False, out=out)
    grid(st, ["period", "tier"], f"star {method}: signed lift by period and tier", sign_col="sign",
         unit=calls_unit, net=False, out=out)
    ch = st[st.action.isin(["up", "down"])]
    grid(ch, ["action", "tier"], f"star {method}: rating changes, unsigned returns by tier", unit=calls_unit, out=out)
    up = ch[ch.action == "up"]
    grid(up, ["sample", "tier"], f"star {method}: UPGRADES by sample and tier", unit=calls_unit, out=out)
    grid(up, ["period", "tier"], f"star {method}: UPGRADES by period and tier", unit=calls_unit, out=out)
    grid(up[up.tier == "top"], ["sample", "period"], f"star {method}: UPGRADES from TOP firms, sample x period",
         unit=stockday, out=out)
    tu = up[(up.tier == "top") & (up.year >= 2021)].dropna(subset=["l20"])
    if len(tu):
        contrib = tu.groupby("sym")["l20"].sum().sort_values(ascending=False)
        txt = (f"\n== star {method}: TOP-firm upgrades 2021+: {len(tu)} calls, {tu.sym.nunique()} stocks, "
               f"{tu.firm_n.nunique()} firms; mean l20 {100 * tu.l20.mean():.2f}%, median {100 * tu.l20.median():.2f}%,"
               f" hit {100 * (tu.l20 > 0).mean():.0f}%; top-5 stocks give {100 * contrib.head(5).sum() / tu.l20.sum():.0f}%"
               f" of the summed lift ({', '.join(contrib.head(5).index)}); by firm:\n"
               + (100 * tu.groupby("firm_n")["l20"].agg(["count", "mean"])).assign(count=lambda d: d["count"] / 100)
               .sort_values("count", ascending=False).head(12).round(2).to_string())
        print(txt)
        out.append(txt)
    grid(ch[ch.action == "down"], ["sample", "tier"], f"star {method}: DOWNGRADES by sample and tier",
         unit=calls_unit, out=out)
    pos = st[st.sign > 0]
    grid(pos, ["sample", "tier"], f"star {method}: all POSITIVE calls (upgrade/init buy/target raise)",
         unit=calls_unit, out=out)
    grid(pos[pos.tier == "top"], ["sample", "period"], f"star {method}: POSITIVE calls from TOP firms, "
         "stock-day unit, sample x period", unit=stockday, out=out)
    return st


def main():
    outdir = Path(sys.argv[1] if len(sys.argv) > 1 else "analyst_out")
    outdir.mkdir(parents=True, exist_ok=True)
    ev, days = build(outdir)
    out: list[str] = []
    hdr = (f"events {len(ev)}, stocks {ev.sym.nunique()}, firms {ev.firm_n.nunique()}, "
           f"{ev.date.min().date()} -> {ev.date.max().date()}; per sample: {ev['sample'].value_counts().to_dict()}\n"
           f"columns (all means date-weighted = average of per-date means): xH% = excess over SPY from the next "
           f"open, H trading days; lH% = lift = xH minus the whole universe's mean xH on the same date;\n"
           f"tH / nwH = date-clustered / Newey-West t of the lift; m20% / tm20 = 20-day lift vs universe stocks in "
           f"the same past-month-return quintile on the same date, Newey-West t;\n"
           f"x20net% = x20 minus round-trip cost (beats SPY after costs?), l20net% = l20 minus cost (beats the "
           f"universe after costs?); median cost {100 * ev.cost.median():.3f}%")
    print(hdr)
    out.append(hdr)
    out.append("\n" + pd.crosstab(ev.year, ev.cat).to_string())
    # 0. the control: any stock-day of these stocks, no signal (survivorship drift of today's members)
    days["period"] = pd.cut(pd.DatetimeIndex(days.t_date).year, [2011, 2016, 2020, 2026],
                            labels=[p[2] for p in PERIODS])
    days = days[pd.DatetimeIndex(days.t_date) >= "2012-01-01"]
    rows = []
    for key, g in days.groupby(["sample", "period"], observed=True):
        r = {"sample": key[0], "period": key[1], "stock-days": len(g)}
        for h in H:
            by = g.groupby("t_date")[f"x{h}"].mean().dropna()
            r[f"x{h}%"] = round(100 * by.mean(), 3)
            r[f"nw{h}"] = round(nw_t(by, h), 2)
        rows.append(r)
    txt = "\n== CONTROL: every stock-day, no signal (excess vs SPY from the next open)\n" + \
        pd.DataFrame(rows).to_string(index=False)
    print(txt)
    out.append(txt)
    # 1. timestamp sanity: is the reaction on the rating date (d0) or before (dm1)? what is left after entry?
    diag = []
    for cat, g in ev.groupby("cat"):
        g = stockday(g)
        diag.append({"cat": cat, "n": len(g), "pre20%": 100 * g.pre20.mean(), "dm1%": 100 * g.dm1.mean(),
                     "d0%": 100 * g.d0.mean(), "oc0%": 100 * g.oc0.mean(), "gap%": 100 * g.gap.mean(), "x1%": 100 * g.x1.mean(),
                     "|d0|%": 100 * g.d0.abs().mean(), "|dm1|%": 100 * g.dm1.abs().mean(),
                     "|x1|%": 100 * g.x1.abs().mean()})
    txt = "\n== timing check (stock-day means, excess over SPY): pre20 = 20 days before, dm1 = day before the " \
          "rating date, d0 = rating date close-to-close, oc0 = rating date open-to-close, gap = overnight into our entry open, x1 = entry day\n" + \
          pd.DataFrame(diag).round(3).to_string(index=False)
    print(txt)
    out.append(txt)
    ev["hour_bin"] = pd.cut(ev.ts.dt.hour + ev.ts.dt.minute / 60, [-0.1, 13.5, 20, 24.1],
                            labels=["<13:30 UTC (pre-open)", "13:30-20 (session)", ">=20 (after close)"])
    ch = ev[ev.action.isin(["up", "down"])]
    diag2 = (100 * ch.groupby(["action", "hour_bin"], observed=True)[["d0", "oc0", "gap", "x1", "x5"]].mean()).round(3)
    diag2.insert(0, "n", ch.groupby(["action", "hour_bin"], observed=True).size())
    txt = "\n== timing check by timestamp hour, rating changes\n" + diag2.to_string()
    print(txt)
    out.append(txt)
    # 2. by action, per sample and pooled
    grid(ev, ["cat"], "by action, all samples (stock-day unit)", out=out)
    grid(ev, ["cat", "sample"], "by action and sample", out=out)
    grid(ev[ev.cat.isin(["upgrade", "downgrade", "init buy", "init sell"])], ["cat", "sample", "period"],
         "rating changes and initiations by sample and period", out=out)
    ev["crowd_bin"] = pd.cut(ev.crowd, [0, 1, 2, 1000], labels=["1 firm", "2 firms", "3+ firms"])
    grid(ev[ev.cat.isin(["upgrade", "downgrade", "maintain"])], ["cat", "crowd_bin"],
         "lone call vs crowded day (3+ firms on the stock that day, usually earnings)", out=out)
    # 3. price-target change (target changes without a rating change: maintain/reiterate)
    pt = ev[ev.pt.isin(["raise", "cut"])].copy()
    pt["pt_bin"] = pd.cut(pt.pt_rel, [-10, -0.10, -0.03, 0, 0.03, 0.10, 10],
                          labels=["cut >10%", "cut 3-10%", "cut <3%", "raise <3%", "raise 3-10%", "raise >10%"])
    grid(pt, ["pt"], "price target raised vs cut (any action)", out=out)
    grid(pt, ["pt", "sample"], "price target raised vs cut by sample", out=out)
    grid(pt, ["pt_bin"], "target change size relative to share price (any action)", out=out)
    grid(pt, ["pt_bin", "sample"], "target change size by sample", out=out)
    grid(pt, ["pt_bin", "period"], "target change size by period", out=out)
    grid(pt, ["pt_bin", "sample", "period"], "target change size by sample and period", out=out)
    grid(pt[pt.action.isin(["main", "reit"])], ["pt_bin"],
         "target change size, target-only changes (rating kept)", out=out)
    grid(pt[pt.crowd == 1], ["pt_bin", "sample"], "target change size, lone calls only (not earnings crowds)",
         out=out)
    strong = ev[(ev.action == "up") & (ev.pt_rel > 0.10)]
    grid(strong, ["sample", "period"], "strongest textbook case: upgrade AND target raised by >10% of the price",
         out=out)
    # 4. star firms
    star(ev, out, "v1")
    star(ev, out, "v2")
    (outdir / "report.txt").write_text("\n".join(out))
    print("\nwrote", outdir / "report.txt")


if __name__ == "__main__":
    main()
