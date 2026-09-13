import numpy as np
import pandas as pd

from auto_invest.backtest.engine import BacktestEngine
from auto_invest.data.fake_provider import FakeProvider
from auto_invest.market_calendar import regular_session_mask
from auto_invest.risk.profile import RiskProfile
from auto_invest.strategies.base import Context, PositionView
from auto_invest.strategies.earnings_gap import EarningsGap
from auto_invest.strategies.orb_stocks_in_play import ORBStocksInPlay
from auto_invest.strategies.registry import get_strategy

# ---------------------------------------------------------------- ORB fixtures

BARS = 78


def intraday(sessions=16, open_vol=3e5, opening=None, cut=2, spike_at=None):
    """`sessions` sessions of flat 5-minute bars (13:30 UTC start). The last session's opening bar is replaced by
    `opening` (dict) with volume `open_vol`; the frame is cut `cut` bars into the last session."""
    days = pd.bdate_range("2024-01-02", periods=sessions)
    stamps = []
    for d in days:
        stamps.extend(pd.date_range(d + pd.Timedelta(hours=13, minutes=30), periods=BARS, freq="5min"))
    idx = pd.DatetimeIndex(stamps, tz="UTC")
    df = pd.DataFrame({"open": 50.0, "high": 50.5, "low": 49.5, "close": 50.05, "volume": 1e5}, index=idx)
    first = (sessions - 1) * BARS
    opening = opening or {"open": 50.0, "high": 50.6, "low": 49.9, "close": 50.5}
    for k, v in opening.items():
        df.iloc[first, df.columns.get_loc(k)] = v
    df.iloc[first, df.columns.get_loc("volume")] = open_vol
    if spike_at is not None:
        df.iloc[first + spike_at, df.columns.get_loc("high")] = 51.0
    return df.iloc[: first + cut]


def test_orb_green_high_rvol_gives_one_stop_signal():
    df = intraday()
    sigs = ORBStocksInPlay().signals({"AAA": df}, Context())
    assert len(sigs) == 1
    s = sigs[0]
    assert s.entry_type == "stop" and s.exit_at_close is True and s.stop < s.entry_price
    assert s.entry_price == 50.61 and s.side == "long" and s.target is None
    assert s.meta["rvol"] == 3.0 and s.meta["or_high"] == 50.6 and s.meta["or_low"] == 49.9
    assert s.strength == 1.0
    assert s.entry_price - s.stop >= 0.002 * s.entry_price - 1e-4  # initial_stop rounds to 4 dp


def test_orb_doji_or_low_rvol_or_red_gives_nothing():
    strat = ORBStocksInPlay()
    doji = intraday(opening={"open": 50.0, "high": 50.6, "low": 49.9, "close": 50.001})
    assert strat.signals({"AAA": doji}, Context()) == []
    low_rvol = intraday(open_vol=5e4)
    assert strat.signals({"AAA": low_rvol}, Context()) == []
    red = intraday(opening={"open": 50.5, "high": 50.6, "low": 49.9, "close": 50.0})
    assert strat.signals({"AAA": red}, Context()) == []


def test_orb_entry_window_and_reemit():
    strat = ORBStocksInPlay()
    assert strat.signals({"AAA": intraday(cut=1)}, Context()) == []      # on the opening bar itself
    assert len(strat.signals({"AAA": intraday(cut=6)}, Context())) == 1  # position 5: still working
    assert len(strat.signals({"AAA": intraday(cut=12)}, Context())) == 1  # position 11: last eligible
    assert strat.signals({"AAA": intraday(cut=13)}, Context()) == []     # position 12: window closed
    assert strat.signals({"AAA": intraday(cut=6, spike_at=3)}, Context()) == []  # level already exceeded
    assert strat.signals({"AAA": intraday()}, Context(held={"AAA"})) == []


