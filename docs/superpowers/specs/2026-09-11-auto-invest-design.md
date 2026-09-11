# auto-invest — Design Spec

Date: 2026-09-11. Status: approved by user (chat), v1.

## 1. Goal

An agentic platform that trades US stocks automatically (short-term trading, not investing) using researched, well-documented systematic strategies, with hard risk limits so no agent can lose the fund, a manager agent orchestrating everything 24/7, and a control dashboard for monitoring and steering risk. Demo (paper) money only until the user explicitly switches to real money. The real-broker connection (Interactive Brokers) is built now and gated.

Decisions made with the user:
- Broker: **Interactive Brokers** (paper first). Market data from **yfinance** so nothing depends on IBKR data subscriptions.
- Horizon: **mixed swing + intraday**.
- News scoring: **Claude API** (model configurable, default `claude-opus-5`), automatic fallback to a rule-based scorer.
- Stack: **Python everything**. FastAPI + asyncio agents serving a plain HTML/JS dashboard. One process.

## 2. Non-goals (v1)

Options, crypto, shorting stocks, multi-user auth, cloud deployment, a polished dashboard design (explicitly deferred), point price forecasts as signals.

## 3. Architecture

```
run.py ─► auto_invest.app (FastAPI + lifespan)
            ├── Orchestrator (manager agent)      ── global risk, capital allocation, kill switch
            │     ├── ScannerAgent                ── universe → watchlist every 15 min
            │     ├── ResearchAgent               ── news ingest + Claude sentiment + earnings dates
            │     ├── ForecastAgent               ── GARCH vol + Monte Carlo fan (daily)
            │     └── StrategyAgent × N           ── one per strategy, own capital slice + stops
            ├── RiskEngine (library)              ── sizing, stops, circuit breakers
            ├── Broker (SimBroker | IBKRBroker)   ── orders, fills, positions
            ├── DataProvider (YFinanceProvider)   ── bars cache, quotes
            ├── Store (SQLite via SQLAlchemy)     ── everything persisted
            └── API (REST + WebSocket) + static dashboard
```

### 3.1 Execution layer

`Broker` protocol (`auto_invest/broker/base.py`):
- `connect()`, `disconnect()`, `is_connected`
- `get_account() -> Account(cash, equity, buying_power)`
- `get_positions() -> list[Position]`
- `submit_bracket(symbol, qty, side, entry_type, limit_price, stop_price, take_profit) -> Order`
- `submit_market(symbol, qty, side) -> Order`, `submit_stop(...)`
- `cancel(order_id)`, `get_open_orders()`, `get_order(order_id)`
- `mark_to_market(prices)` (Sim only; no-op for IBKR)

`SimBroker` (default): demo money (default $100,000), fills market orders at the next available price ± slippage (0.05%, configurable) plus commission ($0.005/share, min $1, IBKR-like). Stop/limit children are simulated against each new bar/quote. State persisted through the Store so restarts keep positions.

`IBKRBroker`: `ib_async` against TWS/IB Gateway. Config: `IBKR_HOST`, `IBKR_PORT` (7497 TWS paper / 4002 Gateway paper by default), `IBKR_CLIENT_ID`. Live requires `IBKR_LIVE=true` **and** `CONFIRM_REAL_MONEY=I_UNDERSTAND`; otherwise the adapter refuses to connect to a live port. Bracket orders use parent + stop + take-profit with OCA group, `transmit` flags set correctly.

`BROKER=sim|ibkr` selects the adapter.

### 3.2 Data layer

`DataProvider` protocol: `get_daily(symbols, years)`, `get_intraday(symbols, interval="5m", days)`, `get_quote(symbols)`, `get_news(symbol)`, `get_earnings_date(symbol)`.
`YFinanceProvider` implements it with a bar cache in SQLite (`bars` table keyed by symbol/interval/ts) and incremental refresh. Batched downloads; retries with backoff; failures never crash agents.

Universe: S&P 500 constituents fetched from Wikipedia (cached to `data/universe.json`, refreshed weekly) with a bundled fallback list of ~120 liquid names + ETFs (SPY, QQQ, IWM, DIA, XLK, XLF, XLE, XLV, XLY, XLI, XLP, XLU, XLB, XLRE, XLC, GLD, TLT).

### 3.3 Agents (asyncio tasks, each with heartbeat + status + log)

All agents subclass `BaseAgent(name, interval, run_once())`, with `start/stop/pause`, exponential backoff on errors, last-run/next-run timestamps, and a rolling log written to the Store.

