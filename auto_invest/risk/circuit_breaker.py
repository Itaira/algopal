"""Portfolio-level circuit breaker. Pure function of PortfolioState -> Decision.
Rules follow docs/research.md section 8 and the vendored drawdown-circuit-breaker skill."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from .profile import RiskProfile


@dataclass
class PortfolioState:
    equity: float
    peak_equity: float
    day_start_equity: float
    open_positions: int = 0
    sector_exposure: dict[str, float] = field(default_factory=dict)  # sector -> notional fraction
    losing_streak: int = 0
    last_loss_at: datetime | None = None
    now: datetime | None = None
    candidate_sector: str | None = None
    candidate_correlations: list[float] = field(default_factory=list)  # corr with each held position
    regime_on: bool = True
    manual_halt: bool = False


@dataclass
class Decision:
    allowed: bool
    size_multiplier: float = 1.0
    reasons: list[str] = field(default_factory=list)
    halt: bool = False               # no new entries at all
    flatten_all: bool = False        # hard off
    flatten_intraday: bool = False
    drawdown: float = 0.0
    day_pnl_pct: float = 0.0

    def block(self, reason: str, halt: bool = False):
        self.allowed = False
        self.reasons.append(reason)
        self.halt = self.halt or halt


class CircuitBreaker:
    def __init__(self, profile: RiskProfile):
        self.profile = profile

    def evaluate(self, st: PortfolioState) -> Decision:
        p = self.profile
        d = Decision(allowed=True)
        d.drawdown = 0.0 if st.peak_equity <= 0 else max(0.0, 1 - st.equity / st.peak_equity)
        d.day_pnl_pct = 0.0 if st.day_start_equity <= 0 else st.equity / st.day_start_equity - 1

        if st.manual_halt:
            d.block("manual kill switch engaged", halt=True)

        # Drawdown ladder
        if d.drawdown >= p.drawdown_hard_off:
            d.block(f"drawdown {d.drawdown:.1%} >= hard-off {p.drawdown_hard_off:.0%}: flatten all", halt=True)
            d.flatten_all = True
        elif d.drawdown >= p.drawdown_halt:
            d.block(f"drawdown {d.drawdown:.1%} >= halt {p.drawdown_halt:.0%}: no new entries", halt=True)
        elif d.drawdown >= p.drawdown_halve:
            d.size_multiplier = min(d.size_multiplier, 0.5)
            d.reasons.append(f"drawdown {d.drawdown:.1%} >= {p.drawdown_halve:.0%}: sizes halved")

        # Daily loss
        if d.day_pnl_pct <= -p.intraday_flatten_loss:
            d.block(f"day P&L {d.day_pnl_pct:.1%} <= -{p.intraday_flatten_loss:.1%}: flatten intraday", halt=True)
            d.flatten_intraday = True
        elif d.day_pnl_pct <= -p.daily_loss_limit:
            d.block(f"day P&L {d.day_pnl_pct:.1%} <= -{p.daily_loss_limit:.1%}: no new entries today", halt=True)

        # Losing streak cooldown
        in_cooldown = False
        if st.losing_streak >= p.losing_streak_cooldown and st.last_loss_at and st.now:
            hours = (st.now - st.last_loss_at).total_seconds() / 3600
            if hours < p.cooldown_hours:
                in_cooldown = True
                d.block(f"{st.losing_streak} consecutive losses: cooldown {p.cooldown_hours - hours:.0f}h left")
        if st.losing_streak >= 3 and not in_cooldown:
            d.size_multiplier = min(d.size_multiplier, 0.5)
            d.reasons.append(f"{st.losing_streak} consecutive losses: sizes halved")

        # Capacity / concentration (only matter for a candidate entry)
        if st.open_positions >= p.max_positions:
            d.block(f"max positions {p.max_positions} reached")
        if st.candidate_sector and st.sector_exposure.get(st.candidate_sector, 0.0) >= p.max_sector_pct:
            d.block(f"sector {st.candidate_sector} at {st.sector_exposure[st.candidate_sector]:.0%} >= cap")
        n_corr = sum(1 for c in st.candidate_correlations if c > p.corr_limit)
        if n_corr >= p.max_correlated:
            d.block(f"{n_corr} held names correlate > {p.corr_limit} with candidate")
        if not st.regime_on:
            d.block("market regime is risk-off (below 200-day SMA / negative 12-month momentum)")
        return d
