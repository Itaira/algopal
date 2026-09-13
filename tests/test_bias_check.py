
from auto_invest.backtest import bias_check
from auto_invest.data.fake_provider import FakeProvider
from auto_invest.strategies.base import Signal, Strategy, last_ts


def test_indicators_have_no_lookahead():
    df = FakeProvider(seed=11).get_daily(["AAA"], years=3)["AAA"]
    assert all(v == 0.0 for v in bias_check.indicator_lookahead(df, n_samples=8).values())


def test_signal_warmup_flags_history_dependent_strategy():
    class Cumulative(Strategy):                 # depends on where history starts: close above its all-history mean
        key, name, warmup_bars = "cum", "Cum", 5

        def signals(self, bars, ctx):
            return [Signal(self.key, s, last_ts(d), entry_price=float(d["close"].iloc[-1]),
                           stop=float(d["close"].iloc[-1]) * 0.9, target=None)
                    for s, d in bars.items() if d["close"].iloc[-1] > d["close"].mean()]

    class Windowed(Cumulative):                 # same idea on a fixed 50-bar window: no dependence
        key = "win"

        def signals(self, bars, ctx):
            return super().signals({s: d.iloc[-50:] for s, d in bars.items()}, ctx)

    bars = FakeProvider(seed=12).get_daily([f"S{i}" for i in range(6)], years=3)
    assert bias_check.signal_warmup(Cumulative(), bars, short=100, long=400, n_dates=20)["dates_differ"] > 0
    assert bias_check.signal_warmup(Windowed(), bars, short=100, long=400, n_dates=20)["dates_differ"] == 0
