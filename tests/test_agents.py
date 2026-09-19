import asyncio

import pytest

from auto_invest.agents import market_hours
from auto_invest.agents.orchestrator import Orchestrator
from auto_invest.agents.strategy_agent import StrategyAgent
from auto_invest.broker.sim import SimBroker
from auto_invest.config import Settings
from auto_invest.data.fake_provider import FakeProvider
from auto_invest.store.repo import Repo
from auto_invest.strategies.base import ExitInstruction, Signal, Strategy, last_ts


class AlwaysLong(Strategy):
    key, name, warmup_bars, timeframe, default_weight = "always", "Always", 50, "daily", 0.3

    def signals(self, bars, ctx):
        out = []
        for sym, df in bars.items():
            if sym == "AAPL":
                c = float(df["close"].iloc[-1])
                out.append(Signal(self.key, sym, last_ts(df), entry_price=c, stop=c * 0.95, target=c * 1.1))
        return out

    def manage(self, pos, df, ctx):
        return ExitInstruction("trail", new_stop=pos.avg_price * 0.97)


@pytest.fixture
def world(tmp_path, monkeypatch):
    settings = Settings(_env_file=None, data_dir=tmp_path, broker="sim", data_provider="fake", auto_start=False,
                        daily_execution="immediate", universe_size=10)
    repo = Repo.from_path(":memory:")
    provider = FakeProvider(seed=5)
    broker = SimBroker(repo, starting_cash=100_000)
    orch = Orchestrator(settings, repo, provider, broker)
    # deterministic market clock: open
    monkeypatch.setattr(market_hours, "is_market_open", lambda now=None: True)
    for mod in ("auto_invest.agents.strategy_agent", "auto_invest.agents.orchestrator", "auto_invest.agents.scanner"):
        monkeypatch.setattr(mod + ".is_market_open", lambda now=None: True, raising=False)
    monkeypatch.setattr("auto_invest.agents.strategy_agent.minutes_to_close", lambda now=None: 300.0)
    monkeypatch.setattr("auto_invest.agents.strategy_agent.is_after_close", lambda now=None: False)
    # regime comes from synthetic SPY data; pin it so tests exercise the pipeline deterministically
    async def _noop_regime(self):
        return None

    monkeypatch.setattr(Orchestrator, "refresh_regime", _noop_regime)
    # avoid Wikipedia: use bundled fallback universe
    monkeypatch.setattr("auto_invest.data.universe.fetch_sp500", lambda: (_ for _ in ()).throw(RuntimeError("offline")))
    return settings, repo, provider, broker, orch


async def test_scanner_builds_watchlist(world):
    settings, repo, provider, broker, orch = world
    orch.scanner.load_universe()
    msg = await orch.scanner.run_once()
    wl = repo.get_watchlist()
    assert wl and "symbols" in msg
    assert {w["symbol"] for w in wl} >= {"SPY", "QQQ"}
    assert wl[0]["rank"] == 1 and all(w["adv"] > 0 for w in wl)


async def test_research_scores_news_with_rule_scorer(world):
    settings, repo, provider, broker, orch = world
    repo.set_watchlist([dict(symbol="AAPL", rank=1, score=1.0), dict(symbol="MSFT", rank=2, score=0.9)])
    msg = await orch.research.run_once()
    assert "2 new headlines" in msg and "scored (rule)" in msg
    news = repo.recent_news()
    assert all(n["score"] in (-1, 0, 1) for n in news)
    assert orch.research.earnings_within("AAPL", 365) is True


async def test_strategy_agent_enters_and_manages(world):
    settings, repo, provider, broker, orch = world
    strat = AlwaysLong()
    orch.strategies[strat.key] = strat
    orch.allocations[strat.key] = 0.3
    agent = StrategyAgent(strat, orch)
    orch.strategy_agents[strat.key] = agent
    repo.set_watchlist([dict(symbol="AAPL", rank=1, score=1.0), dict(symbol="MSFT", rank=2, score=0.9)])
    await orch.tick()  # prices + equity
    msg = await agent.run_once()
    assert "1 orders" in msg
    pos = repo.open_positions("always")
    assert len(pos) == 1 and pos[0]["symbol"] == "AAPL" and pos[0]["stop"] < pos[0]["avg_price"]
    # notional capped by the 30% slice and the profile's max position pct
    assert pos[0]["qty"] * pos[0]["avg_price"] <= 100_000 * 0.3 + 1
    assert any(s["acted"] is False and s["symbol"] == "AAPL" for s in repo.recent_signals())
    # second run: manage raises the stop via strategy.manage, no new entry (already held)
    msg = await agent.run_once()
    assert repo.open_positions("always")[0]["stop"] == pytest.approx(pos[0]["avg_price"] * 0.97)
    assert "0 orders" in msg or "managed" in msg


