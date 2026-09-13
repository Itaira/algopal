"""Tests for the 1-minute strategies gap_fill, vwap_pullback and intraday_reversal (synthetic sessions).
Sessions are 390 one-minute bars starting 13:30 UTC on business days in September 2025 (EDT: 9:30 ET)."""
import time

import numpy as np
import pandas as pd

from auto_invest.backtest.engine import BacktestEngine
from auto_invest.data.fake_provider import FakeProvider
from auto_invest.market_calendar import regular_session_mask
from auto_invest.risk.profile import RiskProfile
from auto_invest.strategies import intraday_utils as iu
from auto_invest.strategies.base import Context, PositionView
from auto_invest.strategies.gap_fill import GapFill
from auto_invest.strategies.intraday_reversal import IntradayReversal
from auto_invest.strategies.vwap_pullback import VWAPPullback

BARS = 390
FIRST = 3 * BARS  # index of the first bar of the last (4th) session


def base(sessions=4, price=100.0, rng=0.5, vol=1e5):
    """Flat 1-minute sessions: prior-session true range = 2*rng, so daily ATR14 = 2*rng (1.0 by default)."""
    days = pd.bdate_range("2025-09-02", periods=sessions)
    stamps = []
    for d in days:
        stamps.extend(pd.date_range(d + pd.Timedelta(hours=13, minutes=30), periods=BARS, freq="1min"))
    idx = pd.DatetimeIndex(stamps, tz="UTC")
    return pd.DataFrame({"open": price, "high": price + rng, "low": price - rng, "close": price, "volume": vol},
                        index=idx)


# ---------------------------------------------------------------- gap fill fixtures

def gap_df(open_=99.8, confirm_close=99.9, cut=15, vol=1e5):
    """Last session gaps to `open_` (prev close 100.0) and drifts linearly to `confirm_close` over the first
    15 bars; the frame is cut `cut` bars into the session."""
    df = base(vol=vol)
    closes = np.linspace(open_, confirm_close, 15)
    for i in range(cut):
        c = closes[i] if i < 15 else confirm_close
        o = open_ if i == 0 else closes[min(i, 15) - 1]
        df.iloc[FIRST + i] = [o, max(o, c) + 0.02, min(o, c) - 0.02, c, vol]
    return df.iloc[: FIRST + cut]


def test_gap_fill_signal_on_confirmation_bar():
    df = gap_df()
    assert iu.session_position(df) == 14
    sigs = GapFill().signals({"AAA": df}, Context())
    assert len(sigs) == 1
    s = sigs[0]
    assert s.entry_type == "market" and s.side == "long" and s.exit_at_close is True
    assert s.entry_price == 99.9 and s.target == 100.0 and s.stop < s.entry_price
    assert abs(s.stop - (99.9 - 0.6 * 1.0)) < 1e-9
    assert s.entry_price - s.stop >= 0.002 * s.entry_price
    assert s.hold_max_bars == 75  # fill at 9:45, time stop at 11:00
    assert s.strength == 1.0
    assert set(s.meta) >= {"gap_pct", "gap_atr", "prev_close", "atr"}
    assert abs(s.meta["gap_pct"] + 0.002) < 1e-9 and abs(s.meta["gap_atr"] - 0.2) < 1e-9
    assert s.meta["prev_close"] == 100.0 and s.meta["atr"] == 1.0


def test_gap_fill_emits_once_per_session_and_catches_up_one_bar():
    strat = GapFill()
    assert len(strat.signals({"AAA": gap_df(cut=15)}, Context())) == 1
    assert strat.signals({"AAA": gap_df(cut=16)}, Context()) == []   # already emitted on bar 14
    assert strat.signals({"AAA": gap_df(cut=17)}, Context()) == []
    fresh = GapFill()
    assert fresh.signals({"AAA": gap_df(cut=14)}, Context()) == []    # confirmation candle not complete
    late = fresh.signals({"AAA": gap_df(cut=16)}, Context())          # bar 14 missed -> bar 15 emits
    assert len(late) == 1 and late[0].meta["session_pos"] == 15 and late[0].hold_max_bars == 74
    assert fresh.signals({"AAA": gap_df(cut=17)}, Context()) == []


