# auto-invest v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the v1 agentic paper-trading platform described in the spec: data + indicators, risk engine, SimBroker, 8 researched strategies with backtests, asyncio agents under an orchestrator, Claude news sentiment, FastAPI API + simple dashboard, gated IBKR adapter, docs.

**Architecture:** Single Python process. `Store` (SQLite) is the shared state; `DataProvider` feeds bars; `Strategy` objects are pure functions over bars; `RiskEngine` turns signals into sized, stop-protected orders; `Broker` executes; `BaseAgent` tasks loop under an `Orchestrator`; FastAPI exposes state and controls; a static dashboard consumes it.

**Tech Stack:** Python 3.13, uv, FastAPI, uvicorn, SQLAlchemy 2, pandas, numpy, pandas-ta, yfinance, arch, anthropic, ib_async, httpx, feedparser, pydantic-settings, pytest, pytest-asyncio, ruff.

**Spec:** `docs/superpowers/specs/2026-09-11-auto-invest-design.md`

## Global Constraints

- Paper money only by default. `BROKER=sim` default; IBKR live refuses unless `IBKR_LIVE=true` and `CONFIRM_REAL_MONEY=I_UNDERSTAND`.
- Every entry order carries a stop; brokers reject entries without one.
- Signals computed on bar t execute at open of t+1 (daily) / next bar (intraday). No lookahead.
- Costs in backtests: 0.05% slippage + $0.005/share per side; 0.03% slippage for SPY/QQQ.
- Risk profile defaults: conservative 0.5%/5/2%/8%, moderate 1%/10/3%/15%, aggressive 2%/20/5%/20% (risk per trade / max positions / daily loss / drawdown halt).
- Default sentiment model `claude-opus-5`; fallback rule scorer when no key.
- Agents never crash the process; risk path fails closed.
- Docs under `docs/` updated at the end of each milestone (`main.md` index + feature docs).

---

## Milestone 1 — Skeleton, config, store, data, indicators, patterns

### Task 1: Project skeleton and config

**Files:** `pyproject.toml`, `auto_invest/__init__.py`, `auto_invest/config.py`, `.env.example`, `run.py`, `tests/conftest.py`, `tests/test_config.py`

**Interfaces produced:** `Settings` (pydantic-settings) with fields: `broker: Literal["sim","ibkr"]="sim"`, `sim_starting_cash: float=100_000`, `ibkr_host="127.0.0.1"`, `ibkr_port=7497`, `ibkr_client_id=7`, `ibkr_live=False`, `confirm_real_money=""`, `anthropic_api_key: str|None`, `sentiment_model="claude-opus-5"`, `risk_profile="moderate"`, `data_dir=Path("data")`, `port=8000`, `universe_size=60`. Property `is_live_allowed -> bool` true only when both gates set. `get_settings()` cached.

- [ ] Test: `Settings(ibkr_live=True, confirm_real_money="")` → `is_live_allowed is False`; with `"I_UNDERSTAND"` → True; default broker `"sim"`.
- [ ] Implement, `uv sync`, run pytest, commit.

### Task 2: Store (SQLite models + repo)

**Files:** `auto_invest/store/db.py`, `auto_invest/store/models.py`, `auto_invest/store/repo.py`, `tests/test_store.py`

**Interfaces produced:** `init_db(path) -> Engine`; models `Bar(symbol, interval, ts, open, high, low, close, volume)`, `NewsItem(id, symbol, title, url, published, source, score, confidence, reason, scored_at)`, `Sentiment(symbol, ts, score)`, `Signal(id, strategy, symbol, ts, side, entry, stop, target, strength, meta_json)`, `Order(id, broker_id, strategy, symbol, side, qty, type, limit_price, stop_price, take_profit, status, created, filled_price, filled_at, parent_id)`, `Fill(...)`, `Position(symbol, strategy, qty, avg_price, stop, target, opened, highest, meta_json)`, `EquitySnapshot(ts, equity, cash, day_pnl, drawdown)`, `AgentRun(agent, started, finished, ok, message)`, `AgentLog(ts, agent, level, message)`, `Setting(key, value_json)`, `Forecast(symbol, ts, kind, payload_json)`, `BacktestResult(strategy, ts, payload_json)`. `Repo(engine)` with typed helpers: `upsert_bars(df, symbol, interval)`, `get_bars(symbol, interval, start=None) -> DataFrame`, `set_setting/get_setting`, `add_log`, `latest_logs(n)`, `add_equity_snapshot`, `equity_curve()`, `save_signal`, `save_order/update_order`, `open_positions()`, `upsert_position/close_position`, `save_news(items) -> new_count`, `unscored_news(limit)`, `set_news_score`, `sentiment_for(symbol, decay_days=3) -> float`, `save_forecast/get_forecast`, `save_backtest/get_backtests`.

