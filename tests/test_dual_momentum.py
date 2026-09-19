"""Tests for dual_momentum (cross-asset GEM rotator): deterministic synthetic bars for the absolute gate, relative
selection, defensive rotation, monthly-only turnover, vol-target sizing, and the two engine hooks it needs
(Signal.target_weight sizing, Context.history)."""
import numpy as np
import pandas as pd

from auto_invest.backtest.engine import BacktestEngine
from auto_invest.data.universe import ETFS
from auto_invest.strategies.base import Context, PositionView, Signal, Strategy, is_month_start
from auto_invest.strategies.dual_momentum import DualMomentum
from auto_invest.strategies.registry import get_strategy


def bars(closes, periods=None):
    closes = np.asarray(closes, dtype=float)
    idx = pd.bdate_range("2024-01-01", periods=len(closes), tz="UTC")
    return pd.DataFrame({"open": closes, "high": closes + 0.5, "low": closes - 0.5, "close": closes,
                         "volume": 1e6}, index=idx)


def to_month_start(df):
    """Truncate so the last bar is the first bar of a calendar month."""
    pos = [i for i in range(1, len(df)) if df.index[i].month != df.index[i - 1].month][-1]
    out = df.iloc[: pos + 1]
    assert is_month_start(out) and len(out) > 260
    return out


def ctx_for(data, **kw):
    return Context(history=lambda s: data.get(s), **kw)


def pos_view(sym, df, bars_held=21):
    px = float(df["close"].iloc[-1])
    return PositionView(symbol=sym, strategy="dual_momentum", qty=10, avg_price=px, stop=px * 0.9, target=None,
                        opened=df.index[-1 - bars_held], bars_held=bars_held, highest=px)


STRONG = np.linspace(100, 200, 300)      # 12-1 return far above the 4.5% hurdle
STRONGER = np.linspace(100, 300, 300)
WEAK = np.linspace(100, 102, 300)        # positive, but below the hurdle
DOWN = np.linspace(200, 100, 300)


def month(**closes):
    return {s: to_month_start(bars(c)) for s, c in closes.items()}


# ---------------------------------------------------------------- registration
def test_registered_at_zero_weight_and_regime_exempt():
    s = get_strategy("dual_momentum")
    assert isinstance(s, DualMomentum) and s.timeframe == "daily"
    assert s.default_weight == 0.0                     # probation until it passes the roadmap gate
    assert s.respects_regime is False                  # it rotates into bonds itself
    assert Strategy.respects_regime is True
    assert s.universe(["AAPL", "AGG", "SPY", "IEF", "EFA"]) == ["SPY", "EFA", "AGG"]


def test_universe_has_the_rotator_etfs():
    assert {"EFA", "AGG", "IEF"} <= {s for s, _ in ETFS}


# ---------------------------------------------------------------- selection
def test_relative_selection_picks_the_highest_scorer():
    data = month(SPY=STRONG, EFA=STRONGER, AGG=STRONG)
    sigs = DualMomentum().signals(data, ctx_for(data))
    assert [s.symbol for s in sigs] == ["EFA"]
    assert sigs[0].strategy == "dual_momentum" and sigs[0].meta["score"] > 0.045


def test_absolute_gate_rejects_the_relative_leader_below_the_hurdle():
    data = month(SPY=WEAK, EFA=DOWN, AGG=STRONG)       # SPY leads the risky assets but does not beat T-bills
    sigs = DualMomentum().signals(data, ctx_for(data))
    assert [s.symbol for s in sigs] == ["AGG"]         # defensive rotation into the bond sleeve


def test_cash_when_bonds_fail_their_gate_too():
    data = month(SPY=DOWN, EFA=DOWN, AGG=WEAK)
    assert DualMomentum().signals(data, ctx_for(data)) == []
    # classic GEM holds bonds unconditionally
    sigs = DualMomentum(defensive_gate=False).signals(data, ctx_for(data))
    assert [s.symbol for s in sigs] == ["AGG"]


def test_no_signal_off_month_start():
    data = {s: bars(c) for s, c in dict(SPY=STRONG, EFA=STRONGER, AGG=STRONG).items()}
    assert not is_month_start(data["SPY"])
    assert DualMomentum().signals(data, ctx_for(data)) == []


def test_no_signal_when_the_pick_is_already_held():
    data = month(SPY=STRONG, EFA=STRONGER, AGG=STRONG)
    view = {s: df for s, df in data.items() if s != "EFA"}          # the engine leaves held symbols out
    assert DualMomentum().signals(view, ctx_for(data, held={"EFA"})) == []


