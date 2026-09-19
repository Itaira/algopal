"""Orchestrator (manager agent): owns the risk profile and capital allocation, runs the circuit breaker
every minute, marks the SimBroker to market, publishes the regime flag, and supervises all agents."""
from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

import numpy as np
import pandas as pd

from ..backtest import cash as cash_yield
from ..broker.sim import SimBroker
from ..risk.circuit_breaker import CircuitBreaker, Decision, PortfolioState
from ..risk.profile import RiskProfile
from ..strategies import param_meta
from ..strategies.registry import all_strategies
from ..data.stream import IBKRStream, PollingStream
from .base import BaseAgent
from .forecast import ForecastAgent
from .intraday_scanner import IntradayScanner
from .stream_agent import StreamAgent
from .watchdog_agent import WatchdogAgent
from .market_hours import is_market_open, market_clock
from .research import ResearchAgent
from .scanner import ScannerAgent
from .strategy_agent import StrategyAgent

log = logging.getLogger("orchestrator")


def _norm(v):
    return list(v) if isinstance(v, tuple) else v


def _fmt(d: dict) -> str:
    return ", ".join(f"{k}={_norm(v)}" for k, v in d.items())


class ManagerLoop(BaseAgent):
    def __init__(self, orch, interval_s: float = 60):
        super().__init__("manager", interval_s, orch.repo)
        self.orch = orch

    async def run_once(self) -> str:
        return await self.orch.tick()


