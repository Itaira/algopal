import pytest

from auto_invest.strategies import explain, param_meta
from auto_invest.strategies.registry import all_strategies

KEYS = sorted(all_strategies())


@pytest.mark.parametrize("key", KEYS)
def test_every_param_has_meta(key):
    meta = param_meta.meta_for(key)
    assert set(meta) == set(all_strategies()[key].default_params())
    for name, m in meta.items():
        assert m["label"] and m["help"] and m["group"] in {"Entry", "Exit", "Risk", "Filters", "Timing"}, name
        assert m["kind"] in param_meta._KINDS, name


@pytest.mark.parametrize("key", KEYS)
def test_opt_values_are_valid(key):
    for name, m in param_meta.meta_for(key).items():
        for v in m.get("opt", []):
            assert param_meta.validate(key, {name: v})[name] == v


@pytest.mark.parametrize("key", KEYS)
def test_every_strategy_explained(key):
    e = explain.STRATEGIES[key]
    for field in ("summary", "risk", "edge", "fails_when", "holding"):
        assert e[field], field
    assert e["buys_when"] and e["sells_when"]
    assert all_strategies()[key].evidence in explain.EVIDENCE


def test_each_strategy_has_some_opt_params():
    for key in KEYS:
        assert sum(1 for m in param_meta.meta_for(key).values() if m.get("opt")) >= 2, key


def test_validate_coerces_and_rejects():
    assert param_meta.validate("rsi2_reversion", {"sma_exit": "7"}) == {"sma_exit": 7}
    assert param_meta.validate("vwap_pullback", {"lunch_skip": ["11:00", "13:00"]}) == {"lunch_skip": ("11:00", "13:00")}
    assert param_meta.validate("orb_v2", {"partial_at_r": None}) == {"partial_at_r": None}
    for bad in ({"nope": 1}, {"entry_rsi": 99}, {"sma_exit": 2.5}, {"entry_rsi": "abc"}):
        with pytest.raises(ValueError):
            param_meta.validate("rsi2_reversion", bad)
    with pytest.raises(ValueError):
        param_meta.validate("orb_v2", {"stop_mode": "wild"})
    with pytest.raises(ValueError):
        param_meta.validate("gap_fill", {"time_stop_et": "25:00"})


def test_overlays_follow_params():
    ov = explain.overlays("rsi2_reversion", {"sma_trend": 150, "sma_exit": 5, "rsi_len": 2, "entry_rsi": 10, "exit_rsi": 70})
    assert {"type": "sma", "length": 150, "label": "SMA 150"} in ov
    assert any(o["type"] == "rsi" and o["length"] == 2 for o in ov)
    assert explain.overlays("orb_v2", {})[0]["type"] == "vwap"


def test_agents_explained():
    for name in ("manager", "scanner", "research", "forecast", "stream", "intraday_scanner"):
        assert explain.AGENTS[name]["summary"] and explain.AGENTS[name]["does"]


@pytest.mark.parametrize("key", KEYS)
def test_explain_placeholders_are_params(key):
    import re

    e = explain.STRATEGIES[key]
    text = " ".join([e["summary"], e["risk"], *e["buys_when"], *e["sells_when"]])
    for name in re.findall(r"\{(\w+)\}", text):
        assert name in all_strategies()[key].default_params(), f"{key}: {{{name}}}"
