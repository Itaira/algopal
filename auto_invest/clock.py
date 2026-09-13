"""One clock for the whole platform. Live code asks `clock.now()` instead of `datetime.now()`, so tests and the
backtest-vs-live replay (backtest/replay.py) can run the real agents at any historical moment."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

_frozen: datetime | None = None


def now() -> datetime:
    """Current time, timezone-aware UTC (or the frozen time)."""
    return _frozen if _frozen is not None else datetime.now(UTC)


def utcnow_naive() -> datetime:
    """Current UTC time without tzinfo (the store keeps naive UTC timestamps)."""
    return now().replace(tzinfo=None)


def set_now(when: datetime | None) -> None:
    """Freeze the clock at `when` (naive values are taken as UTC); None unfreezes it."""
    global _frozen
    if when is None:
        _frozen = None
    else:
        _frozen = when.astimezone(UTC) if when.tzinfo else when.replace(tzinfo=UTC)


@contextmanager
def frozen(when: datetime) -> Iterator[None]:
    prev = _frozen
    set_now(when)
    try:
        yield
    finally:
        set_now(prev)