class Orchestrator:
    def __init__(self, settings, repo, provider, broker, scorer=None):
        self.settings = settings
        self.repo = repo
        self.provider = provider
        self.broker = broker
        saved = repo.get_setting("risk_profile")
        self.profile = RiskProfile.from_dict(saved) if saved else RiskProfile.from_name(settings.risk_profile)
        self.strategy_overrides: dict[str, dict] = self._load_overrides()
        self.strategies = {k: cls(**self.strategy_overrides.get(k, {})) for k, cls in all_strategies().items()}
        defaults = {k: s.default_weight for k, s in self.strategies.items()}
        self.allocations: dict[str, float] = {**defaults, **(repo.get_setting("allocations") or {})}
        self._enabled: dict[str, bool] = repo.get_setting("agents_enabled") or {}
        self.manual_halt: bool = bool(repo.get_setting("manual_halt", False))
        # standby: every agent loop is held (no price polling, no news scoring, so no Claude tokens); persisted
        self.standby: bool = bool(repo.get_setting("standby", False))
        self.breaker = CircuitBreaker(self.profile)
        self.regime_on = True
        self.regime_detail: dict = {}
        self.equity = float(getattr(broker, "starting_cash", settings.sim_starting_cash))
        self.cash = self.equity
        self.prices: dict[str, float] = {}
        self.last_decision = Decision(allowed=True)
        self.state: PortfolioState | None = None
        self._last_snapshot: datetime | None = None
        self._last_regime: datetime | None = None
        self.started_at: datetime | None = None
        self.scanner = ScannerAgent(repo, provider, settings, self)
        self.research = ResearchAgent(repo, provider, settings, scorer=scorer)
        self.forecast = ForecastAgent(repo, provider, settings)
        self.manager = ManagerLoop(self)
        self.stream = self._build_stream()
        self.stream_agent = StreamAgent(self, interval_s=float(settings.fast_tick_seconds))
        self.intraday_scanner = IntradayScanner(self)
        self.strategy_agents: dict[str, StrategyAgent] = {k: StrategyAgent(s, self) for k, s in self.strategies.items()}
        self.watchdog = WatchdogAgent(self, interval_s=float(settings.watchdog_interval_s))
        wl = repo.get_setting("intraday_watchlist") or {}
        self.stream.subscribe(wl.get("symbols", []) + ["SPY", "QQQ"])
        for a in self.agents:
            a.hold = self._held

    def _load_overrides(self) -> dict[str, dict]:
        """Saved parameter edits, re-validated so a bad row cannot stop the platform from starting."""
        saved = self.repo.get_setting("strategy_params") or {}
        out: dict[str, dict] = {}
        for key, upd in saved.items():
            if key not in all_strategies():
                continue
            try:
                out[key] = param_meta.validate(key, upd)
            except ValueError as e:
                log.warning("ignoring saved params for %s: %s", key, e)
        return out

    def set_strategy_params(self, key: str, updates: dict) -> dict:
        """Validate, persist and apply parameter edits to the live strategy. Returns current params."""
        clean = param_meta.validate(key, updates)
        defaults = all_strategies()[key].default_params()
        merged = {**self.strategy_overrides.get(key, {}), **clean}
        overrides = {k: v for k, v in merged.items() if _norm(v) != _norm(defaults.get(k))}
        self.strategy_overrides[key] = overrides
        self._save_overrides()
        self.strategies[key].params.update(clean)
        self.repo.add_log(key, f"parameters changed by user: {_fmt(clean)}")
        return self.strategies[key].params

    def reset_strategy_params(self, key: str) -> dict:
        self.strategy_overrides.pop(key, None)
        self._save_overrides()
        strat = self.strategies[key]
        strat.params.clear()
        strat.params.update(strat.default_params())
        self.repo.add_log(key, "parameters reset to defaults by user")
        return strat.params

    def _save_overrides(self) -> None:
        self.repo.set_setting("strategy_params", {k: {n: _norm(v) for n, v in d.items()}
                                                  for k, d in self.strategy_overrides.items() if d})

    def _build_stream(self):
        mode = self.settings.stream
        if mode == "auto":
            mode = "ibkr" if self.settings.broker == "ibkr" else "polling"
        if mode == "ibkr" and hasattr(self.broker, "ib"):
            return IBKRStream(self.broker.ib)
        return PollingStream(self.provider)

    # ---- lifecycle ----
    @property
    def agents(self) -> list[BaseAgent]:
        return [self.manager, self.scanner, self.research, self.forecast, self.stream_agent, self.intraday_scanner,
                self.watchdog, *self.strategy_agents.values()]

    async def start_all(self) -> None:
        await self.broker.connect()
        self.started_at = datetime.now(UTC)
        try:
            await asyncio.get_event_loop().run_in_executor(None, self.scanner.load_universe)
        except Exception as e:  # noqa: BLE001
            log.warning("universe load failed: %s", e)
        for a in self.agents:
            await a.start()
        self.repo.add_log("manager", f"platform started in {self.settings.mode_label} mode, profile {self.profile.name}")
        if self.standby:
            self.repo.add_log("manager", "bots are paused (standby): no market watching and no Claude news scoring "
                                         "until you wake them", "WARN")

    async def stop_all(self) -> None:
        for a in self.agents:
            await a.stop()
        await self.broker.disconnect()

    # ---- helpers used by agents ----
    def agent_enabled(self, key: str) -> bool:
        return self._enabled.get(key, True) and self.allocations.get(key, 0) > 0

    def price(self, symbol: str, default: float) -> float:
        return float(self.prices.get(symbol, default))

    def sentiment(self, symbol: str) -> float:
        return self.research.sentiment(symbol)

    def veto(self, symbol: str) -> str | None:
        return self.research.veto(symbol)

    def earnings_within(self, symbol: str, days: int) -> bool:
        return self.research.earnings_within(symbol, days)

    def sector_of(self, symbol: str) -> str:
        return self.scanner.sector.get(symbol, "")

    def correlations_with_book(self, symbol: str, bars: dict[str, pd.DataFrame]) -> list[float]:
        df = bars.get(symbol)
        if df is None or len(df) < 70:
            return []
        r = df["close"].pct_change().iloc[-60:]
        out = []
        for p in self.repo.open_positions():
            other = bars.get(p["symbol"])
            if other is None or len(other) < 70 or p["symbol"] == symbol:
                continue
            ro = other["close"].pct_change().iloc[-60:]
            c = r.corr(ro)
            if not np.isnan(c):
                out.append(float(c))
        return out

    def portfolio_state(self, candidate_sector: str | None = None, correlations: list[float] | None = None) -> PortfolioState:
        positions = self.repo.open_positions()
        notional = {}
        for p in positions:
            sec = self.sector_of(p["symbol"])
            notional[sec] = notional.get(sec, 0.0) + p["qty"] * self.price(p["symbol"], p["avg_price"])
        sector_exp = {s: v / self.equity for s, v in notional.items()} if self.equity > 0 else {}
        closed = self.repo.closed_positions(n=50)
        streak, last_loss = 0, None
        for c in closed:  # newest first
            if (c["realized_pnl"] or 0) < 0:
                streak += 1
                last_loss = last_loss or datetime.fromisoformat(c["closed"])
            else:
                break
        peak = max(self.repo.peak_equity() or 0.0, self.equity)
        day_start = self.repo.day_start_equity() or self.equity
        return PortfolioState(equity=self.equity, peak_equity=peak, day_start_equity=day_start,
                              open_positions=len(positions), sector_exposure=sector_exp, losing_streak=streak,
                              last_loss_at=last_loss, now=datetime.now(UTC).replace(tzinfo=None),
                              candidate_sector=candidate_sector, candidate_correlations=correlations or [],
                              regime_on=self.regime_on, manual_halt=self.manual_halt)

    def entry_decision(self, symbol: str, sector: str, correlations: list[float],
                       respect_regime: bool = True) -> Decision:
        """respect_regime=False: a bot that manages its own defensive rotation (Strategy.respects_regime) is not
        blocked by the risk-off flag; every other guard still applies."""
        state = self.portfolio_state(sector or None, correlations)
        if not respect_regime:
            state.regime_on = True
        return self.breaker.evaluate(state)

    # ---- manager tick ----
    async def tick(self) -> str:
        held = [p["symbol"] for p in self.repo.open_positions()]
        working = [o.request.symbol for o in await self.broker.get_open_orders()]
        syms = list(dict.fromkeys(held + working + ["SPY"]))
        fills = []
        if syms and (is_market_open() or not self.prices):
            try:
                quotes = await asyncio.get_event_loop().run_in_executor(None, self.provider.get_quotes, syms)
                self.prices.update({k: v for k, v in quotes.items() if v})
                if isinstance(self.broker, SimBroker):
                    fills = self.broker.set_prices({s: self.prices[s] for s in syms if s in self.prices})
                    fills += self.broker.process_working_orders()
            except Exception as e:  # noqa: BLE001
                log.warning("quote refresh failed: %s", e)
        for f in fills:
            self.repo.add_log("manager", f"{f.role.upper()} {f.request.side} {f.filled_qty} {f.request.symbol} @ {f.filled_price:.2f}")
        if isinstance(self.broker, SimBroker):
            credited = self.broker.accrue_interest()
            if credited > 0:
                self.repo.add_log("manager", f"cash interest {credited:,.2f} at {self.broker.cash_yield:.2%} a year")
        acct = await self.broker.get_account()
        self.equity, self.cash = float(acct.equity), float(acct.cash)
        await self.refresh_regime()
        self.state = self.portfolio_state()
        d = self.breaker.evaluate(self.state)
        if d.flatten_all and not self.manual_halt:
            self.repo.add_log("manager", f"HARD OFF: {'; '.join(d.reasons)}", "ERROR")
            await self.kill(flatten=True, reason="drawdown hard-off")
        elif d.flatten_intraday:
            for a in self.strategy_agents.values():
                if a.strategy.timeframe == "5m":
                    await a.flatten_moc()
        if d.halt != self.last_decision.halt or d.size_multiplier != self.last_decision.size_multiplier:
            self.repo.add_log("manager", f"breaker: allowed={d.allowed} halt={d.halt} size×{d.size_multiplier} "
                                         f"{'; '.join(d.reasons) or 'clean'}", "WARN" if d.halt else "INFO")
        self.last_decision = d
        now = datetime.now(UTC)
        if self._last_snapshot is None or (now - self._last_snapshot).total_seconds() >= 300:
            self.repo.add_equity_snapshot(self.equity, self.cash, d.day_pnl_pct * self.state.day_start_equity, d.drawdown)
            self._last_snapshot = now
        return f"equity {self.equity:,.0f} dd {d.drawdown:.1%} day {d.day_pnl_pct:+.2%} pos {self.state.open_positions}"

    async def refresh_regime(self) -> None:
        now = datetime.now(UTC)
        if self._last_regime and (now - self._last_regime).total_seconds() < 3600:
            return
        try:
            from ..strategies.regime_etf import regime_flag  # type: ignore

            spy = (await asyncio.get_event_loop().run_in_executor(None, self.provider.get_daily, ["SPY"], 2)).get("SPY")
            if spy is not None and len(spy) > 260:
                self.regime_on = bool(regime_flag(spy))
                close = float(spy["close"].iloc[-1])
                self.regime_detail = dict(spy=close, sma200=float(spy["close"].rolling(200).mean().iloc[-1]),
                                          mom12=float(close / spy["close"].iloc[-253] - 1), risk_on=self.regime_on)
        except Exception as e:  # noqa: BLE001
            log.warning("regime refresh failed: %s", e)
        if isinstance(self.broker, SimBroker) and self.settings.cash_yield_history:
            # idle cash earns the current 13-week T-bill yield; keep the configured rate if it is unavailable
            rate = await asyncio.get_event_loop().run_in_executor(None, cash_yield.latest_rate, self.provider)
            if rate is not None:
                self.broker.cash_yield = rate
        self._last_regime = now

    # ---- controls ----
    async def kill(self, flatten: bool = True, reason: str = "manual kill switch") -> dict:
        self.manual_halt = True
        self.repo.set_setting("manual_halt", True)
        fills = await self.broker.flatten_all(reason) if flatten else []
        for a in self.strategy_agents.values():
            a.pause(reason)
        self.repo.add_log("manager", f"KILL SWITCH: {reason}; flattened {len(fills)} positions", "ERROR")
        return dict(halted=True, flattened=len(fills))

    def _held(self) -> bool:
        return self.standby

    def set_standby(self, on: bool) -> dict:
        """Pause or wake every agent at once. Separate from the kill switch and from per-bot pauses: waking the
        engine never resumes a bot the user or the watchdog paused, and never lifts the kill switch."""
        on = bool(on)
        open_positions = len(self.repo.open_positions())
        if on != self.standby:
            self.standby = on
            self.repo.set_setting("standby", on)
            if on:
                self.repo.add_log("manager", "bots paused by user (standby): no market watching, no Claude news "
                                             f"scoring; {open_positions} open positions are not monitored", "WARN")
            else:
                self.repo.add_log("manager", "bots woken by user", "WARN")
                for a in self.agents:
                    a.trigger()
        return dict(standby=self.standby, open_positions=open_positions)

    async def resume(self) -> dict:
        self.manual_halt = False
        self.repo.set_setting("manual_halt", False)
        for a in self.strategy_agents.values():
            a.peak_slice_equity = None
            a.resume()
        self.repo.add_log("manager", "trading resumed by user", "WARN")
        return dict(halted=False)

    def set_profile(self, spec: str | dict) -> RiskProfile:
        self.profile = RiskProfile.from_name(spec) if isinstance(spec, str) else RiskProfile.from_dict(spec)
        self.breaker = CircuitBreaker(self.profile)
        self.repo.set_setting("risk_profile", self.profile.to_dict())
        self.repo.add_log("manager", f"risk profile set to {self.profile.name} "
                                     f"(risk/trade {self.profile.risk_per_trade:.2%}, max pos {self.profile.max_positions})")
        return self.profile

    def set_allocations(self, alloc: dict[str, float]) -> dict[str, float]:
        for k, v in alloc.items():
            if k in self.allocations:
                self.allocations[k] = max(0.0, min(1.0, float(v)))
        self.repo.set_setting("allocations", self.allocations)
        return self.allocations

    def set_agent_enabled(self, key: str, enabled: bool) -> None:
        self._enabled[key] = enabled
        self.repo.set_setting("agents_enabled", self._enabled)
        a = self.strategy_agents.get(key)
        if a:
            if enabled:
                a.resume()
            else:
                a.pause("disabled by user")

    # ---- reporting ----
    def snapshot(self) -> dict:
        d = self.last_decision
        return dict(mode=self.settings.mode_label, broker=self.settings.broker, equity=self.equity, cash=self.cash,
                    drawdown=d.drawdown, day_pnl_pct=d.day_pnl_pct, halted=self.manual_halt or d.halt,
                    manual_halt=self.manual_halt, standby=self.standby,
                    cash_interest=dict(earned=getattr(self.broker, "interest_earned", 0.0),
                                       rate=getattr(self.broker, "cash_yield", 0.0)), breaker=dict(allowed=d.allowed, halt=d.halt,
                                                              size_multiplier=d.size_multiplier, reasons=d.reasons),
                    regime_on=self.regime_on, regime=self.regime_detail, profile=self.profile.to_dict(),
                    allocations=self.allocations, market_open=is_market_open(), market=market_clock(),
                    intraday=self.repo.get_setting("intraday_watchlist") or {},
                    stream=dict(kind=type(self.stream).__name__, symbols=len(self.stream.subscribed),
                                last_update=self.stream.last_update.isoformat() if self.stream.last_update else None),
                    started_at=self.started_at.isoformat() if self.started_at else None,
                    agents=[a.status() | ({"weight": self.allocations.get(a.name, 0.0),
                                           "enabled": self.agent_enabled(a.name),
                                           "timeframe": self.strategies[a.name].timeframe}
                                          if a.name in self.strategies else {}) for a in self.agents])
