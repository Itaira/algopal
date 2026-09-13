"""Tests for the 1-minute strategies orb_v2, noise_band_momentum and last30_momentum.
Synthetic sessions: 390 one-minute bars per business day of September 2025 starting 13:30 UTC (= 09:30 ET
under EDT), columns open/high/low/close/volume."""
import numpy as np
import pandas as pd

from auto_invest.backtest.engine import BacktestEngine
from auto_invest.data.fake_provider import FakeProvider
from auto_invest.market_calendar import regular_session_mask
from auto_invest.risk.profile import RiskProfile
from auto_invest.strategies.base import Context, PositionView
from auto_invest.strategies.last30_momentum import Last30Momentum
from auto_invest.strategies.noise_band_momentum import NoiseBandMomentum
from auto_invest.strategies.orb_v2 import ORBv2
from auto_invest.strategies.registry import REGISTRY

BARS = 390
MIN_1530 = 15 * 60 + 30  # session position of the 15:30 bar is 360


def sessions(n, open_=100.0, high=100.2, low=99.8, close=100.0, volume=1e5, start="2025-09-02"):
    days = pd.bdate_range(start, periods=n)
    stamps = []
    for d in days:
        stamps.extend(pd.date_range(d + pd.Timedelta(hours=13, minutes=30), periods=BARS, freq="1min"))
    idx = pd.DatetimeIndex(stamps, tz="UTC")
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close, "volume": volume}, index=idx)


def col(df, name):
    return df.columns.get_loc(name)


# ---------------------------------------------------------------- ORB v2 fixtures

def orb_frame(n=4, open_vol=3e5, opening=None, cut=5, spike_at=None):
    """Flat 1-minute bars at 50; the last session's first 5 bars form the opening candle `opening` with volume
    `open_vol` per bar (prior sessions: 1e5 per bar -> RVOL = open_vol / 1e5). Cut `cut` bars into the last session."""
    df = sessions(n, open_=50.0, high=50.5, low=49.5, close=50.05)
    first = (n - 1) * BARS
    opening = opening or {"open": 50.0, "high": 50.6, "low": 49.9, "close": 50.5}
    for k, v in opening.items():
        df.iloc[first:first + 5, col(df, k)] = v
    df.iloc[first:first + 5, col(df, "volume")] = open_vol
    if spike_at is not None:
        df.iloc[first + spike_at, col(df, "high")] = 51.0
    return df.iloc[: first + cut]


def test_orb_v2_fires_once_on_completed_opening_range():
    sigs = ORBv2(stop_mode="atr_frac").signals({"AAA": orb_frame()}, Context())
    assert len(sigs) == 1
    s = sigs[0]
    assert s.symbol == "AAA" and s.side == "long" and s.entry_type == "stop" and s.target is None
    assert s.exit_at_close is True and s.stop < s.entry_price
    assert s.entry_price == 50.61
    assert s.stop <= s.entry_price * (1 - 0.002) + 1e-4  # 0.1 x ATR(1.0) is inside the 0.2% floor
    assert s.entry_price - s.stop >= 0.002 * s.entry_price - 1e-4
    assert abs(s.meta["rvol"] - 3.0) < 1e-9 and s.meta["or_high"] == 50.6 and s.meta["or_low"] == 49.9
    assert abs(s.meta["atr"] - 1.0) < 1e-9 and s.meta["stop_mode"] == "atr_frac"
    assert s.strength == 1.0
    assert s.partial_at_r is None and s.breakeven_at_r is None and s.trail_atr_k is None
    assert s.ts.tz_convert("America/New_York").strftime("%H:%M") == "09:34"


def test_orb_v2_or_low_stop_mode_and_fast_exit_passthrough():
    sigs = ORBv2(stop_mode="or_low", partial_at_r=1.0, breakeven_at_r=1.0).signals({"AAA": orb_frame()}, Context())
    assert len(sigs) == 1
    s = sigs[0]
    assert abs(s.stop - 49.89) < 1e-9 and s.meta["stop_mode"] == "or_low"
    assert s.partial_at_r == 1.0 and s.breakeven_at_r == 1.0
    assert s.exit_plan()["partial_at_r"] == 1.0