def test_gap_fill_filters():
    strat = GapFill()
    assert strat.signals({"AAA": gap_df(open_=99.5, confirm_close=99.6)}, Context()) == []   # 0.5 x ATR: too large
    assert strat.signals({"AAA": gap_df(open_=99.95, confirm_close=99.97)}, Context()) == []  # below min_gap_pct
    assert strat.signals({"AAA": gap_df(open_=100.2, confirm_close=100.1)}, Context()) == [] # gap up: long-only
    assert strat.signals({"AAA": gap_df(confirm_close=99.7)}, Context()) == []               # candle away from fill
    assert strat.signals({"AAA": gap_df()}, Context(earnings_within=lambda s, d: True)) == []
    assert strat.signals({"AAA": gap_df()}, Context(sentiment=lambda s: -0.8)) == []
    assert strat.signals({"AAA": gap_df(vol=1e3)}, Context()) == []                          # ADV too low
    assert strat.signals({"AAA": gap_df()}, Context(held={"AAA"})) == []
    assert GapFill(min_price=500.0).signals({"AAA": gap_df()}, Context()) == []
    assert len(GapFill(sentiment_veto=-0.9).signals({"AAA": gap_df()}, Context(sentiment=lambda s: -0.8))) == 1
    assert GapFill().manage(None, gap_df(), Context()) is None


# ---------------------------------------------------------------- vwap pullback fixtures

PULL = [[100.80, 100.82, 100.66, 100.70], [100.70, 100.72, 100.58, 100.62], [100.62, 100.64, 100.50, 100.55],
        [100.55, 100.57, 100.47, 100.50]]
PIN = [100.50, 100.55, 100.40, 100.54]          # pin bar: lower wick 0.10 of 0.15 range, close in the top third
NO_PIN = [100.50, 100.52, 100.44, 100.46]       # plain small bear bar


def pb_df(trigger=PIN, vol=2e5, n_trend=40, extra=()):
    """Last session: 40 bars trending up 2c/bar (9:30-10:09), a 4-bar pullback to VWAP, then the trigger bar
    at 10:14 ET, optionally followed by `extra` bars. Volume 2x the prior sessions -> RVOL 2."""
    df = base()
    rows = []
    for i in range(n_trend):
        c = 100 + 0.02 * (i + 1)
        rows.append([c - 0.02, c + 0.03, c - 0.05, c, vol])
    rows += [r + [vol] for r in PULL]
    rows.append(list(trigger) + [vol])
    rows += [list(r) + [vol] for r in extra]
    for i, r in enumerate(rows):
        df.iloc[FIRST + i] = r
    return df.iloc[: FIRST + len(rows)]


def test_vwap_pullback_signal():
    df = pb_df()
    assert iu.session_position(df) == 44 and df.index[-1].tz_convert(iu.ET).strftime("%H:%M") == "10:14"
    sigs = VWAPPullback().signals({"AAA": df}, Context())
    assert len(sigs) == 1
    s = sigs[0]
    assert s.entry_type == "stop" and s.entry_price == 100.56 and s.target is None
    assert s.stop < s.entry_price and abs(s.stop - (100.56 - 0.30)) < 1e-9
    assert s.entry_price - s.stop >= 0.002 * s.entry_price
    assert s.partial_at_r == 1.0 and s.partial_fraction == 0.5 and s.breakeven_at_r == 1.0
    assert s.min_progress_r == 0.5 and s.progress_bars == 30 and s.exit_at_close is True
    assert abs(s.strength - 0.5) < 1e-9  # rvol 2 / 4
    assert set(s.meta) >= {"patterns", "vwap", "rvol", "adx"}
    assert "pin_bar" in s.meta["patterns"] and abs(s.meta["rvol"] - 2.0) < 1e-9
    assert s.meta["adx"] > 25 and 100.40 < s.meta["vwap"] < 100.54
    plan = s.exit_plan()
    assert plan["partial_at_r"] == 1.0 and plan["breakeven_at_r"] == 1.0 and plan["progress_bars"] == 30


