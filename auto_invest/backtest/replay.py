"""Backtest-vs-live parity replay. Runs the real live StrategyAgent over historical daily bars, one session at a time
with a frozen clock, through a real SimBroker, and returns its trades in the backtester's format so the two code paths
can be compared trade by trade (tests/test_parity.py, `python -m auto_invest.backtest parity`).

Each session D:
  09:31 ET  quotes = D's open. The manager credits cash interest; the agent runs (exits queued after yesterday's close
            execute, queued entries go in at the open).
  intraday  buy-stop entries fill at their trigger when D's high reaches it; then every position's stop and target are
            checked on D's bar by the SimBroker (the backtester's rules, broker/fills.py).
  16:05 ET  quotes = D's close. The agent runs again: it manages positions on the completed bar (stop moves now, exits
            queued for the next open) and computes signals for the next open. Unfilled day orders expire.

Portfolio-level guards that only exist live are neutral here and listed in docs/strategies.md (backtest vs live):
the circuit breaker ladder, sector and correlation caps, news veto and sentiment tilt, half-Kelly, the per-bot 10%
drawdown pause and capital slices (the replay gives the bot the whole account, like the backtester)."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import replace
from datetime import datetime, time
from types import SimpleNamespace

import pandas as pd

from .. import clock
from ..broker.sim import SimBroker
from ..market_calendar import ET
from ..risk.circuit_breaker import Decision
from ..risk.profile import RiskProfile
from ..store.repo import Repo
from ..strategies.base import Strategy

log = logging.getLogger(__name__)
OPEN_AT, CLOSE_AT = time(9, 31), time(16, 5)


class ReplayProvider:
    """Serves bars up to and including the replay's current session, like the live cache would."""

    def __init__(self, bars: dict[str, pd.DataFrame]):
        self.bars = bars
        self.today: pd.Timestamp | None = None

    def get_daily(self, symbols, years: int = 5):
        out = {}
        for s in symbols:
            df = self.bars.get(s)
            if df is not None:
                out[s] = df.loc[:self.today] if self.today is not None else df
        return out

    def get_intraday(self, symbols, interval: str = "5m", days: int = 30):
        return {}

    def get_quotes(self, symbols):
        return {s: float(df["close"].iloc[-1]) for s, df in self.get_daily(symbols).items() if len(df)}

    def get_news(self, symbol: str):
        return []

    def get_earnings_date(self, symbol: str):
        return None


class ReplayOrchestrator:
    """The parts of the Orchestrator a StrategyAgent uses, with the live-only guards neutral."""

    def __init__(self, repo: Repo, provider: ReplayProvider, broker: SimBroker, profile: RiskProfile, key: str):
        self.settings = SimpleNamespace(daily_execution="next_open", fast_tick_seconds=5.0)
        self.repo, self.provider, self.broker, self.profile = repo, provider, broker, profile
        self.allocations = {key: 1.0}
        self.regime_on = True
        self.manual_halt = False
        self.last_decision = Decision(allowed=True)
        self.equity = broker.equity()
        self.prices: dict[str, float] = {}

    def agent_enabled(self, key: str) -> bool:
        return True

    def price(self, symbol: str, default: float) -> float:
        return float(self.prices.get(symbol, default))

    def sentiment(self, symbol: str) -> float:
        return 0.0

    def veto(self, symbol: str):
        return None

    def earnings_within(self, symbol: str, days: int) -> bool:
        return False

    def sector_of(self, symbol: str) -> str:
        return ""

    def correlations_with_book(self, symbol, bars) -> list[float]:
        return []

    def entry_decision(self, symbol: str, sector: str, correlations: list[float],
                       respect_regime: bool = True) -> Decision:
        room = len(self.repo.open_positions()) < self.profile.max_positions
        if room and respect_regime and not self.regime_on:       # the circuit breaker's risk-off entry block
            return Decision(allowed=False, reasons=["risk-off"])
        return Decision(allowed=room, reasons=[] if room else ["max positions"])


