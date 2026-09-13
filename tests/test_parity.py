"""Backtest <-> live parity: the live StrategyAgent, replayed over historical bars through the SimBroker, must make the
same trades as the backtest engine (backtest/replay.py). Plus unit tests for each divergence the replay found."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from auto_invest import clock
from auto_invest.backtest.engine import LIVE_DAILY_BARS, BacktestEngine
from auto_invest.backtest.replay import LiveReplay, compare
from auto_invest.broker.fills import bracket_exit
from auto_invest.market_calendar import is_trading_day
from auto_invest.risk.profile import RiskProfile
from auto_invest.strategies.registry import get_strategy

ET = ZoneInfo("America/New_York")


def trading_days(start: date, n: int) -> pd.DatetimeIndex:
    out, d = [], start
    while len(out) < n:
        if is_trading_day(d):
            out.append(d)
        d += timedelta(days=1)
    return pd.DatetimeIndex(out, tz="UTC")


def synth(symbols, n=700, seed=3, start=date(2021, 1, 4), drift=0.0004):
    """Deterministic daily OHLCV on NYSE trading days: random walks with trends, occasional gaps on heavy volume."""
    rng = np.random.default_rng(seed)
    idx = trading_days(start, n)
    out = {}
    for k, sym in enumerate(symbols):
        sigma = rng.uniform(0.012, 0.028)
        mu = drift + rng.normal(0, 0.0004)
        rets = rng.normal(mu, sigma, n)
        gap = np.where(rng.random(n) < 0.012, rng.choice([-1, 1], n) * rng.uniform(0.05, 0.09, n), 0.0)
        noise, lift = rng.normal(0, sigma / 3, n), rng.uniform(0, sigma, n)
        open_, close = np.empty(n), np.empty(n)
        prev = rng.uniform(30, 250)
        for t in range(n):                     # each open follows the previous close; gap-ups hold their gains
            open_[t] = prev * (1 + noise[t] + gap[t])
            close[t] = open_[t] * np.exp(rets[t]) if gap[t] <= 0 else open_[t] * (1 + lift[t])
            prev = close[t]
        high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, sigma / 2, n)))
        low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, sigma / 2, n)))
        vol = rng.lognormal(np.log(2e6), 0.35, n) * np.where(gap != 0, 4.0, 1.0)
        out[sym] = pd.DataFrame({"open": open_, "high": high, "low": low, "close": close, "volume": vol}, index=idx)
    return out


SYMS = ["AAA", "BBB", "CCC", "DDD", "EEE", "FFF", "GGG", "HHH", "III", "JJJ", "KKK", "LLL"]
PROFILE = RiskProfile(name="parity", kelly_cap=False, sentiment_veto=False, max_positions=6, max_position_pct=0.12)
COSTS = dict(slippage=0.0005, commission=0.005, min_commission=1.0)


def run_both(key, bars, regime=None, cash_yield=0.03, **params):
    strat = get_strategy(key, **params)
    eng = BacktestEngine(strat, bars, PROFILE, regime=regime, cash_yield=cash_yield, **COSTS).run()
    rep = LiveReplay(get_strategy(key, **params), bars, PROFILE, regime=regime, cash_yield=cash_yield, **COSTS)
    live = rep.run()
    return eng, rep, live


@pytest.mark.parametrize("key,params,syms", [
    ("rsi2_reversion", {}, SYMS),                                  # market entries, signal exits, 7-bar time stop
    ("donchian_breakout", {}, SYMS),                               # trailing stops, channel exits
    ("candle_confluence", {"min_pattern_score": 0.3}, SYMS),       # buy-stop day orders, targets, breakeven
    ("ttm_squeeze", {}, SYMS),                                     # momentum-flip exits, chandelier trail
    ("xs_momentum", {"top_n": 4}, SYMS),                           # monthly ranking and rebalance exits
])
def test_live_agent_replay_matches_the_backtest(key, params, syms):
    bars = synth(syms)
    eng, rep, live = run_both(key, bars, **params)
    diffs = compare(eng.trades, live, eng.trades, rep.open_positions())
    assert diffs == [], "\n".join(diffs[:20])
    closed = eng.trades[eng.trades["reason"] != "end"]
    assert len(closed) >= 8, f"{key}: too few trades ({len(closed)}) to prove anything"
    # the replay credits the warm-up period's interest in one step at its first session; compare after that
    start = get_strategy(key).warmup_bars + 1
    eq_live = rep.equity().reindex(eng.equity.index).iloc[start:]
    assert np.allclose(eq_live.to_numpy(), eng.equity.iloc[start:].to_numpy(), rtol=1e-9), "equity curves differ"


def test_replay_with_regime_gate_matches():
    bars = synth(["SPY", "QQQ"], n=720, seed=11, drift=0.0006)
    from auto_invest.backtest.__main__ import regime_series

    eng, rep, live = run_both("regime_etf", bars, regime=regime_series(bars["SPY"]))
    assert compare(eng.trades, live, eng.trades, rep.open_positions()) == []
    assert len(eng.trades) >= 3


def test_compare_reports_differences():
    t = pd.Timestamp("2024-01-02", tz="UTC")
    a = pd.DataFrame([dict(symbol="A", opened=t, closed=t + pd.Timedelta(days=3), entry=10.0, exit=11.0, qty=5,
                           pnl=5.0, reason="stop")])
    b = a.assign(qty=6, pnl=6.0)
    out = compare(a, b)
    assert len(out) == 1 and "qty 5 vs 6" in out[0]


# ---------------------------------------------------------------- the divergences, one by one

def test_bracket_fill_rules():
    assert bracket_exit(99, 100, 94, 95, 110) == (95, "stop")              # traded through: the stop price
    assert bracket_exit(93, 96, 92, 95, 110) == (93, "stop")               # gapped below: the open
    assert bracket_exit(100, 111, 99, 95, 110) == (110, "target")
    assert bracket_exit(112, 113, 111, 95, 110) == (112, "target")         # gapped above: the open
    assert bracket_exit(100, 111, 94, 95, 110) == (95, "stop")             # both: the stop (conservative)
    assert bracket_exit(96, 111, 94, 95, 110, entered_this_bar=True) == (95, "stop")
    assert bracket_exit(96, 111, 96, 95, 110, entered_this_bar=True) is None   # no target on the entry bar


def test_backtest_regime_is_the_live_regime():
    from auto_invest.backtest.__main__ import regime_series
    from auto_invest.strategies.regime_etf import regime_flag
    from auto_invest.strategies.regime_etf import regime_series as live_rule

    spy = synth(["SPY"], n=600, seed=5)["SPY"]
    ours = regime_series(spy)
    assert ours.equals(live_rule(spy))                                     # 12-month return must beat T-bills
    assert bool(ours.iloc[-1]) == regime_flag(spy)


def test_backtest_manages_on_the_entry_bar_and_exits_next_open():
    from auto_invest.strategies.base import ExitInstruction, Signal, Strategy, last_ts

    class OneShot(Strategy):
        key, name, warmup_bars = "one", "One", 3

        def signals(self, bars, ctx):
            d = bars["AAA"]
            return [Signal(self.key, "AAA", last_ts(d), entry_price=float(d["close"].iloc[-1]), stop=50.0)] \
                if len(d) == 4 else []

        def manage(self, pos, df, ctx):
            return ExitInstruction("seen", exit=True) if pos.bars_held == 0 else None

    idx = trading_days(date(2024, 1, 2), 10)
    c = np.linspace(100, 110, 10)
    df = pd.DataFrame({"open": c, "high": c + 1, "low": c - 1, "close": c, "volume": 1e6}, index=idx)
    rep = BacktestEngine(OneShot(), {"AAA": df}, RiskProfile(name="t", max_position_pct=0.5), slippage=0,
                         commission=0, min_commission=0).run()
    t = rep.trades.iloc[0]
    # entered at bar 4's open, managed on bar 4's close (bars_held 0) like the live agent, out at bar 5's open
    assert t["opened"] == idx[4] and t["closed"] == idx[5] and t["exit"] == c[5] and t["reason"] == "seen"


def test_daily_time_stop_exits_at_the_next_open_in_the_backtest():
    from auto_invest.strategies.base import Signal, Strategy, last_ts

    class Hold2(Strategy):
        key, name, warmup_bars = "h2", "H2", 3

        def signals(self, bars, ctx):
            d = bars["AAA"]
            return [Signal(self.key, "AAA", last_ts(d), entry_price=float(d["close"].iloc[-1]), stop=50.0,
                           hold_max_bars=2)] if len(d) == 4 else []

    idx = trading_days(date(2024, 1, 2), 12)
    c = np.linspace(100, 111, 12)
    df = pd.DataFrame({"open": c - 0.5, "high": c + 1, "low": c - 1, "close": c, "volume": 1e6}, index=idx)
    rep = BacktestEngine(Hold2(), {"AAA": df}, RiskProfile(name="t", max_position_pct=0.5), slippage=0,
                         commission=0, min_commission=0).run()
    t = rep.trades.iloc[0]
    # the time stop is decided on the close of the 2nd bar held and executes at the next open, as live
    assert t["closed"] == idx[7] and t["exit"] == c[7] - 0.5 and t["reason"] == "time stop"


def test_backtest_sizes_at_the_open_not_with_the_same_day_close():
    from auto_invest.strategies.base import Signal, Strategy, last_ts

    class TwoEntries(Strategy):
        key, name, warmup_bars = "two", "Two", 3

        def signals(self, bars, ctx):
            out = []
            for sym, d in bars.items():
                if (sym == "AAA" and len(d) == 4) or (sym == "BBB" and len(d) == 6):
                    out.append(Signal(self.key, sym, last_ts(d), entry_price=float(d["close"].iloc[-1]),
                                      stop=float(d["close"].iloc[-1]) * 0.9))
            return out

    idx = trading_days(date(2024, 1, 2), 10)
    a = np.full(10, 100.0)
    a[6] = 150.0                                          # AAA jumps between BBB's entry open and that day's close
    aaa = pd.DataFrame({"open": np.r_[a[:6], [100.0], a[7:]], "high": a + 1, "low": a - 1, "close": a,
                        "volume": 1e6}, index=idx)
    b = np.full(10, 50.0)
    bbb = pd.DataFrame({"open": b, "high": b + 1, "low": b - 1, "close": b, "volume": 1e6}, index=idx)
    prof = RiskProfile(name="t", risk_per_trade=0.01, max_position_pct=1.0)
    rep = BacktestEngine(TwoEntries(), {"AAA": aaa, "BBB": bbb}, prof, slippage=0, commission=0, min_commission=0).run()
    t = rep.trades.set_index("symbol")
    # at BBB's entry (bar 6 open) AAA is worth its open (100), not bar 6's close (150): equity 100k, 1% risk / $5
    assert t.loc["BBB", "qty"] == 200


@pytest.fixture
def agent_world(tmp_path):
    from auto_invest.backtest.replay import ReplayOrchestrator, ReplayProvider
    from auto_invest.agents.strategy_agent import StrategyAgent
    from auto_invest.broker.sim import SimBroker
    from auto_invest.store.repo import Repo

    bars = synth(["AAA", "BBB"], n=800, seed=9)
    repo = Repo.from_path(":memory:")
    broker = SimBroker(repo, starting_cash=100_000)
    prov = ReplayProvider(bars)
    orch = ReplayOrchestrator(repo, prov, broker, PROFILE, "rsi2_reversion")
    agent = StrategyAgent(get_strategy("rsi2_reversion"), orch)
    repo.set_watchlist([dict(symbol="AAA", rank=1, score=1.0), dict(symbol="BBB", rank=2, score=1.0)])
    return bars, repo, broker, prov, orch, agent


def test_live_agent_sees_the_backtest_window(agent_world):
    bars, repo, broker, prov, orch, agent = agent_world
    day = bars["AAA"].index[-1]
    prov.today = day
    with clock.frozen(datetime.combine(day.date(), datetime.min.time().replace(hour=16, minute=5), ET)):
        got = agent.fetch_bars(["AAA", "BBB"])
    assert len(got["AAA"]) == LIVE_DAILY_BARS and got["AAA"].index[-1] == day
    with clock.frozen(datetime.combine(day.date(), datetime.min.time().replace(hour=10), ET)):
        got = agent.fetch_bars(["AAA"])                                # market open: today's bar is partial
    assert len(got["AAA"]) == LIVE_DAILY_BARS and got["AAA"].index[-1] < day


async def test_daily_exit_after_the_close_waits_for_the_open(agent_world):
    from auto_invest.broker.base import OrderRequest

    bars, repo, broker, prov, orch, agent = agent_world
    day = bars["AAA"].index[-2]
    prov.today = day
    px = float(bars["AAA"].at[day, "close"])
    broker.prices["AAA"] = px
    with clock.frozen(datetime.combine(day.date(), datetime.min.time().replace(hour=10), ET)):
        await broker.submit_bracket(OrderRequest("AAA", 10, "buy", stop_loss=px * 0.8, strategy="rsi2_reversion",
                                                 meta={"exit_plan": {"hold_max_bars": 0}, "timeframe": "daily"}))
    after = datetime.combine(day.date(), datetime.min.time().replace(hour=16, minute=5), ET)
    with clock.frozen(after):
        agent.fetch_bars(["AAA"])
        await agent.manage_positions()                    # hold_max_bars 0: the time stop fires on this close
    assert repo.open_positions("rsi2_reversion"), "no fill after the close"
    nxt = bars["AAA"].index[-1]
    prov.today = nxt
    broker.prices["AAA"] = orch.prices["AAA"] = float(bars["AAA"].at[nxt, "open"])
    with clock.frozen(datetime.combine(nxt.date(), datetime.min.time().replace(hour=9, minute=31), ET)):
        agent.fetch_bars(["AAA"])
        await agent.manage_positions()
    closed = repo.closed_positions("rsi2_reversion")
    assert closed and closed[0]["exit_price"] == pytest.approx(float(bars["AAA"].at[nxt, "open"]) * (1 - 0.0005))


async def test_daily_buy_stop_is_a_day_order(agent_world):
    from auto_invest.agents.stream_agent import StreamAgent
    from auto_invest.broker.base import OrderRequest

    bars, repo, broker, prov, orch, agent = agent_world
    stream = StreamAgent(orch)
    broker.prices["AAA"] = 100.0
    with clock.frozen(datetime(2026, 3, 3, 9, 31, tzinfo=ET)):
        o = await broker.submit_bracket(OrderRequest("AAA", 10, "buy", order_type="stop", stop_price=105, stop_loss=95,
                                                     strategy="candle_confluence",
                                                     meta={"timeframe": "daily", "created_at": clock.now().isoformat()}))
    assert o.status == "working"
    with clock.frozen(datetime(2026, 3, 3, 15, 45, tzinfo=ET)):          # an intraday buy-stop would be gone by now
        assert await stream._cancel_stale_entries() == 0
    with clock.frozen(datetime(2026, 3, 3, 16, 5, tzinfo=ET)):
        assert await stream._cancel_stale_entries() == 1


def test_backtest_exits_before_it_enters_at_the_open():
    """Live, queued exits run before queued entries at the open, so a sale frees cash for a new position."""
    from auto_invest.strategies.base import ExitInstruction, Signal, Strategy, last_ts

    class Swap(Strategy):
        key, name, warmup_bars = "swap", "Swap", 3

        def signals(self, bars, ctx):
            out = []
            for sym, d in bars.items():
                if (sym == "AAA" and len(d) == 4) or (sym == "BBB" and len(d) == 6):
                    out.append(Signal(self.key, sym, last_ts(d), entry_price=float(d["close"].iloc[-1]), stop=1.0))
            return out

        def manage(self, pos, df, ctx):
            return ExitInstruction("swap", exit=True) if pos.symbol == "AAA" and len(df) == 6 else None

    idx = trading_days(date(2024, 1, 2), 10)
    flat = np.full(10, 100.0)

    def mk():
        return pd.DataFrame({"open": flat, "high": flat + 1, "low": flat - 1, "close": flat, "volume": 1e6}, index=idx)

    prof = RiskProfile(name="t", risk_per_trade=1.0, max_position_pct=0.9)
    rep = BacktestEngine(Swap(), {"AAA": mk(), "BBB": mk()}, prof, slippage=0, commission=0, min_commission=0).run()
    t = rep.trades.set_index("symbol")
    assert t.loc["AAA", "closed"] == idx[6] and t.loc["BBB", "qty"] == 900      # not limited to the 10% left in cash
