import pytest
from fastapi.testclient import TestClient

from auto_invest.agents.orchestrator import Orchestrator
from auto_invest.app import create_app
from auto_invest.broker.sim import SimBroker
from auto_invest.config import Settings
from auto_invest.data.fake_provider import FakeProvider
from auto_invest.store.repo import Repo


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.setattr("auto_invest.data.universe.fetch_sp500", lambda: (_ for _ in ()).throw(RuntimeError("offline")))
    settings = Settings(_env_file=None, data_dir=tmp_path, broker="sim", data_provider="fake", auto_start=False)
    repo = Repo.from_path(":memory:")
    app = create_app(settings, repo=repo, provider=FakeProvider(seed=9), broker=SimBroker(repo))
    with TestClient(app) as c:
        yield c, app, settings, repo


def test_strategy_detail_shape(ctx):
    c, *_ = ctx
    d = c.get("/api/strategies/rsi2_reversion").json()
    assert d["params"]["entry_rsi"] == 10.0 and d["defaults"]["entry_rsi"] == 10.0
    assert d["meta"]["entry_rsi"]["label"] and d["explain"]["buys_when"]
    assert any(o["type"] == "sma" for o in d["overlays"]) and d["evidence_note"]
    assert c.get("/api/strategies/nope").status_code == 404


def test_params_update_persist_and_reset(ctx):
    c, app, settings, repo = ctx
    r = c.put("/api/strategies/rsi2_reversion/params", json={"params": {"entry_rsi": 5, "sma_exit": "7"}})
    assert r.status_code == 200 and r.json()["params"]["entry_rsi"] == 5 and r.json()["params"]["sma_exit"] == 7
    assert app.state.orch.strategies["rsi2_reversion"].params["entry_rsi"] == 5
    assert app.state.orch.strategy_agents["rsi2_reversion"].strategy.params["sma_exit"] == 7
    assert r.json()["overrides"] == {"entry_rsi": 5, "sma_exit": 7}
    fresh = Orchestrator(settings, repo, FakeProvider(seed=9), SimBroker(repo))
    assert fresh.strategies["rsi2_reversion"].params["entry_rsi"] == 5
    bad = c.put("/api/strategies/rsi2_reversion/params", json={"params": {"entry_rsi": 99}})
    assert bad.status_code == 400 and "entry_rsi" in bad.json()["detail"]
    r = c.post("/api/strategies/rsi2_reversion/params/reset")
    assert r.json()["params"]["entry_rsi"] == 10.0 and r.json()["overrides"] == {}
    assert app.state.orch.strategies["rsi2_reversion"].params["entry_rsi"] == 10.0


def test_symbols_logs_signals_market(ctx):
    c, app, _, repo = ctx
    repo.set_watchlist([dict(symbol="AAPL", rank=1, score=1.0), dict(symbol="MSFT", rank=2, score=0.9)]) \
        if hasattr(repo, "set_watchlist") else None
    syms = c.get("/api/strategies/rsi2_reversion/symbols").json()
    assert isinstance(syms, list) and all({"symbol", "held", "last_signal"} <= set(s) for s in syms)
    repo.add_log("scanner", "hello", "INFO")
    repo.add_log("scanner", "boom", "ERROR")
    repo.add_log("research", "news", "INFO")
    logs = c.get("/api/logs", params={"agent": "scanner"}).json()
    assert {x["message"] for x in logs} == {"hello", "boom"}
    assert [x["message"] for x in c.get("/api/logs", params={"level": "ERROR"}).json()] == ["boom"]
    assert "id" in logs[0]
    repo.save_signal("rsi2_reversion", "AAPL", "2026-09-10", "long", 100.0, 95.0, None, 1.0)
    repo.save_signal("orb_v2", "MSFT", "2026-09-10", "long", 100.0, 99.0, None, 1.0)
    sig = c.get("/api/signals", params={"strategy": "orb_v2"}).json()
    assert [s["symbol"] for s in sig] == ["MSFT"]
    m = c.get("/api/status").json()["status"]["market"]
    assert set(m) >= {"open", "next_open", "minutes_to_close", "now_et"}


def test_agent_explain(ctx):
    c, *_ = ctx
    assert c.get("/api/agents/scanner/explain").json()["summary"]
    assert c.get("/api/agents/rsi2_reversion/explain").json()["buys_when"]
    assert c.get("/api/agents/ghost/explain").status_code == 404


def test_optimize_route_starts_job(ctx, monkeypatch):
    c, app, *_ = ctx
    started = {}

    async def fake_run(self, job_id, orch, symbols):
        started["id"] = job_id
        self.jobs[job_id]["status"] = "done"

    monkeypatch.setattr("auto_invest.backtest.optimize.OptimizerJobs._run", fake_run)
    monkeypatch.setattr("auto_invest.data.universe.load_universe", lambda d: [{"symbol": "AAA"}, {"symbol": "BBB"}])
    r = c.post("/api/strategies/rsi2_reversion/optimize", json={"mode": "quick"})
    assert r.status_code == 200, r.text
    job = r.json()
    assert job["total"] >= 2 and job["rows"][0]["params"]["entry_rsi"] == 10.0
    assert c.get(f"/api/optimize/{job['id']}").status_code == 200
    assert c.get("/api/strategies/rsi2_reversion/optimize/latest").json()["id"] == job["id"]


def test_backtest_summary_has_spark(ctx):
    c, app, _, repo = ctx
    repo.save_backtest("rsi2_reversion", {"metrics": {"sharpe": 1.0}, "equity": [[f"2024-01-{i:02d}", 100 + i] for i in range(1, 29)] * 3})
    row = next(r for r in c.get("/api/backtests", params={"summary": "true"}).json() if r["strategy"] == "rsi2_reversion")
    assert "equity" not in row and len(row["spark"]) == 48 and row["spark"][0] == 101
