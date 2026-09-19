"""Strategy registry. Import side effects register each strategy class."""
from __future__ import annotations

from .base import Strategy

REGISTRY: dict[str, type[Strategy]] = {}


def register(cls: type[Strategy]) -> type[Strategy]:
    REGISTRY[cls.key] = cls
    return cls


def get_strategy(key: str, **params) -> Strategy:
    _load_all()
    if key not in REGISTRY:
        raise KeyError(f"unknown strategy {key!r}; available: {sorted(REGISTRY)}")
    return REGISTRY[key](**params)


def all_strategies() -> dict[str, type[Strategy]]:
    _load_all()
    return dict(REGISTRY)


def _load_all():
    # Import lazily so the registry module has no import cycles.
    import importlib

    for mod in ("regime_etf", "xs_momentum", "dual_momentum", "core_holding", "trend_core", "rsi2_reversion", "donchian_breakout", "ttm_squeeze",
                "candle_confluence", "orb_stocks_in_play", "earnings_gap",
                # v2 fast intraday (1-minute) strategies
                "orb_v2", "noise_band_momentum", "last30_momentum", "gap_fill", "vwap_pullback", "intraday_reversal",
                # research: anomaly detection on price history
                "anomaly_scanner"):
        try:
            importlib.import_module(f"auto_invest.strategies.{mod}")
        except ModuleNotFoundError as e:
            if mod not in str(e):
                raise
