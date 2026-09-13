"""Bracket fills on a bar, shared by the SimBroker and the backtester so both fill stops and targets the same way."""
from __future__ import annotations


def bracket_exit(open_: float, high: float, low: float, stop: float | None, target: float | None,
                 entered_this_bar: bool = False) -> tuple[float, str] | None:
    """(price, reason) when the protective stop or the take-profit fills on this bar, else None.

    - The stop is checked first; if a bar reaches both, the stop is assumed (conservative).
    - A gap through a level fills at the open (worse for a stop, better for a target), otherwise at the level.
    - On the bar the position was entered, the entry happened after the open: only the stop is checked, at the stop
      price, because the order of the later high and low is unknown.
    A quote is a bar with open = high = low = price, which fills at the quote once a level is crossed."""
    if stop is not None and low <= stop:
        return (stop if entered_this_bar else min(open_, stop)), "stop"
    if target is not None and not entered_this_bar and high >= target:
        return max(open_, target), "target"
    return None