def test_signal_for_the_new_pick_while_the_old_one_is_still_held():
    data = month(SPY=STRONG, EFA=STRONGER, AGG=STRONG)
    view = {s: df for s, df in data.items() if s != "SPY"}
    sigs = DualMomentum().signals(view, ctx_for(data, held={"SPY"}))
    assert [s.symbol for s in sigs] == ["EFA"]


# ---------------------------------------------------------------- sizing and stop
def test_strength_is_vol_targeted_and_never_levered():
    rng = np.random.default_rng(7)
    noisy = 100 * np.exp(np.cumsum(0.004 + 0.03 * rng.standard_normal(300)))     # ~48% annual vol, rising
    data = month(SPY=noisy, EFA=DOWN, AGG=DOWN)
    sig, = DualMomentum().signals(data, ctx_for(data))
    assert 0.2 <= sig.strength < 1.0
    assert sig.target_weight == sig.strength
    calm = month(SPY=STRONG, EFA=DOWN, AGG=DOWN)
    sig, = DualMomentum().signals(calm, ctx_for(calm))
    assert sig.strength == 1.0 and sig.target_weight == 1.0


def test_stop_is_below_entry():
    data = month(SPY=STRONG, EFA=STRONGER, AGG=STRONG)
    sig, = DualMomentum().signals(data, ctx_for(data))
    assert sig.stop < sig.entry_price == float(data["EFA"]["close"].iloc[-1])
    assert sig.target is None and sig.trail_atr_k is None        # the exit is the monthly rebalance


# ---------------------------------------------------------------- manage
def test_manage_exits_when_relative_momentum_rotates():
    data = month(SPY=STRONG, EFA=STRONGER, AGG=STRONG)
    out = DualMomentum().manage(pos_view("SPY", data["SPY"]), data["SPY"], ctx_for(data, held={"SPY"}))
    assert out is not None and out.exit is True and out.reason == "rotate"


def test_manage_exits_when_the_absolute_gate_fails():
    data = month(SPY=WEAK, EFA=DOWN, AGG=DOWN)
    out = DualMomentum().manage(pos_view("SPY", data["SPY"]), data["SPY"], ctx_for(data, held={"SPY"}))
    assert out is not None and out.exit is True


def test_manage_holds_the_pick_and_never_moves_the_stop():
    data = month(SPY=STRONG, EFA=STRONGER, AGG=STRONG)
    assert DualMomentum().manage(pos_view("EFA", data["EFA"]), data["EFA"], ctx_for(data, held={"EFA"})) is None


def test_manage_does_not_rotate_mid_month():
    data = {s: bars(c) for s, c in dict(SPY=STRONG, EFA=STRONGER, AGG=STRONG).items()}
    assert DualMomentum().manage(pos_view("SPY", data["SPY"]), data["SPY"], ctx_for(data, held={"SPY"})) is None


# ---------------------------------------------------------------- engine hooks
class _BuyOnce(Strategy):
    key = "buy_once"
    warmup_bars = 5

    def signals(self, bars, ctx):
        df = bars.get("SPY")
        if df is None or ctx.held:
            return []
        px = float(df["close"].iloc[-1])
        return [Signal(strategy=self.key, symbol="SPY", ts=df.index[-1], entry_price=px, stop=px * 0.5,
                       target_weight=self.params.get("w"))]


def _exposure(w):
    eng = BacktestEngine(_BuyOnce(w=w), {"SPY": bars(np.full(40, 100.0))}, slippage=0.0, commission=0.0,
                         min_commission=0.0)
    eng.run()
    t = eng.trades[0]
    return t["qty"] * t["entry"] / 100_000.0


def test_engine_sizes_by_target_weight_instead_of_the_per_name_cap():
    assert abs(_exposure(0.6) - 0.6) < 0.01
    assert abs(_exposure(1.0) - 1.0) < 0.01
    assert _exposure(3.0) <= 1.0                       # never levered
    assert _exposure(None) <= 0.075 + 1e-9             # default: risk-based sizing under the 7.5% cap


def test_engine_rotates_from_equities_to_bonds():
    n = 700
    spy = np.concatenate([np.linspace(100, 200, 400), np.linspace(200, 120, n - 400)])
    data = {"SPY": bars(spy), "EFA": bars(np.linspace(200, 100, n)), "AGG": bars(np.linspace(100, 160, n))}
    rep = BacktestEngine(get_strategy("dual_momentum", stop_atr=50.0), data).run()
    held = list(rep.trades.sort_values("opened")["symbol"])
    assert held[:2] == ["SPY", "AGG"]
    first = rep.trades.sort_values("opened").iloc[0]
    assert first["reason"] == "rotate"
    assert first["qty"] * first["entry"] > 50_000      # a rotator holds most of its capital, not 7.5%
