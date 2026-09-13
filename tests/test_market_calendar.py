"""NYSE calendar: holidays and early closes in the live market clock, the agents and the backtester."""
from datetime import date, datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from auto_invest import clock, market_calendar as mc
from auto_invest.agents import market_hours as mh

ET = ZoneInfo("America/New_York")


def et(y, m, d, hh, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=ET)


def test_calendar_knows_holidays_and_early_closes():
    assert not mc.is_trading_day(date(2026, 11, 26))       # Thanksgiving
    assert not mc.is_trading_day(date(2026, 4, 3))         # Good Friday
    assert not mc.is_trading_day(date(2027, 1, 1))         # New Year's Day
    assert not mc.is_trading_day(date(2026, 11, 28))       # Saturday
    assert mc.is_trading_day(date(2026, 11, 27))
    assert mc.is_early_close(date(2026, 11, 27)) and mc.is_early_close(date(2026, 12, 24))
    assert not mc.is_early_close(date(2026, 11, 30))
    op, cl = mc.session_hours(date(2026, 11, 27))
    assert (op.hour, op.minute, cl.hour, cl.minute) == (9, 30, 13, 0) and cl.tzinfo is not None
    assert mc.session_hours(date(2026, 11, 26)) is None
    assert mc.next_trading_day(date(2026, 12, 31)) == date(2027, 1, 4)


def test_market_hours_respect_holidays():
    assert not mh.is_market_open(et(2026, 11, 26, 11))                 # Thanksgiving morning
    assert not mh.is_after_close(et(2026, 11, 26, 17))                 # no session, so no "after the close"
    assert mh.next_open(et(2026, 11, 25, 17)) == et(2026, 11, 27, 9, 30)
    assert mh.next_open(et(2026, 12, 31, 17)) == et(2027, 1, 4, 9, 30)
    assert mh.next_open(et(2026, 11, 27, 8)) == et(2026, 11, 27, 9, 30)


def test_market_hours_respect_early_close():
    assert mh.is_market_open(et(2026, 11, 27, 12, 30))
    assert not mh.is_market_open(et(2026, 11, 27, 13, 0))
    assert mh.is_after_close(et(2026, 11, 27, 13, 30))
    assert mh.minutes_to_close(et(2026, 11, 27, 12, 50)) == 10
    assert mh.minutes_to_close(et(2026, 11, 30, 15, 50)) == 10
    clk = mh.market_clock(et(2026, 11, 27, 11))
    assert clk["open"] and clk["early_close"] and clk["close_et"].startswith("2026-11-27T13:00")
    assert mh.market_clock(et(2026, 11, 26, 11))["holiday"]


def test_clock_override():
    with clock.frozen(et(2026, 11, 27, 12, 56)):
        assert mh.is_market_open() and mh.minutes_to_close() == 4
        assert clock.now().tzinfo is not None
    assert clock.now().year >= 2026


def test_regular_session_mask_drops_holidays_and_late_bars():
    idx = pd.DatetimeIndex([et(2026, 11, 26, 10), et(2026, 11, 27, 12, 55), et(2026, 11, 27, 13, 0),
                            et(2026, 11, 27, 15, 0), et(2026, 11, 30, 9, 30), et(2026, 11, 30, 15, 55),
                            et(2026, 11, 30, 16, 0)]).tz_convert("UTC")
    assert mc.regular_session_mask(idx).tolist() == [False, True, False, False, True, True, False]


async def test_intraday_agent_flattens_before_an_early_close(tmp_path, monkeypatch):
    from auto_invest.agents.orchestrator import Orchestrator
    from auto_invest.broker.base import OrderRequest
    from auto_invest.broker.sim import SimBroker
    from auto_invest.config import Settings
    from auto_invest.data.fake_provider import FakeProvider
    from auto_invest.store.repo import Repo

    async def _noop(self):
        return None

    monkeypatch.setattr(Orchestrator, "refresh_regime", _noop)
    settings = Settings(_env_file=None, data_dir=tmp_path, broker="sim", data_provider="fake", auto_start=False)
    repo = Repo.from_path(":memory:")
    broker = SimBroker(repo, starting_cash=100_000)
    orch = Orchestrator(settings, repo, FakeProvider(seed=3), broker)
    agent = orch.strategy_agents["orb_stocks_in_play"]            # 5-minute agent, flat before the close
    orch.allocations["orb_stocks_in_play"] = 0.1
    broker.prices["AAPL"] = 100.0
    await broker.submit_bracket(OrderRequest(symbol="AAPL", qty=10, side="buy", stop_loss=95.0,
                                             strategy="orb_stocks_in_play", meta={"exit_at_close": True}))
    repo.set_watchlist([dict(symbol="AAPL", rank=1, score=1.0)])
    with clock.frozen(et(2026, 11, 27, 12, 40)):                  # 20 minutes before the 13:00 close
        await agent.run_once()
    assert repo.open_positions("orb_stocks_in_play")
    with clock.frozen(et(2026, 11, 27, 12, 56)):                  # 12:56 on a half day: flatten now, not at 15:55
        msg = await agent.run_once()
    assert "MOC" in msg and not repo.open_positions("orb_stocks_in_play")


def test_backtest_flattens_intraday_at_the_early_close():
    from auto_invest.backtest.engine import BacktestEngine
    from auto_invest.risk.profile import RiskProfile
    from auto_invest.strategies.base import Signal, Strategy, last_ts

    class OpenOnce(Strategy):
        key, name, timeframe, warmup_bars = "once", "Once", "5m", 3

        def signals(self, bars, ctx):
            out = []
            for sym, df in bars.items():
                t = df.index[-1].tz_convert(ET)
                if (t.hour, t.minute) == (10, 0):
                    c = float(df["close"].iloc[-1])
                    out.append(Signal(self.key, sym, last_ts(df), entry_price=c, stop=c * 0.5, exit_at_close=True))
            return out

    # a data feed that (wrongly) has a full 9:30-16:00 day on the 2026-11-27 half day
    days = [date(2026, 11, 25), date(2026, 11, 27)]
    stamps = [pd.Timestamp(datetime(d.year, d.month, d.day, 9, 30), tz=ET) + pd.Timedelta(minutes=5 * i)
              for d in days for i in range(78)]
    idx = pd.DatetimeIndex(stamps).tz_convert("UTC")
    px = np.linspace(100, 101, len(idx))
    df = pd.DataFrame({"open": px, "high": px + 0.1, "low": px - 0.1, "close": px, "volume": 1e5}, index=idx)
    rep = BacktestEngine(OpenOnce(), {"AAA": df}, RiskProfile(name="t", max_position_pct=0.5),
                         slippage=0.0, commission=0.0, min_commission=0.0).run()
    closes = pd.to_datetime(rep.trades["closed"]).dt.tz_convert(ET)
    assert len(rep.trades) == 2 and set(rep.trades["reason"]) == {"moc"}
    assert [(c.hour, c.minute) for c in closes] == [(15, 55), (12, 55)]
