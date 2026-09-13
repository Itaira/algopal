"""Insider cluster buying study: do open-market insider purchases (SEC Form 4) predict returns vs SPY?

Question: after the public learns (Form 4 FILING date) that several insiders bought their own stock on the open
market, does the stock beat SPY over the next 5 / 20 / 60 trading days, after costs?

Data
- SEC "Insider Transactions Data Sets" (Forms 3/4/5, one ZIP per quarter, 2006q1 onward). Downloaded once into
  data/sec_insider/ (git-ignored) and parsed into a small per-quarter cache. SEC's fair-access policy requires a
  declared User-Agent; set SEC_USER_AGENT in the environment or .env. SEC rejects (HTTP 403) User-Agents without a
  contact email, so the default below will be refused: put "<project name> <contact email>" there. ZIPs downloaded
  by hand in a browser can also be dropped into data/sec_insider/ (names like 2024q1_form345.zip).
- Prices: the normal cached yfinance provider (daily, adjusted), SPY as benchmark.

Method (same as research/event_study.py)
- Qualifying purchase = Form 4 (amendments 4/A excluded), non-derivative, transaction code P, acquired (A),
  by an officer or director (pure 10%-owner funds excluded in the main cut), filed within 30 days of the trade,
  not flagged as a 10b5-1 plan (submission flag or a footnote mentioning 10b5-1), at least $10k per filing,
  price >= $1, exact duplicates dropped.
- Cluster event: on a filing date d, the purchases already filed (filing date <= d) with trade dates in [d-30, d]
  come from >= 2 distinct insiders and total >= $100k, and they did not already on the previous filing date. The
  event date is d (the filing that completes the cluster), never the trade date. One event per stock per 90 days.
- Secondary cuts: clusters with a CEO/CFO buyer, director-only clusters, big clusters (>= 3 insiders or >= $1M),
  single purchases >= $1M, single CEO/CFO purchases >= $100k, single director purchases >= $100k, any purchase
  (reference), and clusters that also count 10% owners.
- Return: excess vs SPY from the NEXT open after d to the close h trading days later (h = 5, 20, 60); t-stats
  clustered by event date (and, stricter, by calendar month). Costs: 0.05% slippage per side + $0.005/share
  commission per side. Control: the same-date equal-weight mean excess of all universe stocks, which removes most
  of the survivorship drift of using today's S&P 500 members.
- Splits: first vs second half of the period, 2021+, sample A (representative_sample(universe, 80), seed 13) and
  sample B (seed 29 on the remaining names).

Run:  uv run python research/insider_study.py OUT_DIR [--first 2006q1] [--last 2026q2] [--years 21] [--refresh]
Outputs in OUT_DIR: events.csv (every event with returns), results.txt (all tables), purchases.csv.gz.
"""
from __future__ import annotations

import argparse
import csv
import io
import os
import pickle
import re
import sys
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

H = (5, 20, 60)
SLIP = 0.0005             # per side
COMM = 0.005              # $ per share, per side
MIN_FILING_VALUE = 10_000
CLUSTER_VALUE = 100_000
WINDOW_DAYS = 30
COOLDOWN_DAYS = 90
MAX_LAG_DAYS = 30
PARSER_VERSION = 2
URL = "https://www.sec.gov/files/structureddata/data/insider-transactions-data-sets/{q}_form345.zip"
DEFAULT_UA = "auto-invest-research/1.0 (private non-commercial paper-trading research)"
CEO_CFO = re.compile(r"chief\s+exec|\bceo\b|chief\s+financial|\bcfo\b|principal\s+exec|principal\s+financial",
                     re.IGNORECASE)
RENAMED = {"BK": "BNY"}   # filing symbol -> today's ticker, where the issuer kept filing under the old symbol
# earlier issuer names of the same listed stock (checked by hand against the dropped-CIK list)
ALIASES = {"APA": {"apache"}, "AVGO": {"avago"}, "ICE": {"intercontinentalexchange"}, "BG": {"bungeltd"},
           "BNY": {"bank"}}
