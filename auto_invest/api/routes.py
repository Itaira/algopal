"""REST control API. Everything the dashboard shows or changes goes through here."""
from __future__ import annotations

import asyncio
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

from ..risk.profile import PROFILES
from .. import roadmap
from ..strategies import explain, param_meta
from ..strategies.registry import all_strategies
from .schemas import (AgentToggle, AllocationUpdate, BacktestRequest, OptimizeRequest, ParamsUpdate, ProfileUpdate,
                      RoadmapToggle, StandbyRequest)

router = APIRouter(prefix="/api")


def _orch(request: Request):
    return request.app.state.orch


def _repo(request: Request):
    return request.app.state.repo


def status_payload(app_state) -> dict:
    orch, repo = app_state.orch, app_state.repo
    snap = orch.snapshot()
    positions = []
    for p in repo.open_positions():
        px = orch.price(p["symbol"], p["avg_price"])
        positions.append(p | dict(price=px, unrealized=(px - p["avg_price"]) * p["qty"],
                                  unrealized_pct=(px / p["avg_price"] - 1) if p["avg_price"] else 0.0,
                                  notional=px * p["qty"]))
    return dict(status=snap, positions=positions, logs=repo.latest_logs(40),
                ts=datetime.now(UTC).isoformat())


@router.get("/status")
def get_status(request: Request):
    return status_payload(request.app.state)


@router.get("/account")
async def get_account(request: Request):
    broker = _orch(request).broker
    a = await broker.get_account()
    return dict(cash=a.cash, equity=a.equity, buying_power=a.buying_power, mode=a.mode,
                cash_interest=getattr(broker, "interest_earned", 0.0), cash_yield=getattr(broker, "cash_yield", 0.0))


@router.get("/positions")
def get_positions(request: Request):
    return status_payload(request.app.state)["positions"]


@router.get("/orders")
def get_orders(request: Request, status: str | None = None, n: int = 200):
    return _repo(request).orders(status=status, n=n)


@router.get("/trades")
def get_trades(request: Request, n: int = 300, strategy: str | None = None):
    rows = _repo(request).closed_positions(strategy=strategy, n=n)
    for r in rows:
        r["pnl_pct"] = (r["exit_price"] / r["avg_price"] - 1) if r.get("exit_price") and r["avg_price"] else None
    return rows


@router.get("/equity")
def get_equity(request: Request, limit: int = 3000):
    return _repo(request).equity_curve(limit=limit)


@router.get("/stats")
def get_stats(request: Request):
    """Per-strategy realized statistics from closed positions."""
    repo, orch = _repo(request), _orch(request)
    out = {}
    for key in list(all_strategies()):
        closed = repo.closed_positions(strategy=key, n=2000)
        pnls = [c["realized_pnl"] or 0.0 for c in closed]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p <= 0]
        openp = repo.open_positions(strategy=key)
        unreal = sum((orch.price(p["symbol"], p["avg_price"]) - p["avg_price"]) * p["qty"] for p in openp)
        out[key] = dict(trades=len(pnls), realized=sum(pnls), unrealized=unreal, open=len(openp),
                        win_rate=(len(wins) / len(pnls)) if pnls else None,
                        profit_factor=(sum(wins) / -sum(losses)) if losses and sum(losses) < 0 else None,
                        expectancy=(sum(pnls) / len(pnls)) if pnls else None,
                        weight=orch.allocations.get(key, 0.0))
    return out


@router.get("/agents")
def get_agents(request: Request):
    return _orch(request).snapshot()["agents"]


@router.post("/agents/{name}/{action}")
async def agent_action(name: str, action: str, request: Request):
    orch = _orch(request)
    agent = next((a for a in orch.agents if a.name == name), None)
    if agent is None:
        raise HTTPException(404, f"unknown agent {name}")
    if action == "pause":
        agent.pause("by user")
    elif action == "resume":
        agent.resume()
    elif action == "run":
        if orch.standby:
            raise HTTPException(409, "All bots are paused (standby). Wake them first.")
        agent.trigger()
    elif action == "enable":
        orch.set_agent_enabled(name, True)
    elif action == "disable":
        orch.set_agent_enabled(name, False)
    else:
        raise HTTPException(400, f"unknown action {action}")
    return agent.status()