class LiveReplay:
    def __init__(self, strategy: Strategy, bars: dict[str, pd.DataFrame], profile: RiskProfile | None = None,
                 regime: pd.Series | None = None, starting_cash: float = 100_000.0, slippage: float = 0.0005,
                 commission: float = 0.005, min_commission: float = 1.0, cash_yield: float = 0.0):
        if strategy.timeframe != "daily":
            raise ValueError("the replay covers daily bots (intraday bots run on the live bar stream)")
        from ..agents.strategy_agent import StrategyAgent
        from ..agents.stream_agent import StreamAgent

        self.strategy = strategy
        self.bars = {s: df for s, df in bars.items() if df is not None and len(df) > strategy.warmup_bars}
        # Kelly sizing only exists live; the replay (like the backtester) sizes from the profile alone
        self.profile = replace(profile or RiskProfile.from_name("moderate"), kelly_cap=False, sentiment_veto=False)
        self.regime = regime
        self.repo = Repo.from_path(":memory:")
        self.broker = SimBroker(self.repo, starting_cash=starting_cash, slippage_pct=slippage,
                                commission_per_share=commission, min_commission=min_commission, cash_yield=cash_yield)
        self.provider = ReplayProvider(self.bars)
        self.orch = ReplayOrchestrator(self.repo, self.provider, self.broker, self.profile, strategy.key)
        self.agent = StrategyAgent(strategy, self.orch)
        self.agent.max_agent_drawdown = 1.0          # the per-bot drawdown pause is a live-only guard
        self.stream = StreamAgent(self.orch)
        self.repo.set_watchlist([dict(symbol=s, rank=i + 1, score=1.0) for i, s in enumerate(self.bars)])
        self.equity_curve: list[tuple[pd.Timestamp, float]] = []

    # ---- helpers ----
    @staticmethod
    def _at(day: pd.Timestamp, t: time) -> datetime:
        return datetime.combine(day.date(), t, ET)

    def _quotes(self, day: pd.Timestamp, field: str) -> dict[str, float]:
        out = {}
        for s, df in self.bars.items():
            if day in df.index:
                out[s] = float(df.at[day, field])
        return out

    def _mark(self, quotes: dict[str, float]) -> None:
        self.broker.prices.update(quotes)
        self.orch.prices.update(quotes)
        self.orch.equity = self.broker.equity()

    def _regime_at(self, day: pd.Timestamp) -> bool:
        if self.regime is None or not len(self.regime):
            return True
        v = self.regime.asof(day)
        return bool(v) if not pd.isna(v) else True

    # ---- run ----
    async def run_async(self) -> pd.DataFrame:
        timeline = pd.DatetimeIndex(sorted(set().union(*[df.index for df in self.bars.values()])))
        warm = self.strategy.warmup_bars
        with clock.frozen(self._at(timeline[0], OPEN_AT)):
            self.broker.accrue_interest()                      # starts the day count
        for i, day in enumerate(timeline):
            self.provider.today = day
            if i > warm:
                await self._session_open(day)
                self._intraday(day)
            if i >= warm:
                await self._session_close(day)
            else:
                self._mark(self._quotes(day, "close"))
            self.equity_curve.append((day, self.broker.equity()))
        return self.trades()

    def run(self) -> pd.DataFrame:
        return asyncio.run(self.run_async())

    async def _session_open(self, day: pd.Timestamp) -> None:
        with clock.frozen(self._at(day, OPEN_AT)):
            self.broker.accrue_interest()
            self._mark(self._quotes(day, "open"))
            await self.agent.run_once()

    def _intraday(self, day: pd.Timestamp) -> None:
        with clock.frozen(self._at(day, time(12, 0))):
            for o in list(self.broker.orders.values()):
                req = o.request
                if o.status != "working" or o.role != "entry" or req.order_type != "stop":
                    continue
                df = self.bars.get(req.symbol)
                if df is None or day not in df.index or float(df.at[day, "high"]) < req.stop_price:
                    continue
                self.broker.prices[req.symbol] = max(float(req.stop_price), float(df.at[day, "open"]))
                self.broker.process_working_orders()
            for sym in list(self.broker.positions):
                df = self.bars.get(sym)
                if df is not None and day in df.index:
                    self.broker.on_bar(sym, df.loc[day], ts=day)

    async def _session_close(self, day: pd.Timestamp) -> None:
        with clock.frozen(self._at(day, CLOSE_AT)):
            self._mark(self._quotes(day, "close"))
            self.orch.regime_on = self._regime_at(day)
            await self.agent.run_once()
            await self.stream._cancel_stale_entries()

    # ---- results ----
    def trades(self) -> pd.DataFrame:
        rows = []
        for p in sorted(self.repo.closed_positions(n=100_000), key=lambda r: (r["closed"], r["symbol"])):
            rows.append(dict(symbol=p["symbol"], opened=_session(p["opened"]), closed=_session(p["closed"]),
                             entry=p["avg_price"], exit=p["exit_price"], qty=int(round(p["qty"] or 0)),
                             pnl=p["realized_pnl"], reason=p["exit_reason"]))
        return pd.DataFrame(rows, columns=["symbol", "opened", "closed", "entry", "exit", "qty", "pnl", "reason"])

    def open_positions(self) -> pd.DataFrame:
        rows = [dict(symbol=p["symbol"], opened=_session(p["opened"]), entry=p["avg_price"], qty=p["qty"])
                for p in self.repo.open_positions()]
        return pd.DataFrame(rows, columns=["symbol", "opened", "entry", "qty"])

    def equity(self) -> pd.Series:
        return pd.Series(dict(self.equity_curve)).sort_index()


