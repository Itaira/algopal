"""StrategyAgent: runs one Strategy against live bars, applies the risk pipeline, submits bracket orders
through the Broker and manages open positions (trailing stops, time stops, signal exits, MOC)."""
from __future__ import annotations

import pandas as pd

from .. import clock
from ..backtest.engine import LIVE_DAILY_BARS
from ..broker.base import BrokerError, OrderRequest
from ..risk import fast_exits
from ..risk.sizing import kelly_from_trades, size_position
from ..strategies.base import Context, PositionView, Signal, Strategy
from .base import BaseAgent
from .market_hours import is_after_close, is_market_open, minutes_since_open, minutes_to_close, session_date


class StrategyAgent(BaseAgent):
    def __init__(self, strategy: Strategy, orch, interval_s: float | None = None):
        fast = strategy.timeframe == "1m"
        interval = interval_s or (float(getattr(orch.settings, "fast_tick_seconds", 5.0)) if fast
                                  else 60 if strategy.timeframe == "5m" else 300)
        super().__init__(strategy.key, interval, orch.repo)
        self.strategy = strategy
        self.orch = orch
        self.pending: list[Signal] = []
        self.last_signal_session = None
        self.peak_slice_equity: float | None = None
        self.max_agent_drawdown = strategy.max_agent_drawdown   # None: no per-bot drawdown block
        self.dd_block: str | None = None
        self.bars: dict[str, pd.DataFrame] = {}
        self.fast = fast
        self.marks: dict[str, pd.Timestamp] = {}     # last bar ts per symbol already evaluated (fast agents)
        self.day_blocked: str | None = None          # session date when the per-agent daily loss cap tripped
        self.deferred: dict[str, str] = {}           # daily exits decided outside market hours: symbol -> reason

    # ---- capital ----
    @property
    def weight(self) -> float:
        return float(self.orch.allocations.get(self.strategy.key, 0.0))

    def slice_equity(self) -> float:
        return self.orch.equity * self.weight

    def open_notional(self) -> float:
        return sum(p["qty"] * self.orch.price(p["symbol"], p["avg_price"]) for p in self.repo.open_positions(self.strategy.key))

    def strategy_pnl(self) -> tuple[float, float]:
        realized = sum(p["realized_pnl"] or 0.0 for p in self.repo.closed_positions(self.strategy.key))
        unrealized = sum((self.orch.price(p["symbol"], p["avg_price"]) - p["avg_price"]) * p["qty"]
                         for p in self.repo.open_positions(self.strategy.key))
        return realized, unrealized

    def check_agent_drawdown(self) -> str | None:
        """Block this bot's new entries while its own P&L drawdown is at or past max_agent_drawdown of its slice.
        It keeps managing what it holds: a bot that stopped looking after its positions would be the bigger risk."""
        if self.max_agent_drawdown is None:
            self.dd_block = None
            return None
        realized, unrealized = self.strategy_pnl()
        cur = self.slice_equity() + realized + unrealized
        self.peak_slice_equity = max(self.peak_slice_equity or cur, cur)
        dd = 1 - cur / self.peak_slice_equity if self.peak_slice_equity > 0 else 0.0
        block = f"agent drawdown {dd:.1%} >= {self.max_agent_drawdown:.0%}: no new entries" if dd >= self.max_agent_drawdown else None
        if block and not self.dd_block:
            self.log(block, "WARN")
        self.dd_block = block
        return block

    def resume(self) -> None:
        """A manual resume also restarts the bot's drawdown measurement from here."""
        self.peak_slice_equity = None
        super().resume()

    # ---- data ----
    def symbols(self) -> list[str]:
        if self.fast:
            wl = (self.repo.get_setting("intraday_watchlist") or {}).get("symbols", [])
        else:
            wl = [w["symbol"] for w in self.repo.get_watchlist()]
        held = [p["symbol"] for p in self.repo.open_positions(self.strategy.key)]
        syms = list(dict.fromkeys(held + self.strategy.universe(wl)))
        if self.strategy.timeframe == "5m":
            syms = syms[:40]
        return syms

    def fetch_bars(self, symbols: list[str]) -> dict[str, pd.DataFrame]:
        if not symbols:
            return {}
        if self.fast:
            self.orch.stream.subscribe(symbols)
            bars = {s: self.orch.stream.get(s) for s in symbols}
            self.bars = {s: df for s, df in bars.items() if df is not None and len(df) >= self.strategy.warmup_bars}
            return self.bars
        if self.strategy.timeframe == "5m":
            bars = self.orch.provider.get_intraday(symbols, interval="5m", days=20)
        else:
            bars = self.orch.provider.get_daily(symbols, years=3)
            if is_market_open():
                # drop today's partial bar: strategies see completed bars only
                today = pd.Timestamp(session_date()).tz_localize("UTC")
                bars = {s: df[df.index.normalize() < today] for s, df in bars.items()}
            # exactly the backtester's window: the last LIVE_DAILY_BARS completed bars (a 2-year calendar slice is
            # ~502 bars, and long EMAs depend on where the window starts)
            bars = {s: df.iloc[-LIVE_DAILY_BARS:] for s, df in bars.items() if df is not None}
        self.bars = {s: df for s, df in bars.items() if df is not None and len(df) >= self.strategy.warmup_bars}
        return self.bars

    def context(self) -> Context:
        held = {p["symbol"] for p in self.repo.open_positions(self.strategy.key)}
        room = max(0, self.orch.profile.max_positions - len(self.repo.open_positions()))
        return Context(regime_on=self.orch.regime_on, now=pd.Timestamp(clock.now()), equity=self.orch.equity,
                       held=held, max_new=min(room, 5), sentiment=self.orch.sentiment,
                       earnings_within=self.orch.earnings_within, sector=self.orch.sector_of,
                       history=self.bars.get)

    # ---- main ----
    async def run_once(self) -> str:
        if not self.orch.agent_enabled(self.strategy.key):
            return "disabled"
        blocked = self.check_agent_drawdown()
        syms = self.symbols()
        if not syms:
            return "waiting for watchlist"
        bars = self.fetch_bars(syms)
        msgs = [blocked] if blocked else []
        managed = await self.manage_positions()
        if managed:
            msgs.append(f"managed {managed}")
        if self.fast:
            return await self.run_fast(bars, msgs)
        intraday = self.strategy.timeframe == "5m"
        if intraday:
            if is_market_open():
                if minutes_to_close() <= 5:
                    n = await self.flatten_moc()
                    if n:
                        msgs.append(f"MOC exits {n}")
                else:
                    sigs = self.compute_signals(bars)
                    n = await self.execute(sigs)
                    msgs.append(f"{len(sigs)} signals, {n} orders")
            else:
                msgs.append("market closed")
        else:
            session = session_date()
            mode = self.orch.settings.daily_execution
            if mode == "immediate":
                if is_market_open() and self.last_signal_session != session:
                    sigs = self.compute_signals(bars)
                    # if entries are blocked (breaker/regime) keep re-evaluating later in the session
                    if self.orch.last_decision.allowed and self.orch.regime_on and not self.orch.manual_halt:
                        self.last_signal_session = session
                    n = await self.execute(sigs)
                    msgs.append(f"{len(sigs)} signals, {n} orders (immediate)")
            else:
                if is_after_close() and self.last_signal_session != session:
                    self.pending = self.compute_signals(bars)
                    self.last_signal_session = session
                    msgs.append(f"{len(self.pending)} signals queued for next open")
                elif is_market_open() and self.pending:
                    n = await self.execute(self.pending)
                    self.pending = []
                    msgs.append(f"{n} queued orders executed at open")
        return "; ".join(msgs) or "idle"

    # ---- fast (1-minute) path ----
    async def run_fast(self, bars: dict[str, pd.DataFrame], msgs: list[str]) -> str:
        if not is_market_open():
            self.marks.clear()
            return "; ".join(msgs + ["market closed"])
        if minutes_to_close() <= 5:
            n = await self.flatten_moc()
            return "; ".join(msgs + [f"MOC exits {n}"])
        session = str(session_date())
        if self.day_blocked == session:
            return "; ".join(msgs + ["daily loss cap: no new entries today"])
        if minutes_since_open() < 1 or minutes_to_close() < 15:
            return "; ".join(msgs + ["outside entry window"])
        fresh = [s for s in self.orch.stream.new_bars_since(self.marks) if s in bars]
        if not fresh:
            return "; ".join(msgs + ["no new bars"])
        for s in fresh:
            self.marks[s] = self.orch.stream.last_ts(s)
        prof = self.orch.profile
        equity = self.orch.equity
        realized = sum(p["realized_pnl"] or 0.0 for p in self.repo.closed_positions_today(self.strategy.key))
        _, unreal = self.strategy_pnl()
        if equity > 0 and (realized + unreal) <= -prof.fast_daily_loss * equity:
            self.day_blocked = session
            self.log(f"per-agent daily loss cap hit ({realized + unreal:,.0f}); entries paused until tomorrow", "WARN")
            return "; ".join(msgs + ["daily loss cap tripped"])
        if self.repo.positions_opened_today(self.strategy.key) >= prof.fast_max_day_trades:
            return "; ".join(msgs + ["max day trades reached"])
        if len(self.repo.open_positions(self.strategy.key)) >= prof.fast_max_positions:
            return "; ".join(msgs + ["max fast positions"])
        sigs = self.compute_signals({s: bars[s] for s in fresh})
        n = await self.execute(sigs)
        return "; ".join(msgs + [f"{len(fresh)} bars, {len(sigs)} signals, {n} orders"])

    def compute_signals(self, bars: dict[str, pd.DataFrame]) -> list[Signal]:
        ctx = self.context()
        view = {s: df for s, df in bars.items() if s not in ctx.held}
        if not view:
            return []
        sigs = self.strategy.signals(view, ctx)
        good = []
        for s in sigs:
            if s.stop >= s.entry_price or s.symbol in ctx.held:
                continue
            self.repo.save_signal(s.strategy, s.symbol, s.ts, s.side, s.entry_price, s.stop, s.target, s.strength, s.meta)
            good.append(s)
        good.sort(key=lambda s: -s.strength)
        return good[: ctx.max_new]

    async def execute(self, sigs: list[Signal]) -> int:
        n = 0
        for sig in sigs:
            reason = await self.try_enter(sig)
            if reason is None:
                n += 1
            else:
                self.log(f"skip {sig.symbol}: {reason}")
        return n

    async def try_enter(self, sig: Signal) -> str | None:
        """Returns None on success, else the reason the entry was skipped."""
        if self.dd_block:
            return self.dd_block
        if self.repo.open_positions_symbol(sig.symbol):
            return "already held by another agent"
        corr = self.orch.correlations_with_book(sig.symbol, self.bars)
        decision = self.orch.entry_decision(sig.symbol, self.orch.sector_of(sig.symbol), corr,
                                            respect_regime=self.strategy.respects_regime)
        if not decision.allowed:
            return "; ".join(decision.reasons) or "blocked by circuit breaker"
        if self.orch.profile.sentiment_veto:
            veto = self.orch.veto(sig.symbol)
            if veto:
                return f"news veto: {veto}"
        entry = float(sig.entry_price)
        if sig.entry_type == "market":
            entry = self.orch.price(sig.symbol, entry)
            if entry <= sig.stop:
                return "price already below stop"
        kelly = kelly_from_trades([p["realized_pnl"] for p in self.repo.closed_positions(self.strategy.key)
                                   if p["realized_pnl"] is not None]) if self.orch.profile.kelly_cap else None
        tilt = 1.0 + 0.25 * max(-1.0, min(1.0, self.orch.sentiment(sig.symbol)))
        if sig.target_weight is not None:       # rotator: a fraction of the bot's slice, never levered
            qty = int(self.slice_equity() * max(0.0, min(1.0, sig.target_weight)) * decision.size_multiplier // entry)
            # like the backtester, trim to the cash on hand less an allowance for slippage and commission
            qty = min(qty, int((await self.orch.broker.get_account()).cash * 0.995 // entry))
        else:
            qty = size_position(self.orch.equity, entry, sig.stop, self.orch.profile, kelly_fraction=kelly,
                                size_multiplier=decision.size_multiplier * max(0.1, min(1.0, sig.strength)) * tilt,
                                risk_override=self.orch.profile.fast_risk_per_trade if self.fast else None)
        cap = self.slice_equity() - self.open_notional()
        qty = min(qty, int(cap // entry)) if cap > 0 else 0
        if qty <= 0:
            return "size 0 (risk/slice capacity)"
        req = OrderRequest(symbol=sig.symbol, qty=qty, side="buy",
                           order_type="stop" if sig.entry_type == "stop" else "market",
                           stop_price=entry if sig.entry_type == "stop" else None, stop_loss=float(sig.stop),
                           take_profit=sig.target, strategy=self.strategy.key, ref_price=entry,
                           meta={**sig.meta, "hold_max_bars": sig.hold_max_bars, "exit_at_close": sig.exit_at_close,
                                 "initial_risk": entry - sig.stop, "signal_ts": str(sig.ts),
                                 "timeframe": self.strategy.timeframe, "exit_plan": sig.exit_plan(),
                                 "entry_valid_bars": sig.meta.get("entry_valid_bars"),
                                 "created_at": clock.now().isoformat()})
        try:
            order = await self.orch.broker.submit_bracket(req)
        except BrokerError as e:
            return f"broker refused: {e}"
        if order.status == "rejected":
            return f"rejected: {order.reason}"
        self.log(f"{order.status.upper()} buy {qty} {sig.symbol} @~{entry:.2f} stop {sig.stop:.2f}"
                 f"{f' target {sig.target:.2f}' if sig.target else ''} ({sig.entry_type}; strength {sig.strength:.2f})")
        return None

    async def manage_positions(self) -> int:
        n = 0
        ctx = self.context()
        for p in self.repo.open_positions(self.strategy.key):
            df = self.bars.get(p["symbol"])
            if df is None or df.empty:
                continue
            opened = pd.Timestamp(p["opened"]).tz_localize("UTC") if pd.Timestamp(p["opened"]).tzinfo is None else pd.Timestamp(p["opened"])
            bars_held = int((df.index > opened).sum())
            meta = p.get("meta") or {}
            # highest high since the entry bar (the backtester's rule), so trailing stops do not depend on the broker
            # having persisted every intraday high
            since = df["high"][df.index >= self._bar_start(df, opened)]
            highest = max(p.get("highest") or p["avg_price"], float(since.max()) if len(since) else 0.0)
            view = PositionView(symbol=p["symbol"], strategy=self.strategy.key, qty=p["qty"], avg_price=p["avg_price"],
                                stop=p["stop"], target=p["target"], opened=opened, bars_held=bars_held,
                                highest=highest, meta=meta)
            plan = meta.get("exit_plan") or {"hold_max_bars": meta.get("hold_max_bars")}
            initial_risk = float(meta.get("initial_risk") or max(p["avg_price"] - p["stop"], 1e-9))
            partial_done = bool(meta.get("partials"))
            acted = False
            for act in fast_exits.evaluate(plan, p["avg_price"], p["stop"], p["qty"], initial_risk, bars_held,
                                           view.highest, df.iloc[-1], df, partial_done):
                if act.kind == "partial" and 0 < act.qty < p["qty"]:
                    try:
                        o = await self.orch.broker.submit_exit(p["symbol"], act.qty, act.reason)
                        self.log(f"PARTIAL {p['symbol']} sold {act.qty} @ {o.filled_price:.2f} ({act.reason})")
                        n += 1
                    except Exception as e:  # noqa: BLE001
                        self.log(f"partial exit failed for {p['symbol']}: {e}", "WARN")
                    if act.new_stop is not None and act.new_stop > p["stop"]:
                        await self.orch.broker.update_stop(p["symbol"], float(act.new_stop))
                        p["stop"] = float(act.new_stop)
                elif act.kind == "stop" and act.new_stop is not None and act.new_stop > p["stop"]:
                    new_stop = self._cap_stop(p, act.new_stop)
                    if new_stop > p["stop"]:
                        await self.orch.broker.update_stop(p["symbol"], new_stop)
                        self.log(f"{p['symbol']} stop -> {new_stop:.2f} ({act.reason})")
                        p["stop"] = new_stop
                        n += 1
                elif act.kind == "exit":
                    await self._exit(p, act.reason)
                    n += 1
                    acted = True
                    break
            if acted:
                continue
            try:
                instr = self.strategy.manage(view, df, ctx)
            except Exception as e:  # noqa: BLE001
                self.log(f"manage failed for {p['symbol']}: {e}", "WARN")
                continue
            if instr is None:
                continue
            if instr.exit:
                await self._exit(p, instr.reason)
                n += 1
            elif instr.new_stop is not None and instr.new_stop > p["stop"]:
                new_stop = self._cap_stop(p, instr.new_stop)
                if new_stop > p["stop"]:
                    await self.orch.broker.update_stop(p["symbol"], new_stop)
                    self.log(f"{p['symbol']} stop raised {p['stop']:.2f} -> {new_stop:.2f} ({instr.reason})")
                    n += 1
        return n

    def _cap_stop(self, p: dict, new_stop: float) -> float:
        """During the session a raised stop stays just under the market (a sell stop above the price would fill at
        once). After the close a daily bot's stop is set as computed: if it is above the last price, the position
        leaves at the next open, which is how the backtester fills a stop the open gaps through."""
        if self.strategy.timeframe == "daily" and not is_market_open():
            return float(new_stop)
        return float(min(new_stop, self.orch.price(p["symbol"], p["avg_price"]) * 0.999))

    def _bar_start(self, df: pd.DataFrame, opened: pd.Timestamp) -> pd.Timestamp:
        """Start of the bar the entry filled in: the session date for daily bars, else the last bar starting at or
        before the fill."""
        if self.strategy.timeframe == "daily":
            return pd.Timestamp(opened.tz_convert("America/New_York").date()).tz_localize("UTC")
        before = df.index[df.index <= opened]
        return before[-1] if len(before) else opened

    async def _exit(self, p: dict, reason: str):
        if self.strategy.timeframe == "daily" and not is_market_open():
            # a decision from a completed daily bar executes at the next open, as in the backtester (a broker would
            # not fill a market order after the close)
            if self.deferred.get(p["symbol"]) != reason:
                self.deferred[p["symbol"]] = reason
                self.log(f"EXIT {p['symbol']} queued for the open ({reason})")
            return
        self.deferred.pop(p["symbol"], None)
        try:
            o = await self.orch.broker.submit_exit(p["symbol"], p["qty"], reason)
            self.log(f"EXIT {p['symbol']} x{p['qty']} @ {o.filled_price:.2f} ({reason})")
        except Exception as e:  # noqa: BLE001
            self.log(f"exit failed for {p['symbol']}: {e}", "ERROR")

    async def flatten_moc(self) -> int:
        n = 0
        for p in self.repo.open_positions(self.strategy.key):
            if (p.get("meta") or {}).get("exit_at_close"):
                await self._exit(p, "moc")
                n += 1
        return n
