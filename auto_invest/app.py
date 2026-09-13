"""FastAPI application factory: wires settings, store, data provider, broker, orchestrator, API and dashboard."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .agents.orchestrator import Orchestrator
from .api.routes import router, status_payload
from .api.ws import Hub, serve
from .backtest.optimize import OptimizerJobs
from .config import Settings, get_settings
from .data.fake_provider import FakeProvider
from .store.repo import Repo

DASHBOARD_DIR = Path(__file__).parent / "dashboard"


def build_broker(settings: Settings, repo: Repo):
    if settings.broker == "ibkr":
        from .broker.ibkr import IBKRBroker

        return IBKRBroker(settings, repo)
    from .broker.sim import SimBroker

    return SimBroker(repo, starting_cash=settings.sim_starting_cash, slippage_pct=settings.slippage_pct,
                     commission_per_share=settings.commission_per_share, min_commission=settings.min_commission,
                     cash_yield=settings.cash_yield)


def build_provider(settings: Settings, repo: Repo):
    if settings.data_provider == "fake":
        return FakeProvider()
    from .data.yfinance_provider import YFinanceProvider

    return YFinanceProvider(repo)


def create_app(settings: Settings | None = None, repo: Repo | None = None, provider=None, broker=None,
               scorer=None) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    repo = repo or Repo.from_path(settings.db_path)
    provider = provider or build_provider(settings, repo)
    broker = broker or build_broker(settings, repo)
    orch = Orchestrator(settings, repo, provider, broker, scorer=scorer)
    hub = Hub()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.auto_start:
            await orch.start_all()
        hub.start(lambda: status_payload(app.state))
        yield
        await hub.stop()
        await orch.stop_all()

    app = FastAPI(title="KINETIC Bots", version="0.1.0", lifespan=lifespan)
    app.state.settings, app.state.repo, app.state.orch, app.state.hub = settings, repo, orch, hub
    app.state.optimizer = OptimizerJobs(repo)
    app.include_router(router)

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        await serve(ws, hub, lambda: status_payload(app.state))

    @app.get("/", include_in_schema=False)
    def index():
        # never cache the page itself: it names the current hashed bundles
        return FileResponse(DASHBOARD_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    # Built React app (web/ -> vite build). Hashed files live under /assets.
    assets = DASHBOARD_DIR / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    app.mount("/assets", StaticFiles(directory=assets), name="assets")
    return app