@router.put("/agents/{name}")
def agent_toggle(name: str, body: AgentToggle, request: Request):
    orch = _orch(request)
    if name not in orch.strategy_agents:
        raise HTTPException(404, f"unknown strategy agent {name}")
    orch.set_agent_enabled(name, body.enabled)
    return orch.strategy_agents[name].status()


@router.get("/strategies")
def get_strategies(request: Request):
    orch = _orch(request)
    return [_jsonable(s.describe()) | {"weight": orch.allocations.get(k, 0.0), "enabled": orch.agent_enabled(k),
                                       "summary": explain.STRATEGIES.get(k, {}).get("summary", s.description)}
            for k, s in orch.strategies.items()]


@router.get("/explain/agents")
def get_agents_explain():
    """Plain-English descriptions of the support agents (scanner, research, ...)."""
    return explain.AGENTS


def _jsonable(v):
    if isinstance(v, tuple):
        return list(v)
    if isinstance(v, dict):
        return {k: _jsonable(x) for k, x in v.items()}
    return v


def strategy_detail(orch, key: str) -> dict:
    if key not in orch.strategies:
        raise HTTPException(404, f"unknown strategy {key}")
    s = orch.strategies[key]
    params = _jsonable(dict(s.params))
    return s.describe() | dict(params=params, defaults=_jsonable(s.default_params()), meta=param_meta.meta_for(key),
                               overrides=_jsonable(orch.strategy_overrides.get(key, {})),
                               explain=explain.STRATEGIES.get(key, {}), evidence_note=explain.EVIDENCE.get(s.evidence, ""),
                               overlays=explain.overlays(key, s.params), weight=orch.allocations.get(key, 0.0),
                               enabled=orch.agent_enabled(key))


@router.get("/strategies/{key}")
def get_strategy_detail(key: str, request: Request):
    return strategy_detail(_orch(request), key)


@router.put("/strategies/{key}/params")
def put_strategy_params(key: str, body: ParamsUpdate, request: Request):
    orch = _orch(request)
    if key not in orch.strategies:
        raise HTTPException(404, f"unknown strategy {key}")
    try:
        orch.set_strategy_params(key, body.params)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return strategy_detail(orch, key)


@router.post("/strategies/{key}/params/reset")
def reset_strategy_params(key: str, request: Request):
    orch = _orch(request)
    if key not in orch.strategies:
        raise HTTPException(404, f"unknown strategy {key}")
    orch.reset_strategy_params(key)
    return strategy_detail(orch, key)


@router.get("/strategies/{key}/symbols")
def get_strategy_symbols(key: str, request: Request):
    """What this bot is looking at right now: its candidate symbols plus anything it holds."""
    orch, repo = _orch(request), _repo(request)
    agent = orch.strategy_agents.get(key)
    if agent is None:
        raise HTTPException(404, f"unknown strategy {key}")
    held = {p["symbol"] for p in repo.open_positions(key)}
    last: dict[str, dict] = {}
    for sig in repo.recent_signals(n=400, strategy=key):
        last.setdefault(sig["symbol"], sig)
    return [dict(symbol=sym, held=sym in held, price=orch.prices.get(sym), last_signal=last.get(sym))
            for sym in agent.symbols()]


@router.post("/strategies/{key}/optimize")
async def start_optimize(key: str, body: OptimizeRequest, request: Request):
    orch = _orch(request)
    if key not in orch.strategies:
        raise HTTPException(404, f"unknown strategy {key}")
    try:
        job_id = request.app.state.optimizer.start(key, body.mode, orch, objective=body.objective)
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from None
    return request.app.state.optimizer.get(job_id)