- [ ] Tests: bars round-trip preserves index & columns; settings round-trip; sentiment decay math (score 1 today, −1 three days ago → weighted mean); positions open/close.
- [ ] Implement, run tests, commit.

### Task 3: Data provider, universe, indicators, candlestick patterns

**Files:** `auto_invest/data/base.py`, `auto_invest/data/yfinance_provider.py`, `auto_invest/data/universe.py`, `auto_invest/data/indicators.py`, `auto_invest/data/patterns.py`, `auto_invest/data/fake_provider.py` (deterministic synthetic bars for tests/offline), `tests/test_indicators.py`, `tests/test_patterns.py`, `tests/test_universe.py`, `tests/test_data_provider.py`

**Interfaces produced:**
- `DataProvider` protocol: `get_daily(symbols, years=5) -> dict[str, DataFrame]`, `get_intraday(symbols, interval="5m", days=30) -> dict[str, DataFrame]`, `get_quotes(symbols) -> dict[str, float]`, `get_news(symbol) -> list[dict(title,url,published,source)]`, `get_earnings_date(symbol) -> date|None`. DataFrames: DatetimeIndex (UTC), columns `open high low close volume`.
- `YFinanceProvider(repo)` caches bars in the store; `refresh(symbols, interval)` incremental.
- `FakeProvider(seed)` → geometric random walk with regime drift, includes SPY/QQQ.
- `universe.load_universe(data_dir) -> list[dict(symbol, sector)]`, `FALLBACK_UNIVERSE` list, `ETFS` list; Wikipedia fetch with caching, falls back silently.
- `indicators`: `sma, ema, rsi, atr, adx, bollinger, keltner, donchian, vwap, linreg_slope, rvol` (pure pandas, tested vs known values).
- `patterns`: `bullish_engulfing, bearish_engulfing, hammer, morning_star, evening_star, three_white_soldiers, doji, inside_bar` → boolean Series; `pattern_score(df) -> Series` in [-1,1].

- [ ] Tests: RSI(2) on a hand-made series equals expected; ATR on 3-bar example; engulfing detects the constructed bar and not others; inside bar; universe fallback when fetch fails (monkeypatch).
- [ ] Implement, run tests, commit.

## Milestone 2 — Risk engine + SimBroker

### Task 4: Risk profile, sizing, stops, circuit breaker

**Files:** `auto_invest/risk/profile.py`, `auto_invest/risk/sizing.py`, `auto_invest/risk/stops.py`, `auto_invest/risk/circuit_breaker.py`, `tests/test_risk.py`

**Interfaces produced:**
- `RiskProfile` dataclass (`name, risk_per_trade, max_positions, daily_loss_limit, drawdown_halve, drawdown_halt, max_position_pct, max_sector_pct, sentiment_veto, intraday_flatten_loss`), `PROFILES` dict, `RiskProfile.from_name(name)`, `to_dict/from_dict`.
- `size_position(equity, entry, stop, profile, kelly_fraction=None) -> int` (floor; 0 if stop ≥ entry; cap by max_position_pct; cap by half-Kelly if provided). `half_kelly(win_rate, avg_win, avg_loss) -> float` clipped [0, 1].
- `initial_stop(entry, atr, structure_low=None, k=2.0)`, `chandelier_stop(highest_high, atr, k=3.0)`, `update_trailing(position, bar, atr, k)`, `time_stop_hit(opened, now, max_bars)`, `breakeven_stop(entry, stop, price, r_multiple=1.0)`.
- `CircuitBreaker(profile)` with `evaluate(state: PortfolioState) -> Decision(allowed: bool, size_multiplier: float, reasons: list[str], halt: bool, flatten_intraday: bool)`, where `PortfolioState(equity, peak_equity, day_start_equity, open_positions: int, sector_exposure: dict[str,float], losing_streak: int, correlations: list[float])`.

- [ ] Tests: sizing example equity 100k, risk 1%, entry 100, stop 95 → 200 shares; capped by 5% → 50 shares if max_position_pct=0.05; daily loss −2.1% with limit 2% → not allowed; drawdown 11% with halve 10% → multiplier 0.5; drawdown 16% with halt 15% → halt; chandelier math; breakeven moves stop to entry after +1R.
- [ ] Implement, run tests, commit.

### Task 5: Broker protocol + SimBroker

**Files:** `auto_invest/broker/base.py`, `auto_invest/broker/sim.py`, `tests/test_sim_broker.py`

