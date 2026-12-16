"""Download and cache Yahoo analyst rating changes (and split history) per ticker, politely.

    uv run python research/analyst_fetch.py [ab|all] [sleep_seconds]

Writes data/analyst_raw/<SYM>.pkl = {"ud": upgrades_downgrades DataFrame, "splits": Series, "fetched": iso time}.
Tickers already cached are skipped, so reruns never refetch. Order: sample A, sample B, then (with "all") the rest
of today's S&P 500. Also backfills ~15 years of daily bars for the same tickers and SPY into the local bar cache,
then downloads split-adjusted (not dividend-adjusted) closes to data/analyst_raw/_close_unadj.pkl.
`closes` as the first argument runs only that last step. The pickles are this script's own local cache (trusted)."""
import pickle
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from auto_invest.config import get_settings
from auto_invest.data.universe import load_universe, representative_sample

RAW = Path("data/analyst_raw")


def samples():
    s = get_settings()
    uni_all = load_universe(s.data_dir)
    uni = [u["symbol"] for u in uni_all]                     # same list the event study sampled from (incl. ETFs)
    etfs = {u["symbol"] for u in uni_all if u.get("is_etf")}
    a = representative_sample(uni, 80)
    b = representative_sample([x for x in uni if x not in a], 80, seed=29)
    rest = [x for x in uni if x not in a and x not in b]
    return ([x for x in a if x not in etfs], [x for x in b if x not in etfs], [x for x in rest if x not in etfs])


def fetch_one(sym: str) -> dict:
    import yfinance as yf
    t = yf.Ticker(sym)
    ud = t.upgrades_downgrades
    if ud is None:
        ud = pd.DataFrame()
    try:
        splits = t.splits
    except Exception:  # noqa: BLE001
        splits = pd.Series(dtype=float)
    return {"ud": ud, "splits": splits, "fetched": datetime.now(UTC).isoformat()}


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "ab"
    pause = float(sys.argv[2]) if len(sys.argv) > 2 else 1.5
    a, b, rest = samples()
    if which == "closes":                       # only the unadjusted-close step (everything else already cached)
        fetch_unadjusted_closes(a + b + rest)
        return
    todo = a + b + (rest if which == "all" else [])
    RAW.mkdir(parents=True, exist_ok=True)
    n_new = 0
    for i, sym in enumerate(todo):
        f = RAW / f"{sym}.pkl"
        if f.exists():
            continue
        for attempt in range(3):
            try:
                d = fetch_one(sym)
                break
            except Exception as e:  # noqa: BLE001
                print(sym, "failed", attempt + 1, e, flush=True)
                time.sleep(10 * (attempt + 1))
        else:
            continue
        f.write_bytes(pickle.dumps(d))
        n_new += 1
        print(i, sym, len(d["ud"]), "ratings", flush=True)
        time.sleep(pause)
    print("fetched", n_new, "new tickers", flush=True)
    # daily bars back to 2011 (ratings history starts ~2012), through the normal cached provider
    from auto_invest.data.yfinance_provider import YFinanceProvider
    from auto_invest.store.repo import Repo
    repo = Repo.from_path(get_settings().db_path)
    prov = YFinanceProvider(repo)
    prov.get_daily(sorted(set(todo) | {"SPY"}), years=15)
    print("bars backfilled", flush=True)
    fetch_unadjusted_closes(todo)


def fetch_unadjusted_closes(syms, pause: float = 3.0):
    """Split-adjusted but NOT dividend-adjusted closes (yfinance auto_adjust=False 'Close'), batches of 50.
    Combined with the split history this gives the actual quoted price, the scale analysts' price targets use."""
    import yfinance as yf
    f = RAW / "_close_unadj.pkl"
    have = pickle.loads(f.read_bytes()) if f.exists() else {}
    have = {k: v for k, v in have.items() if len(v)}
    todo = [s for s in syms if s not in have]
    for i in range(0, len(todo), 50):
        batch = todo[i:i + 50]
        raw = yf.download(batch, start="2011-01-01", interval="1d", auto_adjust=False, group_by="ticker",
                          threads=True, progress=False)
        for s in batch:
            if isinstance(raw.columns, pd.MultiIndex) and s in raw.columns.get_level_values(0):
                cl = raw[s]["Close"].dropna()
                if len(cl):                       # failed (rate-limited) downloads come back empty: retry next run
                    have[s] = cl
        f.write_bytes(pickle.dumps(have))
        print("unadjusted closes", len(have), flush=True)
        time.sleep(pause)


if __name__ == "__main__":
    main()