@router.get("/strategies/{key}/optimize/latest")
def latest_optimize(key: str, request: Request):
    return request.app.state.optimizer.latest(key)


@router.get("/optimize/{job_id}")
def get_optimize(job_id: str, request: Request):
    job = request.app.state.optimizer.get(job_id)
    if job is None:
        raise HTTPException(404, "unknown optimization job")
    return job


@router.post("/optimize/{job_id}/cancel")
def cancel_optimize(job_id: str, request: Request):
    return dict(cancelled=request.app.state.optimizer.cancel(job_id))


@router.get("/agents/{name}/explain")
def get_agent_explain(name: str, request: Request):
    orch = _orch(request)
    if name in orch.strategies:
        return strategy_detail(orch, name)["explain"]
    if name in explain.AGENTS:
        return explain.AGENTS[name]
    raise HTTPException(404, f"unknown agent {name}")


@router.get("/logs")
def get_logs(request: Request, agent: str | None = None, level: str | None = None, n: int = 300):
    return _repo(request).latest_logs(n=max(1, min(n, 1000)), agent=agent, level=level)


@router.get("/settings")
def get_settings(request: Request):
    orch = _orch(request)
    return dict(profile=orch.profile.to_dict(), profiles={k: v.to_dict() for k, v in PROFILES.items()},
                allocations=orch.allocations, mode=orch.settings.mode_label, broker=orch.settings.broker,
                sentiment_model=orch.settings.sentiment_model,
                sentiment_scorer=getattr(orch.research.scorer, "name", "?"),
                daily_execution=orch.settings.daily_execution, data_provider=orch.settings.data_provider,
                live_allowed=orch.settings.is_live_allowed)


@router.put("/settings/profile")
def put_profile(body: ProfileUpdate, request: Request):
    orch = _orch(request)
    data = body.model_dump(exclude_none=True)
    if "name" in data and data["name"] not in PROFILES and data["name"] != "custom":
        raise HTTPException(400, f"unknown profile {data['name']}")
    if data.get("name") in PROFILES and len(data) == 1:
        prof = orch.set_profile(data["name"])
    else:
        merged = orch.profile.to_dict() | data
        if data.get("name") in PROFILES:
            merged = PROFILES[data["name"]].to_dict() | {k: v for k, v in data.items() if k != "name"}
        merged["name"] = data.get("name") or ("custom" if len(data) else orch.profile.name)
        if merged["name"] in PROFILES and any(merged[k] != PROFILES[merged["name"]].to_dict()[k] for k in data if k != "name"):
            merged["name"] = "custom"
        prof = orch.set_profile(merged)
    return prof.to_dict()


@router.put("/settings/allocations")
def put_allocations(body: AllocationUpdate, request: Request):
    return _orch(request).set_allocations(body.allocations)


@router.post("/kill")
async def kill(request: Request, flatten: bool = True):
    return await _orch(request).kill(flatten=flatten, reason="manual kill switch (dashboard)")


@router.post("/resume")
async def resume(request: Request):
    return await _orch(request).resume()


@router.post("/standby")
def standby(body: StandbyRequest, request: Request):
    """Pause (on=true) or wake (on=false) every agent: no market watching and no Claude news scoring while paused."""
    return _orch(request).set_standby(body.on)


@router.get("/watchlist")
def get_watchlist(request: Request):
    return _repo(request).get_watchlist()


@router.get("/news")
def get_news(request: Request, n: int = 60, symbol: str | None = None):
    return _repo(request).recent_news(n=n, symbol=symbol)


@router.get("/signals")
def get_signals(request: Request, n: int = 100, strategy: str | None = None):
    return _repo(request).recent_signals(n=n, strategy=strategy)


