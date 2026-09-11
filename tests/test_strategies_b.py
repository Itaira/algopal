"""Tests for the second batch of strategies: Donchian breakout, TTM squeeze, candlestick confluence."""
import numpy as np
import pandas as pd
import pytest

from auto_invest.backtest.engine import BacktestEngine
from auto_invest.data.fake_provider import FakeProvider
from auto_invest.data.indicators import atr, donchian, rsi
from auto_invest.risk.stops import chandelier_stop
from auto_invest.strategies.base import Context, PositionView
from auto_invest.strategies.candle_confluence import CandleConfluence
from auto_invest.strategies.donchian_breakout import DonchianBreakout
from auto_invest.strategies.registry import all_strategies
from auto_invest.strategies.ttm_squeeze import TTMSqueeze

N = 300


def bars(closes, opens=None, highs=None, lows=None, volume=None, pad=0.5):
    """Daily bars on a UTC business-day index. Default high/low = body +/- pad, volume 1e6."""
    closes = np.asarray(closes, dtype=float)
    opens = np.asarray(opens, dtype=float) if opens is not None else np.r_[closes[0], closes[:-1]]
    highs = np.asarray(highs, dtype=float) if highs is not None else np.maximum(opens, closes) + pad
    lows = np.asarray(lows, dtype=float) if lows is not None else np.minimum(opens, closes) - pad
    vol = np.full(len(closes), 1e6) if volume is None else np.asarray(volume, dtype=float)
    idx = pd.bdate_range("2024-01-01", periods=len(closes), tz="UTC")
    return pd.DataFrame({"open": opens, "high": highs, "low": lows, "close": closes, "volume": vol}, index=idx)


def ctx():
    return Context(now=pd.Timestamp("2025-03-01", tz="UTC"))


def position(strategy, df, stop, meta=None, avg=None, highest=None):
    avg = float(df["close"].iloc[-1]) if avg is None else avg
    return PositionView(symbol="AAA", strategy=strategy, qty=10, avg_price=avg, stop=stop, target=None,
                        opened=df.index[-5], bars_held=4, highest=highest if highest is not None else avg,
                        meta=meta or {})


# ---------------------------------------------------------------------------------------------- registry
def test_registered():
    reg = all_strategies()
    assert reg["donchian_breakout"] is DonchianBreakout
    assert reg["ttm_squeeze"] is TTMSqueeze
    assert reg["candle_confluence"] is CandleConfluence
    for cls in (DonchianBreakout, TTMSqueeze, CandleConfluence):
        d = cls().describe()
        assert d["warmup_bars" if "warmup_bars" in d else "key"] and d["doc_ref"].startswith("docs/research.md#")


# ---------------------------------------------------------------------------------------------- Donchian
def _donchian_breakout_bars():
    closes = 100 + 0.05 * np.arange(N)          # steady uptrend: close > SMA(200), no 20-day breakout
    closes[-1] = closes[-2] + 3.0                # last bar: breakout above the prior 20-bar high
    df = bars(closes)
    df.iloc[-1, df.columns.get_loc("high")] = closes[-1] + 1.0   # wide range -> ATR(20) rises
    return df


def test_donchian_signal_fires_on_breakout():
    df = _donchian_breakout_bars()
    strat = DonchianBreakout()
    sigs = strat.signals({"AAA": df}, ctx())
    assert len(sigs) == 1
    s = sigs[0]
    assert s.symbol == "AAA" and s.entry_type == "market" and s.side == "long"
    assert s.entry_price == float(df["close"].iloc[-1])
    assert s.stop < s.entry_price and s.target is None and s.strength == 1.0
    assert s.meta["channel_high"] == pytest.approx(float(donchian(df, 20)["upper"].iloc[-1]))
    assert s.entry_price > s.meta["channel_high"]


def test_donchian_no_signal_without_breakout_or_trend():
    strat = DonchianBreakout()
    # no breakout: last bar is just another small step
    df = bars(100 + 0.05 * np.arange(N))
    assert strat.signals({"AAA": df}, ctx()) == []
    # breakout bar but price is below the 200-day SMA (downtrend)
    closes = 200 - 0.2 * np.arange(N)
    closes[-1] = closes[-2] + 3.0
    df = bars(closes)
    df.iloc[-1, df.columns.get_loc("high")] = closes[-1] + 1.0
    assert strat.signals({"AAA": df}, ctx()) == []
    # ATR not rising: identical breakout geometry to the fire case but the symbol is already held
    assert strat.signals({"AAA": _donchian_breakout_bars()}, Context(held={"AAA"})) == []
    # illiquid
    assert DonchianBreakout(min_adv=1e12).signals({"AAA": _donchian_breakout_bars()}, ctx()) == []