**Interfaces produced:** dataclasses `Account(cash, equity, buying_power)`, `BrokerPosition(symbol, qty, avg_price, market_price, unrealized_pnl)`, `OrderRequest(symbol, qty, side, order_type="market", limit_price=None, stop_price=None, take_profit=None, strategy="", tif="day")`, `BrokerOrder(id, request, status, filled_qty, filled_price, filled_at, children: list[str])`. `Broker` protocol as in spec. `SimBroker(repo, starting_cash, slippage_pct=0.0005, commission_per_share=0.005, min_commission=1.0)`: `set_prices(dict)`, `on_bar(symbol, bar)` evaluates stops/targets (stop wins if both hit), `submit_bracket` requires stop (raises `ValueError` otherwise), market fills at current price ± slippage, `flatten_all()`, `mark_to_market()`; persists positions/orders through repo; restore on init.

- [ ] Tests: buy 100 @100 with stop 95 tp 110: cash decreases by 100×100.05 + max(0.5,1); bar low 94 → stop fill at 95 (minus slippage), position closed; bar high 111 → tp fill; both hit in one bar → stop; entry without stop raises; restart restores positions.
- [ ] Implement, run tests, commit.

## Milestone 3 — Strategies + backtester

### Task 6: Strategy base + registry + backtester

**Files:** `auto_invest/strategies/base.py`, `auto_invest/strategies/registry.py`, `auto_invest/backtest/engine.py`, `auto_invest/backtest/metrics.py`, `auto_invest/backtest/walk_forward.py`, `auto_invest/backtest/monte_carlo.py`, `auto_invest/backtest/__main__.py`, `tests/test_backtest.py`

**Interfaces produced:**
- `Signal(strategy, symbol, ts, side="long", entry_type="market"|"stop", entry_price, stop, target, strength: float, hold_max_bars: int|None, meta: dict)`; `ExitInstruction(reason, price=None)`.
- `Strategy` ABC: `key`, `name`, `timeframe`, `doc_ref`, `default_weight`, `params: dict`, `warmup_bars`, `signals(bars: dict[str, DataFrame], context: Context) -> list[Signal]` (Context has `regime_on: bool`, `sentiment: Callable[[str], float]`, `earnings_within: Callable[[str,int], bool]`, `now`), `manage(position: PositionView, df: DataFrame) -> ExitInstruction|None`, `universe(symbols) -> list[str]`.
- `REGISTRY: dict[str, type[Strategy]]`, `get_strategy(key)`.
- `BacktestEngine(strategy, bars, profile, starting_cash=100_000, slippage=0.0005, commission=0.005).run() -> BacktestReport(equity: Series, trades: DataFrame, metrics: dict)`; walks bars day by day, calls `signals` with bars up to t, executes at t+1 open, brackets on high/low, `manage` each bar.
- `metrics.compute(equity, trades) -> dict(cagr, sharpe, sortino, max_drawdown, win_rate, profit_factor, expectancy, n_trades, avg_hold_bars)`.
- `walk_forward.split(index, train_years=3, test_years=1) -> list[(train_slice, test_slice)]`; `monte_carlo.trade_bootstrap(trade_returns, n=5000, seed) -> dict(p5_dd, p50_dd, p95_dd)`.
- CLI: `python -m auto_invest.backtest run --strategy KEY [--years 5] [--provider yf|fake]` → `reports/backtests/KEY.json` + saves to store.

- [ ] Tests: a toy strategy that buys once when close crosses above a level on a synthetic series yields exactly one trade with expected entry at next open and exit at stop; metrics on a known equity curve; walk_forward produces expected folds; monte_carlo returns ordered percentiles.
- [ ] Implement, run tests, commit.

### Task 7: The eight strategies (parallelizable, 3 groups)

**Files:** `auto_invest/strategies/{regime_etf,xs_momentum,rsi2_reversion,donchian_breakout,ttm_squeeze,candle_confluence,orb_stocks_in_play,earnings_gap}.py`, `tests/test_strategies.py`

Each strategy: parameters as a dataclass with research defaults (see `docs/research.md` section in `doc_ref`), pure `signals`, `manage` implementing its exits, registered in `registry.py`. Test each on synthetic bars constructed to trigger exactly one signal and on bars that must not trigger. Group A: regime_etf, xs_momentum, rsi2_reversion. Group B: donchian_breakout, ttm_squeeze, candle_confluence. Group C: orb_stocks_in_play (5m), earnings_gap.

- [ ] Tests + implement per group, run full suite, commit per group.

## Milestone 4 — Agents, orchestrator, sentiment

### Task 8: Sentiment scorers

