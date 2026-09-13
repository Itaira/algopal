import pytest
from fastapi.testclient import TestClient

from auto_invest.app import create_app
from auto_invest.broker.sim import SimBroker
from auto_invest.config import Settings
from auto_invest.data.fake_provider import FakeProvider
from auto_invest.store.repo import Repo


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr("auto_invest.data.universe.fetch_sp500", lambda: (_ for _ in ()).throw(RuntimeError("offline")))
    settings = Settings(_env_file=None, data_dir=tmp_path, broker="sim", data_provider="fake", auto_start=False)
    repo = Repo.from_path(":memory:")
    app = create_app(settings, repo=repo, provider=FakeProvider(seed=9), broker=SimBroker(repo))
    with TestClient(app) as c:
        yield c


def test_status_and_settings(client):
    r = client.get("/api/status")
    assert r.status_code == 200
    s = r.json()["status"]
    assert s["mode"] == "SIM" and s["equity"] == 100_000 and s["profile"]["name"] == "moderate"
    assert {a["name"] for a in s["agents"]} >= {"manager", "scanner", "research", "forecast", "rsi2_reversion"}
    st = client.get("/api/settings").json()
    assert st["sentiment_scorer"] == "rule" and st["live_allowed"] is False


def test_profile_update_roundtrip(client):
    r = client.put("/api/settings/profile", json={"name": "aggressive"})
    assert r.json()["risk_per_trade"] == 0.02
    r = client.put("/api/settings/profile", json={"risk_per_trade": 0.015})
    assert r.json()["name"] == "custom" and r.json()["risk_per_trade"] == 0.015
    assert client.get("/api/status").json()["status"]["profile"]["risk_per_trade"] == 0.015
    assert client.put("/api/settings/profile", json={"name": "yolo"}).status_code == 400
    assert client.put("/api/settings/profile", json={"risk_per_trade": 0.5}).status_code == 422


def test_allocations_and_agent_toggle(client):
    r = client.put("/api/settings/allocations", json={"allocations": {"rsi2_reversion": 0.4}})
    assert r.json()["rsi2_reversion"] == 0.4
    r = client.put("/api/agents/rsi2_reversion", json={"enabled": False})
    assert r.json()["state"] == "paused"
    assert client.post("/api/agents/rsi2_reversion/resume").status_code == 200
    assert client.post("/api/agents/nope/pause").status_code == 404
    strategies = client.get("/api/strategies").json()
    assert len(strategies) >= 8 and all("doc_ref" in s for s in strategies)


def test_kill_and_resume(client):
    r = client.post("/api/kill")
    assert r.json()["halted"] is True
    assert client.get("/api/status").json()["status"]["manual_halt"] is True
    assert client.post("/api/resume").json()["halted"] is False


def test_bars_forecast_news_backtests(client):
    r = client.get("/api/bars/SPY?limit=50")
    b = r.json()
    assert len(b["bars"]) == 50 and {"time", "open", "high", "low", "close"} <= set(b["bars"][0])
    assert client.get("/api/forecast/SPY").json()["garch"] is None
    assert client.get("/api/news").json() == []
    assert client.get("/api/backtests").json() == []
    assert client.get("/api/stats").json()["rsi2_reversion"]["trades"] == 0
    assert client.get("/api/health").json()["ok"] is True
    assert client.get("/").status_code == 200


def test_backtest_run_endpoint(client):
    r = client.post("/api/backtests/run", json={"strategy": "rsi2_reversion", "years": 2, "symbols": ["AAPL", "MSFT"]})
    assert r.status_code == 200 and "n_trades" in r.json()["rsi2_reversion"]
    assert len(client.get("/api/backtests").json()) == 1
    assert client.post("/api/backtests/run", json={"strategy": "nope"}).status_code == 400


def test_websocket(client):
    with client.websocket_connect("/ws") as ws:
        data = ws.receive_json()
        assert data["status"]["mode"] == "SIM"


def test_intraday_endpoint_and_1m_bars(client):
    d = client.get("/api/intraday").json()
    assert "agents" in d and "stream" in d and d["tick_seconds"] > 0
    b = client.get("/api/bars/SPY?interval=1m&limit=30").json()
    assert len(b["bars"]) == 30


def test_standby_pauses_all_bots_and_persists(client):
    r = client.post("/api/standby", json={"on": True})
    assert r.status_code == 200 and r.json() == {"standby": True, "open_positions": 0}
    s = client.get("/api/status").json()["status"]
    assert s["standby"] is True and s["manual_halt"] is False          # separate from the kill switch
    assert client.post("/api/agents/research/run").status_code == 409    # no manual runs while paused
    orch = client.app.state.orch
    assert all(a.hold() for a in orch.agents)
    assert orch.repo.get_setting("standby") is True                      # survives a restart
    assert client.post("/api/standby", json={"on": False}).json()["standby"] is False
    assert not any(a.hold() for a in orch.agents)
    assert client.post("/api/agents/research/run").status_code == 200
