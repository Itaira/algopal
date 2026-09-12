# Dashboard and API

Static page at `/` (`auto_invest/dashboard/`), REST under `/api`, live updates over `/ws` every 3 s.
Charts use TradingView lightweight-charts v5 (CDN). Colors follow the validated dark palette in the
dataviz skill.

## Sections

- **Header**: mode badge (SIM / IBKR PAPER / IBKR LIVE), market open/closed, regime, breaker state,
  equity, day P&L, drawdown, cash, positions, **KILL SWITCH** / Resume.
- **Risk & control**: profile selector, news-veto and half-Kelly toggles, sliders for risk per trade,
  max positions, daily loss, drawdown ladder, position and sector caps. Apply persists immediately.
- **Capital allocation**: percent of equity per strategy agent (0 disables trading for that agent).
- **Agents**: card per agent with state, slice, cadence, runs/errors, last message; Run now / Pause /
  Resume / Enable / Disable.
- **Fast intraday layer**: per fast agent trades today, open, win rate, realized/unrealized, day-cap state;
  stream kind, symbol count and last bar update. **Stocks in play**: today's scanner picks (score, RVOL,
  gap, catalyst); click a symbol to open its 1-minute chart.
- **Equity curve**, **Open positions** (click a symbol to chart it), **Chart** (candles + volume, trade
  markers, dashed stop/target lines; daily or 5-min), **Forecast** (GARCH vol numbers + Monte Carlo fan;
  labelled descriptive), **News & sentiment**, **Strategy statistics**, **Backtests**, **Recent trades**,
  **Live log**.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | /api/status | snapshot: equity, breaker, regime, profile, allocations, agents, positions, logs |
| GET | /api/account, /positions, /orders, /trades, /equity, /stats, /signals | data views |
| GET | /api/agents · POST /api/agents/{name}/{run,pause,resume,enable,disable} · PUT /api/agents/{name} | agent control |
| GET | /api/strategies | strategy descriptions, params, evidence, weights |
| GET | /api/settings · PUT /api/settings/profile · PUT /api/settings/allocations | risk controls |
| POST | /api/kill?flatten=true · POST /api/resume | kill switch |
| GET | /api/watchlist, /news, /sentiment/{symbol}, /forecast/{symbol}, /bars/{symbol}?interval=1d|5m|1m | research/data |
| GET | /api/intraday | fast layer: stocks in play, per-agent day stats, trades today, stream health |
| GET | /api/backtests · POST /api/backtests/run {strategy, years, symbols} | backtests |
| GET | /api/health | stale-agent and broker check |
| WS | /ws | pushes the /api/status payload every 3 s |

Later redesign: the page is intentionally plain; the API is stable so a React/Next.js front end can
replace it without touching the engine.