async def test_breaker_blocks_entries_and_kill_flattens(world):
    settings, repo, provider, broker, orch = world
    strat = AlwaysLong()
    orch.strategies[strat.key] = strat
    orch.allocations[strat.key] = 0.3
    agent = StrategyAgent(strat, orch)
    orch.strategy_agents[strat.key] = agent
    repo.set_watchlist([dict(symbol="AAPL", rank=1, score=1.0)])
    await orch.tick()
    orch.regime_on = False
    assert "0 orders" in await agent.run_once()
    assert not orch.entry_decision("AAPL", "", []).allowed
    orch.regime_on = True
    await agent.run_once()
    assert len(repo.open_positions()) == 1
    res = await orch.kill(flatten=True)
    assert res["flattened"] == 1 and repo.open_positions() == [] and orch.manual_halt
    assert agent.state == "paused"
    assert "0 orders" in await agent.run_once() or agent.state == "paused"
    snap = orch.snapshot()
    assert snap["halted"] and snap["mode"] == "SIM"
    await orch.resume()
    assert not orch.manual_halt and agent.state == "running"


class Rotator(AlwaysLong):
    """Sized by portfolio weight and exempt from the risk-off block, like dual_momentum."""
    key, respects_regime = "rotator", False

    def signals(self, bars, ctx):
        assert ctx.history("MSFT") is bars["MSFT"]        # Context.history serves any loaded symbol
        return [Signal(s.strategy, s.symbol, s.ts, entry_price=s.entry_price, stop=s.stop, target_weight=0.8)
                for s in super().signals(bars, ctx)]


async def test_rotator_sizes_by_weight_and_ignores_risk_off(world):
    settings, repo, provider, broker, orch = world
    strat = Rotator()
    orch.strategies[strat.key] = strat
    orch.allocations[strat.key] = 0.3
    agent = StrategyAgent(strat, orch)
    orch.strategy_agents[strat.key] = agent
    repo.set_watchlist([dict(symbol="AAPL", rank=1, score=1.0), dict(symbol="MSFT", rank=2, score=0.9)])
    await orch.tick()
    orch.regime_on = False
    assert not orch.entry_decision("AAPL", "", []).allowed          # everyone else stays blocked
    assert "1 orders" in await agent.run_once()
    pos = repo.open_positions("rotator")[0]
    notional = pos["qty"] * pos["avg_price"]
    # 80% of the 30% slice, not the 7.5% per-name cap
    assert 100_000 * 0.3 * 0.8 * 0.97 < notional <= 100_000 * 0.3 * 0.8 + 1


async def test_rotator_at_full_weight_leaves_room_for_costs(world):
    """100% of a 100% slice must still fill: the order is trimmed to the cash left after slippage and commission
    (the backtester does the same), not rejected for insufficient cash."""
    settings, repo, provider, broker, orch = world

    class AllIn(Rotator):
        key = "all_in"

        def signals(self, bars, ctx):
            return [Signal(s.strategy, s.symbol, s.ts, entry_price=s.entry_price, stop=s.stop, target_weight=1.0)
                    for s in AlwaysLong.signals(self, bars, ctx)]

    strat = AllIn()
    orch.strategies[strat.key] = strat
    orch.allocations[strat.key] = 1.0
    agent = StrategyAgent(strat, orch)
    orch.strategy_agents[strat.key] = agent
    repo.set_watchlist([dict(symbol="AAPL", rank=1, score=1.0), dict(symbol="MSFT", rank=2, score=0.9)])
    await orch.tick()
    assert "1 orders" in await agent.run_once()
    pos = repo.open_positions("all_in")[0]
    assert pos["qty"] * pos["avg_price"] > 100_000 * 0.98


