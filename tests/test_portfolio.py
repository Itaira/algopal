"""Combined multi-bot backtest: several strategies on one account (shared cash and position slots, a capital slice
per bot, the live risk-off entry block), plus the buy-and-hold core that puts idle capital to work."""
import numpy as np
import pandas as pd

from auto_invest.backtest.engine import BacktestEngine
from auto_invest.backtest.portfolio import Book
from auto_invest.risk.profile import RiskProfile
from auto_invest.strategies.base import Context, ExitInstruction, Signal, Strategy
from auto_invest.strategies.core_holding import CoreHolding
from auto_invest.strategies.regime_etf import RegimeETF
from auto_invest.strategies.registry import get_strategy

FREE = dict(slippage=0.0, commission=0.0, min_commission=0.0)


def bars(closes):
    closes = np.asarray(closes, dtype=float)
    idx = pd.bdate_range("2024-01-01", periods=len(closes), tz="UTC")
    return pd.DataFrame({"open": closes, "high": closes + 0.5, "low": closes - 0.5, "close": closes,
                         "volume": 1e6}, index=idx)


class Buyer(Strategy):
    """Buys `symbol` once with a 10% stop; optionally exits after `hold` bars."""
    warmup_bars = 5

    def __init__(self, key, symbol, **params):
        super().__init__(**params)
        self.key, self.symbol = key, symbol
        self.seen_held: list[set] = []

    def universe(self, symbols):
        return [s for s in symbols if s == self.symbol]

    def signals(self, bars, ctx):
        self.seen_held.append(set(ctx.held))
        df = bars.get(self.symbol)
        if df is None or ctx.held:
            return []
        px = float(df["close"].iloc[-1])
        return [Signal(strategy=self.key, symbol=self.symbol, ts=df.index[-1], entry_price=px, stop=px * 0.9,
                       target_weight=self.params.get("w"))]

    def manage(self, pos, df, ctx):
        if self.params.get("hold") and pos.bars_held >= self.params["hold"]:
            return ExitInstruction(f"{self.key}_time", exit=True)
        return None


FLAT = {"AAA": bars(np.full(60, 100.0)), "BBB": bars(np.full(60, 50.0))}


# ---------------------------------------------------------------- risk-off entry block (live circuit breaker)
def _regime(df, on_from):
    return pd.Series([i >= on_from for i in range(len(df))], index=df.index)


def test_engine_blocks_entries_while_risk_off_like_the_live_breaker():
    data = {"AAA": FLAT["AAA"]}
    eng = BacktestEngine(Buyer("a", "AAA"), data, regime=_regime(data["AAA"], 30), **FREE)
    eng.run()
    assert pd.Timestamp(eng.trades[0]["opened"]) == data["AAA"].index[31]      # first risk-on signal, next open
    # without a regime series nothing is blocked
    eng = BacktestEngine(Buyer("a", "AAA"), data, **FREE)
    eng.run()
    assert pd.Timestamp(eng.trades[0]["opened"]) == data["AAA"].index[6]


def test_engine_does_not_block_a_regime_exempt_strategy():
    class Exempt(Buyer):
        respects_regime = False

    data = {"AAA": FLAT["AAA"]}
    eng = BacktestEngine(Exempt("a", "AAA"), data, regime=_regime(data["AAA"], 30), **FREE)
    eng.run()
    assert pd.Timestamp(eng.trades[0]["opened"]) == data["AAA"].index[6]


# ---------------------------------------------------------------- the book
def test_book_runs_each_bot_on_its_own_symbols_and_attributes_trades():
    a, b = Buyer("a", "AAA", hold=10), Buyer("b", "BBB")
    rep = BacktestEngine(Book({a: 0.5, b: 0.5}), FLAT, **FREE).run()
    by = rep.trades.groupby("strategy")["symbol"].agg(list).to_dict()
    assert set(by["a"]) == {"AAA"} and by["b"] == ["BBB"]
    assert len(by["a"]) > 1                                       # `a` exits on its own manage() and re-enters
    assert set(rep.trades[rep.trades["strategy"] == "a"]["reason"]) <= {"a_time", "end"}
    # each bot only sees its own holdings in ctx.held: `a` re-entered above although `b` held BBB all along
    assert all(h <= {"AAA"} for h in a.seen_held) and all(h <= {"BBB"} for h in b.seen_held)


def test_book_caps_each_bot_at_its_slice():
    a, b = Buyer("a", "AAA", w=1.0), Buyer("b", "BBB", w=1.0)
    eng = BacktestEngine(Book({a: 0.6, b: 0.2}), FLAT, **FREE)
    eng.run()
    notional = {t["strategy"]: t["qty"] * t["entry"] for t in eng.trades}
    assert abs(notional["a"] - 60_000) < 200 and abs(notional["b"] - 20_000) < 200


def test_book_slice_also_caps_risk_sized_bots():
    a = Buyer("a", "AAA")                                         # 1% risk / 10% stop = 10% notional, capped at 7.5%
    eng = BacktestEngine(Book({a: 0.03}), {"AAA": FLAT["AAA"]}, **FREE)
    eng.run()
    assert eng.trades[0]["qty"] * eng.trades[0]["entry"] <= 3_000