def test_vwap_pullback_filters():
    strat = VWAPPullback()
    assert strat.signals({"AAA": pb_df(trigger=NO_PIN)}, Context()) == []            # no candle trigger
    assert strat.signals({"AAA": pb_df(vol=1e5)}, Context()) == []                   # RVOL 1 < 2
    assert VWAPPullback(lunch_skip=("10:00", "13:30")).signals({"AAA": pb_df()}, Context()) == []  # lunch
    assert VWAPPullback(entry_until="10:00").signals({"AAA": pb_df()}, Context()) == []            # window
    assert VWAPPullback(min_adx=99.0).signals({"AAA": pb_df()}, Context()) == []                   # ADX gate
    assert strat.signals({"AAA": pb_df()}, Context(held={"AAA"})) == []
    assert len(VWAPPullback(require_candle=False).signals({"AAA": pb_df(trigger=NO_PIN)}, Context())) == 1
    # price below VWAP: pullback that broke below VWAP does not qualify
    broke = pb_df(trigger=[100.30, 100.35, 100.20, 100.34])
    assert strat.signals({"AAA": broke}, Context()) == []


def test_vwap_pullback_reemits_while_valid_then_throttles():
    strat = VWAPPullback()
    assert len(strat.signals({"AAA": pb_df()}, Context())) == 1
    quiet = [100.54, 100.55, 100.50, 100.52]
    again = strat.signals({"AAA": pb_df(extra=[quiet])}, Context())         # bar 2 of 3: same levels re-emitted
    assert len(again) == 1 and again[0].entry_price == 100.56 and again[0].meta.get("reemit") is True
    assert len(strat.signals({"AAA": pb_df(extra=[quiet, quiet])}, Context())) == 1
    assert strat.signals({"AAA": pb_df(extra=[quiet] * 3)}, Context()) == []  # validity expired, throttled
    assert strat.signals({"AAA": pb_df(extra=[quiet] * 4)}, Context()) == []
    spent = VWAPPullback()
    assert len(spent.signals({"AAA": pb_df()}, Context())) == 1
    through = [100.54, 100.60, 100.50, 100.52]                                  # traded through the level
    assert spent.signals({"AAA": pb_df(extra=[through])}, Context()) == []
    one_bar = VWAPPullback(entry_valid_bars=1)
    assert len(one_bar.signals({"AAA": pb_df()}, Context())) == 1
    assert one_bar.signals({"AAA": pb_df(extra=[quiet])}, Context()) == []


def test_vwap_pullback_manage_trail_and_lost_vwap():
    strat = VWAPPullback()
    df = pb_df()
    vwap_now = float(iu.session_vwap(iu.current_session(df))["vwap"].iloc[-1])
    pos = PositionView("AAA", "vwap_pullback", qty=10, avg_price=100.56, stop=100.26, target=None,
                       opened=df.index[-5], bars_held=5, highest=100.9)
    instr = strat.manage(pos, df, Context())
    assert instr is not None and instr.exit is False and instr.reason == "trail_vwap"
    assert abs(instr.new_stop - round(vwap_now - 0.05, 4)) < 1e-9 and instr.new_stop > pos.stop
    pos.bars_held = 4
    assert strat.manage(pos, df, Context()) is None
    pos.bars_held = 5
    assert VWAPPullback(trail_to_vwap=False).manage(pos, df, Context()) is None
    lost = pb_df(extra=[[100.35, 100.36, 100.28, 100.30]] * 3)                  # three closes below VWAP
    instr = strat.manage(pos, lost, Context())
    assert instr is not None and instr.exit is True and instr.reason == "lost_vwap"
    two = pb_df(extra=[[100.35, 100.36, 100.28, 100.30]] * 2)
    instr = strat.manage(pos, two, Context())
    assert instr is not None and instr.exit is False


# ---------------------------------------------------------------- intraday reversal fixtures

REV = [99.98, 100.03, 99.85, 100.0]   # pin bar dipping through -2 sigma, closing back above it


def rev_df(trigger=REV, tvol=2e5, n=60, vol=1e5, chop=(100.12, 99.92)):
    """Range day: 60 alternating bars in a 20c range (OR30 = 0.2 <= 0.3*ATR, no gap), then the trigger bar at
    10:30 ET with `tvol` volume."""
    df = base()
    hi, lo = chop
    for i in range(n):
        df.iloc[FIRST + i] = [100.0, hi, lo, 100.05, vol] if i % 2 == 0 else [100.05, hi, lo, 100.0, vol]
    df.iloc[FIRST + n] = list(trigger) + [tvol]
    return df.iloc[: FIRST + n + 1]


