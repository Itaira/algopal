import asyncio

import numpy as np
import pandas as pd
import pytest

from auto_invest.agents.orchestrator import Orchestrator
from auto_invest.backtest import optimize
from auto_invest.broker.sim import SimBroker
from auto_invest.config import Settings
from auto_invest.data.fake_provider import FakeProvider
from auto_invest.store.repo import Repo


def test_candidates_baseline_cap_and_seed():
    cur = {"entry_rsi": 10.0, "exit_rsi": 70.0, "disaster_atr": 3.0}
    c = optimize.candidates("rsi2_reversion", cur, cap=5)
    assert c[0] == {"disaster_atr": 3.0, "entry_rsi": 10.0, "exit_rsi": 70.0}
    assert len(c) == 5 and c[0] not in c[1:]
    assert c == optimize.candidates("rsi2_reversion", cur, cap=5)
    assert len(optimize.candidates("rsi2_reversion", cur, cap=100)) == 27


def test_split_metrics():
    idx = pd.bdate_range("2024-01-01", periods=100)
    eq = pd.Series(np.linspace(100_000, 110_000, 100), index=idx)
    trades = pd.DataFrame(dict(pnl=[100.0, -50.0, 200.0], closed=[idx[10], idx[50], idx[90]],
                               bars_held=[3, 3, 3], r_multiple=[1.0, -0.5, 2.0]))
    m = optimize.split_metrics(eq, trades, idx[70])
    assert m["is"]["trades"] == 2 and m["oos"]["trades"] == 1
    assert m["is"]["ret"] > 0 and m["oos"]["ret"] > 0
    assert m["oos"]["win_rate"] == 1.0


def _row(is_sh, oos_sh, n=50, err=None):
    return {"is": {"sharpe": is_sh, "trades": n}, "oos": {"sharpe": oos_sh}, "error": err}


def test_recommend_rules():
    assert optimize.recommend([_row(0.5, 0.3), _row(0.9, 0.4), _row(1.2, -0.1)])[0] == 1
    assert "weak" in optimize.recommend([_row(0.1, 0.3), _row(0.3, 0.4)])[1]
    # losing in-sample disqualifies a candidate even if it did better out of sample
    assert optimize.recommend([_row(-0.3, -0.1), _row(-0.2, 0.4)])[0] is None
    assert optimize.recommend([_row(0.5, 0.3), _row(0.9, 0.2)])[0] is None       # worse OOS than baseline
    assert optimize.recommend([_row(0.5, 0.3), _row(0.9, 0.5, n=5)])[0] is None  # too few trades
    idx, reason = optimize.recommend([_row(1.5, 0.6), _row(0.9, 0.7)])
    assert idx is None and "current settings" in reason.lower()


def test_job_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr("auto_invest.data.universe.fetch_sp500", lambda: (_ for _ in ()).throw(RuntimeError("offline")))
    settings = Settings(_env_file=None, data_dir=tmp_path, broker="sim", data_provider="fake", auto_start=False)
    repo = Repo.from_path(":memory:")
    orch = Orchestrator(settings, repo, FakeProvider(seed=3), SimBroker(repo))
    jobs = optimize.OptimizerJobs(repo)

    async def go():
        jid = jobs.start("donchian_breakout", "quick", orch, symbols=["AAA", "BBB", "CCC"], cap=3, workers=2)
        with pytest.raises(RuntimeError):
            jobs.start("donchian_breakout", "quick", orch, symbols=["AAA"], cap=2, workers=1)
        for _ in range(600):
            await asyncio.sleep(0.2)
            if jobs.get(jid)["status"] not in ("loading", "running"):
                break
        return jobs.get(jid)

    job = asyncio.run(go())
    assert job["status"] == "done", job.get("error")
    assert job["done"] == job["total"] == 3 and job["split_date"]
    assert all(r["is"] is not None and "rank" in r for r in job["rows"])
    assert repo.get_setting("optimize:donchian_breakout")["id"] == job["id"]
    assert orch.strategies["donchian_breakout"].params["entry_len"] == 20  # never applied automatically


def test_recommend_by_calmar():
    def row(is_sh, oos_sh, is_cal, oos_cal):
        return {"is": {"sharpe": is_sh, "calmar": is_cal, "trades": 50},
                "oos": {"sharpe": oos_sh, "calmar": oos_cal}, "error": None}

    rows = [row(0.5, 0.3, 0.4, 0.3), row(0.9, 0.4, 0.5, 0.35), row(0.6, 0.35, 1.2, 0.8)]
    assert optimize.recommend(rows)[0] == 1                       # Sharpe picks the higher Sharpe
    best, msg = optimize.recommend(rows, "calmar")
    assert best == 2 and "Calmar" in msg                          # Calmar picks the smaller drawdown per return
    rows[2]["oos"]["sharpe"] = -0.1                               # still needs a positive Sharpe in both halves
    assert optimize.recommend(rows, "calmar")[0] == 1


def test_segment_reports_calmar():
    import pandas as pd

    eq = pd.Series([100, 110, 99, 121], index=pd.bdate_range("2024-01-01", periods=4))
    seg = optimize._segment(eq, pd.DataFrame())
    assert seg["calmar"] is not None and seg["calmar"] > 0
