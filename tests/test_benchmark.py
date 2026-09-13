"""SPY buy-and-hold and 60/40 benchmarks over the same window as every backtest."""
import math

import numpy as np
import pandas as pd
import pytest

from auto_invest.backtest import benchmark as bm


def series(values, start="2024-01-02", freq="B"):
    idx = pd.date_range(start, periods=len(values), freq=freq, tz="UTC")
    return pd.Series(np.asarray(values, dtype=float), index=idx)


def test_buy_and_hold_tracks_the_close_over_the_same_window():
    close = series(np.linspace(100, 150, 300))
    idx = close.index[50:250]
    eq = bm.buy_and_hold(close, idx, 100_000)
    assert eq.index.equals(idx) and eq.iloc[0] == 100_000
    assert eq.iloc[-1] == pytest.approx(100_000 * close.iloc[249] / close.iloc[50])


def test_sixty_forty_rebalances_monthly():
    idx = pd.DatetimeIndex(["2024-01-31", "2024-02-29", "2024-03-28"], tz="UTC")
    spy = pd.Series([100.0, 110.0, 121.0], index=idx)
    bond = pd.Series([50.0, 50.0, 50.0], index=idx)
    eq = bm.sixty_forty(spy, bond, idx, 1.0)
    # month 1: 0.6 * 10% = +6%; weights reset to 60/40 at the new month; month 2: +6% again
    assert eq.iloc[-1] == pytest.approx(1.06 * 1.06)


def test_sixty_forty_drifts_inside_a_month():
    idx = pd.DatetimeIndex(["2024-01-02", "2024-01-03", "2024-01-04"], tz="UTC")
    spy = pd.Series([100.0, 110.0, 121.0], index=idx)
    bond = pd.Series([50.0, 50.0, 50.0], index=idx)
    eq = bm.sixty_forty(spy, bond, idx, 1.0)
    assert eq.iloc[-1] == pytest.approx(0.6 * 1.21 + 0.4)      # no rebalance within January


def test_summary_and_comparison_without_infinities():
    flat = series([100.0] * 300)
    s = bm.summary(flat)
    assert s["total_return"] == 0 and s["max_drawdown"] == 0 and s["return_per_dd"] is None
    up = series(np.linspace(100, 120, 300))
    bot = series(100_000 * np.r_[np.linspace(1, 0.9, 150), np.linspace(0.9, 1.05, 150)])
    out = bm.compare(bot, {"spy": up * 1000})
    assert out["spy"]["excess_return"] == pytest.approx(0.05 - 0.2)
    assert out["bot"]["return_per_dd"] == pytest.approx(out["bot"]["cagr"] / 0.1, rel=1e-6)
    assert all(v is None or math.isfinite(v) for d in out.values() for v in d.values() if not isinstance(v, str))


def test_intraday_window_starts_at_the_previous_close():
    daily = pd.Series([100.0, 101.0, 103.0], index=pd.DatetimeIndex(["2026-09-09", "2026-09-10", "2026-09-11"], tz="UTC"))
    idx = pd.DatetimeIndex(["2026-09-10 13:30", "2026-09-10 19:55", "2026-09-11 13:30", "2026-09-11 19:55"], tz="UTC")
    eq = bm.buy_and_hold(daily, idx, 1.0, bar=pd.Timedelta(minutes=5))
    # bars are stamped at their start; the 16:00 ET close (20:00 UTC) is known when the 19:55 bar ends
    assert eq.tolist() == pytest.approx([1.0, 1.01, 1.01, 1.03])


def test_run_one_adds_benchmarks(tmp_path):
    from auto_invest.backtest.__main__ import run_one
    from auto_invest.data.fake_provider import FakeProvider
    from auto_invest.risk.profile import RiskProfile
    from auto_invest.store.repo import Repo

    repo = Repo.from_path(":memory:")
    p = run_one("donchian_breakout", FakeProvider(seed=4), repo, 2, ["AAPL", "MSFT", "NVDA"],
                RiskProfile.from_name("moderate"), tmp_path, walk=False)
    b = p["benchmarks"]
    assert set(b) >= {"spy", "sixty_forty", "bot"} and b["spy"]["label"] == "SPY buy and hold"
    assert b["spy"]["excess_return"] == pytest.approx(p["metrics"]["total_return"] - b["spy"]["total_return"])
    assert p["metrics"]["return_per_dd"] == b["bot"]["return_per_dd"]
    assert [x[0] for x in p["benchmark_equity"]["spy"]] == [x[0] for x in p["equity"]]
    assert p["benchmark_equity"]["spy"][0][1] == pytest.approx(p["equity"][0][1])


def test_api_summary_includes_benchmarks_not_their_curves(tmp_path):
    from fastapi.testclient import TestClient

    from auto_invest.app import create_app
    from auto_invest.config import Settings

    settings = Settings(_env_file=None, data_dir=tmp_path, broker="sim", data_provider="fake", auto_start=False)
    with TestClient(create_app(settings)) as c:
        repo = c.app.state.repo
        repo.save_backtest("toy", dict(metrics={"total_return": 0.1, "profit_factor": float("inf")},
                                       config={}, equity=[["2024-01-02", 1.0]],
                                       benchmarks={"spy": {"total_return": 0.2}},
                                       benchmark_equity={"spy": [["2024-01-02", 1.0]]}))
        rows = c.get("/api/backtests?summary=true").json()
        assert rows[0]["benchmarks"]["spy"]["total_return"] == 0.2 and "benchmark_equity" not in rows[0]
        assert rows[0]["metrics"]["profit_factor"] is None                   # infinity is not valid JSON
        full = c.get("/api/backtests/toy").json()
        assert full["benchmark_equity"]["spy"][0][1] == 1.0
