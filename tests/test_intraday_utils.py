import numpy as np
import pandas as pd

from auto_invest.strategies import intraday_utils as iu


def mk(sessions=3, per=390, price=100.0):
    days = pd.bdate_range("2025-01-06", periods=sessions)
    stamps = []
    for d in days:
        stamps.extend(pd.date_range(d + pd.Timedelta(hours=14, minutes=30), periods=per, freq="1min"))  # 9:30 ET in Jan (UTC-5)
    idx = pd.DatetimeIndex(stamps, tz="UTC")
    n = len(idx)
    close = price + np.linspace(0, 1, n)
    return pd.DataFrame({"open": close, "high": close + 0.2, "low": close - 0.2, "close": close, "volume": 1000.0}, index=idx)


def test_sessions_and_opening_range():
    df = mk()
    assert iu.bars_per_session(df) == 390 and len(iu.current_session(df)) == 390
    assert len(iu.prior_sessions(df, 2)) == 2
    orb = iu.opening_range(iu.current_session(df), 5)
    assert orb["bars"] == 5 and orb["direction"] == 1 and orb["complete"]
    assert iu.session_position(df) == 389
    assert iu.minute_of_day(df).iloc[0] == 9 * 60 + 30


def test_rvol_gap_vwap_atr():
    df = mk()
    df.iloc[-390:-385, df.columns.get_loc("volume")] = 3000.0  # today's first 5 min 3x
    assert abs(iu.rvol_opening(df, 5, 14) - 3.0) < 1e-9
    assert iu.rvol_cumulative(df) > 1.0
    g = iu.gap_pct(df)
    assert g is not None and abs(g) < 0.01
    v = iu.session_vwap(df)
    assert (v["upper1"] >= v["vwap"]).all() and (v["lower2"] <= v["lower1"]).all()
    a = iu.daily_atr_from_intraday(df, 14)
    assert a is not None and a > 0
    assert iu.trend_day_flag(df, a) in ("trend", "range", "mixed", "unknown")