def test_donchian_manage_channel_exit_and_trail():
    strat = DonchianBreakout()
    closes = 100 + 0.05 * np.arange(N)
    df_up = bars(closes)
    pos = position("donchian_breakout", df_up, stop=90.0, highest=float(df_up["high"].max()))
    instr = strat.manage(pos, df_up, ctx())
    assert instr is not None and instr.exit is False
    a = float(atr(df_up, 20).iloc[-1])
    assert instr.new_stop == pytest.approx(max(90.0, chandelier_stop(pos.highest, a, 3.0)))
    # close below the prior 10-bar low -> channel exit
    closes[-1] = closes[-2] - 5.0
    df_dn = bars(closes)
    instr = strat.manage(position("donchian_breakout", df_dn, stop=90.0), df_dn, ctx())
    assert instr is not None and instr.exit is True and instr.reason == "channel_exit"


# ---------------------------------------------------------------------------------------------- TTM squeeze
def _squeeze_bars(last_close=105.0):
    rise = np.linspace(60, 100, 260)                       # uptrend so close > SMA(200)
    flat = 100 + 0.05 * np.where(np.arange(39) % 2 == 0, 1, -1)   # 39 tight bars -> BB inside KC
    closes = np.r_[rise, flat, last_close]
    return bars(closes)


def test_ttm_squeeze_fires_with_positive_momentum():
    df = _squeeze_bars()
    sigs = TTMSqueeze().signals({"AAA": df}, ctx())
    assert len(sigs) == 1
    s = sigs[0]
    assert s.symbol == "AAA" and s.entry_type == "market" and s.entry_price == 105.0
    assert s.stop < s.entry_price and s.strength == 1.0 and s.target is None
    assert s.meta["squeeze_bars"] >= 6 and s.meta["momentum"] > 0


def test_ttm_squeeze_no_signal_cases():
    strat = TTMSqueeze()
    # still squeezed on the last bar: no fire
    assert strat.signals({"AAA": _squeeze_bars(last_close=100.05)}, ctx()) == []
    # fires down: momentum negative
    assert strat.signals({"AAA": _squeeze_bars(last_close=95.0)}, ctx()) == []
    # fires up but squeeze was too short
    assert TTMSqueeze(min_squeeze_bars=100).signals({"AAA": _squeeze_bars()}, ctx()) == []


def test_ttm_squeeze_manage_momentum_flip_and_trail():
    strat = TTMSqueeze()
    df = _squeeze_bars()
    pos = position("ttm_squeeze", df, stop=100.0, highest=106.0)
    instr = strat.manage(pos, df, ctx())
    assert instr is not None and instr.exit is False
    assert instr.new_stop == pytest.approx(chandelier_stop(106.0, float(atr(df, 20).iloc[-1]), 3.0))
    # two consecutive bars of negative momentum -> exit
    closes = df["close"].to_numpy().copy()
    closes[-2], closes[-1] = 95.0, 94.0
    df_flip = bars(closes)
    instr = strat.manage(position("ttm_squeeze", df_flip, stop=90.0), df_flip, ctx())
    assert instr is not None and instr.exit is True and instr.reason == "momentum_flip"


# ---------------------------------------------------------------------------------------------- candles
def _engulfing_pullback_bars(last_volume=3e6, trend_start=50.0):
    """Uptrend, then a 28-bar pullback, then a bullish engulfing bar on 3x volume at the pullback low."""
    up = np.linspace(trend_start, 100, 270)
    down = np.linspace(100, 92, 29)[1:]                    # 28 declining closes
    closes = np.r_[up, down, 91.7, 92.5]
    opens = np.r_[closes[0], closes[:-1]]
    opens[-2], opens[-1] = 92.3, 91.6                      # bear candle, then engulfing bull candle
    df = bars(closes, opens, pad=0.3)
    df.iloc[-1, df.columns.get_loc("low")] = 91.4
    df.iloc[-1, df.columns.get_loc("high")] = 92.7
    df.iloc[-1, df.columns.get_loc("volume")] = last_volume
    return df


