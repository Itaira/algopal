"""Fast-exit rules shared by the backtester and the live agent. Pure functions over a position's exit
plan (see Signal.exit_plan) and the latest bar / bar history."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd



@dataclass
class ExitAction:
    kind: str                 # partial | exit | stop
    reason: str
    qty: int = 0              # for partial
    price: float | None = None
    new_stop: float | None = None


def evaluate(plan: dict, entry: float, stop: float, qty: int, initial_risk: float, bars_held: int, highest: float,
             bar: pd.Series, hist: pd.DataFrame | None, partial_done: bool) -> list[ExitAction]:
    """Return the actions to take on this bar, in order of priority. `bar` is the current completed bar."""
    acts: list[ExitAction] = []
    if initial_risk <= 0 or qty <= 0:
        return acts
    high, close = float(bar["high"]), float(bar["close"])
    r_high = (high - entry) / initial_risk
    r_close = (close - entry) / initial_risk

    partial_at = plan.get("partial_at_r")
    if partial_at and not partial_done and r_high >= partial_at:
        part_qty = max(1, int(round(qty * float(plan.get("partial_fraction", 0.5)))))
        if part_qty < qty:
            price = entry + partial_at * initial_risk
            acts.append(ExitAction("partial", f"partial +{partial_at:g}R", qty=part_qty, price=price,
                                   new_stop=max(stop, entry) if plan.get("breakeven_at_r") is None else None))
    be = plan.get("breakeven_at_r")
    if be is not None and r_high >= be and stop < entry:
        acts.append(ExitAction("stop", f"breakeven +{be:g}R", new_stop=entry))
    k = plan.get("trail_atr_k")
    if k and hist is not None and len(hist) >= int(plan.get("trail_atr_len", 14)) + 1:
        from ..strategies import features as F

        a = F.last(hist, "atr", int(plan.get("trail_atr_len", 14)))
        if a == a and a > 0:
            trail = max(highest, high) - float(k) * float(a)
            if trail > stop:
                acts.append(ExitAction("stop", f"trail {k:g}xATR", new_stop=round(trail, 4)))
    mp, pb = plan.get("min_progress_r"), plan.get("progress_bars")
    if mp is not None and pb and bars_held >= int(pb) and r_close < float(mp):
        acts.append(ExitAction("exit", f"no progress after {pb} bars"))
    hm = plan.get("hold_max_bars")
    if hm is not None and bars_held >= int(hm):
        acts.append(ExitAction("exit", "time stop"))
    return acts
