"""Parameter optimizer behind the dashboard's Optimize button.

Method (shown to the user verbatim in the result notes):
- Candidates are combinations of each strategy's few `opt` parameters (param_meta), sampled down to a cap,
  plus the current settings as the baseline.
- Bars are loaded once. Each candidate is backtested once over the full history in a process pool.
- Metrics are computed separately for the first 70% of the period (in-sample) and the last 30%
  (out-of-sample). Entries only ever see past bars, so the out-of-sample part is honest.
- Ranking uses in-sample Sharpe only. The recommendation is the best in-sample candidate whose
  out-of-sample Sharpe is positive and at least the baseline's, with enough in-sample trades.
  Otherwise: keep the current settings.
The optimizer never changes live settings; applying a result is a separate user action.
"""
from __future__ import annotations

import asyncio
import itertools
import logging
import math
import os
import random
import time
import uuid
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime

import pandas as pd

from ..strategies import param_meta
from ..strategies.registry import get_strategy
from . import metrics

log = logging.getLogger("optimize")

MODES = {"quick": dict(symbols=30, cap=12), "thorough": dict(symbols=80, cap=24)}
IS_FRACTION = 0.7
MIN_IS_TRADES = 20
WEAK_SHARPE = 0.5


def _norm(v):
    return list(v) if isinstance(v, tuple) else v


def candidates(key: str, current: dict, cap: int, seed: int = 7) -> list[dict]:
    """Partial parameter dicts over the strategy's `opt` params. Index 0 is always the baseline."""
    meta = param_meta.meta_for(key)
    space = {n: m["opt"] for n, m in meta.items() if m.get("opt")}
    names = sorted(space)
    base = {n: _norm(current.get(n, meta[n]["default"])) for n in names}
    combos = [dict(zip(names, vals, strict=True)) for vals in itertools.product(*(space[n] for n in names))]
    combos = [c for c in combos if c != base]
    if len(combos) > cap - 1:
        combos = random.Random(seed).sample(combos, cap - 1)
    return [base, *combos]


def _clean(x):
    if isinstance(x, float) and not math.isfinite(x):
        return None
    return x


def _segment(eq: pd.Series, trades: pd.DataFrame, rf: pd.Series | None = None) -> dict:
    m = metrics.compute(eq, trades, rf=rf)
    dd = m.get("max_drawdown", 0.0) or 0.0
    calmar = (m.get("cagr", 0.0) or 0.0) / abs(dd) if dd < 0 else None     # annual return per unit of worst drawdown
    return dict(ret=_clean(m.get("total_return", 0.0)), sharpe=_clean(m.get("sharpe", 0.0)), calmar=_clean(calmar),
                max_dd=_clean(m.get("max_drawdown", 0.0)), trades=int(m.get("n_trades", 0)),
                win_rate=_clean(m.get("win_rate", 0.0)) if len(trades) else None,
                profit_factor=_clean(m.get("profit_factor")) if len(trades) else None)


def split_metrics(equity: pd.Series, trades: pd.DataFrame, split_ts, rf: pd.Series | None = None) -> dict:
    """In-sample (before split_ts) and out-of-sample metrics. Intraday equity is reduced to daily closes so
    Sharpe is annualized the same way for every strategy. Trades are assigned by their close time."""
    split_ts = pd.Timestamp(split_ts)
    eq = equity.dropna()
    if len(eq):
        eq = eq.groupby(pd.DatetimeIndex(eq.index).normalize()).last()
    if rf is not None and len(rf):
        rf = rf.groupby(pd.DatetimeIndex(rf.index).normalize()).sum()
    is_eq = eq[eq.index < split_ts]
    oos_eq = eq[eq.index >= split_ts]
    if len(is_eq):  # start the out-of-sample curve from the last in-sample value
        oos_eq = pd.concat([is_eq.iloc[-1:], oos_eq])
    if len(trades):
        closed = pd.to_datetime(trades["closed"])
        if getattr(closed.dt, "tz", None) is not None:
            closed = closed.dt.tz_localize(None)
        split_naive = split_ts.tz_localize(None) if split_ts.tzinfo else split_ts
        is_tr, oos_tr = trades[closed < split_naive], trades[closed >= split_naive]
    else:
        is_tr = oos_tr = trades
    return {"is": _segment(is_eq, is_tr, rf), "oos": _segment(oos_eq, oos_tr, rf)}


OBJECTIVES = {"sharpe": "Sharpe", "calmar": "Calmar"}


def _obj(seg: dict | None, objective: str) -> float:
    return ((seg or {}).get(objective) or 0.0) if seg else -1e9