@router.get("/sentiment/{symbol}")
def get_sentiment(symbol: str, request: Request):
    orch = _orch(request)
    return dict(symbol=symbol, score=orch.sentiment(symbol), veto=orch.veto(symbol),
                negative_3d=_repo(request).negative_headlines(symbol, 3))


@router.get("/forecast/{symbol}")
def get_forecast(symbol: str, request: Request):
    repo = _repo(request)
    return dict(symbol=symbol, garch=repo.get_forecast(symbol, "garch"), fan=repo.get_forecast(symbol, "fan"),
                note="Descriptive, not predictive: volatility is forecastable, direction is not.")


@router.get("/bars/{symbol}")
def get_bars(symbol: str, request: Request, interval: str = "1d", limit: int = 400):
    orch = _orch(request)
    symbol = symbol.upper()
    if interval == "1d":
        df = orch.provider.get_daily([symbol], years=2).get(symbol)
    elif interval == "1m":
        df = orch.stream.get(symbol)
        if df is None or df.empty:
            df = orch.provider.get_intraday([symbol], interval="1m", days=3).get(symbol)
    else:
        df = orch.provider.get_intraday([symbol], interval=interval, days=10).get(symbol)
    if df is None or df.empty:
        raise HTTPException(404, f"no bars for {symbol}")
    df = df.tail(limit)
    bars = [dict(time=int(t.timestamp()), open=float(r.open), high=float(r.high), low=float(r.low),
                 close=float(r.close), volume=float(r.volume)) for t, r in df.iterrows()]
    repo = _repo(request)
    markers = []
    for p in repo.closed_positions(n=500) + repo.open_positions():
        if p["symbol"] != symbol:
            continue
        markers.append(dict(time=int(datetime.fromisoformat(p["opened"]).replace(tzinfo=UTC).timestamp()),
                            side="buy", price=p["avg_price"], strategy=p["strategy"]))
        if p.get("closed"):
            markers.append(dict(time=int(datetime.fromisoformat(p["closed"]).replace(tzinfo=UTC).timestamp()),
                                side="sell", price=p["exit_price"], strategy=p["strategy"], reason=p["exit_reason"]))
    pos = repo.open_positions_symbol(symbol)
    return dict(symbol=symbol, interval=interval, bars=bars, markers=markers,
                stop=pos[0]["stop"] if pos else None, target=pos[0]["target"] if pos else None)


@router.get("/intraday")
def get_intraday(request: Request):
    """Fast-layer status: stocks in play, today's trades per fast agent, day P&L, stream health."""
    repo, orch = _repo(request), _orch(request)
    wl = repo.get_setting("intraday_watchlist") or {}
    closed = repo.closed_positions_today()
    per_agent: dict[str, dict] = {}
    for key, strat in orch.strategies.items():
        if strat.timeframe != "1m":
            continue
        rows = [c for c in closed if c["strategy"] == key]
        openp = repo.open_positions(strategy=key)
        unreal = sum((orch.price(p["symbol"], p["avg_price"]) - p["avg_price"]) * p["qty"] for p in openp)
        pnl = [c["realized_pnl"] or 0.0 for c in rows]
        a = orch.strategy_agents.get(key)
        per_agent[key] = dict(trades_today=len(rows), open=len(openp), realized_today=sum(pnl), unrealized=unreal,
                              win_rate_today=(sum(1 for x in pnl if x > 0) / len(pnl)) if pnl else None,
                              day_blocked=bool(a and a.day_blocked), weight=orch.allocations.get(key, 0.0),
                              state=a.state if a else "n/a")
    return dict(watchlist=wl, agents=per_agent, trades_today=closed[:100],
                stream=dict(kind=type(orch.stream).__name__, symbols=sorted(orch.stream.subscribed),
                            last_update=orch.stream.last_update.isoformat() if orch.stream.last_update else None),
                tick_seconds=orch.settings.fast_tick_seconds, commission_per_share=orch.settings.commission_per_share)


