import numpy as np
import pandas as pd

from auto_invest.data import indicators as ind


def bars(closes, highs=None, lows=None):
    closes = pd.Series(closes, dtype=float)
    highs = pd.Series(highs, dtype=float) if highs is not None else closes + 1
    lows = pd.Series(lows, dtype=float) if lows is not None else closes - 1
    idx = pd.date_range("2024-01-01", periods=len(closes), freq="D", tz="UTC")
    return pd.DataFrame({"open": closes.values, "high": highs.values, "low": lows.values,
                         "close": closes.values, "volume": 1000.0}, index=idx)


def test_sma_and_ema_basic():
    s = pd.Series([1, 2, 3, 4, 5], dtype=float)
    assert ind.sma(s, 3).tolist()[2:] == [2.0, 3.0, 4.0]
    e = ind.ema(s, 3)
    assert np.isnan(e.iloc[1]) and abs(e.iloc[-1] - 4.0625) < 1e-9


def test_rsi2_extremes():
    up = pd.Series(np.arange(1, 30, dtype=float))
    assert ind.rsi(up, 2).iloc[-1] == 100.0
    down = pd.Series(np.arange(30, 1, -1, dtype=float))
    assert ind.rsi(down, 2).iloc[-1] == 0.0
    # textbook RSI(14) check on a classic series (StockCharts example) approximate
    closes = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89, 46.03,
              45.61, 46.28, 46.28, 46.00, 46.03, 46.41, 46.22, 45.64]
    r = ind.rsi(pd.Series(closes), 14)
    assert abs(r.iloc[14] - 70.53) < 0.1  # StockCharts textbook value


def test_atr_and_adx():
    df = bars([10, 11, 12, 11, 12, 13, 14, 15, 16, 15, 14, 13, 14, 15, 16, 17],
              highs=[11, 12, 13, 12, 13, 14, 15, 16, 17, 16, 15, 14, 15, 16, 17, 18],
              lows=[9, 10, 11, 10, 11, 12, 13, 14, 15, 14, 13, 12, 13, 14, 15, 16])
    a = ind.atr(df, 3)
    assert np.isnan(a.iloc[1]) and a.iloc[-1] > 0
    assert abs(ind.true_range(df).iloc[0] - 2.0) < 1e-9
    x = ind.adx(df, 3)
    assert x.dropna().between(0, 100).all()


def test_bollinger_keltner_donchian():
    df = bars(np.linspace(100, 120, 40))
    bb = ind.bollinger(df["close"], 20)
    assert ((bb["upper"] - bb["mid"]).dropna() >= 0).all()
    kc = ind.keltner(df, 20)
    assert ((kc["upper"] - kc["lower"]).dropna() >= 0).all()
    dc = ind.donchian(df, 5)
    # prior-5-bar high excludes today's bar: at t, upper == high[t-1]
    assert dc["upper"].iloc[10] == df["high"].iloc[5:10].max()


def test_rvol_and_linreg():
    v = pd.Series([100.0] * 10 + [300.0])
    assert abs(ind.rvol(v, 5).iloc[-1] - 3.0) < 1e-9
    s = pd.Series(np.arange(10, dtype=float) * 2)
    assert abs(ind.linreg_slope(s, 5).iloc[-1] - 2.0) < 1e-9
    assert abs(ind.linreg_value(s, 5).iloc[-1] - 18.0) < 1e-9


def test_vwap_resets_daily():
    idx = pd.to_datetime(["2024-01-01 10:00", "2024-01-01 11:00", "2024-01-02 10:00"], utc=True)
    df = pd.DataFrame({"open": 1, "high": [10, 20, 30], "low": [10, 20, 30], "close": [10, 20, 30],
                       "volume": [1, 1, 1]}, index=idx)
    v = ind.vwap(df)
    assert v.tolist() == [10.0, 15.0, 30.0]