def _session(ts) -> pd.Timestamp:
    """Session date (as the backtester's daily bar timestamp, UTC midnight) of a stored naive-UTC time."""
    t = pd.Timestamp(ts)
    t = t.tz_localize("UTC") if t.tzinfo is None else t
    return pd.Timestamp(t.tz_convert(ET).date()).tz_localize("UTC")


def compare(engine_trades: pd.DataFrame, live_trades: pd.DataFrame, engine_open: pd.DataFrame | None = None,
            live_open: pd.DataFrame | None = None, price_tol: float = 1e-6) -> list[str]:
    """Differences between the backtester's closed trades and the replayed live trades (empty list = identical).
    The engine closes whatever is left at the end ('end'); those are compared with the live open positions."""
    eng = engine_trades[engine_trades["reason"] != "end"] if len(engine_trades) else engine_trades
    out: list[str] = []
    key = ["symbol", "opened"]
    e = eng.assign(opened=pd.to_datetime(eng["opened"]), closed=pd.to_datetime(eng["closed"])).set_index(key) \
        if len(eng) else pd.DataFrame()
    lv = live_trades.set_index(key) if len(live_trades) else pd.DataFrame()
    for k in sorted(set(e.index) - set(lv.index)):
        out.append(f"only in backtest: {k[0]} opened {k[1].date()} closed {e.loc[k, 'closed'].date()} ({e.loc[k, 'reason']})")
    for k in sorted(set(lv.index) - set(e.index)):
        out.append(f"only live: {k[0]} opened {k[1].date()} closed {lv.loc[k, 'closed'].date()} ({lv.loc[k, 'reason']})")
    for k in sorted(set(e.index) & set(lv.index)):
        a, b = e.loc[k], lv.loc[k]
        diffs = []
        if a["closed"].date() != b["closed"].date():
            diffs.append(f"closed {a['closed'].date()} vs {b['closed'].date()}")
        if int(a["qty"]) != int(b["qty"]):
            diffs.append(f"qty {int(a['qty'])} vs {int(b['qty'])}")
        for f in ("entry", "exit"):
            if abs(float(a[f]) - float(b[f])) > price_tol * max(1.0, abs(float(a[f]))):
                diffs.append(f"{f} {float(a[f]):.4f} vs {float(b[f]):.4f}")
        if abs(float(a["pnl"]) - float(b["pnl"])) > 1e-4 * max(1.0, abs(float(a["pnl"]))):
            diffs.append(f"pnl {float(a['pnl']):.2f} vs {float(b['pnl']):.2f}")
        if a["reason"] != b["reason"]:
            diffs.append(f"reason {a['reason']} vs {b['reason']}")
        if diffs:
            out.append(f"{k[0]} opened {k[1].date()}: " + ", ".join(diffs))
    if engine_open is not None and live_open is not None:
        end = engine_trades[engine_trades["reason"] == "end"] if len(engine_trades) else engine_trades
        a = {(r.symbol, pd.Timestamp(r.opened)) for r in end.itertuples()} if len(end) else set()
        b = {(r.symbol, pd.Timestamp(r.opened)) for r in live_open.itertuples()} if len(live_open) else set()
        if a != b:
            out.append(f"open at the end differ: backtest {sorted(a - b)} live {sorted(b - a)}")
    return out
