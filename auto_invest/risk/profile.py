"""Risk profiles: the dial the dashboard exposes. Values follow docs/research.md section 8."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class RiskProfile:
    name: str = "moderate"
    risk_per_trade: float = 0.01        # fraction of equity risked between entry and stop
    max_positions: int = 10
    daily_loss_limit: float = 0.03      # stop new entries when day P&L <= -x
    intraday_flatten_loss: float = 0.045  # flatten intraday positions when day P&L <= -x
    drawdown_halve: float = 0.10        # from equity peak: halve sizes
    drawdown_halt: float = 0.15         # from equity peak: no new entries, manual review
    drawdown_hard_off: float = 0.20     # from equity peak: flatten everything, stop
    max_position_pct: float = 0.075     # max notional per name
    max_sector_pct: float = 0.25
    max_correlated: int = 3             # reject if >= this many held names correlate > corr_limit
    corr_limit: float = 0.7
    losing_streak_cooldown: int = 5     # consecutive losses -> pause entries for cooldown_hours
    cooldown_hours: float = 24.0
    sentiment_veto: bool = True
    kelly_cap: bool = True
    # fast intraday layer
    fast_risk_per_trade: float = 0.005     # risk per trade for 1-minute strategies
    fast_max_positions: int = 3            # open positions per fast agent
    fast_max_day_trades: int = 25          # entries per fast agent per session
    fast_daily_loss: float = 0.015         # per fast agent: stop entries for the day at -x of equity
    allocations: dict[str, float] = field(default_factory=dict)  # strategy_key -> weight (0..1)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> RiskProfile:
        base = PROFILES.get(d.get("name", "moderate"), PROFILES["moderate"]).to_dict()
        base.update({k: v for k, v in d.items() if k in base})
        return cls(**base)

    @classmethod
    def from_name(cls, name: str) -> RiskProfile:
        if name not in PROFILES:
            raise ValueError(f"unknown risk profile {name!r}; choose from {list(PROFILES)}")
        return RiskProfile(**PROFILES[name].to_dict())


PROFILES: dict[str, RiskProfile] = {
    "conservative": RiskProfile(name="conservative", risk_per_trade=0.005, max_positions=5,
                                daily_loss_limit=0.02, intraday_flatten_loss=0.03, drawdown_halve=0.05,
                                drawdown_halt=0.08, drawdown_hard_off=0.12, max_position_pct=0.05,
                                max_sector_pct=0.20, losing_streak_cooldown=3, sentiment_veto=True,
                                fast_risk_per_trade=0.0025, fast_max_positions=2, fast_max_day_trades=12,
                                fast_daily_loss=0.01),
    "moderate": RiskProfile(name="moderate"),
    "aggressive": RiskProfile(name="aggressive", risk_per_trade=0.02, max_positions=20,
                              daily_loss_limit=0.05, intraday_flatten_loss=0.07, drawdown_halve=0.12,
                              drawdown_halt=0.20, drawdown_hard_off=0.25, max_position_pct=0.10,
                              max_sector_pct=0.35, losing_streak_cooldown=7, sentiment_veto=False,
                              fast_risk_per_trade=0.01, fast_max_positions=5, fast_max_day_trades=40,
                              fast_daily_loss=0.025),
}
