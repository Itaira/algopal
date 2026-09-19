"""trend_core: the account's core holding. In the index while it is above its 200-day average, with a band so it does
not flip on every touch of the average; optional modest leverage through a 2x fund; a wide crash stop."""
import numpy as np
import pandas as pd

from auto_invest.backtest.engine import BacktestEngine
from auto_invest.data.universe import ETFS
from auto_invest.strategies.base import Context, PositionView
from auto_invest.strategies.registry import get_strategy
from auto_invest.strategies.trend_core import TrendCore, band_state

FREE = dict(slippage=0.0, commission=0.0, min_commission=0.0)


def bars(closes):
    closes = np.asarray(closes, dtype=float)
    idx = pd.bdate_range("2022-01-03", periods=len(closes), tz="UTC")
    return pd.DataFrame({"open": closes, "high": closes * 1.002, "low": closes * 0.998, "close": closes,
                         "volume": 1e6}, index=idx)


def ctx(data, **kw):
    return Context(history=data.get, **kw)


UP = bars(np.linspace(100, 160, 320))
DOWN = bars(np.linspace(160, 100, 320))


def test_registered_off_by_default_and_regime_exempt():
    s = get_strategy("trend_core")
    assert isinstance(s, TrendCore) and s.default_weight == 0.0 and s.respects_regime is False
    assert s.max_agent_drawdown is None                    # its exit is the rule, not the per-agent pause
    assert s.universe(["AAPL", "SSO", "SPY"]) == ["SPY"]                      # unlevered by default
    assert "SSO" in {sym for sym, _ in ETFS}


def test_band_state_needs_a_clear_break_to_flip():
    flat = np.full(260, 100.0)
    px = pd.Series(np.concatenate([flat, [102.0, 103.5, 101.0, 98.0, 96.5, 99.0, 103.5]]))
    st = band_state(px, 200, 0.03).iloc[-7:].tolist()
    #        +2% no   +3.5% on  back inside: stays on   -3.5% off  inside: stays off  +3.5% on
    assert st == [0.0, 1.0, 1.0, 1.0, 0.0, 0.0, 1.0]


def test_buys_the_index_and_the_2x_fund_by_weight_when_the_trend_is_on():
    data = {"SPY": UP, "SSO": UP}
    levered = TrendCore(symbols=["SPY", "SSO"], first_weight=0.75)
    sigs = levered.signals(data, ctx(data))
    assert {s.symbol: round(s.target_weight, 6) for s in sigs} == {"SPY": 0.75, "SSO": 0.25}
    assert all(s.stop < s.entry_price and s.target is None for s in sigs)
    only = TrendCore().signals(data, ctx(data))
    assert [(s.symbol, s.target_weight) for s in only] == [("SPY", 1.0)]
    # a holding that is already there is not bought again; the missing one is
    assert [s.symbol for s in levered.signals({"SSO": UP}, ctx(data, held={"SPY"}))] == ["SSO"]


def test_stays_out_when_the_index_is_below_the_band():
    data = {"SPY": DOWN, "SSO": UP}                         # the 2x fund's own chart is irrelevant
    assert TrendCore().signals(data, ctx(data)) == []


def test_exits_every_holding_when_the_index_breaks_down():
    data = {"SPY": DOWN, "SSO": DOWN}
    pos = PositionView(symbol="SSO", strategy="trend_core", qty=10, avg_price=150.0, stop=100.0, target=None,
                       opened=DOWN.index[-30], bars_held=29, highest=160.0)
    out = TrendCore(symbols=["SPY", "SSO"]).manage(pos, DOWN, ctx(data, held={"SSO"}))
    assert out is not None and out.exit and out.reason == "trend_off"
    up = {"SPY": UP, "SSO": UP}
    assert TrendCore().manage(pos, UP, ctx(up, held={"SSO"})) is None      # no trail, no stop moves


def test_engine_round_trip_in_up_out_down():
    px = np.concatenate([np.linspace(100, 150, 400), np.linspace(150, 100, 200), np.linspace(100, 140, 300)])
    data = {"SPY": bars(px), "SSO": bars(px)}
    rep = BacktestEngine(get_strategy("trend_core", symbols=["SPY", "SSO"], first_weight=0.75), data, **FREE).run()
    t = rep.trades.sort_values("opened")
    assert list(t["reason"].iloc[:2]) == ["trend_off", "trend_off"] and set(t["symbol"].iloc[:2]) == {"SPY", "SSO"}
    first = t.iloc[:2]
    assert (first["qty"] * first["entry"]).sum() > 95_000          # fully invested: 75% + 25%
    assert t["opened"].nunique() >= 2                              # it came back in after the recovery