def test_orb_v2_no_fire_variants():
    strat = ORBv2()
    assert strat.signals({"AAA": orb_frame(cut=4)}, Context()) == []  # range not complete yet (09:33)
    doji = orb_frame(opening={"open": 50.0, "high": 50.6, "low": 49.9, "close": 50.001})
    assert strat.signals({"AAA": doji}, Context()) == []
    red = orb_frame(opening={"open": 50.5, "high": 50.6, "low": 49.9, "close": 50.0})
    assert strat.signals({"AAA": red}, Context()) == []
    assert strat.signals({"AAA": orb_frame(open_vol=5e4)}, Context()) == []            # RVOL 0.5
    assert strat.signals({"AAA": orb_frame()}, Context(held={"AAA"})) == []             # held
    assert strat.signals({"AAA": orb_frame(cut=361)}, Context()) == []                  # 15:30: too late
    assert strat.signals({"AAA": orb_frame(cut=20, spike_at=10)}, Context()) == []      # level already exceeded
    assert ORBv2(min_atr=2.0).signals({"AAA": orb_frame()}, Context()) == []            # ATR 1.0 < 2.0
    assert ORBv2(min_price=60.0).signals({"AAA": orb_frame()}, Context()) == []


def test_orb_v2_reemits_until_1530_and_entry_valid_bars():
    strat = ORBv2()
    assert len(strat.signals({"AAA": orb_frame(cut=60)}, Context())) == 1    # 10:29, still working
    assert len(strat.signals({"AAA": orb_frame(cut=360)}, Context())) == 1   # 15:29, last eligible bar
    limited = ORBv2(entry_valid_bars=3)
    assert len(limited.signals({"AAA": orb_frame(cut=5)}, Context())) == 1
    assert len(limited.signals({"AAA": orb_frame(cut=7)}, Context())) == 1
    assert limited.signals({"AAA": orb_frame(cut=8)}, Context()) == []


def test_orb_v2_ranks_by_rvol_and_respects_max_new():
    bars = {"A": orb_frame(open_vol=2e5), "B": orb_frame(open_vol=4e5), "C": orb_frame(open_vol=3e5)}
    sigs = ORBv2().signals(bars, Context(max_new=2))
    assert [s.symbol for s in sigs] == ["B", "C"]
    assert [s.symbol for s in ORBv2(top_n=1).signals(bars, Context(max_new=5))] == ["B"]


# ---------------------------------------------------------------- noise-band fixtures

def nb_frame(n=6, last_close=100.5, cut=11, today_open=100.0):
    """Prior sessions: every bar opens at 100.0 and closes at 100.1 (|close/open - 1| = 0.001 at every minute,
    prev_close = 100.1). Last session: flat at `today_open` except the last bar, which closes at `last_close`."""
    df = sessions(n, open_=100.0, high=100.3, low=99.9, close=100.1)
    first = (n - 1) * BARS
    for k in ("open", "close"):
        df.iloc[first:, col(df, k)] = today_open
    df.iloc[first:, col(df, "high")] = today_open + 0.2
    df.iloc[first:, col(df, "low")] = today_open - 0.2
    df = df.iloc[: first + cut].copy()
    df.iloc[-1, col(df, "close")] = last_close
    df.iloc[-1, col(df, "high")] = last_close + 0.2
    df.iloc[-1, col(df, "low")] = last_close - 0.2
    return df


def test_noise_band_fires_on_check_bar_above_band():
    sigs = NoiseBandMomentum().signals({"SPY": nb_frame()}, Context())
    assert len(sigs) == 1
    s = sigs[0]
    assert s.symbol == "SPY" and s.entry_type == "market" and s.exit_at_close is True and s.target is None
    assert s.entry_price == 100.5 and s.stop < s.entry_price
    assert abs(s.meta["sigma"] - 0.001) < 1e-9
    assert abs(s.meta["upper"] - 100.1 * 1.001) < 1e-9
    assert abs(s.meta["lower"] - 100.0 * 0.999) < 1e-9
    vwap = (10 * 100.0 + 100.5) / 11
    assert abs(s.meta["vwap"] - vwap) < 1e-6
    assert abs(s.stop - round(vwap, 4)) < 1e-6          # max(vwap, lower) with vwap > lower
    assert s.stop <= s.entry_price * (1 - 0.002)
    assert s.strength == 1.0                            # flat session closes -> no realized vol -> full size
    assert s.meta["session_pos"] == 10
    assert s.ts.tz_convert("America/New_York").strftime("%H:%M") == "09:40"


