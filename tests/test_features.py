"""The indicator cache must not change a backtest: every daily bot gives identical trades and equity with the cache
(indicators computed once per symbol) and without it (recomputed on every 504-bar window)."""
import math

import numpy as np
import pandas as pd
import pytest

from auto_invest.backtest.engine import BacktestEngine
from auto_invest.data import indicators as ind
from auto_invest.risk.profile import RiskProfile
from auto_invest.strategies import features as F
from auto_invest.strategies.registry import get_strategy
from test_parity import synth

DAILY = [("regime_etf", {}), ("xs_momentum", {"top_n": 6}), ("rsi2_reversion", {}), ("donchian_breakout", {}),
         ("earnings_gap", {"min_gap": 0.03, "vol_mult": 2.0, "close_range_frac": 0.4}), ("ttm_squeeze", {}),
         ("candle_confluence", {"min_pattern_score": 0.3}), ("anomaly_scanner", {})]


@pytest.fixture(scope="module")
def bars():
    # 900 bars: long enough that the 504-bar window slides for ~400 bars, where caching could differ
    return synth(["SPY", "QQQ", "AAA", "BBB", "CCC", "DDD", "EEE", "FFF", "GGG", "HHH"], n=900, seed=21)


@pytest.mark.parametrize("key,params", DAILY)
def test_cache_gives_identical_backtests(bars, key, params):
    from auto_invest.backtest.__main__ import regime_series

    prof = RiskProfile(name="t", max_positions=6, max_position_pct=0.12)
    kw = dict(regime=regime_series(bars["SPY"]), cash_yield=0.03)
    slow = BacktestEngine(get_strategy(key, **params), bars, prof, precompute=False, **kw).run()
    fast = BacktestEngine(get_strategy(key, **params), bars, prof, precompute=True, **kw).run()
    assert len(slow.trades) >= 3, f"{key}: too few trades to prove anything"
    cols = ["symbol", "opened", "closed", "qty", "reason"]
    pd.testing.assert_frame_equal(fast.trades[cols], slow.trades[cols])
    for c in ("entry", "exit", "pnl"):
        assert np.allclose(fast.trades[c], slow.trades[c], rtol=1e-12, atol=1e-9), c
    assert np.allclose(fast.equity.to_numpy(), slow.equity.to_numpy(), rtol=1e-12)


def test_last_and_series_match_direct_computation(bars):
    df = bars["AAA"]
    feats = F.SymbolFeatures(df)
    w = F.bind(df.iloc[300:804], feats, 300, 804)
    try:
        assert F.last(w, "sma", "close", 200) == pytest.approx(ind.sma(w["close"], 200).iloc[-1], rel=1e-12)
        assert F.last(w, "atr", 14, back=5) == pytest.approx(ind.atr(w, 14).iloc[-6], rel=1e-10)
        assert F.last(w, "rsi", 2) == pytest.approx(ind.rsi(w["close"], 2).iloc[-1], rel=1e-10)
        assert F.series(w, "donchian_upper", 20).index.equals(w.index)
    finally:
        F.unbind_all()
    unbound = df.iloc[300:804]                    # not bound: computed on the frame itself (the live path)
    assert F.last(unbound, "adx", 14) == pytest.approx(ind.adx(unbound, 14).iloc[-1], rel=1e-12)
    assert math.isnan(F.last(df.iloc[:5], "sma", "close", 200))
