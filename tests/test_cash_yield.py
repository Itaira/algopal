"""Idle cash earns interest (T-bill rate) in the SimBroker and in backtests, reported separately."""
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from auto_invest import clock
from auto_invest.backtest import cash
from auto_invest.backtest.engine import BacktestEngine
from auto_invest.broker.base import OrderRequest
from auto_invest.broker.sim import SimBroker
from auto_invest.risk.profile import RiskProfile
from auto_invest.store.repo import Repo
from auto_invest.strategies.base import Strategy


def daily(n=253, start="2024-01-02", px=100.0):
    idx = pd.bdate_range(start, periods=n, tz="UTC")
    c = np.full(n, px)
    return pd.DataFrame({"open": c, "high": c + 1, "low": c - 1, "close": c, "volume": 1e6}, index=idx)


class Idle(Strategy):
    key, name, warmup_bars = "idle", "Idle", 5

    def signals(self, bars, ctx):
        return []


def test_sim_broker_accrues_daily_interest_on_idle_cash():
    repo = Repo.from_path(":memory:")
    b = SimBroker(repo, starting_cash=100_000, cash_yield=0.0365)
    with clock.frozen(datetime(2026, 3, 2, 15)):
        assert b.accrue_interest() == 0.0                  # first call only starts the day count
    with clock.frozen(datetime(2026, 3, 2, 20)):
        assert b.accrue_interest() == 0.0                  # same day: nothing more
    with clock.frozen(datetime(2026, 3, 5, 15)):           # three calendar days later
        got = b.accrue_interest()
    assert got == pytest.approx(100_000 * ((1 + 0.0365 / 365) ** 3 - 1))
    assert b.cash == pytest.approx(100_000 + got) and b.interest_earned == pytest.approx(got)
    again = SimBroker(repo, starting_cash=100_000, cash_yield=0.0365)     # restart keeps cash, total and date
    assert again.cash == pytest.approx(b.cash) and again.interest_earned == pytest.approx(got)
    with clock.frozen(datetime(2026, 3, 5, 18)):
        assert again.accrue_interest() == 0.0


async def test_sim_broker_interest_only_on_cash_not_positions():
    repo = Repo.from_path(":memory:")
    b = SimBroker(repo, starting_cash=100_000, slippage_pct=0.0, commission_per_share=0.0, min_commission=0.0,
                  cash_yield=0.0365)
    b.set_prices({"AAA": 100.0})
    await b.submit_bracket(OrderRequest(symbol="AAA", qty=600, side="buy", stop_loss=90.0, strategy="t"))
    with clock.frozen(datetime(2026, 3, 2, 15)):
        b.accrue_interest()
    with clock.frozen(datetime(2026, 3, 3, 15)):
        got = b.accrue_interest()
    assert got == pytest.approx(40_000 * 0.0365 / 365)
    acct = await b.get_account()
    assert acct.equity == pytest.approx(100_000 + got)


def test_backtest_constant_cash_yield_is_reported_separately():
    df = daily()
    rep = BacktestEngine(Idle(), {"AAA": df}, cash_yield=0.05).run()
    days = (df.index[-1] - df.index[0]).days
    assert rep.equity.iloc[-1] == pytest.approx(100_000 * (1 + 0.05 / 365) ** days, rel=1e-9)
    m = rep.metrics
    assert m["interest_earned"] == pytest.approx(rep.equity.iloc[-1] - 100_000)
    assert m["interest_return"] == pytest.approx(m["total_return"])
    assert m["total_return_ex_interest"] == pytest.approx(0.0, abs=1e-12)
    assert m["cash_yield_avg"] == pytest.approx(0.05)
    assert BacktestEngine(Idle(), {"AAA": df}).run().metrics["interest_earned"] == 0.0   # default: off