def recommend(rows: list[dict], objective: str = "sharpe") -> tuple[int | None, str]:
    """rows[0] is the baseline. Returns (index to apply or None, plain-English reason). Every candidate must have
    a positive Sharpe in both halves; `objective` (Sharpe, or Calmar = annual return / max drawdown, freqtrade's
    CalmarHyperOptLoss idea) ranks the survivors in-sample and must not fall below the baseline out of sample."""
    if not rows or rows[0].get("error"):
        return None, "The current settings could not be backtested, so nothing can be compared."
    name = OBJECTIVES[objective]
    base_oos = _obj(rows[0]["oos"], objective)
    ok = [i for i, r in enumerate(rows) if not r.get("error") and r["is"]["trades"] >= MIN_IS_TRADES
          and (r["is"]["sharpe"] or 0.0) > 0
          and (r["oos"]["sharpe"] or 0.0) > 0 and _obj(r["oos"], objective) >= base_oos]
    if not ok:
        return None, ("No candidate was profitable in both halves: none had a positive Sharpe in-sample and out of "
                      f"sample, an out-of-sample {name} at least as good as the current settings, with {MIN_IS_TRADES}+ "
                      "in-sample trades. Keep the current settings.")
    best = max(ok, key=lambda i: _obj(rows[i]["is"], objective))
    if best == 0:
        return None, "Your current settings ranked best in-sample and held up out of sample. Keep them."
    r = rows[best]
    msg = (f"Best in-sample {name} ({_obj(r['is'], objective):.2f}) among candidates that also held up out of sample "
           f"(out-of-sample {name} {_obj(r['oos'], objective):.2f} vs {base_oos:.2f} for the current settings).")
    if (r["is"]["sharpe"] or 0.0) < WEAK_SHARPE:
        msg += (f" The in-sample Sharpe is below {WEAK_SHARPE}, so the evidence is weak: treat this as a small tilt, "
                "not proof, and watch it on paper before relying on it.")
    return best, msg


# ---------------- worker process ----------------
_W: dict = {}


def _init_worker(cfg: dict) -> None:
    _W.clear()
    _W.update(cfg)


def _run_candidate(key: str, params: dict) -> tuple[pd.Series, pd.DataFrame, pd.Series | None]:
    from .engine import BacktestEngine

    strat = get_strategy(key, **params)
    rep = BacktestEngine(strat, _W["bars"], _W["profile"], regime=_W["regime"], slippage=_W["slippage"],
                         commission=_W["commission"], min_commission=_W["min_commission"],
                         cash_yield=_W.get("cash_yield", 0.0)).run()
    return rep.equity, rep.trades, rep.rf


# ---------------- data preparation ----------------
def prepare(key: str, provider, symbols: list[str], years: int = 5, cash_yield: float = 0.0,
            cash_history: bool = False) -> dict:
    """Load bars once. Returns bars for trading, the regime series (daily only), the idle-cash rate schedule,
    interval and split date."""
    from ..data.fake_provider import FakeProvider
    from . import cash
    from .__main__ import regime_series

    strat = get_strategy(key)
    if strat.timeframe == "daily":
        bars = provider.get_daily(sorted(set(symbols) | {"SPY"}), years=years)
        interval = "1d"
    else:
        interval = "5m"
        bars = provider.get_intraday(sorted(set(symbols) | {"SPY"}), interval=interval, days=59)
    spy = bars.get("SPY")
    regime = regime_series(spy) if spy is not None and strat.timeframe == "daily" else None
    trade = {s: df for s, df in bars.items() if s in symbols and df is not None and len(df) > strat.warmup_bars}
    if not trade:
        raise ValueError("no symbols with enough history to backtest")
    idx = pd.DatetimeIndex(sorted(set().union(*[df.index for df in trade.values()])))
    start = idx[min(strat.warmup_bars, len(idx) - 1)]
    split = start + (idx[-1] - start) * IS_FRACTION
    rates = cash.cash_yield_for(provider, years, cash_yield,
                                history=cash_history and not isinstance(provider, FakeProvider))
    return dict(bars=trade, regime=regime, interval=interval, split=split, start=start, end=idx[-1], cash_yield=rates)


