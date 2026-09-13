from auto_invest import roadmap

DOC = """# Plan

Intro line one.
Intro line two.

**Success criteria (portfolio):** Sharpe >= 0.8,
max drawdown <= 15%.

## Phase 0 — Measure

- [ ] **Fix universe.** First 80 names only.
  Re-run everything.
- [x] **Cash interest.** Pays 0%.

## Phase 1 — Stop losses

Short note for the phase.

- [ ] **Normalize capital.** 123% today.

Footer text.
"""


def test_parse_and_toggle(tmp_path):
    p = tmp_path / "r.md"
    p.write_text(DOC)
    d = roadmap.parse(p)
    assert d["title"] == "Plan" and d["intro"] == "Intro line one. Intro line two."
    assert d["criteria"] == "Sharpe >= 0.8, max drawdown <= 15%."
    assert [ph["title"] for ph in d["phases"]] == ["Measure", "Stop losses"]
    assert d["phases"][1]["note"] == "Short note for the phase."
    first = d["phases"][0]["items"][0]
    assert first["title"] == "Fix universe" and first["text"] == "First 80 names only. Re-run everything." and not first["done"]
    assert d["done"] == 1 and d["total"] == 3 and d["next"]["title"] == "Fix universe"
    assert d["footer"] == "Footer text."
    d2 = roadmap.set_done(first["id"], True, p)
    assert d2["done"] == 2 and "- [x] **Fix universe.**" in p.read_text()
    roadmap.set_done(first["id"], False, p)
    assert "- [ ] **Fix universe.**" in p.read_text()


def test_real_roadmap_parses():
    d = roadmap.parse()
    assert d["total"] >= 20 and len(d["phases"]) >= 6 and d["criteria"]


def test_routes(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from auto_invest.app import create_app
    from auto_invest.broker.sim import SimBroker
    from auto_invest.config import Settings
    from auto_invest.data.fake_provider import FakeProvider
    from auto_invest.store.repo import Repo

    p = tmp_path / "r.md"
    p.write_text(DOC)
    monkeypatch.setattr(roadmap, "ROADMAP_PATH", p)
    monkeypatch.setattr("auto_invest.data.universe.fetch_sp500", lambda: (_ for _ in ()).throw(RuntimeError("offline")))
    repo = Repo.from_path(":memory:")
    app = create_app(Settings(_env_file=None, data_dir=tmp_path, broker="sim", data_provider="fake", auto_start=False),
                     repo=repo, provider=FakeProvider(seed=1), broker=SimBroker(repo))
    with TestClient(app) as c:
        d = c.get("/api/roadmap").json()
        item = d["phases"][1]["items"][0]["id"]
        r = c.put(f"/api/roadmap/{item}", json={"done": True})
        assert r.status_code == 200 and r.json()["done"] == 2
        assert "- [x] **Normalize capital.**" in p.read_text()
        assert c.put("/api/roadmap/nope", json={"done": True}).status_code == 404
