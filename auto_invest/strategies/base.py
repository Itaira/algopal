"""Strategy interface. A Strategy is a pure function of bars -> signals plus a position manager.
Signals computed on bar t are executed on bar t+1 by the backtester and by the live StrategyAgent."""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field

import pandas as pd


@dataclass
class Signal:
    strategy: str
    symbol: str
    ts: pd.Timestamp                 # bar timestamp the signal was computed on
    entry_price: float               # reference: last close (market) or trigger level (stop)
    stop: float                      # protective stop, REQUIRED (< entry_price)
    side: str = "long"
    entry_type: str = "market"       # market | stop  (stop = buy-stop at entry_price)
    target: float | None = None
    strength: float = 1.0            # 0..1, scales size (multiplied into risk fraction)
    target_weight: float | None = None  # rotators: hold this fraction (0..1) of the bot's capital; replaces the
                                     # stop-risk sizing and the per-name cap
    hold_max_bars: int | None = None # time stop in bars of the strategy timeframe
    exit_at_close: bool = False      # intraday: flatten before session close
    # fast-exit toolkit (handled by the engine and the live agent, no manage() code needed)
    partial_at_r: float | None = None      # take partial_fraction off at +R multiple ...
    partial_fraction: float = 0.5          # ... this fraction of the position
    breakeven_at_r: float | None = None    # move stop to entry once +R reached
    trail_atr_k: float | None = None       # chandelier trail: highest - k * ATR(trail_atr_len)
    trail_atr_len: int = 14
    min_progress_r: float | None = None    # exit if unrealized R < this after progress_bars bars
    progress_bars: int | None = None
    meta: dict = field(default_factory=dict)

    def exit_plan(self) -> dict:
        """Serializable exit rules stored with the position."""
        return dict(hold_max_bars=self.hold_max_bars, exit_at_close=self.exit_at_close, partial_at_r=self.partial_at_r,
                    partial_fraction=self.partial_fraction, breakeven_at_r=self.breakeven_at_r,
                    trail_atr_k=self.trail_atr_k, trail_atr_len=self.trail_atr_len, min_progress_r=self.min_progress_r,
                    progress_bars=self.progress_bars)

    @property
    def risk_per_share(self) -> float:
        return self.entry_price - self.stop


@dataclass
class PositionView:
    symbol: str
    strategy: str
    qty: int
    avg_price: float
    stop: float
    target: float | None
    opened: pd.Timestamp
    bars_held: int = 0
    highest: float = 0.0
    meta: dict = field(default_factory=dict)

    @property
    def initial_risk(self) -> float:
        return float(self.meta.get("initial_risk", max(self.avg_price - self.stop, 1e-9)))


@dataclass
class ExitInstruction:
    reason: str
    exit: bool = False               # True: close the position at next opportunity
    new_stop: float | None = None    # move the protective stop (only ever upward is enforced by engine)


@dataclass
class Context:
    regime_on: bool = True
    now: pd.Timestamp | None = None
    equity: float = 100_000.0
    held: set[str] = field(default_factory=set)          # symbols this strategy currently holds
    max_new: int = 5                                     # how many new entries may be opened this cycle
    sentiment: Callable[[str], float] = lambda s: 0.0    # -1..1
    earnings_within: Callable[[str, int], bool] = lambda s, d: False
    sector: Callable[[str], str] = lambda s: ""
    history: Callable[[str], pd.DataFrame | None] = lambda s: None   # any symbol's bars up to now (held ones too)
    owners: dict[str, str] = field(default_factory=dict)  # combined backtest: held symbol -> bot that holds it


class Strategy(ABC):
    key: str = "base"
    name: str = "Base"
    timeframe: str = "daily"         # daily | 5m | 1m
    doc_ref: str = "docs/research.md"
    default_weight: float = 0.0
    warmup_bars: int = 260           # bars of history needed before the first signal
    evidence: str = "moderate"
    description: str = ""
    respects_regime: bool = True     # False: exempt from the orchestrator's risk-off entry block
    max_agent_drawdown: float | None = 0.10   # live: no new entries once the bot's own drawdown reaches this; None = off

    def __init__(self, **params):
        self.params = self.default_params()
        self.params.update(params)

    @classmethod
    def default_params(cls) -> dict:
        return {}

    def universe(self, symbols: list[str]) -> list[str]:
        """Filter the symbols this strategy trades. Default: all."""
        return list(symbols)

    @abstractmethod
    def signals(self, bars: dict[str, pd.DataFrame], ctx: Context) -> list[Signal]:
        """Entry signals computed on the LAST bar of each DataFrame."""

    def manage(self, pos: PositionView, df: pd.DataFrame, ctx: Context) -> ExitInstruction | None:
        """Called every bar for each open position with bars up to and including the current bar."""
        return None

    def owner(self, key: str) -> Strategy:
        """The strategy behind a signal's or position's `strategy` key (a Book returns the member bot)."""
        return self

    def slice_of(self, key: str) -> float | None:
        """Fraction of equity the bot `key` may hold (its allocation); None = the whole account."""
        return None

    def describe(self) -> dict:
        return dict(key=self.key, name=self.name, timeframe=self.timeframe, doc_ref=self.doc_ref,
                    default_weight=self.default_weight, evidence=self.evidence, params=self.params,
                    description=self.description)


def last_ts(df: pd.DataFrame) -> pd.Timestamp:
    return pd.Timestamp(df.index[-1])


def is_month_start(df: pd.DataFrame) -> bool:
    """True if the last bar is the first bar of a calendar month in this series."""
    if len(df) < 2:
        return False
    return df.index[-1].month != df.index[-2].month
