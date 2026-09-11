from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from auto_invest.store.repo import Repo


def make_repo():
    return Repo.from_path(":memory:")


def test_bars_roundtrip():
    repo = make_repo()
    idx = pd.date_range("2024-01-01", periods=5, freq="D", tz="UTC")
    df = pd.DataFrame({"open": np.arange(5.0), "high": np.arange(5.0) + 1, "low": np.arange(5.0) - 1,
                       "close": np.arange(5.0) + 0.5, "volume": 1000.0}, index=idx)
    assert repo.upsert_bars(df, "AAA", "1d") == 5
    assert repo.upsert_bars(df, "AAA", "1d") == 5  # idempotent upsert
    out = repo.get_bars("AAA", "1d")
    assert list(out.columns) == ["open", "high", "low", "close", "volume"]
    assert len(out) == 5 and out.index.tz is not None
    assert out["close"].iloc[-1] == 4.5
    assert repo.get_bars("AAA", "1d", limit=2).shape[0] == 2
    assert repo.get_bars("ZZZ", "1d").empty


def test_settings_roundtrip():
    repo = make_repo()
    repo.set_setting("risk", {"name": "aggressive", "x": 1.5})
    assert repo.get_setting("risk") == {"name": "aggressive", "x": 1.5}
    assert repo.get_setting("missing", 42) == 42


def test_sentiment_decay_and_veto():
    repo = make_repo()
    now = datetime(2025, 1, 10, 12)
    repo.save_news([
        {"symbol": "AAA", "title": "good", "url": "u1", "published": now},
        {"symbol": "AAA", "title": "bad", "url": "u2", "published": now - timedelta(days=3)},
        {"symbol": "AAA", "title": "bad2", "url": "u3", "published": now - timedelta(days=1)},
    ])
    ids = {n["url"]: n["id"] for n in repo.unscored_news()}
    repo.set_news_score(ids["u1"], 1, 1.0, "", "rule")
    repo.set_news_score(ids["u2"], -1, 1.0, "", "rule")
    s = repo.sentiment_for("AAA", decay_days=3, now=now)
    # weights: 1.0 for today, e^-1 for 3 days old -> (1 - 0.3679) / 1.3679
    assert abs(s - (1 - np.exp(-1)) / (1 + np.exp(-1))) < 1e-6
    assert repo.unscored_news()[0]["url"] == "u3"
    repo.set_news_score(ids["u3"], -1, 0.9, "", "rule")
    assert repo.negative_headlines("AAA", days=3, now=now) == 2


def test_positions_open_close():
    repo = make_repo()
    repo.upsert_position("AAA", "s1", 10, 100.0, 95.0, 110.0)
    assert len(repo.open_positions()) == 1
    repo.upsert_position("AAA", "s1", 10, 100.0, 98.0, 110.0)  # update stop, still one row
    assert repo.open_positions()[0]["stop"] == 98.0
    pnl = repo.close_position("AAA", "s1", 105.0, "target")
    assert pnl == 50.0 and repo.open_positions() == []
    assert repo.closed_positions()[0]["exit_reason"] == "target"


def test_orders_and_equity():
    repo = make_repo()
    oid = repo.save_order(strategy="s1", symbol="AAA", side="buy", qty=5, order_type="market")
    repo.update_order(oid, status="filled", filled_qty=5, filled_price=10.0)
    assert repo.orders(status="filled")[0]["id"] == oid
    repo.add_equity_snapshot(100_000, 50_000, 0, 0)
    repo.add_equity_snapshot(101_000, 50_000, 1000, 0)
    assert repo.peak_equity() == 101_000
    assert len(repo.equity_curve()) == 2
