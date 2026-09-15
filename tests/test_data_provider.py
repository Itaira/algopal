import pandas as pd
from datetime import timedelta

from auto_invest.data.base import normalize_bars
from auto_invest.data.fake_provider import FakeProvider
from auto_invest.data.universe import ETFS, FALLBACK_STOCKS, load_universe
from auto_invest.data.yfinance_provider import YFinanceProvider
from auto_invest.store.repo import Repo


def test_fake_provider_shapes_and_determinism():
    p1, p2 = FakeProvider(seed=1), FakeProvider(seed=1)
    d1, d2 = p1.get_daily(["SPY", "AAPL"], years=2), p2.get_daily(["SPY", "AAPL"], years=2)
    assert list(d1["SPY"].columns) == ["open", "high", "low", "close", "volume"]
    assert len(d1["SPY"]) == 504 and d1["SPY"].index.tz is not None
    assert (d1["AAPL"]["close"] == d2["AAPL"]["close"]).all()
    assert (d1["SPY"]["high"] >= d1["SPY"][["open", "close"]].max(axis=1)).all()
    intra = p1.get_intraday(["SPY"], days=3)["SPY"]
    assert len(intra) == 234
    assert p1.get_quotes(["SPY"])["SPY"] > 0
    assert p1.get_news("SPY")[0]["symbol"] == "SPY"


def test_fake_provider_is_deterministic_across_processes():
    """The seed must fix the walk in every process: Python randomizes str hashes per process (PYTHONHASHSEED),
    which once made tests pass or fail depending on the run."""
    import os
    import subprocess
    import sys

    code = ("from auto_invest.data.fake_provider import FakeProvider; "
            "print(FakeProvider(seed=3).get_daily(['AAPL'], years=1)['AAPL']['close'].round(6).tolist()[-5:])")
    outs = {subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                           env={**os.environ, "PYTHONHASHSEED": h}).stdout for h in ("1", "2")}
    assert len(outs) == 1


def test_normalize_bars_handles_yahoo_style():
    idx = pd.date_range("2024-01-01", periods=3, freq="D")  # naive
    df = pd.DataFrame({"Open": [1, 2, 3], "High": [2, 3, 4], "Low": [0, 1, 2], "Close": [1.5, 2.5, 3.5],
                       "Volume": [10, 20, 30]}, index=idx)
    out = normalize_bars(df)
    assert out.index.tz is not None and out["close"].tolist() == [1.5, 2.5, 3.5]


def test_yfinance_provider_uses_cache(monkeypatch):
    repo = Repo.from_path(":memory:")
    prov = YFinanceProvider(repo)
    calls = []
    fake = FakeProvider(seed=3)

    def fake_download(symbols, interval, start=None, period=None):
        calls.append((tuple(symbols), interval))
        return {s: fake.get_daily([s], years=1)[s] for s in symbols}

    monkeypatch.setattr(prov, "_download", fake_download)
    bars = prov.get_daily(["AAPL", "MSFT"], years=1)
    assert len(bars["AAPL"]) > 200 and len(calls) == 1
    bars2 = prov.get_daily(["AAPL", "MSFT"], years=1)  # within TTL -> no new download
    assert len(calls) == 1 and len(bars2["MSFT"]) == len(bars["MSFT"])


def test_universe_fallback(tmp_path):
    def boom():
        raise RuntimeError("offline")

    u = load_universe(tmp_path, fetch=boom)
    syms = {m["symbol"] for m in u}
    assert "SPY" in syms and "AAPL" in syms
    assert len(u) == len(FALLBACK_STOCKS) + len(ETFS)
    assert not (tmp_path / "universe.json").exists()


def test_universe_cache(tmp_path):
    def ok():
        return [{"symbol": f"S{i}", "name": "", "sector": "X", "is_etf": False} for i in range(450)]

    u = load_universe(tmp_path, fetch=ok)
    assert (tmp_path / "universe.json").exists() and len(u) == 450 + len(ETFS)

    def boom():
        raise RuntimeError("offline")

    assert len(load_universe(tmp_path, fetch=boom)) == 450 + len(ETFS)  # served from cache


def test_yfinance_provider_incremental_refresh(monkeypatch):
    repo = Repo.from_path(":memory:")
    prov = YFinanceProvider(repo, daily_ttl_hours=0)  # every call refreshes
    fake = FakeProvider(seed=4)
    starts = []

    def fake_download(symbols, interval, start=None, period=None):
        starts.append(start)
        return {s: fake.get_daily([s], years=1)[s] for s in symbols}

    monkeypatch.setattr(prov, "_download", fake_download)
    prov.get_daily(["AAPL"], years=1)
    prov.get_daily(["AAPL"], years=1)  # second call: cached bars exist -> incremental window, no tz error
    assert len(starts) == 2 and starts[1] > starts[0] and starts[1].tzinfo is None
    prov.get_daily(["AAPL", "MSFT"], years=1)  # a new symbol in the batch forces full history again
    assert starts[2] < starts[1]


def test_yfinance_provider_backfills_short_history(monkeypatch):
    """A symbol cached with 1 year must be backfilled when 3 years are requested (once per process, so a
    recently listed stock with little history does not trigger a full download on every call)."""
    repo = Repo.from_path(":memory:")
    prov = YFinanceProvider(repo, daily_ttl_hours=0)
    fake = FakeProvider(seed=5)
    starts = []

    def fake_download(symbols, interval, start=None, period=None):
        starts.append(start)
        return {s: fake.get_daily([s], years=1)[s] for s in symbols}

    monkeypatch.setattr(prov, "_download", fake_download)
    prov.get_daily(["AAPL"], years=1)
    prov.get_daily(["AAPL"], years=3)         # cache holds 1 year only -> download from 3 years back
    assert starts[1] < starts[0] - timedelta(days=365)
    prov.get_daily(["AAPL"], years=3)         # still short (the source has no more) -> incremental, no retry
    assert starts[2] > starts[0]
