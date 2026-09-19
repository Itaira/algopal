"""Tests for regime_etf, xs_momentum and rsi2_reversion: deterministic synthetic bars that trigger
exactly one signal on the last bar, non-triggering variants, manage() behaviour, and engine smoke runs."""
import numpy as np
import pandas as pd

from auto_invest.backtest.engine import BacktestEngine
from auto_invest.data.fake_provider import FakeProvider
from auto_invest.strategies.base import Context, PositionView, is_month_start
from auto_invest.strategies.regime_etf import RegimeETF, regime_flag, regime_series
from auto_invest.strategies.registry import get_strategy
from auto_invest.strategies.rsi2_reversion import RSI2Reversion
from auto_invest.strategies.xs_momentum import CrossSectionalMomentum


def bars(closes, opens=None, volume=1e6):
    closes = np.asarray(closes, dtype=float)
    opens = np.asarray(opens, dtype=float) if opens is not None else closes
    idx = pd.bdate_range("2024-01-01", periods=len(closes), tz="UTC")
    return pd.DataFrame({"open": opens, "high": np.maximum(opens, closes) + 0.5,
                         "low": np.minimum(opens, closes) - 0.5, "close": closes, "volume": volume}, index=idx)


def to_month_start(df):
    """Truncate so the last bar is the first bar of a calendar month."""
    pos = [i for i in range(1, len(df)) if df.index[i].month != df.index[i - 1].month][-1]
    out = df.iloc[: pos + 1]
    assert is_month_start(out) and len(out) > 260
    return out


def pos_view(sym, strat, df, bars_held, highest):
    return PositionView(symbol=sym, strategy=strat, qty=10, avg_price=150.0, stop=140.0, target=None,
                        opened=df.index[-1 - bars_held], bars_held=bars_held, highest=highest)


UP = np.linspace(100, 200, 300)
DOWN = np.linspace(200, 100, 300)


# ---------------------------------------------------------------- regime_etf
def test_regime_etf_registered_and_universe():
    s = get_strategy("regime_etf")
    assert isinstance(s, RegimeETF) and s.key == "regime_etf" and s.default_weight == 0.15
    assert s.universe(["AAPL", "QQQ", "SPY", "XLK"]) == ["SPY", "QQQ"]


def test_regime_etf_signal_when_condition_turns_on():
    # flat 299 bars then a jump: close > SMA200 and 12m return > hurdle turn true on the last bar only
    df = bars([100.0] * 299 + [110.0])
    sigs = RegimeETF().signals({"SPY": df, "AAPL": df}, Context())
    assert len(sigs) == 1
    sig = sigs[0]
    assert sig.symbol == "SPY" and sig.strategy == "regime_etf" and sig.entry_price == 110.0
    assert sig.stop < sig.entry_price and sig.target is None and sig.meta["regime"] is True
    # already held -> nothing
    assert RegimeETF().signals({"SPY": df}, Context(held={"SPY"})) == []


def test_regime_etf_signal_on_month_start_and_not_mid_month():
    up = bars(UP)
    ms = to_month_start(up)
    sigs = RegimeETF().signals({"QQQ": ms}, Context())
    assert len(sigs) == 1 and sigs[0].symbol == "QQQ" and sigs[0].stop < sigs[0].entry_price
    # same trend, last bar not a month start and condition was already true -> no new signal (turnover control)
    mid = up.iloc[: len(ms) + 5]
    assert not is_month_start(mid)
    assert RegimeETF().signals({"QQQ": mid}, Context()) == []


def test_regime_etf_no_signal_below_sma():
    df = to_month_start(bars(DOWN))
    assert RegimeETF().signals({"SPY": df}, Context()) == []


def test_regime_etf_manage_and_flags():
    up, dn = bars(UP), bars(DOWN)
    s = RegimeETF()
    trail = s.manage(pos_view("SPY", s.key, up, 29, 190.0), up, Context())
    assert trail is not None and trail.exit is False and trail.new_stop is not None
    assert trail.new_stop < float(up["close"].iloc[-1])
    off = s.manage(pos_view("SPY", s.key, dn, 29, 190.0), dn, Context())
    assert off is not None and off.exit is True and off.reason == "regime_off"
    assert regime_flag(up) is True and regime_flag(dn) is False
    assert regime_flag(up.iloc[:100]) is False  # not enough history
    ser = regime_series(up)
    assert ser.dtype == bool and not ser.iloc[:252].any() and ser.iloc[-1]


def test_regime_etf_backtest_smoke():
    data = FakeProvider(seed=1).get_daily(["SPY", "QQQ"], years=3)
    rep = BacktestEngine(get_strategy("regime_etf"), data).run()
    assert rep.metrics["n_trades"] >= 0 and len(rep.equity) == 252 * 3


# ---------------------------------------------------------------- xs_momentum
def test_xs_momentum_registered_and_universe():
    s = get_strategy("xs_momentum")
    assert isinstance(s, CrossSectionalMomentum) and s.key == "xs_momentum"
    assert s.universe(["SPY", "AAPL", "XLK", "MSFT"]) == ["AAPL", "MSFT"]


def test_xs_momentum_ranks_higher_momentum_first():
    a = to_month_start(bars(np.linspace(100, 300, 300)))
    b = to_month_start(bars(np.linspace(100, 150, 300)))
    sigs = CrossSectionalMomentum(top_n=1).signals({"B": b, "A": a}, Context())
    assert len(sigs) == 1
    sig = sigs[0]
    assert sig.symbol == "A" and sig.strategy == "xs_momentum" and sig.stop < sig.entry_price
    assert 0.2 <= sig.strength <= 1.0 and sig.meta["score"] > 0
    both = CrossSectionalMomentum(top_n=2).signals({"B": b, "A": a}, Context())
    assert [s.symbol for s in both] == ["A", "B"]
    # slots left = top_n - held; max_new also caps
    assert CrossSectionalMomentum(top_n=2).signals({"B": b, "A": a}, Context(held={"ZZZ"})) and \
        len(CrossSectionalMomentum(top_n=2).signals({"B": b, "A": a}, Context(held={"ZZZ"}))) == 1
    assert len(CrossSectionalMomentum(top_n=5).signals({"B": b, "A": a}, Context(max_new=1))) == 1