- **Orchestrator (manager)**: owns the `RiskProfile` and `AgentConfig`s; allocates capital slices per strategy (weights from config); runs the global `CircuitBreaker` every minute (daily loss, drawdown from peak, max positions, sector concentration); on trip: pauses all strategy agents and optionally flattens intraday positions; publishes a `RegimeState` (risk-on/off from the Regime strategy) that other agents read; writes the equity curve snapshot every 5 min.
- **ScannerAgent** (every 15 min in market hours, hourly otherwise): ranks universe by liquidity (ADV), ATR%, 20/60/120-day momentum, RVOL; writes `watchlist` (top N, default 60).
- **ResearchAgent** (every 10 min): pulls news for watchlist + held symbols (yfinance news + Yahoo/Google RSS), dedupes by URL, scores new headlines in batches of 20 with Claude (structured JSON: score −1/0/+1, confidence, one-line reason), stores per-symbol sentiment with 3-day exponential decay; keeps earnings dates; exposes `sentiment(symbol)` and `veto(symbol)`.
- **ForecastAgent** (daily after close): GARCH(1,1) 10-day vol forecast per watchlist symbol and SPY; Monte Carlo fan (bootstrap, 1,000 paths, 30 days) for SPY and held symbols; stored for the dashboard. Labeled descriptive.
- **StrategyAgent** (one per strategy): loop = fetch bars → strategy.signals() → apply RiskEngine (regime gate, sentiment veto, sizing, stop/target) → submit brackets via Broker → manage open positions (trailing stops, time stops, signal exits). Each has its own **per-trade stop** on every order and a **per-agent drawdown cap** (default 10% of its slice) that pauses the agent.

### 3.4 Strategies (`auto_invest/strategies/`)

`Strategy` protocol: `name`, `timeframe` (`daily`|`5m`), `universe_filter()`, `signals(bars: dict[str, DataFrame]) -> list[Signal]`, `exit_rules(position, bars) -> Exit | None`, `params` (dataclass with research-backed defaults), `doc_ref` (section in docs/research.md).

v1 strategies with default capital weights:

| Key | Strategy | Weight | Timeframe |
|---|---|---|---|
| regime_etf | 200-SMA + 12-mo absolute momentum on SPY/QQQ; also emits regime flag | 20% | daily |
| xs_momentum | 12-1 cross-sectional momentum, top 20, inverse-vol, monthly | 20% | daily |
| rsi2_reversion | Connors RSI(2) < 10 above SMA200, exit SMA5/RSI>70/7 bars, ADX<30 | 15% | daily |
| donchian_breakout | 20/10 Donchian, rising-ATR filter, 2×ATR stop, chandelier | 10% | daily |
| ttm_squeeze | BB inside KC ≥ 6 bars, fire with momentum sign, 1.5×ATR stop | 5% | daily |
| candle_confluence | engulfing/hammer/morning star/inside bar + pullback + volume + support | 5% | daily |
| orb_stocks_in_play | 5-min ORB, top 20 RVOL, 1% risk, MOC exit | 15% | 5m |
| earnings_gap | gap > 5% on 3× volume, close in top 25% range, stop day low, ≤ 20 days | 10% | daily |

News sentiment is a filter on all of them (veto on strong negative; small tilt to sizing).

### 3.5 Risk engine (`auto_invest/risk/`)

- `RiskProfile`: `conservative | moderate | aggressive | custom` mapping to `risk_per_trade` (0.5/1/2%), `max_positions` (5/10/20), `daily_loss_limit` (2/3/5%), `drawdown_halve` (5/10/12%), `drawdown_halt` (8/15/20%), `max_position_pct` (5/7.5/10%), `max_sector_pct` (20/25/35%), `sentiment_veto` (on/on/off).
- `PositionSizer`: fixed-fractional `shares = floor(equity × risk / (entry − stop))`, capped by `max_position_pct` and by half-Kelly on the strategy's last 100 trades once ≥ 30 trades exist.
- `StopEngine`: initial stop = max(structure, k×ATR); chandelier trailing; time stop; breakeven move at +1R (configurable).
- `CircuitBreaker`: daily loss, drawdown-from-peak (halve → halt → hard off), losing streak cooldown, max positions, sector concentration, correlation check (60-day corr > 0.7 with ≥ 3 held). Returns `Decision(allowed, size_multiplier, reasons)`.
- Every order must carry a stop; the broker layer rejects entries without one.

### 3.6 Backtester (`auto_invest/backtest/`)

