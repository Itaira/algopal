# Architecture

One Python process. Everything shares one SQLite store; agents are asyncio tasks supervised by the
orchestrator; the API and dashboard read the same state.

```
run.py ─► auto_invest.app.create_app()
   ├─ Settings (.env)                       auto_invest/config.py
   ├─ Repo (SQLite via SQLAlchemy)          auto_invest/store/
   ├─ DataProvider (yfinance | fake)        auto_invest/data/
   ├─ Broker (SimBroker | IBKRBroker)       auto_invest/broker/
   ├─ Orchestrator                          auto_invest/agents/orchestrator.py
   │    ├─ ManagerLoop (60s)   breaker, marks, regime, equity snapshots
   │    ├─ ScannerAgent (15m)  universe → watchlist
   │    ├─ ResearchAgent (10m) news → Claude/rule sentiment, earnings dates
   │    ├─ ForecastAgent (6h)  GARCH vol + Monte Carlo fan
   │    └─ StrategyAgent × 8   signals → risk pipeline → bracket orders → position management
   ├─ FastAPI routes (/api/*) + WebSocket (/ws)   auto_invest/api/
   └─ Dashboard (static HTML/JS)                  auto_invest/dashboard/
```

## Data flow for one trade

1. **Scanner** ranks the universe (S&P 500 + ETFs, cached from Wikipedia with a bundled fallback) by
   dollar volume, ATR%, 3-month momentum and relative volume → `watchlist` table.
2. **StrategyAgent** loads bars for the watchlist (daily: 2 years, completed bars only; 5-min: 20 days),
   calls `strategy.signals(bars, ctx)`. `ctx` carries the regime flag, sentiment lookup, earnings lookup,
   held symbols and how many new entries are allowed.
3. Each `Signal` goes through `try_enter`: not already held → circuit breaker decision (drawdown ladder,
   daily loss, max positions, sector cap, correlation, regime, manual halt) → news veto → sizing
   (`size_position`: fixed-fractional risk on total equity, capped by max position %, half-Kelly, the
   agent's capital slice, and the breaker's size multiplier) → `broker.submit_bracket(OrderRequest)`.
4. **Broker** fills (Sim: at price ± slippage + commission; IBKR: parent + OCA stop/target children) and
   persists the position with its stop.
5. **ManagerLoop** refreshes quotes every minute, pushes them into SimBroker (stops/targets evaluated),
   evaluates the breaker, writes equity snapshots.
6. **StrategyAgent.manage_positions** calls `strategy.manage(position, bars, ctx)` every cycle: trailing
   stops (chandelier), breakeven, time stops, signal exits, MOC for intraday.

## Timing rules

- Daily strategies see **completed** daily bars only (today's partial bar is dropped while the market
  is open). Default `DAILY_EXECUTION=next_open`: signals are computed after the close and executed at
  the next open. `immediate` executes at the current quote during market hours (demo-friendly).
- Intraday (5-min) strategies run every 60 s during market hours and flatten at 15:55 ET.
- Market hours: NYSE 9:30–16:00 ET, weekdays (holidays not modelled in v1).

## Agent supervision

`BaseAgent` wraps every `run_once()` in try/except, logs to `agent_logs`, records `agent_runs`, and
backs off exponentially (up to 15 min) on repeated errors. Agents expose `pause/resume/trigger`, and the
dashboard shows state, last run, last message and error counts. A failing agent never takes down the
process. The `/api/health` endpoint reports stale agents.

## Storage

SQLite (`data/auto_invest.db`, WAL). Tables: bars, universe, watchlist, news, signals, orders, positions,
equity_snapshots, agent_runs, agent_logs, settings, forecasts, backtests. Runtime settings (risk profile,
allocations, enabled agents, manual halt, SimBroker cash) live in `settings` and survive restarts.

## Error handling

- Data failures: cached bars are used; strategies skip symbols without enough history.
- Broker refusals (`MissingStopError`, insufficient cash) are logged as skips, never raised into agents.
- Any exception in the risk path results in no order (fail closed).
- The kill switch persists `manual_halt=true`; the platform restarts halted until the user resumes.

## Testing

`tests/` covers config gates, store, indicators (textbook RSI/ATR values), candlestick detectors, data
providers, risk engine, SimBroker fills/brackets/restarts, backtester semantics, every strategy (fire and
no-fire cases plus backtest smoke), sentiment (rule + fake Claude client + fallback), forecasting, agents
(scanner, research, strategy entry/manage, breaker, kill/resume, persistence), API and WebSocket, and the
IBKR adapter against a fake IB object. Run `uv run pytest -q`.
