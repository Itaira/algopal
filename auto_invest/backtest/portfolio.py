"""Combined multi-bot backtest. A Book presents several strategies to the BacktestEngine as one, so they run on one
account the way the live agents do: shared cash and position slots, one owner per symbol, a capital slice per bot
(its allocation), each bot managing only its own positions, and the risk-off entry block per bot."""
from __future__ import annotations

from dataclasses import replace

import pandas as pd

from ..strategies.base import Context, ExitInstruction, PositionView, Signal, Strategy

PER_BOT_MAX_NEW = 5      # the live StrategyAgent opens at most 5 positions per cycle


class Book(Strategy):
    key = "book"
    name = "Combined book"
    timeframe = "daily"

    def __init__(self, allocations: dict[Strategy, float]):
        super().__init__()
        members = [s for s, w in allocations.items() if w > 0]
        if not members or any(s.timeframe != "daily" for s in members):
            raise ValueError("a Book needs at least one daily strategy with a positive allocation")
        self.members = {s.key: s for s in members}
        self.allocations = {s.key: float(w) for s, w in allocations.items() if w > 0}
        self.warmup_bars = max(s.warmup_bars for s in members)
        self.params = {k: dict(weight=self.allocations[k], **s.params) for k, s in self.members.items()}

    def owner(self, key: str) -> Strategy:
        return self.members.get(key, self)

    def slice_of(self, key: str) -> float | None:
        return self.allocations.get(key)

    def universe(self, symbols: list[str]) -> list[str]:
        keep: dict[str, None] = {}
        for s in self.members.values():
            keep.update(dict.fromkeys(s.universe(symbols)))
        return list(keep)

    def signals(self, bars: dict[str, pd.DataFrame], ctx: Context) -> list[Signal]:
        out: list[Signal] = []
        for key, strat in self.members.items():
            mine = set(strat.universe(list(bars)))
            view = {s: df for s, df in bars.items() if s in mine}
            if not view:
                continue
            held = {s for s, k in ctx.owners.items() if k == key}
            sub = replace(ctx, held=held, max_new=min(ctx.max_new, PER_BOT_MAX_NEW))
            taken = {s.symbol for s in out}
            out += [s for s in strat.signals(view, sub) if s.symbol not in taken][: sub.max_new]
        return out

    def manage(self, pos: PositionView, df: pd.DataFrame, ctx: Context) -> ExitInstruction | None:
        strat = self.members.get(pos.strategy)
        if strat is None:
            return None
        held = {s for s, k in ctx.owners.items() if k == pos.strategy}
        return strat.manage(pos, df, replace(ctx, held=held))