Vectorized daily engine: next-open execution, slippage + commission, bracket stops evaluated on bar high/low (conservative: stop before target when both hit), position sizing via the RiskEngine, equity curve, trade list, metrics (CAGR, Sharpe, Sortino, max DD, win rate, profit factor, expectancy, trades count), walk-forward splitter (3y/1y rolling), Monte Carlo of trade sequence. Intraday strategies backtest on the available 60 days of 5-min bars. `python -m auto_invest.backtest run --strategy rsi2_reversion` writes `reports/backtests/<strategy>.json` and the dashboard reads them.

### 3.7 Storage (`auto_invest/store/`)

SQLite (`data/auto_invest.db`), SQLAlchemy 2.x models: `bars`, `universe`, `watchlist`, `news`, `sentiment`, `signals`, `orders`, `fills`, `positions`, `equity_snapshots`, `agent_runs`, `agent_logs`, `settings`, `forecasts`, `backtests`.

### 3.8 API + dashboard (`auto_invest/api/`, `auto_invest/dashboard/`)

REST: `/api/status`, `/api/account`, `/api/positions`, `/api/orders`, `/api/trades`, `/api/equity`, `/api/agents`, `/api/agents/{name}/{start|pause|stop}`, `/api/strategies`, `/api/settings` (GET/PUT risk profile, allocations, sentiment model), `/api/kill` (POST flatten + halt), `/api/resume`, `/api/watchlist`, `/api/news`, `/api/forecast/{symbol}`, `/api/bars/{symbol}`, `/api/backtests`, `/api/backtests/run`.
WebSocket `/ws`: pushes status, equity, positions, agent logs every few seconds.

Dashboard (single `index.html` + `app.js` + `style.css`, lightweight-charts from CDN): header with mode badge (SIM / IBKR PAPER / IBKR LIVE), equity, day P&L, drawdown, kill switch; risk profile selector + sliders; agent cards (status, slice, P&L, last run, pause/resume); positions table with stops; candlestick chart with trade markers + selected symbol; news/sentiment feed; forecast fan chart; backtest results table; live log.

### 3.9 Configuration

`.env` (see `.env.example`): `BROKER`, `SIM_STARTING_CASH`, `IBKR_*`, `IBKR_LIVE`, `CONFIRM_REAL_MONEY`, `ANTHROPIC_API_KEY`, `SENTIMENT_MODEL`, `RISK_PROFILE`, `DATA_DIR`, `PORT`. Runtime-editable settings (risk profile, allocations) live in the `settings` table and override `.env` defaults.

### 3.10 Error handling

Agents never crash the process: each run is wrapped, errors logged to `agent_logs`, backoff doubles up to 15 min. Data failures return cached bars with a `stale` flag; strategies skip stale symbols. Broker disconnect: orchestrator pauses strategy agents, retries connect with backoff, resumes. Any exception in the risk path fails closed (no order).

### 3.11 Testing

pytest, TDD. Unit tests: indicators, each strategy's signals on synthetic bars, position sizer, stop engine, circuit breaker, SimBroker fills/brackets, backtester on a deterministic series, sentiment parsing and fallback, API endpoints (TestClient) and settings round-trip. Integration smoke: one orchestrator cycle end-to-end with a fake data provider and SimBroker.

## 4. Repository layout

```
auto_invest/
  __init__.py  config.py  app.py  logging.py
  broker/   base.py  sim.py  ibkr.py
  data/     base.py  yfinance_provider.py  universe.py  indicators.py  patterns.py
  agents/   base.py  orchestrator.py  scanner.py  research.py  forecast.py  strategy_agent.py
  strategies/  base.py  regime_etf.py  xs_momentum.py  rsi2_reversion.py  donchian_breakout.py
               ttm_squeeze.py  candle_confluence.py  orb_stocks_in_play.py  earnings_gap.py  registry.py
  risk/     profile.py  sizing.py  stops.py  circuit_breaker.py
  backtest/ engine.py  metrics.py  walk_forward.py  monte_carlo.py  __main__.py
  forecast/ garch.py  monte_carlo.py
  sentiment/ claude_scorer.py  rule_scorer.py
  store/    db.py  models.py  repo.py
  api/      routes.py  ws.py  schemas.py
  dashboard/ index.html  app.js  style.css
tests/
docs/  main.md  research.md  architecture.md  strategies.md  risk.md  broker.md  dashboard.md  runbook.md
run.py  pyproject.toml  .env.example  README.md
```

## 5. Milestones

1. Skeleton, config, store, data provider + indicators + patterns (tests).
2. Risk engine + SimBroker (tests).
3. Strategies + backtester + reports.
4. Agents + orchestrator + sentiment.
5. API + dashboard.
6. IBKR adapter (tested against a fake IB object; manual test needs Gateway).
7. Docs + runbook.
