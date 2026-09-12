import numpy as np
import pandas as pd

from auto_invest.backtest.engine import BacktestEngine
from auto_invest.risk.fast_exits import evaluate
from auto_invest.risk.profile import RiskProfile
from auto_invest.strategies.base import Signal, Strategy, last_ts


def bar(o, h, l, c):
    return pd.Series({"open": o, "high": h, "low": l, "close": c, "volume": 1000.0})


def test_partial_breakeven_progress_time():
    plan = dict(partial_at_r=1.0, partial_fraction=0.5, breakeven_at_r=1.0, min_progress_r=0.5, progress_bars=5,
                hold_max_bars=20)
    # entry 100, stop 98 (risk 2). bar reaches 102.5 -> +1.25R high
    acts = evaluate(plan, 100, 98, 100, 2.0, 1, 100, bar(100, 102.5, 99.5, 102), None, False)
    kinds = [(a.kind, a.reason) for a in acts]
    assert kinds[0][0] == "partial" and acts[0].qty == 50 and acts[0].price == 102.0
    assert any(k == "stop" and "breakeven" in r for k, r in kinds)
    # after partial done, no second partial; no-progress exit after 5 bars below +0.5R
    acts = evaluate(plan, 100, 100, 50, 2.0, 5, 102.5, bar(100, 100.5, 99.8, 100.4), None, True)
    assert [a.kind for a in acts] == ["exit"] and "no progress" in acts[0].reason
    acts = evaluate(plan, 100, 100, 50, 2.0, 20, 102.5, bar(100, 103, 101, 102), None, True)
    assert any(a.reason == "time stop" for a in acts)


def test_trailing_stop_uses_atr():
    idx = pd.date_range("2025-01-06 14:30", periods=30, freq="1min", tz="UTC")
    hist = pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1.0}, index=idx)
    plan = dict(trail_atr_k=2.0, trail_atr_len=14)
    acts = evaluate(plan, 100, 98, 10, 2.0, 3, 110, bar(109, 110, 108.5, 109.5), hist, False)
    assert acts and acts[0].kind == "stop" and acts[0].new_stop == 106.0  # 110 - 2*ATR(=2)


class PartialToy(Strategy):
    key, name, warmup_bars = "ptoy", "PToy", 3

    def signals(self, bars, ctx):
        out = []
        for sym, df in bars.items():
            if len(df) == 5:
                c = float(df["close"].iloc[-1])
                out.append(Signal(self.key, sym, last_ts(df), entry_price=c, stop=c - 2, partial_at_r=1.0,
                                  breakeven_at_r=1.0, hold_max_bars=6))
        return out


def test_engine_applies_partial_and_breakeven():
    closes = [100, 100, 100, 100, 100, 100, 103, 102, 101, 100.5, 100.2, 100, 100, 100]
    idx = pd.bdate_range("2024-01-01", periods=len(closes), tz="UTC")
    df = pd.DataFrame({"open": closes, "high": [c + 0.5 for c in closes], "low": [c - 0.5 for c in closes],
                       "close": closes, "volume": 1e6}, index=idx)
    rep = BacktestEngine(PartialToy(), {"AAA": df}, RiskProfile(name="t", risk_per_trade=0.01, max_position_pct=1.0),
                         slippage=0.0, commission=0.0, min_commission=0.0).run()
    t = rep.trades.iloc[0]
    # entry at bar 6 open (100); bar 7 high 103.5 -> partial at 102 (+1R), stop to breakeven 100; stop hit at bar 12 low 99.5
    assert t["entry"] == 100 and t["reason"] == "stop" and t["exit"] == 100.0
    assert t["qty"] == 250 and t["pnl"] == 250 * 2.0  # 250 of 500 sold at +2/share, rest flat