def test_backtest_uses_a_historical_rate_series():
    df = daily()
    half = df.index[len(df) // 2]
    rates = pd.Series(np.where(df.index < half, 0.0, 0.04), index=df.index)
    rep = BacktestEngine(Idle(), {"AAA": df}, cash_yield=rates).run()
    assert rep.equity.loc[:half].iloc[-2] == 100_000          # nothing while the rate was 0
    assert rep.equity.iloc[-1] > 100_000
    assert 0.0 < rep.metrics["cash_yield_avg"] < 0.04


def test_backtest_interest_on_uninvested_cash_only():
    df = daily(px=100.0)

    class BuyOnce(Strategy):
        key, name, warmup_bars = "b1", "B1", 5

        def signals(self, bars, ctx):
            from auto_invest.strategies.base import Signal, last_ts

            d = bars["AAA"]
            if len(d) == 6 and not ctx.held:
                return [Signal(self.key, "AAA", last_ts(d), entry_price=100.0, stop=50.0)]
            return []

    prof = RiskProfile(name="t", risk_per_trade=1.0, max_position_pct=0.5)
    rep = BacktestEngine(BuyOnce(), {"AAA": df}, prof, slippage=0, commission=0, min_commission=0,
                         cash_yield=0.05).run()
    idle = BacktestEngine(Idle(), {"AAA": df}, cash_yield=0.05).run()
    # half the account sits in the stock (flat price), so roughly half the interest
    assert rep.metrics["interest_earned"] == pytest.approx(idle.metrics["interest_earned"] / 2, rel=0.03)


def test_tbill_rates_from_provider_and_sanity_fallback():
    class Stub:
        def __init__(self, close):
            self.close = close

        def get_daily(self, symbols, years=5):
            d = daily(n=60)
            d["close"] = self.close
            return {"^IRX": d}

    r = cash.tbill_rates(Stub(3.9), years=1)
    assert r is not None and r.iloc[-1] == pytest.approx(0.039)
    assert cash.tbill_rates(Stub(95.0), years=1) is None          # not a rate (e.g. synthetic data): ignored
    assert cash.cash_yield_for(Stub(95.0), years=1, constant=0.04, history=True) == 0.04
    assert cash.cash_yield_for(Stub(3.9), years=1, constant=0.04, history=False) == 0.04
    got = cash.cash_yield_for(Stub(3.9), years=1, constant=0.04, history=True)
    assert isinstance(got, pd.Series) and cash.describe(got) == "13-week T-bill (^IRX) history"
    assert cash.latest_rate(Stub(3.9)) == pytest.approx(0.039)


def test_run_one_reports_cash_yield(tmp_path, monkeypatch):
    from auto_invest.backtest.__main__ import run_one
    from auto_invest.data.fake_provider import FakeProvider

    repo = Repo.from_path(":memory:")
    payload = run_one("rsi2_reversion", FakeProvider(seed=2), repo, 2, ["AAPL", "MSFT"],
                      RiskProfile.from_name("moderate"), tmp_path, walk=False)
    assert payload["metrics"]["interest_earned"] > 0
    assert "cash_yield" in payload["config"] and "interest" in payload["note"]


def test_sharpe_is_on_returns_above_the_cash_rate():
    """Interest on idle cash must not look like skill: an account that only holds cash has a Sharpe of 0."""
    df = daily()
    rep = BacktestEngine(Idle(), {"AAA": df}, cash_yield=0.05).run()
    assert rep.metrics["total_return"] > 0.04 and rep.metrics["sharpe"] == 0.0
    assert rep.rf is not None and rep.rf.sum() == pytest.approx(np.log1p(rep.metrics["total_return"]), rel=0.01)


def test_benchmark_sharpe_uses_the_same_risk_free_rate():
    from auto_invest.backtest import benchmark as bm

    idx = pd.bdate_range("2024-01-02", periods=300, tz="UTC")
    rng = np.random.default_rng(1)
    eq = pd.Series(100 * np.cumprod(1 + rng.normal(0.0005, 0.01, 300)), index=idx)
    rf = pd.Series(0.0002, index=idx)
    assert bm.summary(eq, rf=rf)["sharpe"] < bm.summary(eq)["sharpe"]