def test_book_shares_the_global_position_limit():
    a, b = Buyer("a", "AAA"), Buyer("b", "BBB")
    eng = BacktestEngine(Book({a: 0.5, b: 0.5}), FLAT, RiskProfile(max_positions=1), **FREE)
    eng.run()
    assert len({t["symbol"] for t in eng.trades}) == 1


def test_book_blocks_only_the_bots_that_respect_the_regime():
    class Exempt(Buyer):
        respects_regime = False

    a, b = Buyer("a", "AAA"), Exempt("b", "BBB")
    eng = BacktestEngine(Book({a: 0.5, b: 0.5}), FLAT, regime=_regime(FLAT["AAA"], 30), **FREE)
    eng.run()
    opened = {t["strategy"]: pd.Timestamp(t["opened"]) for t in eng.trades}
    assert opened["b"] == FLAT["BBB"].index[6] and opened["a"] == FLAT["AAA"].index[31]


# ---------------------------------------------------------------- core holding
def test_core_holding_buys_its_weights_once_and_holds():
    s = get_strategy("core_holding", symbols=["SPY", "AGG"], first_weight=0.6)
    assert isinstance(s, CoreHolding) and s.default_weight == 0.0 and s.respects_regime is False
    data = {"SPY": bars(np.linspace(100, 130, 300)), "AGG": bars(np.full(300, 100.0)), "QQQ": bars(np.full(300, 9.0))}
    assert s.universe(list(data)) == ["SPY", "AGG"]
    sigs = s.signals(data, Context())
    assert {x.symbol: round(x.target_weight, 9) for x in sigs} == {"SPY": 0.6, "AGG": 0.4}
    assert get_strategy("core_holding").weights() == {"SPY": 1.0}
    assert all(x.stop < x.entry_price for x in sigs)
    assert [x.symbol for x in s.signals({"AGG": data["AGG"]}, Context(held={"SPY"}))] == ["AGG"]
    rep = BacktestEngine(s, data, **FREE).run()
    assert len(rep.trades) == 2 and set(rep.trades["reason"]) == {"end"}
    assert rep.equity.iloc[-1] > 100_000 * (1 + 0.6 * 0.25)


def test_regime_etf_can_be_sized_by_weight():
    up = bars(np.linspace(100, 200, 300))
    cut = [i for i in range(1, len(up)) if up.index[i].month != up.index[i - 1].month][-1]
    up = up.iloc[: cut + 1]                                        # last bar = first bar of a month
    sig, = RegimeETF(symbols=["SPY"], position_weight=0.5).signals({"SPY": up}, Context())
    assert sig.target_weight == 0.5
    sig, = RegimeETF(symbols=["SPY"]).signals({"SPY": up}, Context())
    assert sig.target_weight is None


# ---------------------------------------------------------------- regime_etf timed on another symbol (leveraged ETFs)
def _month_start(df):
    cut = [i for i in range(1, len(df)) if df.index[i].month != df.index[i - 1].month][-1]
    return df.iloc[: cut + 1]


def test_regime_etf_can_take_its_regime_from_the_index():
    from auto_invest.strategies.base import PositionView

    up, down = _month_start(bars(np.linspace(100, 200, 300))), _month_start(bars(np.linspace(200, 100, 300)))
    strat = RegimeETF(symbols=["UPRO"], signal_symbol="SPY")
    # the traded ETF looks weak but the index is risk-on: buy
    sig, = strat.signals({"UPRO": down}, Context(history={"SPY": up}.get))
    assert sig.symbol == "UPRO" and sig.stop < sig.entry_price
    # the traded ETF looks strong but the index is risk-off: stay out, and exit if held
    assert strat.signals({"UPRO": up}, Context(history={"SPY": down}.get)) == []
    pos = PositionView(symbol="UPRO", strategy="regime_etf", qty=10, avg_price=150.0, stop=140.0, target=None,
                       opened=up.index[-30], bars_held=29, highest=200.0)
    out = strat.manage(pos, up, Context(history={"SPY": down}.get))
    assert out is not None and out.exit and out.reason == "regime_off"
    # default: the traded symbol's own trend, as before
    assert RegimeETF(symbols=["UPRO"]).signals({"UPRO": down}, Context(history={"SPY": up}.get)) == []


def test_regime_etf_trail_can_be_switched_off():
    from auto_invest.strategies import param_meta
    from auto_invest.strategies.base import PositionView

    up = _month_start(bars(np.linspace(100, 200, 300)))
    pos = PositionView(symbol="SPY", strategy="regime_etf", qty=10, avg_price=150.0, stop=100.0, target=None,
                       opened=up.index[-30], bars_held=29, highest=200.0)
    assert RegimeETF(symbols=["SPY"]).manage(pos, up, Context()).new_stop is not None       # default: chandelier trail
    assert RegimeETF(symbols=["SPY"], trail_atr=None).manage(pos, up, Context()) is None     # off: hold until regime-off
    # the dashboard accepts "off" for the trail and a wide crash-breaker stop
    assert param_meta.validate("regime_etf", {"trail_atr": None, "stop_atr": 10.0}) == {"trail_atr": None, "stop_atr": 10.0}