def test_xs_momentum_no_signal_off_month_start():
    a, b = bars(np.linspace(100, 300, 300)), bars(np.linspace(100, 150, 300))
    assert not is_month_start(a)
    assert CrossSectionalMomentum().signals({"A": a, "B": b}, Context()) == []


def test_xs_momentum_filters():
    dn = to_month_start(bars(DOWN))
    assert CrossSectionalMomentum().signals({"A": dn}, Context()) == []            # negative score / below SMA
    cheap = to_month_start(bars(np.linspace(5, 9, 300)))
    assert CrossSectionalMomentum().signals({"A": cheap}, Context()) == []         # price < min_price
    thin = to_month_start(bars(np.linspace(100, 300, 300), volume=10))
    assert CrossSectionalMomentum().signals({"A": thin}, Context()) == []          # ADV too small
    etf = to_month_start(bars(np.linspace(100, 300, 300)))
    assert CrossSectionalMomentum().signals({"SPY": etf}, Context()) == []         # ETF excluded


def test_xs_momentum_manage():
    s = CrossSectionalMomentum()
    dn = to_month_start(bars(DOWN))
    out = s.manage(pos_view("A", s.key, dn, 25, 200.0), dn, Context())
    assert out is not None and out.exit is True and out.reason == "rebalance"
    # minimum hold not reached -> only trail
    short = s.manage(pos_view("A", s.key, dn, 5, 200.0), dn, Context())
    assert short is not None and short.exit is False and short.new_stop is not None
    up = to_month_start(bars(UP))
    keep = s.manage(pos_view("A", s.key, up, 25, 200.0), up, Context())
    assert keep is not None and keep.exit is False and keep.new_stop < 200.0


def test_xs_momentum_backtest_smoke():
    data = FakeProvider(seed=1).get_daily(["AAPL", "MSFT", "NVDA", "AMZN"], years=3)
    rep = BacktestEngine(get_strategy("xs_momentum", top_n=3), data).run()
    assert rep.metrics["n_trades"] >= 0


# ---------------------------------------------------------------- rsi2_reversion
def _oversold_series(drift=0.2, amp=4.0, n=297, drop=3.0):
    """Noisy uptrend (moderate ADX) ending with three straight down days -> RSI(2) < 10, close > SMA200."""
    i = np.arange(n)
    base = 150 + drift * i + amp * np.sin(0.5 * i)
    return np.concatenate([base, [base[-1] - drop, base[-1] - 2 * drop, base[-1] - 3 * drop]])


def test_rsi2_registered():
    s = get_strategy("rsi2_reversion")
    assert isinstance(s, RSI2Reversion) and s.key == "rsi2_reversion" and s.default_weight == 0.12


def test_rsi2_signal_on_oversold_dip():
    df = bars(_oversold_series())
    sigs = RSI2Reversion().signals({"X": df}, Context())
    assert len(sigs) == 1
    sig = sigs[0]
    assert sig.symbol == "X" and sig.strategy == "rsi2_reversion"
    assert sig.stop < sig.entry_price and sig.entry_price == float(df["close"].iloc[-1])
    assert sig.hold_max_bars == 7 and 0.5 <= sig.strength <= 1.0
    assert sig.meta["rsi"] < 10 and sig.meta["adx"] < 30
    assert sig.entry_price - sig.stop <= sig.entry_price * 0.15 + 1e-6
    assert RSI2Reversion().signals({"X": df}, Context(held={"X"})) == []


def test_rsi2_no_signal_variants():
    # linear trend: RSI(2) oversold after the drop but ADX ~ 85 -> filtered
    lin = bars(np.concatenate([np.linspace(100, 200, 297), [197, 194, 191]]))
    assert RSI2Reversion().signals({"X": lin}, Context()) == []
    # not oversold (last bar up)
    not_os = bars(np.concatenate([_oversold_series()[:-1], [_oversold_series()[-2] + 5]]))
    assert RSI2Reversion().signals({"X": not_os}, Context()) == []
    # below SMA200
    dn = bars(np.concatenate([np.linspace(200, 100, 297), [97, 94, 91]]))
    assert RSI2Reversion().signals({"X": dn}, Context()) == []
    # earnings within window
    df = bars(_oversold_series())
    assert RSI2Reversion().signals({"X": df}, Context(earnings_within=lambda s, d: True)) == []
    # ADV too small
    assert RSI2Reversion().signals({"X": bars(_oversold_series(), volume=10)}, Context()) == []


def test_rsi2_manage():
    s = RSI2Reversion()
    dip = _oversold_series()
    stay = bars(dip)
    assert s.manage(pos_view("X", s.key, stay, 1, 200.0), stay, Context()) is None
    bounce = bars(np.concatenate([dip, [dip[-1] + 8]]))
    out = s.manage(pos_view("X", s.key, bounce, 2, 200.0), bounce, Context())
    assert out is not None and out.exit is True and out.reason == "mean_reverted"


def test_rsi2_backtest_smoke():
    data = FakeProvider(seed=1).get_daily(["SPY", "AAPL"], years=2)
    rep = BacktestEngine(get_strategy("rsi2_reversion"), data).run()
    assert rep.metrics["n_trades"] >= 0
