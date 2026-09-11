"""Stop-loss helpers. Every entry must have a stop; these functions compute and maintain it."""
from __future__ import annotations

from datetime import datetime


def initial_stop(entry: float, atr: float, structure_low: float | None = None, k: float = 2.0,
                 min_pct: float = 0.005, max_pct: float = 0.15) -> float:
    """Widest of structure stop and k*ATR, clamped to [min_pct, max_pct] below entry."""
    candidates = [entry - k * atr]
    if structure_low is not None and structure_low < entry:
        candidates.append(structure_low)
    stop = min(candidates)  # the wider (lower) one, so noise doesn't knock us out
    stop = min(stop, entry * (1 - min_pct))
    stop = max(stop, entry * (1 - max_pct))
    return round(stop, 4)


def chandelier_stop(highest_high: float, atr: float, k: float = 3.0) -> float:
    return round(highest_high - k * atr, 4)


def breakeven_stop(entry: float, stop: float, price: float, r_multiple: float = 1.0) -> float:
    """Once price >= entry + r_multiple * initial risk, raise stop to entry."""
    risk = entry - stop
    if risk > 0 and price >= entry + r_multiple * risk:
        return max(stop, entry)
    return stop


def update_trailing(current_stop: float, highest_high: float, atr: float, k: float = 3.0) -> float:
    """Trailing stops only move up."""
    return max(current_stop, chandelier_stop(highest_high, atr, k))


def time_stop_hit(bars_held: int, max_bars: int | None) -> bool:
    return max_bars is not None and bars_held >= max_bars


def stop_hit(bar_low: float, stop: float) -> bool:
    return bar_low <= stop


def target_hit(bar_high: float, target: float | None) -> bool:
    return target is not None and bar_high >= target


def is_stale(opened: datetime, now: datetime, max_days: int) -> bool:
    return (now - opened).days >= max_days
