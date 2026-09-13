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
   │    ├─ StreamAgent (5s)    1-minute bar stream → SimBroker marks, buy-stop fills, stale-entry cancels
   │    ├─ IntradayScanner     9:35–10:30 ET "stocks in play" (RVOL, gap/ATR, catalyst) → intraday watchlist
   │    ├─ StrategyAgent × 8   swing (daily) + 5-min: signals → risk pipeline → brackets → management
   │    └─ StrategyAgent × 6   fast (1-minute): wake every 5 s, act on each completed bar, fast exits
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
   stops (chandelier, from the highest high since the entry bar), breakeven, time stops, signal exits, MOC for
   intraday. A daily bot's exit decided outside market hours is queued and executes at the next open, as in the
   backtester.

## Fast intraday layer (v2)

- `BarStream` (`data/stream.py`) keeps rolling 1-minute bars. `PollingStream` polls yfinance 1-minute data
  (about a minute of delay, 7 days of history) and is the default with the SimBroker; `IBKRStream` aggregates
  ib_async 5-second real-time bars and warms up from IBKR 1-minute history when `BROKER=ibkr`
  (`STREAM=auto|polling|ibkr`).
- Fast strategy agents (`timeframe == "1m"`) run every `FAST_TICK_SECONDS`. They only compute signals for
  symbols with a newly completed bar (per-agent marks), manage positions every tick, and enforce per-agent
  caps: `fast_max_positions`, `fast_max_day_trades`, `fast_daily_loss` (entries paused for the session).
- Fast exits (`risk/fast_exits.py`) are declared on the `Signal` and stored with the position
  (`meta.exit_plan`): partial at +R with breakeven, chandelier trail on 1-minute ATR, no-progress time stop,
  max-hold time stop. The same function drives the backtester and the live agent; partial exits go through
  `broker.submit_exit(symbol, qty)` (SimBroker and IBKR both reduce the position and resize the bracket).
- All fast positions carry `exit_at_close` and are flattened at 15:55 ET; buy-stop entries are cancelled
  after their `entry_valid_bars` or at 15:30.

## Timing rules

- Daily strategies see **completed** daily bars only (today's partial bar is dropped while the market
  is open), exactly the last 504 of them, the backtester's window. Default `DAILY_EXECUTION=next_open`: signals are computed after the close and executed at
  the next open. `immediate` executes at the current quote during market hours (demo-friendly).
- Intraday (5-min) strategies run every 60 s during market hours and flatten 5 minutes before the close
  (15:55 ET, 12:55 on early-close days); fast agents stop new entries 15 minutes before the close and working
  buy-stops are cancelled 30 minutes before it.
- Market hours come from the NYSE exchange calendar (`auto_invest/market_calendar.py`, backed by
  `exchange_calendars` XNYS): exchange holidays have no session (no signals, no "after the close" run, the next
  open skips them) and early closes end at 13:00 ET. The dashboard clock shows `holiday` / `early_close` flags.
- Intraday backtests keep only bars inside regular sessions (holidays and bars after an early close are
  dropped) and flatten `exit_at_close` positions on the last bar before the calendar close.
- Time comes from `auto_invest/clock.py` (`clock.now()`); tests and the replay harness freeze it to run the
  real agents at a historical moment.

## Agent supervision

`BaseAgent` wraps every `run_once()` in try/except, logs to `agent_logs`, records `agent_runs`, and
backs off exponentially (up to 15 min) on repeated errors. Agents expose `pause/resume/trigger`, and the
dashboard shows state, last run, last message and error counts. A failing agent never takes down the
process. The `/api/health` endpoint reports stale agents.

## Storage

SQLite (`data/auto_invest.db`, WAL). Tables: bars, universe, watchlist, news, signals, orders, positions,
equity_snapshots, agent_runs, agent_logs, settings, forecasts, backtests. Runtime settings (risk profile,
allocations, enabled agents, manual halt, SimBroker cash) live in `settings` and survive restarts.

## Backtest engine speed

Strategies read indicators through `strategies/features.py` (`F.last(df, "atr", 14)`). Live that computes on the
agent's window as before; in a backtest the engine binds each 504-bar window it hands out to the symbol's
`SymbolFeatures`, which computes every indicator once over the whole history and answers by position. The engine
also looks bars up by position (numpy arrays, dicts) instead of pandas `loc`/`asof`. `BacktestEngine(...,
precompute=False)` keeps the old recompute-every-window path as the reference: `tests/test_features.py` requires
identical trades and equity for every daily bot. On the fixed 80-stock sample (5 years, anomaly scanner 6), one
process, 2026-09-13: identical trades and equity for all 8 daily bots, 920 s → 37 s in total.

| Bot | Before | After |
|---|---|---|
| candle_confluence | 530 s | 4.4 s |
| anomaly_scanner (anomaly detection scoring dominates) | 115 s | 19.6 s |
| ttm_squeeze | 109 s | 2.3 s |
| rsi2_reversion | 90 s | 2.9 s |
| donchian_breakout | 62 s | 1.8 s |
| xs_momentum | 8.1 s | 1.7 s |
| earnings_gap | 4.8 s | 4.0 s |
| regime_etf | 1.8 s | 0.1 s |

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
IBKR adapter against a fake IB object, and backtest-vs-live parity: the live agent replayed through the
SimBroker must make the backtester's trades (`backtest/replay.py`, see
[strategies.md](strategies.md#backtest-vs-live-parity)). Run `uv run pytest -q`.