PLAN = re.compile(r"10b5-?\s*1|10b-5-?\s*1|10b5\s*\(\s*1\s*\)", re.IGNORECASE)


# ----------------------------------------------------------------------------------------------- download
def quarters(first: str, last: str) -> list[str]:
    y, q = int(first[:4]), int(first[-1])
    out = []
    while (y, q) <= (int(last[:4]), int(last[-1])):
        out.append(f"{y}q{q}")
        y, q = (y + 1, 1) if q == 4 else (y, q + 1)
    return out


def download(qs: list[str], cache: Path) -> list[Path]:
    import httpx
    from dotenv import load_dotenv

    load_dotenv()
    ua = os.environ.get("SEC_USER_AGENT", DEFAULT_UA)
    cache.mkdir(parents=True, exist_ok=True)
    paths = []
    with httpx.Client(headers={"User-Agent": ua, "Accept-Encoding": "gzip, deflate"}, timeout=300,
                      follow_redirects=True) as client:
        for q in qs:
            p = cache / f"{q}_form345.zip"
            if p.exists() and zipfile.is_zipfile(p):
                paths.append(p)
                continue
            time.sleep(1.0)  # far below SEC's 10 requests/second limit
            r = client.get(URL.format(q=q))
            if r.status_code == 404:
                print(f"{q}: not published (404), skipped", flush=True)
                continue
            if r.status_code != 200:
                raise SystemExit(f"SEC returned HTTP {r.status_code} for {q}. SEC requires a User-Agent with a contact "
                                 f"email: set SEC_USER_AGENT in .env, or put the ZIPs in {cache} by hand.")
            p.write_bytes(r.content)
            if not zipfile.is_zipfile(p):
                p.unlink()
                raise SystemExit(f"{q}: response was not a ZIP (probably an SEC block page)")
            print(f"{q}: {len(r.content) / 1e6:.1f} MB", flush=True)
            paths.append(p)
    return paths


# ----------------------------------------------------------------------------------------------- parsing
def _read(z: zipfile.ZipFile, stem: str, cols: list[str], optional: tuple[str, ...] = ()) -> pd.DataFrame:
    names = {Path(n).stem.upper(): n for n in z.namelist()}
    if stem not in names:
        raise SystemExit(f"{stem}.tsv not found in {z.filename}; files: {sorted(names)}")
    with z.open(names[stem]) as f:
        head = f.readline().decode("utf-8", "replace").rstrip("\r\n").split("\t")
    missing = [c for c in cols if c not in head]
    if missing:
        raise SystemExit(f"{stem}: missing columns {missing}; header is {head}")
    want = cols + [c for c in optional if c in head]
    with z.open(names[stem]) as f:
        return pd.read_csv(io.TextIOWrapper(f, encoding="utf-8", errors="replace"), sep="\t", dtype=str,
                           usecols=want, quoting=csv.QUOTE_NONE, on_bad_lines="skip", keep_default_na=False)


def _date(s: pd.Series) -> pd.Series:
    d = pd.to_datetime(s, format="%d-%b-%Y", errors="coerce")
    if d.isna().mean() > 0.5:  # some files use ISO dates
        d = pd.to_datetime(s, errors="coerce", format="mixed")
    return d


def _truthy(s: pd.Series) -> pd.Series:
    return s.fillna("").str.strip().str.lower().isin({"1", "true", "y", "yes", "x"})


