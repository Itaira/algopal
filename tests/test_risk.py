from datetime import datetime, timedelta

import pytest

from auto_invest.risk.circuit_breaker import CircuitBreaker, PortfolioState
from auto_invest.risk.profile import PROFILES, RiskProfile
from auto_invest.risk.sizing import half_kelly, kelly_from_trades, size_position
from auto_invest.risk.stops import (breakeven_stop, chandelier_stop, initial_stop, time_stop_hit,
                                    update_trailing)


def test_profiles_and_roundtrip():
    assert set(PROFILES) == {"conservative", "moderate", "aggressive"}
    p = RiskProfile.from_name("aggressive")
    assert p.risk_per_trade == 0.02 and p.max_positions == 20
    d = p.to_dict()
    d["risk_per_trade"] = 0.015
    assert RiskProfile.from_dict(d).risk_per_trade == 0.015
    with pytest.raises(ValueError):
        RiskProfile.from_name("yolo")
    assert PROFILES["conservative"].drawdown_halt < PROFILES["moderate"].drawdown_halt < PROFILES["aggressive"].drawdown_halt


def test_sizing_fixed_fractional_and_caps():
    p = RiskProfile(name="moderate", risk_per_trade=0.01, max_position_pct=0.5)
    assert size_position(100_000, 100, 95, p) == 200
    p.max_position_pct = 0.05
    assert size_position(100_000, 100, 95, p) == 50
    assert size_position(100_000, 100, 100, p) == 0
    assert size_position(100_000, 100, 95, RiskProfile(risk_per_trade=0.01, max_position_pct=0.5),
                         size_multiplier=0.5) == 100
    assert size_position(100_000, 100, 95, RiskProfile(risk_per_trade=0.01, max_position_pct=0.5),
                         kelly_fraction=0.005) == 100  # Kelly caps below profile risk
    assert size_position(100_000, 100, 95, RiskProfile(risk_per_trade=0.01, max_position_pct=0.5),
                         kelly_fraction=0.5) == 200  # Kelly never raises above profile


def test_kelly():
    assert abs(half_kelly(0.6, 1.5, 1.0) - (0.6 - 0.4 / 1.5) / 2) < 1e-9
    assert half_kelly(0.3, 1.0, 1.0) == 0.0
    assert kelly_from_trades([1.0] * 10) is None
    assert kelly_from_trades([1.5] * 20 + [-1.0] * 15) > 0


def test_stops():
    assert initial_stop(100, 2.0, k=2.0) == 96.0
    assert initial_stop(100, 2.0, structure_low=94.5, k=2.0) == 94.5  # wider structure stop wins
    assert initial_stop(100, 0.01, k=2.0) == 99.5  # min distance clamp
    assert initial_stop(100, 20.0, k=2.0) == 85.0  # max distance clamp
    assert chandelier_stop(120, 2.0, 3.0) == 114.0
    assert update_trailing(110, 120, 2.0, 3.0) == 114.0
    assert update_trailing(116, 120, 2.0, 3.0) == 116.0  # never moves down
    assert breakeven_stop(100, 95, 104.9) == 95
    assert breakeven_stop(100, 95, 105) == 100
    assert time_stop_hit(7, 7) and not time_stop_hit(6, 7) and not time_stop_hit(100, None)


def state(**kw):
    base = dict(equity=100_000, peak_equity=100_000, day_start_equity=100_000)
    base.update(kw)
    return PortfolioState(**base)


def test_breaker_allows_clean_state():
    d = CircuitBreaker(RiskProfile.from_name("moderate")).evaluate(state())
    assert d.allowed and d.size_multiplier == 1.0 and not d.halt


def test_breaker_daily_loss_and_flatten():
    cb = CircuitBreaker(RiskProfile.from_name("conservative"))  # 2% / 3%
    d = cb.evaluate(state(equity=97_900))
    assert not d.allowed and d.halt and not d.flatten_intraday
    d = cb.evaluate(state(equity=96_900))
    assert d.flatten_intraday


def test_breaker_drawdown_ladder():
    cb = CircuitBreaker(RiskProfile.from_name("moderate"))  # 10 / 15 / 20
    d = cb.evaluate(state(equity=89_000, day_start_equity=89_000))
    assert d.allowed and d.size_multiplier == 0.5
    d = cb.evaluate(state(equity=84_000, day_start_equity=84_000))
    assert not d.allowed and d.halt and not d.flatten_all
    d = cb.evaluate(state(equity=79_000, day_start_equity=79_000))
    assert d.flatten_all


def test_breaker_capacity_sector_corr_regime_streak():
    cb = CircuitBreaker(RiskProfile.from_name("moderate"))
    assert not cb.evaluate(state(open_positions=10)).allowed
    assert not cb.evaluate(state(candidate_sector="Energy", sector_exposure={"Energy": 0.3})).allowed
    assert not cb.evaluate(state(candidate_correlations=[0.9, 0.8, 0.75])).allowed
    assert cb.evaluate(state(candidate_correlations=[0.9, 0.8])).allowed
    assert not cb.evaluate(state(regime_on=False)).allowed
    now = datetime(2025, 1, 1, 12)
    d = cb.evaluate(state(losing_streak=5, last_loss_at=now - timedelta(hours=2), now=now))
    assert not d.allowed and "cooldown" in d.reasons[0]
    d = cb.evaluate(state(losing_streak=5, last_loss_at=now - timedelta(hours=30), now=now))
    assert d.allowed and d.size_multiplier == 0.5
    assert not cb.evaluate(state(manual_halt=True)).allowed