def test_orb_ranks_by_rvol_and_respects_max_new():
    strat = ORBStocksInPlay()
    bars = {"A": intraday(open_vol=2e5), "B": intraday(open_vol=4e5), "C": intraday(open_vol=3e5)}
    sigs = strat.signals(bars, Context(max_new=2))
    assert [s.symbol for s in sigs] == ["B", "C"]


def test_orb_registered():
    assert isinstance(get_strategy("orb_stocks_in_play"), ORBStocksInPlay)
    assert isinstance(get_strategy("earnings_gap"), EarningsGap)


# ---------------------------------------------------------------- earnings gap fixtures

def daily(gap_open=107.0, high=110.0, low=106.5, close=109.5, volume=4e6, n=70):
    idx = pd.bdate_range("2024-01-01", periods=n, tz="UTC")
    df = pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1e6}, index=idx)
    df.iloc[-1] = [gap_open, high, low, close, volume]
    return df


def test_earnings_gap_signal():
    sigs = EarningsGap().signals({"AAA": daily()}, Context())
    assert len(sigs) == 1
    s = sigs[0]
    assert s.entry_type == "market" and s.entry_price == 109.5 and s.hold_max_bars == 20
    assert s.stop == 106.49 and s.stop < s.entry_price
    assert abs(s.meta["gap"] - 0.07) < 1e-9 and s.meta["rvol"] == 4.0 and s.meta["day_low"] == 106.5
    assert abs(s.strength - 0.7) < 1e-9


def test_earnings_gap_filters():
    strat = EarningsGap()
    assert strat.signals({"AAA": daily(gap_open=103.0)}, Context()) == []            # small gap
    assert strat.signals({"AAA": daily(volume=1.5e6)}, Context()) == []              # low volume
    assert strat.signals({"AAA": daily(close=107.5)}, Context()) == []               # weak close
    assert strat.signals({"AAA": daily()}, Context(sentiment=lambda s: -1.0)) == []  # sentiment veto
    assert strat.signals({"AAA": daily()}, Context(held={"AAA"})) == []
    assert len(EarningsGap(use_sentiment=False).signals({"AAA": daily()}, Context(sentiment=lambda s: -1.0))) == 1


def test_earnings_gap_manage():
    strat = EarningsGap()
    base = daily()
    pos = PositionView("AAA", "earnings_gap", qty=10, avg_price=110.0, stop=106.49, target=None,
                       opened=base.index[-1], bars_held=2, highest=112.0, meta={"day_low": 106.5})
    failed = pd.concat([base, pd.DataFrame({"open": 108.0, "high": 108.5, "low": 105.0, "close": 105.5,
                                            "volume": 2e6}, index=[base.index[-1] + pd.Timedelta(days=1)])])
    instr = strat.manage(pos, failed, Context())
    assert instr is not None and instr.exit is True and instr.reason == "gap_failed"
    fine = pd.concat([base, pd.DataFrame({"open": 110.0, "high": 113.0, "low": 109.0, "close": 112.0,
                                          "volume": 2e6}, index=[base.index[-1] + pd.Timedelta(days=1)])])
    instr = strat.manage(pos, fine, Context())
    assert instr is not None and instr.exit is False and isinstance(instr.new_stop, float)
    assert instr.new_stop < 113.0


# ---------------------------------------------------------------- smoke tests on synthetic data

def test_smoke_backtests_run():
    fp = FakeProvider(seed=1)
    intra = fp.get_intraday(["AAPL", "MSFT", "SPY"], days=20)
    rep = BacktestEngine(ORBStocksInPlay(), intra, RiskProfile.from_name("moderate")).run()
    # the engine keeps regular NYSE sessions only (a synthetic weekday that is an exchange holiday is dropped)
    assert len(rep.equity) == int(regular_session_mask(intra["AAPL"].index).sum()) and np.isfinite(rep.equity.iloc[-1])
    dly = fp.get_daily(["AAPL", "MSFT", "SPY"], years=2)
    rep = BacktestEngine(EarningsGap(), dly, RiskProfile.from_name("moderate")).run()
    assert len(rep.equity) == 504 and np.isfinite(rep.equity.iloc[-1])