def test_intraday_reversal_signal():
    df = rev_df()
    assert df.index[-1].tz_convert(iu.ET).strftime("%H:%M") == "10:30"
    assert iu.trend_day_flag(df, iu.daily_atr_from_intraday(df)) == "range"
    sigs = IntradayReversal().signals({"AAA": df}, Context())
    assert len(sigs) == 1
    s = sigs[0]
    b = iu.session_vwap(iu.current_session(df)).iloc[-1]
    assert s.entry_type == "market" and s.entry_price == 100.0
    assert s.stop < s.entry_price and s.entry_price - s.stop >= 0.002 * s.entry_price
    assert abs(s.target - round(float(b["vwap"]), 4)) < 1e-9 and s.target > s.entry_price
    assert s.hold_max_bars == 30 and s.exit_at_close is True
    assert abs(s.strength - 0.65) < 1e-9  # pin bar score
    assert set(s.meta) >= {"patterns", "vwap", "sd", "rvol"}
    assert "pin_bar" in s.meta["patterns"] and s.meta["rvol"] <= 1.5 and s.meta["sd"] > 0
    assert 99.85 <= s.meta["band"] < s.entry_price
    band1 = IntradayReversal(target="band1").signals({"AAA": df}, Context())
    assert len(band1) == 0 or band1[0].target < s.target  # vwap - sd sits below the entry here -> no trade


def test_intraday_reversal_filters():
    strat = IntradayReversal()
    trend = rev_df(chop=(100.45, 99.55))                                       # OR30 = 0.9 >= 0.5*ATR
    assert iu.trend_day_flag(trend, iu.daily_atr_from_intraday(trend)) != "range"
    assert strat.signals({"AAA": trend}, Context()) == []
    assert strat.signals({"AAA": rev_df(vol=2e5, tvol=4e5)}, Context()) == []    # RVOL 2 > 1.5
    assert strat.signals({"AAA": rev_df(tvol=1e5)}, Context()) == []            # no volume spike
    assert strat.signals({"AAA": rev_df(trigger=[99.98, 100.03, 99.97, 100.0])}, Context()) == []  # no band touch
    assert strat.signals({"AAA": rev_df(trigger=[100.0, 100.01, 99.85, 99.86])}, Context()) == []  # closed below band
    assert strat.signals({"AAA": rev_df(trigger=[99.98, 100.03, 99.85, 99.94])}, Context()) == []  # no reversal candle
    assert IntradayReversal(entry_from="11:00").signals({"AAA": rev_df()}, Context()) == []
    assert IntradayReversal(lunch_skip=("10:00", "13:30")).signals({"AAA": rev_df()}, Context()) == []
    assert strat.signals({"AAA": rev_df()}, Context(held={"AAA"})) == []
    assert strat.manage(None, rev_df(), Context()) is None
    # the range-day flag is the only thing blocking the wide-chop day
    assert len(IntradayReversal(require_range_day=False).signals({"AAA": trend}, Context())) == 1
    loose = IntradayReversal(require_range_day=False, max_rvol=5.0)
    assert len(loose.signals({"AAA": rev_df(vol=2e5, tvol=4e5)}, Context())) == 1


def test_intraday_reversal_session_budget():
    strat = IntradayReversal(max_trades_per_session=2)
    assert len(strat.signals({"AAA": rev_df(n=60)}, Context())) == 1
    assert len(strat.signals({"AAA": rev_df(n=62)}, Context())) == 1
    assert strat.signals({"AAA": rev_df(n=64)}, Context()) == []


# ---------------------------------------------------------------- engine smoke tests

def _smoke(strat):
    fp = FakeProvider(seed=1)
    intra = fp.get_intraday(["AAPL", "MSFT", "SPY"], "1m", days=6)
    t0 = time.time()
    rep = BacktestEngine(strat, intra, RiskProfile.from_name("moderate")).run()
    assert len(rep.equity) == int(regular_session_mask(intra["AAPL"].index).sum()) and np.isfinite(rep.equity.iloc[-1])
    assert rep.config["timeframe"] == "1m"
    assert time.time() - t0 < 30


def test_smoke_gap_fill():
    _smoke(GapFill())


def test_smoke_vwap_pullback():
    _smoke(VWAPPullback())


def test_smoke_intraday_reversal():
    _smoke(IntradayReversal())