def test_candle_reversal_confluence_signal():
    df = _engulfing_pullback_bars()
    sigs = CandleConfluence().signals({"AAA": df}, ctx())
    assert len(sigs) == 1
    s = sigs[0]
    assert s.symbol == "AAA" and s.entry_type == "stop"
    assert s.entry_price == pytest.approx(92.71)
    assert s.stop == pytest.approx(91.39) and s.stop < s.entry_price
    assert s.target == pytest.approx(s.entry_price + 2.0 * (s.entry_price - s.stop))
    assert s.strength == pytest.approx(0.7)                # bullish engulfing weight
    assert s.hold_max_bars == 10 and "bullish_engulfing" in s.meta["patterns"]


def test_candle_reversal_requires_confluence():
    strat = CandleConfluence()
    # same pattern without the volume surge
    assert strat.signals({"AAA": _engulfing_pullback_bars(last_volume=1e6)}, ctx()) == []
    # same pattern in a downtrend (close below SMA200)
    assert strat.signals({"AAA": _engulfing_pullback_bars(trend_start=200.0)}, ctx()) == []
    # already held / illiquid
    assert strat.signals({"AAA": _engulfing_pullback_bars()}, Context(held={"AAA"})) == []
    assert CandleConfluence(min_adv=1e12).signals({"AAA": _engulfing_pullback_bars()}, ctx()) == []


def _inside_bar_bars():
    closes = np.linspace(60, 101, N)
    opens = np.r_[closes[0], closes[:-1]]
    df = bars(closes, opens, pad=0.2)
    # mother bar (wide), then an inside bar
    df.iloc[-2, [df.columns.get_loc(c) for c in ("open", "high", "low", "close")]] = [99.0, 102.0, 98.0, 101.0]
    df.iloc[-1, [df.columns.get_loc(c) for c in ("open", "high", "low", "close")]] = [100.0, 101.0, 99.5, 100.5]
    return df


def test_candle_inside_bar_breakout_signal():
    df = _inside_bar_bars()
    sigs = CandleConfluence().signals({"AAA": df}, ctx())
    assert len(sigs) == 1
    s = sigs[0]
    assert s.entry_type == "stop" and s.entry_price == pytest.approx(102.01) and s.stop == pytest.approx(97.99)
    assert s.stop < s.entry_price and s.target is None and s.hold_max_bars == 20 and s.strength == 0.6
    assert s.meta["patterns"] == ["inside_bar"]
    assert CandleConfluence(inside_bar_enabled=False).signals({"AAA": df}, ctx()) == []


def test_candle_manage_reversal_rsi_exit_and_breakeven():
    strat = CandleConfluence()
    df = _engulfing_pullback_bars()
    closes = df["close"].to_numpy().copy()
    closes[-3:] = [93.0, 94.0, 95.0]                       # three up closes -> RSI(2) = 100
    df_up = bars(closes)
    assert float(rsi(df_up["close"], 2).iloc[-1]) > 70
    pos = position("candle_confluence", df_up, stop=91.39, avg=92.71,
                   meta={"patterns": ["bullish_engulfing"], "initial_risk": 1.32})
    instr = strat.manage(pos, df_up, ctx())
    assert instr is not None and instr.exit is True and instr.reason == "rsi_exit"
    assert instr.new_stop == pytest.approx(92.71)          # +1R reached -> breakeven
    # no exit while RSI is low and price < +1R
    closes[-3:] = [92.0, 91.9, 91.8]
    df_dn = bars(closes)
    pos = position("candle_confluence", df_dn, stop=91.39, avg=92.71,
                   meta={"patterns": ["bullish_engulfing"], "initial_risk": 1.32})
    assert strat.manage(pos, df_dn, ctx()) is None


def test_candle_manage_inside_bar_trails():
    strat = CandleConfluence()
    df = _inside_bar_bars()
    pos = position("candle_confluence", df, stop=97.99, avg=102.01, highest=110.0, meta={"patterns": ["inside_bar"]})
    instr = strat.manage(pos, df, ctx())
    assert instr is not None and instr.exit is False
    assert instr.new_stop == pytest.approx(chandelier_stop(110.0, float(atr(df, 14).iloc[-1]), 3.0))


# ---------------------------------------------------------------------------------------------- smoke
@pytest.fixture(scope="module")
def fake_bars():
    return FakeProvider(seed=1).get_daily(["SPY", "QQQ", "AAPL"], years=3)


@pytest.mark.parametrize("cls", [DonchianBreakout, TTMSqueeze, CandleConfluence])
def test_backtest_smoke(cls, fake_bars):
    rep = BacktestEngine(cls(), fake_bars).run()
    assert len(rep.equity) > 0 and np.isfinite(rep.equity.iloc[-1])
    assert rep.strategy == cls.key and "n_trades" in rep.metrics
    if len(rep.trades):
        assert (rep.trades["qty"] > 0).all()