class OptimizerJobs:
    """One optimization at a time; results kept in memory and the latest per strategy saved to the repo."""

    def __init__(self, repo):
        self.repo = repo
        self.jobs: dict[str, dict] = {}
        self._tasks: dict[str, asyncio.Task] = {}

    def running(self) -> dict | None:
        return next((j for j in self.jobs.values() if j["status"] in ("loading", "running")), None)

    def get(self, job_id: str) -> dict | None:
        j = self.jobs.get(job_id)
        return None if j is None else {k: v for k, v in j.items() if not k.startswith("_")}

    def latest(self, key: str) -> dict | None:
        live = [j for j in self.jobs.values() if j["key"] == key]
        if live:
            return self.get(max(live, key=lambda j: j["created"])["id"])
        return self.repo.get_setting(f"optimize:{key}")

    def cancel(self, job_id: str) -> bool:
        j = self.jobs.get(job_id)
        if not j or j["status"] not in ("loading", "running"):
            return False
        j["_cancel"] = True
        return True

    def start(self, key: str, mode: str, orch, symbols: list[str] | None = None, cap: int | None = None,
              workers: int | None = None, objective: str = "sharpe") -> str:
        if self.running():
            raise RuntimeError("another optimization is already running")
        spec = MODES[mode]
        strat = orch.strategies[key]
        if symbols is None:
            from ..data.universe import load_universe, representative_sample

            uni = [u["symbol"] for u in load_universe(orch.settings.data_dir)]
            symbols = representative_sample(strat.universe(uni), spec["symbols"])
        cands = candidates(key, dict(strat.params), cap or spec["cap"])
        job_id = uuid.uuid4().hex[:10]
        notes = ["Each candidate is backtested once over the whole period; the first 70% of the dates is "
                 f"in-sample, the last 30% out-of-sample. Ranking uses in-sample {OBJECTIVES[objective]} only.",
                 "Costs included: slippage and per-share commission as configured.",
                 "Past results do not guarantee future results. Prefer settings that are good in both halves "
                 "over the single best in-sample number."]
        if strat.timeframe != "daily":
            notes.insert(0, "Intraday bots are optimized on about 59 days of 5-minute bars, the longest free "
                            "history. Treat the result as a hint, not proof.")
        job = dict(
            id=job_id, key=key, mode=mode, objective=objective, status="loading", created=datetime.now(UTC).isoformat(),
            finished=None, done=0, total=len(cands), eta_s=None, elapsed_s=0.0, symbols=len(symbols),
            varied=sorted(cands[0]), baseline=cands[0], rows=[dict(params=c, **{"is": None, "oos": None}) for c in cands],
            recommended=None, reason="", split_date=None, period=None, notes=notes, error=None,
            workers=workers or max(1, min(6, (os.cpu_count() or 2) - 2)))
        loop = asyncio.get_running_loop()  # must be called from the event loop (async route)
        self.jobs[job_id] = job
        self._tasks[job_id] = loop.create_task(self._run(job_id, orch, symbols))
        return job_id

    async def _run(self, job_id: str, orch, symbols: list[str]) -> None:
        job = self.jobs[job_id]
        key = job["key"]
        loop = asyncio.get_running_loop()
        t0 = time.monotonic()
        try:
            data = await loop.run_in_executor(None, prepare, key, orch.provider, symbols, 5,
                                              orch.settings.cash_yield, orch.settings.cash_yield_history)
            job.update(status="running", split_date=str(pd.Timestamp(data["split"]).date()),
                       period=[str(pd.Timestamp(data["start"]).date()), str(pd.Timestamp(data["end"]).date())])
            base = dict(orch.strategies[key].params)
            cfg = dict(bars=data["bars"], regime=data["regime"], profile=orch.profile,
                       slippage=orch.settings.slippage_pct, commission=orch.settings.commission_per_share,
                       min_commission=orch.settings.min_commission, cash_yield=data["cash_yield"])
            with ProcessPoolExecutor(max_workers=job["workers"], initializer=_init_worker, initargs=(cfg,)) as pool:
                futs = {}
                for i, row in enumerate(job["rows"]):
                    futs[loop.run_in_executor(pool, _run_candidate, key, {**base, **row["params"]})] = i
                pending = set(futs)
                while pending:
                    done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                    for f in done:
                        i = futs[f]
                        try:
                            eq, trades, rf = f.result()
                            job["rows"][i].update(split_metrics(eq, trades, data["split"], rf))
                        except Exception as e:  # noqa: BLE001
                            job["rows"][i]["error"] = str(e)[:300]
                        job["done"] += 1
                    elapsed = time.monotonic() - t0
                    job["elapsed_s"] = round(elapsed, 1)
                    job["eta_s"] = round(elapsed / job["done"] * (job["total"] - job["done"]), 1) if job["done"] else None
                    if job.get("_cancel"):
                        for f in pending:
                            f.cancel()
                        pool.shutdown(wait=False, cancel_futures=True)
                        job.update(status="cancelled", finished=datetime.now(UTC).isoformat())
                        return
            for r in job["rows"]:
                r.setdefault("error", None)
            order = sorted(range(len(job["rows"])),
                           key=lambda i: -_obj(job["rows"][i]["is"], job.get("objective", "sharpe")))
            for rank, i in enumerate(order, 1):
                job["rows"][i]["rank"] = rank
            job["recommended"], job["reason"] = recommend(job["rows"], job.get("objective", "sharpe"))
            job.update(status="done", finished=datetime.now(UTC).isoformat(), eta_s=0)
            self.repo.set_setting(f"optimize:{key}", self.get(job_id))
            orch.repo.add_log(key, f"optimization finished ({job['total']} candidates): {job['reason']}")
        except Exception as e:  # noqa: BLE001
            log.exception("optimization %s failed", job_id)
            job.update(status="error", error=str(e)[:500], finished=datetime.now(UTC).isoformat())
