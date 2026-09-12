import pandas as pd
import pytest

from auto_invest.agents import intraday_scanner as isc
from auto_invest.agents import stream_agent as sa
from auto_invest.agents import strategy_agent as sag
from auto_invest.agents.orchestrator import Orchestrator
from auto_invest.agents.strategy_agent import StrategyAgent
from auto_invest.broker.sim import SimBroker
from auto_invest.config import Settings
from auto_invest.data.fake_provider import FakeProvider
from auto_invest.store.repo import Repo
from auto_invest.strategies.base import Signal, Strategy, last_ts


class FastToy(Strategy):
    key, name, timeframe, warmup_bars, default_weight = "ftoy", "FastToy", "1m", 100, 0.2

    def signals(self, bars, ctx):
        out = []
        for sym, df in bars.items():
            if sym == "AAPL":
                c = float(df["close"].iloc[-1])
                out.append(Signal(self.key, sym, last_ts(df), entry_price=c, stop=c * 0.99, partial_at_r=1.0,
                                  breakeven_at_r=1.0, exit_at_close=True))
        return out


@pytest.fixture
def world(tmp_path, monkeypatch):
    settings = Settings(_env_file=None, data_dir=tmp_path, broker="sim", data_provider="fake", auto_start=False,
                        fast_tick_seconds=1, intraday_watchlist_size=5)
    repo = Repo.from_path(":memory:")
    provider = FakeProvider(seed=11)
    broker = SimBroker(repo, starting_cash=100_000)
    for mod in (isc, sa, sag, "auto_invest.agents.orchestrator"):
        monkeypatch.setattr(mod if not isinstance(mod, str) else __import__(mod, fromlist=["x"]), "is_market_open",
                            lambda now=None: True, raising=False)
    monkeypatch.setattr(isc, "minutes_since_open", lambda now=None: 10.0)
    monkeypatch.setattr(sag, "minutes_since_open", lambda now=None: 10.0)
    monkeypatch.setattr(sag, "minutes_to_close", lambda now=None: 300.0)

    async def _noop(self):
        return None

    monkeypatch.setattr(Orchestrator, "refresh_regime", _noop)
    monkeypatch.setattr("auto_invest.data.universe.fetch_sp500", lambda: (_ for _ in ()).throw(RuntimeError("offline")))
    orch = Orchestrator(settings, repo, provider, broker)
    return settings, repo, provider, broker, orch


async def test_intraday_scanner_picks_stocks_in_play(world):
    settings, repo, provider, broker, orch = world
    repo.set_watchlist([dict(symbol=s, rank=i + 1, score=1.0) for i, s in enumerate(["AAPL", "MSFT", "NVDA", "AMZN", "META", "JPM"])])
    msg = await orch.intraday_scanner.run_once()
    wl = repo.get_setting("intraday_watchlist")
    assert wl and wl["symbols"][:2] == ["SPY", "QQQ"] and len(wl["symbols"]) <= 7
    assert "symbols" in msg and orch.stream.subscribed >= set(wl["symbols"])


async def test_stream_agent_feeds_sim_broker_prices(world):
    settings, repo, provider, broker, orch = world
    orch.stream.subscribe(["AAPL"])
    msg = await orch.stream_agent.run_once()
    assert "AAPL" in orch.prices and orch.prices["AAPL"] == broker.prices["AAPL"] and "3 symbols" in msg


async def test_fast_agent_enters_once_per_bar_and_takes_partial(world):
    settings, repo, provider, broker, orch = world
    strat = FastToy()
    orch.strategies[strat.key] = strat
    orch.allocations[strat.key] = 0.2
    agent = StrategyAgent(strat, orch)
    orch.strategy_agents[strat.key] = agent
    repo.set_setting("intraday_watchlist", {"symbols": ["SPY", "QQQ", "AAPL"]})
    orch.stream.subscribe(["AAPL"])
    await orch.stream_agent.run_once()
    await orch.tick()
    assert agent.interval_s == 1 and agent.fast
    msg = await agent.run_once()
    assert "1 orders" in msg
    pos = repo.open_positions("ftoy")[0]
    assert pos["meta"]["exit_plan"]["partial_at_r"] == 1.0
    # same bars again -> nothing new
    assert "no new bars" in await agent.run_once()
    # price runs +1.5R on a new bar -> partial exit and breakeven stop
    df = orch.stream.get("AAPL")
    risk = pos["avg_price"] - pos["stop"]
    new = df.tail(1).copy()
    new.index = new.index + pd.Timedelta(minutes=1)
    new["open"] = new["close"] = pos["avg_price"] + 1.4 * risk
    new["high"] = pos["avg_price"] + 1.6 * risk
    new["low"] = pos["avg_price"] + 1.0 * risk
    orch.stream._merge("AAPL", new)
    broker.set_prices({"AAPL": float(new["close"].iloc[0])})
    orch.prices["AAPL"] = float(new["close"].iloc[0])
    msg = await agent.run_once()
    after = repo.open_positions("ftoy")[0]
    assert after["qty"] < pos["qty"] and after["meta"]["partials"][0]["reason"].startswith("partial")
    assert after["stop"] >= pos["avg_price"]


async def test_fast_agent_day_trade_cap(world):
    settings, repo, provider, broker, orch = world
    strat = FastToy()
    orch.strategies[strat.key] = strat
    orch.allocations[strat.key] = 0.2
    agent = StrategyAgent(strat, orch)
    orch.strategy_agents[strat.key] = agent
    orch.profile.fast_max_day_trades = 0
    repo.set_setting("intraday_watchlist", {"symbols": ["AAPL"]})
    orch.stream.subscribe(["AAPL"])
    await orch.stream_agent.run_once()
    await orch.tick()
    assert "max day trades" in await agent.run_once()
    assert repo.open_positions() == []