def test_noise_band_no_fire_variants():
    strat = NoiseBandMomentum()
    assert strat.signals({"SPY": nb_frame(last_close=100.15)}, Context()) == []    # inside the band
    assert strat.signals({"SPY": nb_frame(cut=12)}, Context()) == []              # off-check bar (pos 11)
    assert strat.signals({"SPY": nb_frame()}, Context(held={"SPY"})) == []        # held
    assert strat.signals({"AAA": nb_frame()}, Context()) == []                    # not in the symbol list
    assert strat.signals({"SPY": nb_frame(cut=1)}, Context()) == []               # 09:30: before entry_from
    assert strat.signals({"SPY": nb_frame(cut=361)}, Context()) == []             # 15:30: after entry_until
    assert strat.signals({"SPY": nb_frame(n=3)}, Context()) == []                 # only 2 prior sessions
    assert strat.universe(["SPY", "AAPL", "QQQ"]) == ["SPY", "QQQ"]


def test_noise_band_strength_vol_targets():
    strat = NoiseBandMomentum()
    df = nb_frame(n=8)
    # alternate the completed-session closes 100 / 104 -> realized daily vol ~4.4% > 2% target -> scaled down
    for i in range(7):
        df.iloc[(i + 1) * BARS - 1, col(df, "close")] = 100.0 + 4.0 * (i % 2)
    st = strat._strength(df)
    assert 0.25 <= st < 1.0
    flat = strat._strength(nb_frame())
    assert flat == 1.0


def test_noise_band_manage_reentered_noise_and_vwap_trail():
    strat = NoiseBandMomentum()
    base = nb_frame()
    pos = PositionView("SPY", "noise_band_momentum", qty=10, avg_price=100.5, stop=100.0, target=None,
                       opened=base.index[-1], bars_held=1, highest=100.7)

    def extend(df, closes):
        rows = pd.DataFrame({"open": closes, "high": [c + 0.2 for c in closes], "low": [c - 0.2 for c in closes],
                             "close": closes, "volume": 1e5},
                            index=[df.index[-1] + pd.Timedelta(minutes=i + 1) for i in range(len(closes))])
        return pd.concat([df, rows])

    back_in = extend(base, [100.1])  # below upper 100.2001 -> back inside the noise area
    instr = strat.manage(pos, back_in, Context())
    assert instr is not None and instr.exit is True and instr.reason == "reentered_noise"
    assert instr.new_stop is not None and instr.new_stop > pos.stop  # VWAP (~100.05) still above the stop

    strong = extend(base, [100.5, 100.5, 100.5])  # stays above the band; VWAP rises to ~100.14
    instr = strat.manage(pos, strong, Context())
    assert instr is not None and instr.exit is False and instr.reason == "trail_vwap"
    expected_vwap = (10 * 100.0 + 4 * 100.5) / 14
    assert abs(instr.new_stop - round(expected_vwap, 4)) < 1e-6 and instr.new_stop > pos.stop

    high_stop = PositionView("SPY", "noise_band_momentum", qty=10, avg_price=100.5, stop=100.3, target=None,
                             opened=base.index[-1], bars_held=1, highest=100.7)
    assert strat.manage(high_stop, strong, Context()) is None  # VWAP below the stop, price above the band


# ---------------------------------------------------------------- last-30 fixtures

