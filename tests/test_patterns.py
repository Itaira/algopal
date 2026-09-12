import pandas as pd

from auto_invest.data import patterns as p


def mk(rows):
    idx = pd.date_range("2024-01-01", periods=len(rows), freq="D", tz="UTC")
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx).assign(volume=1000.0)


def test_bullish_engulfing():
    df = mk([[10, 10.5, 9, 9.2],      # bear
             [9.0, 11, 8.9, 10.8]])   # bull engulfing prior body
    assert p.bullish_engulfing(df).tolist() == [False, True]
    assert p.bearish_engulfing(df).tolist() == [False, False]


def test_hammer_and_shooting_star():
    ham = mk([[10, 10.1, 7, 9.9]])
    assert p.hammer(ham).iloc[0] and not p.shooting_star(ham).iloc[0]
    star = mk([[10, 13, 9.9, 10.1]])
    assert p.shooting_star(star).iloc[0] and not p.hammer(star).iloc[0]


def test_morning_star():
    df = mk([[10, 10.2, 8, 8.2],       # long bear
             [8.0, 8.1, 7.6, 7.9],     # small body below
             [8.0, 9.9, 7.9, 9.6]])    # bull closing above midpoint (9.1)
    assert p.morning_star(df).iloc[-1]
    assert not p.evening_star(df).iloc[-1]


def test_three_white_soldiers_and_inside_bar():
    df = mk([[10, 11.1, 9.9, 11], [10.5, 12.1, 10.4, 12], [11.5, 13.1, 11.4, 13]])
    assert p.three_white_soldiers(df).iloc[-1]
    ib = mk([[10, 12, 8, 11], [10.5, 11.5, 9, 10]])
    assert p.inside_bar(ib).tolist() == [False, True]


def test_pattern_score_and_active():
    df = mk([[10, 10.5, 9, 9.2], [9.0, 11, 8.9, 10.8]])
    assert p.pattern_score(df).iloc[-1] == 0.7
    assert "bullish_engulfing" in p.active_patterns(df)
    assert p.pattern_score(mk([[10, 11, 9, 10.5]])).iloc[0] == 0.0


def test_v2_intraday_patterns():
    pin = mk([[10, 10.2, 8.0, 10.1]])
    assert p.pin_bar(pin).iloc[0] and not p.bearish_pin_bar(pin).iloc[0]
    two = mk([[10, 10.2, 9.0, 9.2], [9.1, 10.5, 8.9, 10.4]])
    assert p.two_bar_reversal(two).iloc[-1]
    three = mk([[10, 10.5, 9.5, 9.8], [9.7, 9.9, 9.0, 9.2], [9.3, 10.3, 9.2, 10.2]])
    assert p.three_bar_reversal(three).iloc[-1] and p.bullish_reversal_score(three).iloc[-1] == 0.9
    assert p.outside_bar(mk([[10, 10.5, 9.5, 10], [9.9, 11, 9, 10.5]])).iloc[-1]
    rng = mk([[10, 12, 8, 11]] * 7 + [[10, 10.5, 9.9, 10.2]])
    assert p.nr7(rng).iloc[-1] and not p.nr7(rng).iloc[-2]
    assert p.bearish_reversal_score(mk([[10, 13, 9.9, 10.1]])).iloc[-1] == 0.65
