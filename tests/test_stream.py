import pandas as pd
import pytest

from auto_invest.data.fake_provider import FakeProvider
from auto_invest.data.stream import IBKRStream, PollingStream, aggregate_1m


async def test_polling_stream_tracks_new_bars():
    prov = FakeProvider(seed=3)
    st = PollingStream(prov, days=2, drop_partial=False)
    st.subscribe(["AAPL", "MSFT"])
    await st.update()
    assert len(st.get("AAPL")) == 780 and st.last_price("AAPL") > 0
    marks = {}
    assert sorted(st.new_bars_since(marks)) == ["AAPL", "MSFT"]
    marks = {s: st.last_ts(s) for s in ["AAPL", "MSFT"]}
    assert st.new_bars_since(marks) == []
    # a newer bar arriving is detected
    df = st.get("AAPL")
    newer = df.tail(1).copy()
    newer.index = newer.index + pd.Timedelta(minutes=1)
    st._merge("AAPL", newer)
    assert st.new_bars_since(marks) == ["AAPL"]
    st.unsubscribe(["MSFT"])
    assert st.subscribed == {"AAPL"}


def test_aggregate_1m_drops_forming_minute():
    idx = pd.date_range("2025-01-06 14:30:00", periods=25, freq="5s", tz="UTC")  # 2 full minutes + 5 s
    df = pd.DataFrame({"open": range(25), "high": [x + 1 for x in range(25)], "low": [x - 1 for x in range(25)],
                       "close": [x + 0.5 for x in range(25)], "volume": 10}, index=idx)
    out = aggregate_1m(df)
    assert len(out) == 2
    assert out.iloc[0]["open"] == 0 and out.iloc[0]["close"] == 11.5 and out.iloc[0]["high"] == 12 and out.iloc[0]["volume"] == 120


class FakeRTBar:
    def __init__(self, t, o, h, l, c, v):
        self.time, self.open_, self.high, self.low, self.close, self.volume = t, o, h, l, c, v


class FakeHistBar:
    def __init__(self, t, o, h, l, c, v):
        self.date, self.open, self.high, self.low, self.close, self.volume = t, o, h, l, c, v


class FakeIB:
    def __init__(self):
        self.rt = {}
        self.cancelled = []

    async def reqHistoricalDataAsync(self, contract, **kw):
        t0 = pd.Timestamp("2025-01-06 14:30", tz="UTC")
        return [FakeHistBar(t0 + pd.Timedelta(minutes=i), 100 + i, 101 + i, 99 + i, 100.5 + i, 1000) for i in range(30)]

    def reqRealTimeBars(self, contract, size, what, useRTH):
        t0 = pd.Timestamp("2025-01-06 15:00", tz="UTC")
        bars = [FakeRTBar(t0 + pd.Timedelta(seconds=5 * i), 130, 131, 129, 130.5, 50) for i in range(14)]
        self.rt[contract.symbol] = bars
        return bars

    def cancelRealTimeBars(self, bars):
        self.cancelled.append(bars)


async def test_ibkr_stream_warmup_and_aggregation():
    pytest.importorskip("ib_async")
    ib = FakeIB()
    st = IBKRStream(ib, warmup_days=1)
    st.subscribe(["AAPL"])
    await st.update()
    df = st.get("AAPL")
    assert len(df) == 31  # 30 warmup minutes + one completed real-time minute (second minute still forming)
    assert df.index[-1] == pd.Timestamp("2025-01-06 15:00", tz="UTC") and df.iloc[-1]["volume"] == 600
    st.unsubscribe(["AAPL"])
    await st.update()
    assert ib.cancelled and "AAPL" not in st._rt