**Files:** `auto_invest/sentiment/rule_scorer.py`, `auto_invest/sentiment/claude_scorer.py`, `auto_invest/sentiment/__init__.py`, `tests/test_sentiment.py`

**Interfaces produced:** `score_headlines(items: list[dict]) -> list[ScoredItem(id, score:int, confidence:float, reason:str)]` on both; `get_scorer(settings) -> Scorer` picks Claude when key present else rule. Claude scorer: batches of 20, structured JSON output, prompt caching on the system prompt, `max_tokens` sane, errors → rule fallback. Rule scorer: lexicon of positive/negative finance terms.

- [ ] Tests: rule scorer signs; Claude scorer with a fake client returns parsed scores; malformed response falls back.
- [ ] Implement, run tests, commit.

### Task 9: BaseAgent, Scanner, Research, Forecast, StrategyAgent, Orchestrator

**Files:** `auto_invest/agents/base.py`, `scanner.py`, `research.py`, `forecast.py`, `strategy_agent.py`, `orchestrator.py`, `auto_invest/forecast/garch.py`, `auto_invest/forecast/monte_carlo.py`, `tests/test_agents.py`, `tests/test_forecast.py`

**Interfaces produced:** `BaseAgent(name, interval_s, repo)`: `start/stop/pause/resume`, `status -> dict(name, state, last_run, next_run, runs, errors, last_error, interval)`, abstract `run_once()`, backoff on error (×2 up to 900s). `Orchestrator(settings, repo, provider, broker)`: builds agents from `registry` + allocations, `start_all/stop_all`, `kill(flatten=True)`, `resume()`, `set_profile(name|dict)`, `set_allocations(dict)`, `snapshot() -> dict` (equity, positions, agents, breaker decision, regime), `market_open() -> bool` (NYSE hours, weekdays, ET). `StrategyAgent` cycle as in spec; slices capital: `slice_equity = total_equity × weight`; own drawdown cap → pause. `ForecastAgent` uses `garch.forecast_vol(returns, horizon=10)` and `monte_carlo.fan(prices, days=30, n=1000)`.

- [ ] Tests (fake provider + SimBroker): scanner writes watchlist; research stores + scores news with the rule scorer; strategy agent submits a bracket when the strategy fires and refuses when the breaker halts; orchestrator kill flattens and pauses; regime off blocks longs; garch returns positive vol; fan percentiles ordered.
- [ ] Implement, run tests, commit.

## Milestone 5 — API + dashboard

### Task 10: FastAPI app, routes, websocket

**Files:** `auto_invest/app.py`, `auto_invest/api/routes.py`, `auto_invest/api/ws.py`, `auto_invest/api/schemas.py`, `tests/test_api.py`

Routes as in spec §3.8. Lifespan builds repo/provider/broker/orchestrator and starts agents unless `AUTO_START=false`. Static mount `/` → dashboard.

- [ ] Tests with TestClient + fake provider: status, settings PUT round-trip changes profile, kill endpoint halts, bars endpoint returns OHLC list.
- [ ] Implement, run tests, commit.

### Task 11: Dashboard

**Files:** `auto_invest/dashboard/index.html`, `app.js`, `style.css`

Sections as in spec §3.8; lightweight-charts v5 from jsdelivr; polling + WebSocket; controls call the API. Manual verification: run `python run.py`, open browser, check charts render and kill switch works.

- [ ] Implement, verify in browser, commit.

## Milestone 6 — IBKR adapter

### Task 12: IBKRBroker

**Files:** `auto_invest/broker/ibkr.py`, `tests/test_ibkr_broker.py`

`IBKRBroker(settings)` using `ib_async.IB`, `connectAsync`, live-port guard (`7496`/`4001` refused unless `is_live_allowed`), bracket = parent MKT/STP + STP child + LMT child with OCA + transmit flags, positions/account mapping, `get_open_orders`, `cancel`. Tested with a fake `IB` object injected.

- [ ] Tests: refuses live port without gates; bracket builds three orders with correct linkage; positions map.
- [ ] Implement, run tests, commit.

## Milestone 7 — Docs, runbook, smoke run

### Task 13: Docs + end-to-end smoke

**Files:** `docs/main.md`, `docs/architecture.md`, `docs/strategies.md`, `docs/risk.md`, `docs/broker.md`, `docs/dashboard.md`, `docs/runbook.md`, `README.md`

- [ ] Run backtests for all daily strategies on real yfinance data; save reports; summarize in `docs/strategies.md`.
- [ ] Start the app with `BROKER=sim`, verify agents run one cycle, dashboard loads.
- [ ] Write docs, commit.