def _json_safe(v):
    """Replace inf/NaN (e.g. a profit factor with no losing trades) with None: they are not valid JSON."""
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, dict):
        return {k: _json_safe(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_json_safe(x) for x in v]
    return v


@router.get("/backtests")
def get_backtests(request: Request, summary: bool = False):
    rows = _repo(request).get_backtests()
    if summary:
        rows = [{k: v for k, v in r.items() if k not in ("equity", "trades", "benchmark_equity")}
                | {"spark": _spark(r.get("equity") or [])} for r in rows]
    return _json_safe(rows)


def _spark(equity: list, points: int = 48) -> list[float]:
    """Downsampled equity values for a sparkline (first and last point always kept)."""
    vals = [float(v) for _, v in equity]
    if len(vals) <= points:
        return vals
    step = (len(vals) - 1) / (points - 1)
    return [vals[round(i * step)] for i in range(points)]


@router.get("/backtests/{name}")
def get_backtest(name: str, request: Request):
    row = next((r for r in _repo(request).get_backtests() if r["strategy"] == name), None)
    if row is None:
        raise HTTPException(404, f"no backtest for {name}")
    return _json_safe(row)


@router.post("/backtests/run")
async def run_backtest(body: BacktestRequest, request: Request):
    from ..backtest.__main__ import run_one

    orch, repo = _orch(request), _repo(request)
    keys = list(all_strategies()) if body.strategy == "all" else [body.strategy]
    if any(k not in all_strategies() for k in keys):
        raise HTTPException(400, f"unknown strategy {body.strategy}")
    out_dir = Path(orch.settings.data_dir) / "backtests"
    loop = asyncio.get_event_loop()
    results = {}
    for k in keys:
        try:
            payload = await loop.run_in_executor(None, run_one, k, orch.provider, repo, body.years, body.symbols,
                                                 orch.profile, out_dir)
            results[k] = payload["metrics"]
        except Exception as e:  # noqa: BLE001
            results[k] = {"error": str(e)}
    return _json_safe(results)


@router.get("/watchdog")
def get_watchdog(request: Request):
    """Behaviour watchdog (anomaly detection) for every bot: risk, level, reasons, model, history."""
    wd = _orch(request).watchdog
    return dict(results=wd.results, last_run=wd.last_run_at, interval=wd.interval_s,
                auto_pause=_orch(request).settings.watchdog_auto_pause,
                levels=dict(watch=0.3, alert=0.75, critical=0.9))


@router.get("/watchdog/{key}")
def get_watchdog_bot(key: str, request: Request):
    orch = _orch(request)
    if key not in orch.strategies:
        raise HTTPException(404, f"unknown strategy {key}")
    backtests = {b["strategy"]: b for b in _repo(request).get_backtests()}
    rep = orch.watchdog.check(key, backtests.get(key))
    orch.watchdog.results[key] = rep
    return rep


@router.get("/roadmap")
def get_roadmap():
    """The profitability checklist parsed from docs/profitability-roadmap.md (the file is the source of truth)."""
    if not roadmap.ROADMAP_PATH.exists():
        raise HTTPException(404, "docs/profitability-roadmap.md not found")
    return roadmap.parse(roadmap.ROADMAP_PATH)


@router.put("/roadmap/{item_id}")
def put_roadmap_item(item_id: str, body: RoadmapToggle):
    """Tick or untick one checklist item; writes the change back into the markdown file."""
    try:
        return roadmap.set_done(item_id, body.done, roadmap.ROADMAP_PATH)
    except KeyError:
        raise HTTPException(404, f"unknown roadmap item {item_id}") from None


@router.get("/health")
def health(request: Request):
    orch = _orch(request)
    stale = [a.name for a in orch.agents
             if a.state == "running" and a.last_ok and datetime.now(UTC).replace(tzinfo=None) - a.last_ok
             > timedelta(seconds=max(a.interval_s * 3, 600))]
    return dict(ok=not stale, stale_agents=stale, broker_connected=orch.broker.is_connected)