def parse_quarter(path: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Returns (open-market purchase rows with filing and owner info, issuer symbol table for CIK mapping)."""
    cached = path.with_name(path.stem + f"_parsed_v{PARSER_VERSION}.pkl")
    if cached.exists():  # our own cache file, written below from the SEC ZIP (local, never downloaded)
        return pickle.loads(cached.read_bytes())
    with zipfile.ZipFile(path) as z:
        sub = _read(z, "SUBMISSION", ["ACCESSION_NUMBER", "FILING_DATE", "DOCUMENT_TYPE", "ISSUERCIK", "ISSUERNAME",
                                      "ISSUERTRADINGSYMBOL"], optional=("AFF10B5ONE",))
        tr = _read(z, "NONDERIV_TRANS", ["ACCESSION_NUMBER", "TRANS_DATE", "TRANS_CODE", "TRANS_SHARES",
                                         "TRANS_PRICEPERSHARE", "TRANS_ACQUIRED_DISP_CD"])
        tr = tr[tr.TRANS_CODE.str.strip().str.upper() == "P"]
        own = _read(z, "REPORTINGOWNER", ["ACCESSION_NUMBER", "RPTOWNERCIK", "RPTOWNERNAME", "RPTOWNER_RELATIONSHIP"],
                    optional=("RPTOWNER_TITLE",))
        foot = _read(z, "FOOTNOTES", ["ACCESSION_NUMBER", "FOOTNOTE_TXT"])
    sub["FILING_DATE"] = _date(sub.FILING_DATE)
    symbols = (sub.dropna(subset=["FILING_DATE"]).sort_values("FILING_DATE")
               .groupby("ISSUERCIK").agg(symbol=("ISSUERTRADINGSYMBOL", "last"), name=("ISSUERNAME", "last"),
                                         last_filing=("FILING_DATE", "last")).reset_index())
    acc = set(tr.ACCESSION_NUMBER)
    sub = sub[sub.ACCESSION_NUMBER.isin(acc)]
    own = own[own.ACCESSION_NUMBER.isin(acc)].copy()
    foot = foot[foot.ACCESSION_NUMBER.isin(acc)]
    rel = own.RPTOWNER_RELATIONSHIP.fillna("").str.lower()
    own["is_dir"] = rel.str.contains("director")
    own["is_off"] = rel.str.contains("officer")
    own["is_ten"] = rel.str.contains("ten") | rel.str.contains("10")
    title = own.get("RPTOWNER_TITLE", pd.Series("", index=own.index)).fillna("")
    own["ceo_cfo"] = title.str.contains(CEO_CFO)
    own["title"] = title
    owners = own.groupby("ACCESSION_NUMBER").agg(
        owner_key=("RPTOWNERCIK", "min"), owner=("RPTOWNERNAME", "first"), n_owners=("RPTOWNERCIK", "nunique"),
        is_dir=("is_dir", "any"), is_off=("is_off", "any"), is_ten=("is_ten", "any"), ceo_cfo=("ceo_cfo", "any"),
        title=("title", "first")).reset_index()
    plan_acc = set(foot.ACCESSION_NUMBER[foot.FOOTNOTE_TXT.fillna("").str.contains(PLAN)])
    tr = tr.copy()
    tr["trans_date"] = _date(tr.TRANS_DATE)
    tr["shares"] = pd.to_numeric(tr.TRANS_SHARES, errors="coerce")
    tr["price"] = pd.to_numeric(tr.TRANS_PRICEPERSHARE, errors="coerce")
    tr["acquired"] = tr.TRANS_ACQUIRED_DISP_CD.str.strip().str.upper() == "A"
    df = (tr[["ACCESSION_NUMBER", "trans_date", "shares", "price", "acquired"]]
          .merge(sub, on="ACCESSION_NUMBER", how="inner").merge(owners, on="ACCESSION_NUMBER", how="left"))
    df["plan"] = df.ACCESSION_NUMBER.isin(plan_acc)
    if "AFF10B5ONE" in df:
        df["plan"] |= _truthy(df.AFF10B5ONE)
        df = df.drop(columns="AFF10B5ONE")
    df = df.rename(columns={"ACCESSION_NUMBER": "accession", "FILING_DATE": "filing_date", "DOCUMENT_TYPE": "form",
                            "ISSUERCIK": "cik", "ISSUERNAME": "issuer", "ISSUERTRADINGSYMBOL": "filing_symbol"})
    out = (df, symbols)
    cached.write_bytes(pickle.dumps(out))
    return out


def load_parts(parts: list[tuple[pd.DataFrame, pd.DataFrame]]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Concatenate the quarters. A few 2020-2022 rows carry CIKs without the leading zeros, so CIKs are
    normalised (otherwise one issuer or one insider would look like two); empty names count as missing."""
    cik = lambda s: s.fillna("").astype(str).str.strip().str.lstrip("0")
    purch = pd.concat([p for p, _ in parts], ignore_index=True)
    syms = pd.concat([x for _, x in parts], ignore_index=True)
    purch["cik"], purch["owner_key"] = cik(purch.cik), cik(purch.owner_key)
    syms["ISSUERCIK"] = cik(syms.ISSUERCIK)
    syms[["symbol", "name"]] = syms[["symbol", "name"]].replace("", np.nan)
    return purch, syms


def norm_symbol(s: str) -> str:
    s = (s or "").strip().upper().replace(".", "-").replace("/", "-").replace(" ", "")
    return re.sub(r"[^A-Z0-9-]", "", s)


def map_ciks(symbols: pd.DataFrame, universe: dict[str, str]) -> tuple[dict[str, str], pd.DataFrame]:
    """CIK -> today's universe ticker, using the trading symbol on the issuer's MOST RECENT filing (so filings made
    under an old symbol still map). Symbols like "LEN, LEN.B" or "BFA, BFB" are split and class letters tried
    (BRK.A -> BRK-B). A CIK is kept when the first word of its issuer name matches the first word of the universe
    name (this drops e.g. Michael Baker Corp, the old owner of BKR, and Clear Channel filing under COO); when no
    CIK of a ticker passes, the most recent one is kept (renames such as Facebook -> Meta)."""
    def ticker_of(sym: str) -> str | None:
        for tok in re.split(r"[,;\s]+", sym or ""):
            t = norm_symbol(tok)
            t = RENAMED.get(t, t)
            for c in (t, re.sub(r"-A$", "-B", t), t[:-1] + "-" + t[-1] if re.fullmatch(r"[A-Z]{2,4}[AB]", t) else t):
                if c in universe:
                    return c
        return None

    import unicodedata
    stop = {"the", "inc", "corp", "corporation", "company", "co", "ltd", "plc", "group", "holdings", "legacy"}

    def first(x: str) -> str:
        x = unicodedata.normalize("NFKD", x if isinstance(x, str) else "").encode("ascii", "ignore").decode().lower().replace("-", "")
        return next((w for w in re.findall(r"[a-z0-9]+", x) if w not in stop), "")

    s = symbols.sort_values("last_filing").groupby("ISSUERCIK").last().reset_index()
    s["ticker"] = s.symbol.map(ticker_of)
    s = s.dropna(subset=["ticker"])
    recent = s.last_filing.max() - pd.Timedelta(days=365)
    keep = {}
    for t, g in s.groupby("ticker"):
        ok = g[g["name"].map(first).isin({first(universe[t])} | ALIASES.get(t, set()))]
        if ok.empty:  # renamed issuer: trust only a CIK that still files today
            ok = g[g.last_filing >= recent].sort_values("last_filing").tail(1)
        for c in ok.ISSUERCIK:
            keep[c] = t
    return keep, s


# ----------------------------------------------------------------------------------------------- events
def qualifying(p: pd.DataFrame, include_ten: bool = False) -> pd.DataFrame:
    """One row per purchase filing (insider x accession), after the noise filters in the module docstring."""
    p = p[(p.form.str.strip() == "4") & p.acquired & (p.shares > 0) & (p.price >= 1) & (p.price < 100_000)
          & ~p.plan & p.trans_date.notna() & p.filing_date.notna()]
    lag = (p.filing_date - p.trans_date).dt.days
    p = p[(lag >= 0) & (lag <= MAX_LAG_DAYS)]
    role = p.is_dir.fillna(False) | p.is_off.fillna(False)
    if include_ten:
        role |= p.is_ten.fillna(False)
    # same trade reported twice (e.g. REIT and its operating partnership, or re-filed) counts once
    p = p[role].drop_duplicates(["ticker", "owner_key", "trans_date", "shares", "price"])
    p = p.assign(value=p.shares * p.price)
    f = p.groupby(["ticker", "accession"]).agg(
        filing_date=("filing_date", "first"), trans_date=("trans_date", "max"), owner_key=("owner_key", "first"),
        owner=("owner", "first"), title=("title", "first"), is_dir=("is_dir", "first"), is_off=("is_off", "first"),
        is_ten=("is_ten", "first"), ceo_cfo=("ceo_cfo", "first"), value=("value", "sum")).reset_index()
    return f[(f.value >= MIN_FILING_VALUE) & (f.value < 1e9)]


def _cooldown(ev: pd.DataFrame) -> pd.DataFrame:
    keep, last = [], {}
    for r in ev.sort_values("date").itertuples():
        if r.ticker in last and (r.date - last[r.ticker]).days < COOLDOWN_DAYS:
            continue
        last[r.ticker] = r.date
        keep.append(r.Index)
    return ev.loc[keep]


def clusters(f: pd.DataFrame, min_insiders: int = 2, min_value: float = CLUSTER_VALUE) -> pd.DataFrame:
    rows = []
    for t, g in f.groupby("ticker"):
        g = g.sort_values("filing_date")
        fd, td = g.filing_date.to_numpy(), g.trans_date.to_numpy()
        active_before = False
        for d in np.unique(fd):
            w = g[(fd <= d) & (td >= d - np.timedelta64(WINDOW_DAYS, "D")) & (td <= d)]
            active = w.owner_key.nunique() >= min_insiders and w.value.sum() >= min_value
            if active and not active_before:
                rows.append({"ticker": t, "date": pd.Timestamp(d), "n_insiders": w.owner_key.nunique(),
                             "value": w.value.sum(), "ceo_cfo": bool(w.ceo_cfo.fillna(False).any()),
                             "officer": bool(w.is_off.fillna(False).any()),
                             "insiders": "; ".join(sorted(set(w.owner.fillna("?"))))[:200]})
            active_before = active
    ev = pd.DataFrame(rows)
    return _cooldown(ev) if len(ev) else ev


def singles(f: pd.DataFrame, mask: pd.Series) -> pd.DataFrame:
    g = f[mask]
    ev = pd.DataFrame({"ticker": g.ticker, "date": g.filing_date, "n_insiders": 1, "value": g.value,
                       "ceo_cfo": g.ceo_cfo.fillna(False), "officer": g.is_off.fillna(False),
                       "insiders": g.owner.fillna("?")})
    ev = ev.sort_values("value", ascending=False).drop_duplicates(["ticker", "date"])  # one per stock-day
    return _cooldown(ev.reset_index(drop=True))


def build_events(purch: pd.DataFrame) -> pd.DataFrame:
    f = qualifying(purch)
    f10 = qualifying(purch, include_ten=True)
    cl = clusters(f)
    parts = {
        "cluster": cl,
        "cluster_ceo_cfo": cl[cl.ceo_cfo] if len(cl) else cl,
        "cluster_directors_only": cl[~cl.officer] if len(cl) else cl,
        "cluster_big (>=3 or >=$1M)": cl[(cl.n_insiders >= 3) | (cl.value >= 1e6)] if len(cl) else cl,
        "cluster_incl_10pct_owners": clusters(f10),
        "single >= $1M": singles(f, f.value >= 1e6),
        "single CEO/CFO >= $100k": singles(f, f.ceo_cfo.fillna(False) & (f.value >= 1e5)),
        "single director-only >= $100k": singles(f, f.is_dir.fillna(False) & ~f.is_off.fillna(False)
                                                  & (f.value >= 1e5)),
        "any purchase >= $10k": singles(f, f.value >= MIN_FILING_VALUE),
    }
    return pd.concat([p.assign(kind=k) for k, p in parts.items() if len(p)], ignore_index=True)


# ----------------------------------------------------------------------------------------------- returns
def returns_panel(bars: dict[str, pd.DataFrame], spy: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Per symbol: forward returns from next open to close +h, excess over SPY (as research/event_study.py)."""
    out = {}
    spy = spy.copy()
    spy.index = spy.index.tz_localize(None).normalize() if spy.index.tz is not None else spy.index.normalize()
    for sym, df in bars.items():
        df = df.dropna()
        if len(df) < 70:
            continue
        df = df.copy()
        df.index = df.index.tz_localize(None).normalize() if df.index.tz is not None else df.index.normalize()
        o, c = df.open.astype(float).to_numpy(), df.close.astype(float).to_numpy()
        sp = spy.reindex(df.index)
        so, sc = sp.open.astype(float).to_numpy(), sp.close.astype(float).to_numpy()
        r = pd.DataFrame(index=df.index)
        r["entry"] = np.r_[o[1:], np.nan]
        for h in H:
            fwd, sfwd = np.r_[c[h:], [np.nan] * h], np.r_[sc[h:], [np.nan] * h]
            r[f"r{h}"] = fwd / r.entry.to_numpy() - 1
            r[f"x{h}"] = r[f"r{h}"] - (sfwd / np.r_[so[1:], np.nan] - 1)
        out[sym] = r
    return out


def attach_returns(ev: pd.DataFrame, panel: dict[str, pd.DataFrame]) -> pd.DataFrame:
    xs = pd.concat({s: p[[f"x{h}" for h in H]] for s, p in panel.items()}, names=["sym", "date"])
    ctrl = xs.groupby(level="date").mean()  # equal-weight universe excess on each date (survivorship control)
    rows = []
    for r in ev.itertuples():
        p = panel.get(r.ticker)
        if p is None:
            rows.append(None)
            continue
        t = p.index.searchsorted(r.date, side="right") - 1  # last trading day <= filing date
        if t < 0 or r.date - p.index[t] > pd.Timedelta(days=5):
            rows.append(None)
            continue
        row = p.iloc[t]
        d = {"bar_date": p.index[t], "entry": row.entry}
        for h in H:
            d[f"x{h}"] = row[f"x{h}"]
            d[f"c{h}"] = ctrl[f"x{h}"].get(p.index[t], np.nan)
        rows.append(d)
    ok = [i for i, d in enumerate(rows) if d is not None]
    add = pd.DataFrame([rows[i] for i in ok], index=ev.index[ok])
    ev = ev.join(add, how="inner")
    ev["cost"] = 2 * SLIP + 2 * COMM / ev.entry
    for h in H:
        ev[f"n{h}"] = ev[f"x{h}"] - ev.cost            # net excess vs SPY
        ev[f"a{h}"] = ev[f"x{h}"] - ev[f"c{h}"]         # excess vs same-date universe average (gross)
    return ev


# ----------------------------------------------------------------------------------------------- stats
def _t(v: pd.Series, key: pd.Series) -> float:
    by = v.groupby(key).mean()
    return by.mean() / (by.std(ddof=1) / np.sqrt(len(by))) if len(by) > 2 and by.std(ddof=1) > 0 else np.nan


def stat(g: pd.DataFrame, h: int, years: float | None = None) -> pd.Series:
    g = g.dropna(subset=[f"x{h}"])
    if g.empty:
        return pd.Series(dtype=float)
    month = g.bar_date.dt.to_period("M")
    return pd.Series({
        "n": len(g), "per_yr": len(g) / years if years else np.nan,
        "gross%": 100 * g[f"x{h}"].mean(), "net%": 100 * g[f"n{h}"].mean(), "med_net%": 100 * g[f"n{h}"].median(),
        "hit": (g[f"n{h}"] > 0).mean(), "t_date": _t(g[f"n{h}"], g.bar_date), "t_month": _t(g[f"n{h}"], month),
        "vs_univ%": 100 * g[f"a{h}"].mean(), "t_vs_univ": _t(g[f"a{h}"], g.bar_date)})


def report(ev: pd.DataFrame, a: set, b: set, start: pd.Timestamp, end: pd.Timestamp, out) -> None:
    mid = start + (end - start) / 2
    yrs = (end - start).days / 365.25
    cuts = {
        "all (S&P 500 today)": (ev, yrs),
        f"first half (< {mid.date()})": (ev[ev.bar_date < mid], yrs / 2),
        f"second half (>= {mid.date()})": (ev[ev.bar_date >= mid], yrs / 2),
        "2021+": (ev[ev.bar_date >= "2021-01-01"], (end - pd.Timestamp("2021-01-01")).days / 365.25),
        "sample A": (ev[ev.ticker.isin(a)], yrs), "sample B": (ev[ev.ticker.isin(b)], yrs),
    }
    pd.set_option("display.width", 200)
    for h in H:
        print(f"\n===== horizon {h} trading days: excess vs SPY from next open after the filing date, net of costs; "
              f"vs_univ = gross excess over the same-date universe average =====", file=out)
        for cname, (g, y) in cuts.items():
            tab = pd.DataFrame({k: stat(x, h, y) for k, x in g.groupby("kind", sort=False)}).T
            print(f"\n-- {cname}", file=out)
            print(tab.round(3).to_string() if len(tab) else "(no events)", file=out)
    print("\n===== robustness: gross excess over the same-date universe average (vs_univ, %) and date-clustered t =====",
          file=out)
    rows = {}
    for k in ("cluster", "single CEO/CFO >= $100k", "any purchase >= $10k"):
        g = ev[ev.kind == k]
        yr = g.bar_date.dt.year
        for cname, x in {"all": g, "without 2008-2009": g[~yr.isin([2008, 2009])],
                         "2021-2025 (full years)": g[(yr >= 2021) & (yr <= 2025)],
                         "1%-99% trimmed": g}.items():
            r = {"n": len(x)}
            for h in H:
                v = x.dropna(subset=[f"a{h}"])
                if cname.startswith("1%"):
                    lo, hi = v[f"a{h}"].quantile([0.01, 0.99])
                    v = v[(v[f"a{h}"] >= lo) & (v[f"a{h}"] <= hi)]
                r[f"vs_univ{h}%"] = 100 * v[f"a{h}"].mean()
                r[f"t{h}"] = _t(v[f"a{h}"], v.bar_date)
                r[f"median{h}%"] = 100 * v[f"a{h}"].median()
            rows[(k, cname)] = r
    print(pd.DataFrame(rows).T.round(2).to_string(), file=out)
    cl = ev[ev.kind == "cluster"]
    if len(cl):
        print("\n===== cluster events by year (net excess %, mean) =====", file=out)
        by = cl.groupby(cl.bar_date.dt.year).agg(n=("n20", "size"), net5=("n5", "mean"), net20=("n20", "mean"),
                                                 net60=("n60", "mean"), vs_univ20=("a20", "mean"))
        by[["net5", "net20", "net60", "vs_univ20"]] *= 100
        print(by.round(2).to_string(), file=out)
        print("\n===== cluster events: median trade size and typical concurrency =====", file=out)
        print(f"median cluster value ${cl.value.median():,.0f}; median insiders {cl.n_insiders.median():.0f}; "
              f"mean cost {100 * cl.cost.mean():.3f}% round trip", file=out)
        for h in H:
            print(f"  holding {h}d: about {len(cl) / yrs * h / 252:.1f} positions open at once on average", file=out)


# ----------------------------------------------------------------------------------------------- main
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out", help="output directory")
    ap.add_argument("--first", default="2006q1")
    ap.add_argument("--last", default="2026q2")
    ap.add_argument("--years", type=int, default=21, help="years of daily price history to load")
    ap.add_argument("--refresh", action="store_true", help="refresh/backfill cached prices via yfinance first "
                                                           "(needed once: the shared cache holds 1-8 years)")
    args = ap.parse_args()
    from auto_invest.config import get_settings
    from auto_invest.data.universe import load_universe, representative_sample
    from auto_invest.data.yfinance_provider import YFinanceProvider
    from auto_invest.store.repo import Repo

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    s = get_settings()
    uni_rows = load_universe(s.data_dir)
    uni = [u["symbol"] for u in uni_rows]
    a = representative_sample(uni, 80)
    b = representative_sample([x for x in uni if x not in a], 80, seed=29)
    stocks = {u["symbol"]: u["name"] for u in uni_rows if not u["is_etf"]}

    t0 = time.time()
    zips = download(quarters(args.first, args.last), Path(s.data_dir) / "sec_insider")
    parts = [parse_quarter(p) for p in zips]
    purch, syms = load_parts(parts)
    print(f"parsed {len(zips)} quarters, {len(purch):,} code-P rows in {time.time() - t0:.0f}s", flush=True)

    cik2t, _ = map_ciks(syms, stocks)
    purch["ticker"] = purch.cik.map(cik2t)
    unmapped = sorted(set(stocks) - set(cik2t.values()))
    same = (purch.dropna(subset=["ticker"]).filing_symbol.map(norm_symbol) == purch.dropna(subset=["ticker"]).ticker)
    print(f"mapped {len(set(cik2t.values()))}/{len(stocks)} universe stocks to {len(cik2t)} CIKs; "
          f"{100 * same.mean():.1f}% of mapped purchase rows carry today's symbol; unmapped: {unmapped[:40]}",
          flush=True)
    purch = purch.dropna(subset=["ticker"])
    purch.to_csv(out_dir / "purchases.csv.gz", index=False)

    ev = build_events(purch)
    repo = Repo.from_path(s.db_path)
    want = sorted(set(ev.ticker) | set(stocks) | {"SPY"})
    since = pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=365 * args.years)
    if args.refresh:  # download / extend the cached daily bars (yfinance) before reading them
        YFinanceProvider(repo).get_daily(want, years=args.years)
    bars = {x: repo.get_bars(x, "1d", start=since.to_pydatetime()) for x in want}
    bars = {x: v for x, v in bars.items() if not v.empty}
    panel = returns_panel({k: v for k, v in bars.items() if k != "SPY"}, bars["SPY"])
    ev = attach_returns(ev, panel)
    ev.to_csv(out_dir / "events.csv", index=False)
    start = max(pd.Timestamp(f"{args.first[:4]}-01-01"), min(p.index[0] for p in panel.values()))
    end = ev.dropna(subset=["x60"]).bar_date.max()
    with open(out_dir / "results.txt", "w") as f:
        print(f"universe {len(stocks)} stocks, prices from {start.date()}, events through {end.date()}; "
              f"sample A {len(a)}, sample B {len(b)}", file=f)
        print(f"CIK mapping: {len(set(cik2t.values()))}/{len(stocks)} stocks; unmapped {unmapped}", file=f)
        report(ev, set(a), set(b), start, end, f)
    print((out_dir / "results.txt").read_text())
    print(f"done in {time.time() - t0:.0f}s", file=sys.stderr)


if __name__ == "__main__":
    main()
