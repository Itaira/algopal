import numpy as np
import pandas as pd

from auto_invest.backtest import metrics, monte_carlo, walk_forward
from auto_invest.backtest.engine import BacktestEngine
from auto_invest.risk.profile import RiskProfile
from auto_invest.strategies.base import ExitInstruction, Signal, Strategy, last_ts


def bars(closes, opens=None):
    closes = np.asarray(closes, dtype=float)
    opens = np.asarray(opens, dtype=float) if opens is not None else closes
    idx = pd.bdate_range("2024-01-01", periods=len(closes), tz="UTC")
    return pd.DataFrame({"open": opens, "high": np.maximum(opens, closes) + 0.5,
                         "low": np.minimum(opens, closes) - 0.5, "close": closes, "volume": 1e6}, index=idx)


class CrossAbove(Strategy):
    key, name, warmup_bars = "toy", "Toy", 3

    def signals(self, bars, ctx):
        out = []
        for sym, df in bars.items():
            if df["close"].iloc[-1] > 105 >= df["close"].iloc[-2]:
                out.append(Signal(self.key, sym, last_ts(df), entry_price=float(df["close"].iloc[-1]),
                                  stop=100.0, target=None))
        return out

    def manage(self, pos, df, ctx):
        if pos.bars_held >= 3:
            return ExitInstruction("manage", exit=True)
        return None


def test_single_trade_next_open_and_stop():
    # closes: cross above 105 at index 5 -> entry at open of index 6; low hits 100 at index 8 -> stop
    closes = [100, 101, 102, 103, 104, 106, 108, 107, 99.4, 99, 99, 99]
    opens = [100, 101, 102, 103, 104, 105, 107, 108, 106, 99, 99, 99]
    df = bars(closes, opens)
    profile = RiskProfile(name="t", risk_per_trade=0.01, max_position_pct=1.0)
    rep = BacktestEngine(CrossAbove(), {"AAA": df}, profile, slippage=0.0, commission=0.0, min_commission=0.0).run()
    assert len(rep.trades) == 1
    t = rep.trades.iloc[0]
    assert t["entry"] == 107.0 and t["reason"] == "stop" and t["exit"] == 100.0
    assert t["qty"] == 142  # 1% of 100k = 1000 risk / 7 per share
    assert t["pnl"] == (100 - 107) * 142
    assert rep.metrics["n_trades"] == 1 and rep.metrics["win_rate"] == 0.0
    assert rep.equity.iloc[-1] == 100_000 + t["pnl"]


def test_manage_exit_executes_next_open():
    closes = [100, 101, 102, 103, 104, 106, 108, 109, 110, 111, 112, 113, 114]
    df = bars(closes)
    rep = BacktestEngine(CrossAbove(), {"AAA": df}, RiskProfile(name="t", max_position_pct=1.0),
                         slippage=0.0, commission=0.0, min_commission=0.0).run()
    t = rep.trades.iloc[0]
    assert t["reason"] == "manage" and t["bars_held"] == 4 and t["exit"] == 112.0


def test_regime_gating_context():
    df = bars([100, 101, 102, 103, 104, 106, 108, 109, 110, 111, 112])
    regime = pd.Series(False, index=df.index)

    class Gated(CrossAbove):
        def signals(self, bars, ctx):
            return [] if not ctx.regime_on else super().signals(bars, ctx)

    rep = BacktestEngine(Gated(), {"AAA": df}, regime=regime).run()
    assert len(rep.trades) == 0


def test_metrics_walk_forward_monte_carlo():
    idx = pd.bdate_range("2018-01-01", periods=252 * 5, tz="UTC")
    eq = pd.Series(100_000 * (1.0003) ** np.arange(len(idx)), index=idx)
    trades = pd.DataFrame({"pnl": [100, -50, 200, -25], "bars_held": [3, 2, 5, 1], "r_multiple": [1, -0.5, 2, -0.25]})
    m = metrics.compute(eq, trades)
    assert 0.07 < m["cagr"] < 0.09 and m["win_rate"] == 0.5 and m["profit_factor"] == 4.0
    assert m["max_drawdown"] == 0.0
    folds = walk_forward.split(idx, 3, 1)
    assert len(folds) == 2 and folds[0][1].start == folds[0][0].stop
    mc = monte_carlo.trade_bootstrap([0.01, -0.005, 0.02, -0.01, 0.015, -0.02, 0.03], n=500, seed=1)
    assert mc["p5_dd"] <= mc["p50_dd"] <= mc["p95_dd"] <= 0


def test_representative_sample_spreads_across_the_list():
    from auto_invest.data.universe import representative_sample

    syms = [f"{chr(65 + i // 20)}{i:03d}" for i in range(500)]  # 25 letters x 20
    s = representative_sample(syms, 80)
    assert len(s) == 80 and s == representative_sample(syms, 80)
    assert len({x[0] for x in s}) >= 20
    assert representative_sample(syms[:10], 80) == sorted(syms[:10])


def test_entry_filter_vetoes_signals():
    closes = [100, 101, 102, 103, 104, 106, 108, 107, 99.4, 99, 99, 99]
    opens = [100, 101, 102, 103, 104, 105, 107, 108, 106, 99, 99, 99]
    profile = RiskProfile(name="t", risk_per_trade=0.01, max_position_pct=1.0)
    seen = []

    def veto(sig, df):
        seen.append((sig.symbol, df.index[-1]))
        return False

    rep = BacktestEngine(CrossAbove(), {"AAA": bars(closes, opens)}, profile, entry_filter=veto).run()
    assert len(rep.trades) == 0 and len(seen) == 1       # the filter sees the signal day's bars and blocks it
