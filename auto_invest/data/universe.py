"""Tradable universe: S&P 500 constituents (cached) + liquid ETFs, with an offline fallback."""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

log = logging.getLogger(__name__)

ETFS = [("SPY", "Index"), ("QQQ", "Index"), ("IWM", "Index"), ("DIA", "Index"), ("XLK", "Technology"),
        ("XLF", "Financials"), ("XLE", "Energy"), ("XLV", "Health Care"), ("XLY", "Consumer Discretionary"),
        ("XLI", "Industrials"), ("XLP", "Consumer Staples"), ("XLU", "Utilities"), ("XLB", "Materials"),
        ("XLRE", "Real Estate"), ("XLC", "Communication Services"), ("GLD", "Commodity"), ("TLT", "Bonds"),
        ("EFA", "International"), ("AGG", "Bonds"), ("IEF", "Bonds"),
        ("SSO", "Index")]

FALLBACK_STOCKS = [
    ("AAPL", "Information Technology"), ("MSFT", "Information Technology"), ("NVDA", "Information Technology"),
    ("AVGO", "Information Technology"), ("AMD", "Information Technology"), ("CRM", "Information Technology"),
    ("ORCL", "Information Technology"), ("ADBE", "Information Technology"), ("CSCO", "Information Technology"),
    ("INTC", "Information Technology"), ("QCOM", "Information Technology"), ("TXN", "Information Technology"),
    ("AMZN", "Consumer Discretionary"), ("TSLA", "Consumer Discretionary"), ("HD", "Consumer Discretionary"),
    ("MCD", "Consumer Discretionary"), ("NKE", "Consumer Discretionary"), ("LOW", "Consumer Discretionary"),
    ("SBUX", "Consumer Discretionary"), ("BKNG", "Consumer Discretionary"), ("TJX", "Consumer Discretionary"),
    ("GOOGL", "Communication Services"), ("META", "Communication Services"), ("NFLX", "Communication Services"),
    ("DIS", "Communication Services"), ("CMCSA", "Communication Services"), ("T", "Communication Services"),
    ("VZ", "Communication Services"), ("TMUS", "Communication Services"),
    ("BRK-B", "Financials"), ("JPM", "Financials"), ("V", "Financials"), ("MA", "Financials"), ("BAC", "Financials"),
    ("WFC", "Financials"), ("GS", "Financials"), ("MS", "Financials"), ("AXP", "Financials"), ("BLK", "Financials"),
    ("C", "Financials"), ("SCHW", "Financials"),
    ("UNH", "Health Care"), ("LLY", "Health Care"), ("JNJ", "Health Care"), ("ABBV", "Health Care"),
    ("MRK", "Health Care"), ("PFE", "Health Care"), ("TMO", "Health Care"), ("ABT", "Health Care"),
    ("DHR", "Health Care"), ("AMGN", "Health Care"), ("ISRG", "Health Care"), ("GILD", "Health Care"),
    ("XOM", "Energy"), ("CVX", "Energy"), ("COP", "Energy"), ("SLB", "Energy"), ("EOG", "Energy"),
    ("PG", "Consumer Staples"), ("KO", "Consumer Staples"), ("PEP", "Consumer Staples"), ("COST", "Consumer Staples"),
    ("WMT", "Consumer Staples"), ("PM", "Consumer Staples"), ("MDLZ", "Consumer Staples"), ("CL", "Consumer Staples"),
    ("CAT", "Industrials"), ("GE", "Industrials"), ("HON", "Industrials"), ("UNP", "Industrials"),
    ("RTX", "Industrials"), ("BA", "Industrials"), ("DE", "Industrials"), ("LMT", "Industrials"), ("UPS", "Industrials"),
    ("ETN", "Industrials"), ("ADP", "Industrials"),
    ("LIN", "Materials"), ("SHW", "Materials"), ("FCX", "Materials"), ("NEM", "Materials"),
    ("NEE", "Utilities"), ("SO", "Utilities"), ("DUK", "Utilities"),
    ("PLD", "Real Estate"), ("AMT", "Real Estate"), ("EQIX", "Real Estate"),
]

WIKI_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
CACHE_TTL_S = 7 * 24 * 3600


def fetch_sp500() -> list[dict]:
    """Fetch S&P 500 constituents from Wikipedia. Raises on failure."""
    import pandas as pd

    tables = pd.read_html(WIKI_URL, storage_options={"User-Agent": "Mozilla/5.0"})
    df = tables[0]
    cols = {c.lower(): c for c in df.columns}
    sym_col = cols.get("symbol")
    sec_col = cols.get("gics sector")
    name_col = cols.get("security")
    out = []
    for _, r in df.iterrows():
        sym = str(r[sym_col]).replace(".", "-").strip()
        out.append({"symbol": sym, "name": str(r[name_col]) if name_col else "",
                    "sector": str(r[sec_col]) if sec_col else "", "is_etf": False})
    if len(out) < 400:
        raise ValueError("unexpected S&P 500 table size")
    return out


def load_universe(data_dir: Path | str, fetch=fetch_sp500, use_cache: bool = True) -> list[dict]:
    """S&P 500 from cache/Wikipedia, else fallback list; ETFs always appended."""
    data_dir = Path(data_dir)
    cache = data_dir / "universe.json"
    stocks: list[dict] | None = None
    if use_cache and cache.exists() and time.time() - cache.stat().st_mtime < CACHE_TTL_S:
        try:
            stocks = json.loads(cache.read_text())
        except Exception:  # noqa: BLE001
            stocks = None
    if stocks is None:
        try:
            stocks = fetch()
            data_dir.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(stocks))
        except Exception as e:  # noqa: BLE001
            log.warning("universe fetch failed (%s); using bundled fallback list", e)
            if cache.exists():
                try:
                    stocks = json.loads(cache.read_text())
                except Exception:  # noqa: BLE001
                    stocks = None
            if stocks is None:
                stocks = [{"symbol": s, "name": s, "sector": sec, "is_etf": False} for s, sec in FALLBACK_STOCKS]
    etfs = [{"symbol": s, "name": s, "sector": sec, "is_etf": True} for s, sec in ETFS]
    seen = set()
    out = []
    for m in stocks + etfs:
        if m["symbol"] not in seen:
            seen.add(m["symbol"])
            out.append(m)
    return out


def sector_of(universe: list[dict]) -> dict[str, str]:
    return {m["symbol"]: m.get("sector", "") for m in universe}


def representative_sample(symbols: list[str], n: int, seed: int = 13) -> list[str]:
    """A reproducible random sample across the whole list (the S&P list is sorted by company name, so taking
    the first n would test mostly companies starting with A or B). Returns all symbols if n >= len."""
    import random

    uniq = sorted(dict.fromkeys(symbols))
    if n >= len(uniq):
        return uniq
    return sorted(random.Random(seed).sample(uniq, n))