async def test_agent_drawdown_blocks_entries_but_keeps_managing(world):
    """A bot past its own drawdown limit must stop buying but keep managing what it holds (its exits and stops)."""
    settings, repo, provider, broker, orch = world
    strat = AlwaysLong()
    orch.strategies[strat.key] = strat
    orch.allocations[strat.key] = 0.3
    agent = StrategyAgent(strat, orch)
    orch.strategy_agents[strat.key] = agent
    repo.set_watchlist([dict(symbol="AAPL", rank=1, score=1.0), dict(symbol="MSFT", rank=2, score=0.9)])
    await orch.tick()
    await agent.run_once()
    pos = repo.open_positions("always")[0]
    agent.peak_slice_equity = agent.slice_equity() * 2          # pretend the bot is 50% under its peak
    msg = await agent.run_once()
    assert agent.state != "paused" and "drawdown" in msg
    assert repo.open_positions("always")[0]["stop"] == pytest.approx(pos["avg_price"] * 0.97)   # manage() still ran
    await orch.broker.submit_exit("AAPL", pos["qty"], "test")
    await agent.run_once()
    assert repo.open_positions("always") == []                   # and it did not buy again


async def test_agent_drawdown_limit_comes_from_the_strategy(world):
    settings, repo, provider, broker, orch = world

    class NoLimit(AlwaysLong):
        key, max_agent_drawdown = "nolimit", None

    strat = NoLimit()
    orch.strategies[strat.key] = strat
    orch.allocations[strat.key] = 0.3
    agent = StrategyAgent(strat, orch)
    orch.strategy_agents[strat.key] = agent
    repo.set_watchlist([dict(symbol="AAPL", rank=1, score=1.0)])
    await orch.tick()
    agent.peak_slice_equity = agent.slice_equity() * 2
    assert "1 orders" in await agent.run_once()


async def test_profile_and_allocation_controls_persist(world):
    settings, repo, provider, broker, orch = world
    orch.set_profile("aggressive")
    orch.set_allocations({"rsi2_reversion": 0.5, "nope": 1.0})
    orch.set_agent_enabled("rsi2_reversion", False)
    orch2 = Orchestrator(settings, repo, provider, broker)
    assert orch2.profile.name == "aggressive"
    assert orch2.allocations["rsi2_reversion"] == 0.5 and "nope" not in orch2.allocations
    assert orch2.agent_enabled("rsi2_reversion") is False


async def test_base_agent_loop_backoff(world):
    settings, repo, provider, broker, orch = world
    from auto_invest.agents.base import BaseAgent

    class Flaky(BaseAgent):
        def __init__(self):
            super().__init__("flaky", 0.05, repo)
            self.n = 0

        async def run_once(self):
            self.n += 1
            if self.n == 1:
                raise RuntimeError("first run fails")
            return "ok"

    a = Flaky()
    await a.start()
    await asyncio.sleep(0.3)
    await a.stop()
    assert a.errors == 1 and a.runs >= 1 and a.state == "stopped"
    assert any("first run fails" in l["message"] for l in repo.latest_logs(50))


def test_market_hours():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    et = ZoneInfo("America/New_York")
    assert market_hours.is_market_open(datetime(2025, 1, 6, 10, 0, tzinfo=et))      # Monday 10:00
    assert not market_hours.is_market_open(datetime(2025, 1, 6, 16, 0, tzinfo=et))  # at close
    assert not market_hours.is_market_open(datetime(2025, 1, 4, 10, 0, tzinfo=et))  # Saturday
    assert market_hours.is_after_close(datetime(2025, 1, 6, 17, 0, tzinfo=et))
    assert market_hours.next_open(datetime(2025, 1, 3, 17, 0, tzinfo=et)).weekday() == 0


async def test_held_agent_skips_runs_until_released():
    import asyncio

    from auto_invest.agents.base import BaseAgent
    from auto_invest.store.repo import Repo

    class Counter(BaseAgent):
        async def run_once(self):
            return "ran"

    held = {"on": True}
    a = Counter("counter", 0.05, Repo.from_path(":memory:"))
    a.hold = lambda: held["on"]
    await a.start()
    await asyncio.sleep(0.3)
    assert a.runs == 0 and a.status()["state"] == "standby"
    held["on"] = False
    a.trigger()
    await asyncio.sleep(0.3)
    await a.stop()
    assert a.runs >= 1
