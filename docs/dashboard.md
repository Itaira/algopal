# Dashboard and API

The control room is a React app in `web/` (Vite 8, React 19, TypeScript). `npm run build` writes it into
`auto_invest/dashboard/`, which FastAPI serves at `/` (page, `Cache-Control: no-cache`) and `/assets`
(hashed bundles). The build output is committed so `python run.py` needs no Node. Live data: the `/ws`
WebSocket pushes the `/api/status` payload every 3 s; other views poll through React Query.

Design spec: [superpowers/specs/2026-09-12-dashboard-redesign-design.md](superpowers/specs/2026-09-12-dashboard-redesign-design.md).

## Visual system ("Graphite")

Dark graphite grounds with one faint cool tint, one amber accent (`#f0993e`) for actions, selection and
focus only, TradingView candle colors (`#26a69a` / `#ef5350`), Geist for UI and Geist Mono for tickers,
parameter values and log lines, tabular figures for numbers. Tokens live in `web/src/styles/tokens.css`;
nothing else hardcodes colors except the chart canvas constants in `CandleChart.tsx`. Every metric and
control has an explanation behind an (i) tip from `web/src/lib/glossary.ts`.

## Pages

| Page | Route | What it shows |
|---|---|---|
| Overview | `#/` | Account strip, equity curve, guard-rail meters (drawdown ladder, loss today), "How a trade happens" pipeline with live status per stage, bots table, open positions, latest activity |
| Bots | `#/bots` | Swing bots, intraday bots and support agents with a one-line summary, evidence, state, capital, trades, win rate, P&L |
| Bot page | `#/bots/:key?tab=` | Header with Run now / Pause / Enable and capital. Tabs: **How it works** (rulebook with live parameter values as clickable chips, risk, why it works, when it struggles, live stats, positions, schedule), **Chart** (symbols the bot monitors, candles with the bot's own indicators, its trade markers, stop/target lines, RSI pane where relevant), **Settings** (every parameter with explanation, default, range, per-row reset, sticky save bar; **Optimize** panel), **Performance** (latest backtest, walk-forward years, Monte Carlo drawdowns, live closed trades), **Log** (signals with outcome, bot log). Support agents get a description, status and log |
| Charts | `#/charts?symbol=&iv=` | TradingView-style: watchlist / stocks in play / positions rail with symbol search, chart with indicator toggles (SMA 20/50/200, VWAP, Bollinger, RSI), side panel with position, signals, news and sentiment, volatility forecast |
| Activity | `#/activity?tab=` | Log (agent, level, search, follow live), trades with summary, orders, signals |
| Risk | `#/risk` | Profile presets with a comparison table, limit editor with live context and validation, circuit-breaker ladder, intraday limits, capital allocation bar and editor (warns above 100%) |
| Research | `#/research` | Sortable backtest comparison (variants grouped), Sharpe ranking, run backtests, method notes |

The kill switch sits in the top bar on every page and opens a confirmation dialog: halt and close all, or
halt and keep positions. The top bar also shows the market clock, regime, breaker state, equity, today's
P&L and the mode (Paper / IBKR paper / LIVE money).

## Optimizer

`auto_invest/backtest/optimize.py`, started from a bot's Settings tab. It backtests combinations of the
2–3 parameters marked `opt` in `param_meta.py` (plus the current settings), in a process pool, over one
load of bars. Metrics are split by date: first 70% in-sample (used for ranking), last 30% out-of-sample.
The recommendation is the best in-sample candidate that has a positive out-of-sample Sharpe at least as
good as the current settings and 20+ in-sample trades; otherwise "keep the current settings". Results
with in-sample Sharpe below 0.5 are labelled weak evidence. The optimizer never changes live settings:
"Use these" loads a candidate into the settings form, and the user saves it. Quick mode is 30 stocks and
12 combinations (about a minute for a daily bot); thorough is 80 stocks and 24 combinations. One job at
a time; the latest result per bot is saved in the settings table.

## Parameters and explanations

- `auto_invest/strategies/param_meta.py`: label, help, kind, range, unit, group and optimizer values for
  every parameter of every strategy; `validate()` is the single gate for edits. A test fails if a new
  parameter ships without metadata.
- `auto_invest/strategies/explain.py`: per strategy summary, buy rules, sell rules, risk, edge, failure
  mode and holding period. Rule text uses `{param}` placeholders so the rulebook always shows current
  values; a test checks every placeholder is a real parameter. Also descriptions of the six support agents
  and chart overlays per strategy.
- Edits persist in the `strategy_params` setting (only values that differ from defaults), apply live to
  the running agent, and are logged.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | /api/status | snapshot: equity, breaker, regime, profile, allocations, market clock, agents, positions, logs |
| GET | /api/account, /positions, /orders, /trades?strategy=, /equity, /stats, /signals?strategy= | data views |
| GET | /api/logs?agent=&level=&n= | log lines (up to 1000) |
| GET | /api/agents · POST /api/agents/{name}/{run,pause,resume,enable,disable} · PUT /api/agents/{name} | agent control |
| GET | /api/agents/{name}/explain · /api/explain/agents | plain-English descriptions |
| GET | /api/strategies | list with summary, weight, enabled |
| GET | /api/strategies/{key} | params, defaults, overrides, meta, explanation, overlays, weight |
| PUT | /api/strategies/{key}/params `{params}` · POST /api/strategies/{key}/params/reset | edit parameters (400 with a message on invalid values) |
| GET | /api/strategies/{key}/symbols | symbols the bot monitors, held flag, last signal |
| POST | /api/strategies/{key}/optimize `{mode}` · GET /api/optimize/{id} · POST /api/optimize/{id}/cancel · GET /api/strategies/{key}/optimize/latest | optimizer jobs (409 if one is running) |
| GET | /api/settings · PUT /api/settings/profile · PUT /api/settings/allocations | risk controls |
| POST | /api/kill?flatten=true · POST /api/resume | kill switch |
| GET | /api/watchlist, /news, /sentiment/{symbol}, /forecast/{symbol}, /bars/{symbol}?interval=1d\|5m\|1m | research/data |
| GET | /api/intraday | fast layer: stocks in play, per-agent day stats, stream health |
| GET | /api/backtests?summary=true · /api/backtests/{name} · POST /api/backtests/run | backtests |
| GET | /api/health | stale-agent and broker check |
| WS | /ws | pushes the /api/status payload every 3 s |

## Frontend layout

```
web/src/
  main.tsx, App.tsx          entry, hash router switch, error boundary, lazy pages
  lib/                       types, api (React Query), live (WebSocket store), format, router, glossary,
                             indicators (SMA/EMA/BB/Keltner/Donchian/VWAP/RSI), params (value formatting)
  components/                Shell (rail + top bar), ui primitives, DataTable, CandleChart, EquityChart,
                             LogList, PositionsTable, Meter, KillDialog, toast, ErrorBoundary
  pages/                     Overview, Bots, bot/* (BotPage, BotChart, Settings, Optimize, Performance,
                             BotLog), Charts, Activity, Risk, Research
  styles/                    tokens, base, components, pages, per-page css
```
