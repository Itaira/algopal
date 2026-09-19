"""Event-driven daily/intraday backtester with next-bar execution, bracket stops on high/low,
slippage + commission, and RiskEngine sizing. Conservative: when a bar hits both stop and target,
the stop is assumed to fill."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ..broker.fills import bracket_exit
from ..market_calendar import ET, regular_session_mask, session_close_utc
from ..risk import fast_exits
from ..risk.profile import RiskProfile
from ..risk.sizing import size_position
from ..strategies import features as F
from ..strategies.base import Context, PositionView, Strategy
from . import metrics as m
from .cash import describe as describe_yield, growth


@dataclass
class BTPosition:
    symbol: str
    qty: int
    entry: float
    stop: float
    target: float | None
    opened: pd.Timestamp
    initial_risk: float
    highest: float
    bars_held: int = 0
    hold_max_bars: int | None = None
    exit_at_close: bool = False
    meta: dict = field(default_factory=dict)
    pending_exit: str | None = None
    plan: dict = field(default_factory=dict)
    partial_done: bool = False
    partial_pnl: float = 0.0


@dataclass
class BacktestReport:
    strategy: str
    equity: pd.Series
    trades: pd.DataFrame
    metrics: dict
    params: dict
    config: dict
    rf: pd.Series | None = None        # per-bar risk-free return (the cash interest rate), for Sharpe on excess returns

    def points(self, series: pd.Series, max_points: int = 1500) -> list[list]:
        """[[time, value], ...] downsampled to at most max_points (the same points for any curve on this index)."""
        if len(series) > max_points:
            series = series.iloc[::math.ceil(len(series) / max_points)]
        daily = self.config.get("timeframe") == "daily"
        return [[str(t.date()) if daily else t.isoformat(), float(v)] for t, v in series.items()]

    def to_dict(self, max_points: int = 1500) -> dict:
        return dict(strategy=self.strategy, metrics=self.metrics, params=self.params, config=self.config,
                    equity=self.points(self.equity, max_points),
                    trades=self.trades.tail(300).assign(
                        opened=lambda d: d["opened"].astype(str), closed=lambda d: d["closed"].astype(str)
                    ).to_dict(orient="records") if len(self.trades) else [])


LIVE_DAILY_BARS = 504   # the live StrategyAgent loads 2 years of daily bars; the backtest uses the same history


def default_window(strategy: Strategy) -> int:
    """History each signal sees. Daily bots match the live agent (2 years) so smoothed indicators such as a 200-day
    EMA give the same values in the backtest and live (see backtest/bias_check.py)."""
    base = max(strategy.warmup_bars + 60, 320)
    return max(base, LIVE_DAILY_BARS) if strategy.timeframe == "daily" else base


class BacktestEngine:
    def __init__(self, strategy: Strategy, bars: dict[str, pd.DataFrame], profile: RiskProfile | None = None,
                 starting_cash: float = 100_000.0, slippage: float = 0.0005, commission: float = 0.005,
                 min_commission: float = 1.0, regime: pd.Series | None = None, window: int | None = None,
                 sentiment=None, max_new_per_bar: int = 5, entry_filter=None, protections=None,
                 cash_yield: float | pd.Series = 0.0, precompute: bool = True):
        self.strategy = strategy
        bars = {s: df for s, df in bars.items() if df is not None and len(df)}
        if strategy.timeframe != "daily":
            # intraday: regular NYSE sessions only (no holidays, no bars after a 13:00 early close)
            bars = {s: df[regular_session_mask(df.index)] for s, df in bars.items()}
        self.bars = {s: df for s, df in bars.items() if len(df) > strategy.warmup_bars}
        self._session_end = {s: self._session_ends(df) for s, df in self.bars.items()} \
            if strategy.timeframe != "daily" else {}
        self.profile = profile or RiskProfile.from_name("moderate")
        self.cash = starting_cash
        self.start_cash = starting_cash
        self.slip = slippage
        self.comm = commission
        self.min_comm = min_commission
        self.regime = regime  # optional Series[bool] indexed by ts
        self.window = window or default_window(strategy)
        self.sentiment = sentiment or (lambda s: 0.0)
        self.max_new = max_new_per_bar
        self.entry_filter = entry_filter  # optional (signal, bars) -> bool veto, e.g. the anomaly veto
        self.protections = protections    # optional risk.protections.Protections (cooldown, stoploss guard...)
        # annual interest on idle cash: a constant or a dated series (T-bill history), credited per calendar day
        self.cash_yield = cash_yield
        self.interest = 0.0
        self._rates_used: list[float] = []
        self._rf: dict = {}                # bar ts -> risk-free return credited at that bar
        # speed: per-symbol arrays and position lookups, and (precompute=True) indicators computed once per symbol
        # over the whole history (strategies/features.py); precompute=False recomputes them on every window
        self.precompute = precompute
        self._feats = {s: F.SymbolFeatures(df) for s, df in self.bars.items()} if precompute else {}
        self._loc = {s: {t: i for i, t in enumerate(df.index)} for s, df in self.bars.items()}
        self._ohlc = {s: df[["open", "high", "low", "close", "volume"]].to_numpy(dtype=float) for s, df in self.bars.items()}
        self._ns = {s: df.index.asi8 for s, df in self.bars.items()}
        self._regime_at: dict = {}
        self._bar = 0
        self.positions: dict[str, BTPosition] = {}
        self.pending: list = []
        self.trades: list[dict] = []
        self.equity_curve: list[tuple[pd.Timestamp, float]] = []

    # ---- helpers ----
    def _commission(self, qty: int) -> float:
        return max(self.min_comm, qty * self.comm)

    def _timeline(self) -> pd.DatetimeIndex:
        idx = pd.DatetimeIndex(sorted(set().union(*[df.index for df in self.bars.values()])))
        return idx

    def _equity(self, ts, field: str = "close") -> float:
        """Cash plus positions marked at this bar's close, or at its open (field="open": what the live agent sees
        when it sizes entries at the open; a symbol without a bar at ts keeps its last close)."""
        return self.cash + sum(self._value(sym, p, ts, field) for sym, p in self.positions.items())

    def _value(self, sym: str, p: BTPosition, ts, field: str = "close") -> float:
        i = self._loc[sym].get(ts)
        a = self._ohlc[sym]
        if i is not None:
            px = a[i, 0] if field == "open" else a[i, 3]
        else:                                   # last close before ts (the symbol has no bar at ts)
            j = int(np.searchsorted(self._ns[sym], ts.value, side="right")) - 1
            px = a[j, 3] if j >= 0 else p.entry
        return p.qty * (px if not np.isnan(px) else p.entry)

    def _bar_at(self, sym: str, i: int) -> dict:
        o, h, lo, c, v = self._ohlc[sym][i]
        return {"open": o, "high": h, "low": lo, "close": c, "volume": v}

    def _window(self, sym: str, i: int) -> pd.DataFrame:
        """The bars a strategy sees on bar i: at most `window` bars ending at i, bound to the symbol's cache."""
        start = max(0, i + 1 - self.window)
        w = self.bars[sym].iloc[start: i + 1]
        return F.bind(w, self._feats[sym], start, i + 1) if self.precompute else w

    def _open_notional(self, key: str, ts) -> float:
        """Open notional of the bot `key`, marked at this bar's open (what the live agent's slice check sees)."""
        return sum(self._value(sym, q, ts, "open") for sym, q in self.positions.items()
                   if q.meta.get("strategy", self.strategy.key) == key)

    def _history(self, sym: str, ts) -> pd.DataFrame | None:
        """Context.history: the window of any symbol (held or not) ending at ts; None if it has no bar at ts."""
        loc = self._loc.get(sym, {}).get(ts)
        return None if loc is None else self._window(sym, loc)

    def _partial(self, sym: str, px: float, qty: int):
        p = self.positions[sym]
        fill = px * (1 - self.slip)
        comm = self._commission(qty)
        self.cash += fill * qty - comm
        p.partial_pnl += (fill - p.entry) * qty - comm
        p.qty -= qty
        p.partial_done = True

    def _close(self, sym: str, px: float, ts, reason: str):
        p = self.positions.pop(sym)
        fill = px * (1 - self.slip)
        comm = self._commission(p.qty)
        self.cash += fill * p.qty - comm
        pnl = (fill - p.entry) * p.qty - comm - p.meta.get("entry_comm", 0.0) + p.partial_pnl
        self.trades.append(dict(symbol=sym, strategy=p.meta.get("strategy", self.strategy.key), opened=p.opened,
                                closed=ts, entry=p.entry, exit=fill, qty=p.qty,
                                pnl=pnl, ret=pnl / max(p.meta.get("equity_at_entry", self.start_cash), 1),
                                r_multiple=(fill - p.entry) / p.initial_risk if p.initial_risk > 0 else 0.0,
                                bars_held=p.bars_held, reason=reason))
        if self.protections is not None:
            self.protections.on_close(self._bar, sym, reason, self.trades[-1]["ret"])

    def _open(self, sig, px: float, ts, equity: float, ref: float):
        """Fill at px (+ slippage). Size and initial risk use `ref`, the price the live agent sizes with: the open
        for market orders, the trigger for buy-stops."""
        share = self.strategy.slice_of(sig.strategy)         # the bot's allocation in a combined backtest, else None
        capital = equity if share is None else equity * share
        if sig.target_weight is not None:       # rotator: a fraction of the bot's capital, never levered
            qty = int(capital * max(0.0, min(1.0, sig.target_weight)) // ref)
            qty = min(qty, int(self.cash * 0.995 // ref))   # the live agent's allowance for slippage and commission
        else:
            qty = size_position(equity, ref, sig.stop, self.profile, size_multiplier=max(0.1, min(1.0, sig.strength)))
        if share is not None:                   # like the live agent: a bot's open notional never exceeds its slice
            qty = min(qty, int(max(0.0, capital - self._open_notional(sig.strategy, ts)) // ref))
        if qty <= 0:
            return
        fill = px * (1 + self.slip)
        comm = self._commission(qty)
        cost = fill * qty + comm
        if cost > self.cash:
            qty = int((self.cash - comm) // fill)
            if qty <= 0:
                return
            cost = fill * qty + self._commission(qty)
        self.cash -= cost
        self.positions[sig.symbol] = BTPosition(symbol=sig.symbol, qty=qty, entry=fill, stop=sig.stop,
                                                target=sig.target, opened=ts, initial_risk=ref - sig.stop,
                                                highest=fill, hold_max_bars=sig.hold_max_bars,
                                                exit_at_close=sig.exit_at_close, plan=sig.exit_plan(),
                                                meta={"entry_comm": self._commission(qty), "equity_at_entry": equity,
                                                      "initial_risk": ref - sig.stop, "strategy": sig.strategy,
                                                      **sig.meta})

    # ---- main loop ----
    def run(self) -> BacktestReport:
        if not self.bars:
            raise ValueError(f"{self.strategy.key}: no symbol has more than warmup_bars={self.strategy.warmup_bars} "
                             f"bars of history; fetch more history or use a larger bar interval")
        timeline = self._timeline()
        warm = self.strategy.warmup_bars
        daily = self.strategy.timeframe == "daily"
        if self.regime is not None and len(self.regime):
            reg = self.regime.sort_index()
            vals = reg.reindex(timeline, method="ffill")
            self._regime_at = {t: (bool(v) if not pd.isna(v) else True) for t, v in zip(timeline, vals)}
        prev_day = None
        for i, ts in enumerate(timeline):
            self._bar = i
            # 0) interest on the cash held overnight (per calendar day since the previous session)
            day = ts.date() if self.strategy.timeframe == "daily" else ts.tz_convert(ET).date()
            if prev_day is not None and day != prev_day:
                self._rf[ts] = self._accrue(prev_ts, (day - prev_day).days)
            prev_day, prev_ts = day, ts
            # 1) this bar's open, in the live agent's order: entries are sized on equity marked at the open, queued
            #    exits execute first (freeing cash), then queued entries
            equity_open = self._equity(ts, "open") if self.pending else 0.0
            for sym in [s for s, q in self.positions.items() if q.pending_exit]:
                i_s = self._loc[sym].get(ts)
                if i_s is not None:
                    p = self.positions[sym]
                    p.bars_held += 1
                    self._close(sym, float(self._ohlc[sym][i_s, 0]), ts, p.pending_exit)
            for sig in self.pending:
                i_s = self._loc.get(sig.symbol, {}).get(ts)
                if i_s is None or sig.symbol in self.positions:
                    continue
                bar = self._bar_at(sig.symbol, i_s)
                if sig.entry_type == "market":
                    self._open(sig, float(bar["open"]), ts, equity_open, ref=float(bar["open"]))
                elif sig.entry_type == "stop" and float(bar["high"]) >= sig.entry_price:
                    self._open(sig, max(float(bar["open"]), sig.entry_price), ts, equity_open, ref=sig.entry_price)
            self.pending = []

            # 2) manage open positions on this bar: stops/targets on high/low, then strategy exits
            for sym in list(self.positions):
                p = self.positions[sym]
                df = self.bars[sym]
                loc = self._loc[sym].get(ts)
                if loc is None:
                    continue
                bar = self._bar_at(sym, loc)
                entered = p.opened == ts
                if not entered:
                    p.bars_held += 1
                # stop/target with the SimBroker's rules; on the entry bar only the stop (broker/fills.py)
                hit = bracket_exit(float(bar["open"]), float(bar["high"]), float(bar["low"]), p.stop, p.target, entered)
                if hit:
                    self._close(sym, hit[0], ts, hit[1])
                    continue
                # like the live agent, the position is managed on every completed bar including the entry bar
                p.highest = max(p.highest, float(bar["high"]))
                hist = self._window(sym, loc)
                acted = False
                for act in fast_exits.evaluate(p.plan, p.entry, p.stop, p.qty, p.initial_risk, p.bars_held, p.highest,
                                               bar, hist, p.partial_done):
                    if act.kind == "partial" and act.qty < p.qty:
                        self._partial(sym, act.price, act.qty)
                        if act.new_stop is not None and act.new_stop > p.stop:
                            p.stop = act.new_stop
                    elif act.kind == "stop" and act.new_stop is not None and act.new_stop > p.stop:
                        p.stop = act.new_stop
                    elif act.kind == "exit":
                        if daily:
                            p.pending_exit = act.reason      # decided on the close, executed at the next open (live)
                        else:
                            self._close(sym, float(bar["close"]), ts, act.reason)
                        acted = True
                        break
                if acted:
                    F.unbind_all()
                    continue
                if p.exit_at_close and self._is_session_end(sym, df, ts):
                    F.unbind_all()
                    self._close(sym, float(bar["close"]), ts, "moc")
                    continue
                pos_view = PositionView(symbol=sym, strategy=p.meta.get("strategy", self.strategy.key), qty=p.qty,
                                        avg_price=p.entry,
                                        stop=p.stop, target=p.target, opened=p.opened, bars_held=p.bars_held,
                                        highest=p.highest, meta=p.meta)
                ctx = self._ctx(ts)
                instr = self.strategy.manage(pos_view, hist, ctx)
                F.unbind_all()
                if instr:
                    if instr.new_stop is not None and instr.new_stop > p.stop:
                        p.stop = float(instr.new_stop)
                    if instr.exit:
                        p.pending_exit = instr.reason

            # 3) compute new signals on this bar (execute next bar)
            if i >= warm:
                ctx = self._ctx(ts)
                if len(self.positions) < self.profile.max_positions:
                    view = {}
                    for sym in self.bars:
                        loc = self._loc[sym].get(ts)
                        if loc is None or sym in self.positions or loc + 1 < warm:
                            continue
                        view[sym] = self._window(sym, loc)
                    if view:
                        try:
                            sigs = self.strategy.signals(view, ctx)
                        except Exception as e:
                            raise RuntimeError(f"{self.strategy.key}.signals failed at {ts}: {e}") from e
                        finally:
                            F.unbind_all()
                        sigs = [s for s in sigs if s.stop < s.entry_price and s.symbol not in self.positions]
                        if not ctx.regime_on:    # the live circuit breaker refuses new entries while risk-off
                            sigs = [s for s in sigs if not self.strategy.owner(s.strategy).respects_regime]
                        if self.protections is not None:
                            sigs = [s for s in sigs if self.protections.allowed(s.symbol, i)]
                        if self.entry_filter is not None:
                            sigs = [s for s in sigs if s.symbol in view and self.entry_filter(s, view[s.symbol])]
                        sigs.sort(key=lambda s: -s.strength)
                        room = self.profile.max_positions - len(self.positions)
                        self.pending = sigs[: min(room, ctx.max_new)]
            self.equity_curve.append((ts, self._equity(ts)))

        # close everything at the end for accounting
        last = timeline[-1]
        for sym in list(self.positions):
            df = self.bars[sym]
            self._close(sym, float(df["close"].iloc[-1]), last, "end")
        equity = pd.Series(dict(self.equity_curve)).sort_index()
        trades = pd.DataFrame(self.trades)
        ppy = {"daily": 252, "5m": 252 * 78, "1m": 252 * 390}.get(self.strategy.timeframe, 252)
        rf = pd.Series(self._rf, dtype=float).reindex(equity.index).fillna(0.0) if self._rf else None
        metrics = m.compute(equity, trades, ppy, rf=rf)
        metrics.update(interest_earned=float(self.interest), interest_return=float(self.interest / self.start_cash),
                       total_return_ex_interest=float((equity.iloc[-1] - self.interest) / self.start_cash - 1)
                       if len(equity) else 0.0,
                       cash_yield_avg=float(np.mean(self._rates_used)) if self._rates_used else 0.0)
        return BacktestReport(strategy=self.strategy.key, equity=equity, trades=trades, rf=rf,
                              metrics=metrics, params=self.strategy.params,
                              config=dict(starting_cash=self.start_cash, slippage=self.slip, commission=self.comm,
                                          profile=self.profile.name, symbols=sorted(self.bars),
                                          timeframe=self.strategy.timeframe,
                                          cash_yield=describe_yield(self.cash_yield)))

    def _rate(self, ts) -> float:
        r = self.cash_yield
        if isinstance(r, pd.Series):
            if r.empty:
                return 0.0
            v = r.asof(ts) if ts >= r.index[0] else r.iloc[0]
            return float(v) if v == v else 0.0
        return float(r or 0.0)

    def _accrue(self, ts, days: int) -> float:
        """Credit interest on cash for `days` calendar days; returns the risk-free return of the period."""
        rate = self._rate(ts)
        self._rates_used.append(rate)
        g = growth(rate, days)
        if self.cash > 0 and g > 0:
            amount = self.cash * g
            self.cash += amount
            self.interest += amount
        return g

    def _ctx(self, ts) -> Context:
        regime_on = True
        if ts in self._regime_at:
            regime_on = self._regime_at[ts]
        elif self.regime is not None and len(self.regime):
            v = self.regime.asof(ts)
            regime_on = bool(v) if not pd.isna(v) else True
        return Context(regime_on=regime_on, now=pd.Timestamp(ts), equity=self._equity(ts),
                       held=set(self.positions), sentiment=self.sentiment, history=lambda s: self._history(s, ts),
                       owners={s: q.meta.get("strategy", self.strategy.key) for s, q in self.positions.items()},
                       # like the live agent: entries allowed now = min(5, free position slots)
                       max_new=min(self.max_new, max(0, self.profile.max_positions - len(self.positions))))

    def _is_session_end(self, sym: str, df: pd.DataFrame, ts) -> bool:
        ends = self._session_end.get(sym)
        loc = df.index.get_loc(ts)
        if ends is not None:
            return bool(ends[loc])
        return loc + 1 >= len(df) or df.index[loc + 1].date() != ts.date()

    @staticmethod
    def _session_ends(df: pd.DataFrame) -> np.ndarray:
        """Last bar of each session: the bar that reaches the exchange close (16:00 ET, 13:00 on early-close days)
        or the last bar of that day in the data."""
        idx = df.index
        et_days = idx.tz_convert("America/New_York").normalize()
        last_of_day = np.r_[et_days[1:] != et_days[:-1], True]
        diffs = np.diff(idx.asi8)
        step = int(np.median(diffs[diffs > 0])) if (diffs > 0).any() else 0
        close_of = {}
        for d in et_days.unique():
            c = session_close_utc(pd.Timestamp(d).tz_convert("UTC") + pd.Timedelta(hours=12))
            close_of[d] = c.value if c is not None else np.iinfo(np.int64).max
        closes = np.array([close_of[d] for d in et_days], dtype=np.int64)
        return last_of_day | (idx.asi8 + step >= closes)
