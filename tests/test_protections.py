import pytest

from auto_invest.risk.protections import ProtectionConfig, Protections


def test_cooldown_blocks_reentry_for_n_bars():
    p = Protections(ProtectionConfig(cooldown_bars=3))
    p.on_close(10, "AAA", "trail", 0.01)
    assert not p.allowed("AAA", 11) and not p.allowed("AAA", 13) and p.allowed("AAA", 14)
    assert p.allowed("BBB", 11) and p.blocked["cooldown"] == 2


def test_stoploss_guard_per_symbol_and_global():
    p = Protections(ProtectionConfig(slg_limit=2, slg_lookback=20, slg_lock=10,
                                     slg_global_limit=3, slg_global_lookback=2, slg_global_lock=2))
    p.on_close(5, "AAA", "stop", -0.01)
    assert p.allowed("AAA", 6)                       # one stop is not enough
    p.on_close(15, "AAA", "stop", -0.01)
    assert not p.allowed("AAA", 20) and p.allowed("AAA", 26)
    p.on_close(40, "BBB", "stop", -0.01)
    p.on_close(40, "CCC", "stop", -0.01)
    p.on_close(41, "DDD", "stop", -0.01)             # 3 stops within 2 bars -> whole bot locked
    assert not p.allowed("ZZZ", 42) and p.allowed("ZZZ", 44)
    assert p.blocked["slguard"] == 1 and p.blocked["slguard_global"] == 1


def test_low_profit_symbol_lock_and_spec_parsing():
    p = Protections(ProtectionConfig.from_spec("lowprofit+cooldown,cooldown_bars=1"))
    assert p.cfg.lp_limit == 3 and p.cfg.cooldown_bars == 1
    for b, r in ((10, -0.02), (30, 0.01), (50, -0.01)):
        p.on_close(b, "AAA", "trail", r)
    assert not p.allowed("AAA", 80) and p.allowed("AAA", 111)
    assert not ProtectionConfig.from_spec("none").active
    with pytest.raises(ValueError):
        ProtectionConfig.from_spec("bogus")


def test_engine_respects_protections():
    import numpy as np
    import pandas as pd

    from auto_invest.backtest.engine import BacktestEngine
    from auto_invest.risk.profile import RiskProfile
    from auto_invest.strategies.base import Signal, Strategy, last_ts

    class Always(Strategy):                           # signals every bar with a stop the next bar will hit
        key, name, warmup_bars = "always", "Always", 2

        def signals(self, bars, ctx):
            return [Signal(self.key, s, last_ts(df), entry_price=float(df["close"].iloc[-1]),
                           stop=float(df["close"].iloc[-1]) * 0.999, target=None) for s, df in bars.items()]

    n = 40
    c = 100 + np.sin(np.arange(n))
    idx = pd.bdate_range("2024-01-01", periods=n, tz="UTC")
    df = pd.DataFrame({"open": c, "high": c + 1, "low": c - 2, "close": c, "volume": 1e6}, index=idx)
    prof = RiskProfile(name="t", risk_per_trade=0.01, max_position_pct=1.0)
    base = BacktestEngine(Always(), {"A": df}, prof).run()
    guarded = BacktestEngine(Always(), {"A": df}, prof,
                             protections=Protections(ProtectionConfig(slg_limit=2, slg_lookback=10, slg_lock=10))).run()
    assert len(guarded.trades) < len(base.trades)
