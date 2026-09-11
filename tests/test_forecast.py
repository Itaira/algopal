from auto_invest.data.fake_provider import FakeProvider
from auto_invest.forecast.garch import forecast_vol
from auto_invest.forecast.monte_carlo import fan


def test_garch_and_fan():
    df = FakeProvider(seed=2).get_daily(["SPY"], years=3)["SPY"]
    g = forecast_vol(df["close"], horizon=5)
    assert g["method"] == "garch11" and len(g["annualized"]) == 5 and all(v > 0 for v in g["annualized"])
    f = fan(df["close"], days=10, n_paths=200, seed=1)
    p = f["percentiles"]
    assert len(p["50"]) == 10 and p["5"][-1] <= p["50"][-1] <= p["95"][-1]
    assert 0 <= f["prob_up"] <= 1
    short = forecast_vol(df["close"].iloc[:50])
    assert short["method"].startswith("realized_fallback")