def l30_frame(n=5, r1_close=102.01, cut=361, last_bump=0.0):
    """Prior sessions close alternately at 100 / 101 (sigma_daily ~1.15%, prev_close = 101). Last session:
    flat at `r1_close` (so r1 = r1_close / 101 - 1); the final bar's close is bumped by `last_bump`."""
    df = sessions(n, open_=100.0, high=101.5, low=99.5, close=100.0)
    for i in range(n - 1):
        df.iloc[i * BARS:(i + 1) * BARS, col(df, "close")] = 100.0 + (i % 2)
    first = (n - 1) * BARS
    df.iloc[first:, col(df, "close")] = r1_close
    df = df.iloc[: first + cut].copy()
    df.iloc[-1, col(df, "close")] = r1_close + last_bump
    return df


def test_last30_fires_once_at_1530():
    df = l30_frame()
    sigs = Last30Momentum().signals({"SPY": df}, Context())
    assert len(sigs) == 1
    s = sigs[0]
    assert s.symbol == "SPY" and s.entry_type == "market" and s.exit_at_close is True and s.target is None
    assert s.entry_price == 102.01 and s.stop < s.entry_price
    assert abs(s.stop - round(102.01 * (1 - 0.003), 4)) < 1e-9
    assert abs(s.meta["r1"] - 0.01) < 1e-9 and s.meta["prev_close"] == 101.0 and s.meta["r12"] is None
    sigma = pd.Series([100.0, 101.0, 100.0, 101.0]).pct_change().dropna().std()
    assert abs(s.meta["sigma_daily"] - sigma) < 1e-9
    assert abs(s.meta["threshold"] - 0.5 * sigma / np.sqrt(13)) < 1e-9
    assert s.strength == 1.0
    assert s.ts.tz_convert("America/New_York").strftime("%H:%M") == "15:30"


def test_last30_no_fire_variants():
    strat = Last30Momentum()
    assert strat.signals({"SPY": l30_frame(cut=360)}, Context()) == []           # 15:29: before entry time
    assert strat.signals({"SPY": l30_frame(cut=362)}, Context()) == []           # 15:31: already emitted
    assert strat.signals({"SPY": l30_frame(r1_close=100.0)}, Context()) == []    # r1 negative
    assert strat.signals({"SPY": l30_frame(r1_close=101.1)}, Context()) == []    # |r1| ~0.1% below threshold
    assert strat.signals({"SPY": l30_frame()}, Context(held={"SPY"})) == []
    assert strat.signals({"AAA": l30_frame()}, Context()) == []                  # not SPY/QQQ
    assert strat.universe(["QQQ", "MSFT"]) == ["QQQ"]


def test_last30_require_r12():
    strat = Last30Momentum(require_r12=True)
    assert strat.signals({"QQQ": l30_frame()}, Context()) == []                 # r12 == 0
    sigs = strat.signals({"QQQ": l30_frame(last_bump=0.5)}, Context())
    assert len(sigs) == 1 and sigs[0].meta["r12"] > 0 and sigs[0].entry_price == 102.51
    assert strat.manage(PositionView("QQQ", "last30_momentum", 1, 102.0, 101.0, None, sigs[0].ts),
                        l30_frame(), Context()) is None


# ---------------------------------------------------------------- registry + smoke backtests

def test_registered_on_import():
    assert REGISTRY["orb_v2"] is ORBv2
    assert REGISTRY["noise_band_momentum"] is NoiseBandMomentum
    assert REGISTRY["last30_momentum"] is Last30Momentum
    for cls in (ORBv2, NoiseBandMomentum, Last30Momentum):
        d = cls().describe()
        assert d["timeframe"] == "1m" and d["doc_ref"].startswith("docs/research-intraday.md#")


def test_smoke_backtests_run():
    intra = FakeProvider(seed=1).get_intraday(["SPY", "QQQ"], "1m", days=7)  # 7 weekdays: one may be a holiday
    for strat in (ORBv2(), NoiseBandMomentum(), Last30Momentum()):
        rep = BacktestEngine(strat, intra, RiskProfile.from_name("moderate")).run()
        assert len(rep.equity) == int(regular_session_mask(intra["SPY"].index).sum()) and np.isfinite(rep.equity.iloc[-1]), strat.key
        assert rep.config["timeframe"] == "1m"
