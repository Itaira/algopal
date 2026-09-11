"""Position sizing: fixed-fractional risk with notional and half-Kelly caps."""
from __future__ import annotations

import math

from .profile import RiskProfile


def half_kelly(win_rate: float, avg_win: float, avg_loss: float) -> float:
    """Half of the Kelly fraction f* = W - (1-W)/(avg_win/avg_loss), clipped to [0, 1]."""
    if avg_loss <= 0 or avg_win <= 0 or not 0 <= win_rate <= 1:
        return 0.0
    b = avg_win / avg_loss
    f = win_rate - (1 - win_rate) / b
    return max(0.0, min(1.0, f / 2))


def kelly_from_trades(pnls: list[float]) -> float | None:
    """Half-Kelly from a list of realized R-multiples or $ P&Ls; None if fewer than 30 trades."""
    if len(pnls) < 30:
        return None
    wins = [p for p in pnls if p > 0]
    losses = [-p for p in pnls if p < 0]
    if not wins or not losses:
        return None
    return half_kelly(len(wins) / len(pnls), sum(wins) / len(wins), sum(losses) / len(losses))


def size_position(equity: float, entry: float, stop: float, profile: RiskProfile,
                  kelly_fraction: float | None = None, size_multiplier: float = 1.0,
                  risk_override: float | None = None) -> int:
    """Shares to buy so that (entry - stop) * shares == equity * risk, capped by notional and Kelly."""
    if equity <= 0 or entry <= 0 or stop >= entry:
        return 0
    risk_frac = (risk_override if risk_override is not None else profile.risk_per_trade) * size_multiplier
    risk_dollars = equity * risk_frac
    per_share = entry - stop
    shares = math.floor(risk_dollars / per_share)
    max_notional = equity * profile.max_position_pct
    shares = min(shares, math.floor(max_notional / entry))
    if profile.kelly_cap and kelly_fraction is not None:
        # Kelly fraction bounds the fraction of equity at risk, never raises it above the profile.
        shares = min(shares, math.floor(equity * min(kelly_fraction, risk_frac) / per_share))
    return max(0, shares)
