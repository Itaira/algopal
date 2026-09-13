# Dashboard and API

The control room is a React app in `web/` (Vite 8, React 19, TypeScript). `npm run build` writes it into
`auto_invest/dashboard/`, which FastAPI serves at `/` (page, `Cache-Control: no-cache`) and `/assets`
(hashed bundles). The build output is committed so `python run.py` needs no Node. Live data: the `/ws`
WebSocket pushes the `/api/status` payload every 3 s; other views poll through React Query.

Design spec: [superpowers/specs/2026-09-12-dashboard-redesign-design.md](superpowers/specs/2026-09-12-dashboard-redesign-design.md).

## Visual system ("Studio" retouch of v4, 2026-09-13)

Layouts are v4 (bento overview, bot data cards, one-page bot view with sticky section nav, see
[superpowers/specs/2026-09-13-dashboard-v4-design.md](superpowers/specs/2026-09-13-dashboard-v4-design.md)). On the
user's request the look was retouched after adam-studio-app.vercel.app: flat near-black surfaces (no glows, grain,
gradients or glass), square edges everywhere (all radius tokens are 0), hairline lavender-grey rules, a flat top
bar with monospace uppercase navigation and an accent underline, solid lavender primary buttons with dark text,
square chips, tags and segmented controls, heavy tight page titles, and big figures in Geist Mono.
Colors are deliberately varied: one action color (lavender `#9b87f5`), status colors (mint `#5ae3ae` gains,
coral `#ff6b7d` losses, amber `#f3ac49` warnings) and an identity palette `--hue-1..8` (lavender, violet, pink,
peach, amber, sky, orchid, rose) so every bot, roadmap phase and pipeline step keeps its own color
(`web/src/lib/hue.ts`): top rule, square marker and sparkline. Chart series stay in a fixed, validated order
(`#8574f5 #bd8230 #c060d4 #23a07f`, dataviz checker: all checks pass on `#0f0d15`).

## Pages

| Page | Route | What it shows |
|---|---|---|
| Overview | `#/` | Bento: hero account card (large balance, today's change, one-sentence headline insight, range pills, equity area chart with tooltip), capital-at-work arc gauge, guard-rail meters, scrolling strip of bot cards with backtest sparklines, the five-step trade pipeline, open positions, latest activity |
| Bots | `#/bots` | Grid of bot data cards (summary, evidence, backtest sparkline, return, Sharpe, max drop, live trades, win rate, P&L, capital) for swing and intraday bots; support agents as a list |
| Bot page | `#/bots/:key?tab=` | Hero card with metric tiles and controls (Run now / Pause / Enable / capital), then sections on one page with a sticky pill nav: **Rules** (rulebook with live parameter values as clickable chips, risk, why it works, when it struggles, live stats, positions, schedule), **Chart** (symbols the bot monitors, candles with the bot's own indicators, its trade markers, stop/target lines, RSI pane where relevant), **Settings** (every parameter with explanation, default, range, per-row reset, sticky save bar; **Optimize** panel), **Performance** (latest backtest with cash interest, equity chart with SPY buy-and-hold and 60/40 lines on the same dates, an "Against the market" table: total return, yearly return, max drop, return ÷ drop and Sharpe for the bot, SPY and 60/40 with the bot's excess over each; walk-forward years, Monte Carlo drawdowns, live closed trades), **Log** (signals with outcome, bot log). Support agents get a description, status and log |
| Charts | `#/charts?symbol=&iv=` | TradingView-style: watchlist / stocks in play / positions rail with symbol search, chart with indicator toggles (SMA 20/50/200, VWAP, Bollinger, RSI), side panel with position, signals, news and sentiment, volatility forecast |
| Activity | `#/activity?tab=` | Log (agent, level, search, follow live), trades with summary, orders, signals |
| Risk | `#/risk` | Three preset cards plus a full comparison, limit editor with live context and validation, circuit-breaker ladder, intraday limits, capital allocation bar and editor (warns above 100%) |
| Research | `#/research` | Top-3 leaderboard (daily bots with 30+ trades only, so short intraday tests cannot lead on luck; each card shows the excess return vs SPY), sortable comparison with sparklines plus **vs SPY** (excess total return) and **Return ÷ drop** (bot, with SPY's value underneath) columns, a "The market, same dates" card (SPY and 60/40 over the daily bots' window and how many bots beat SPY on return and on return per drawdown), Sharpe ranking, run backtests, method notes |
| Roadmap | `#/roadmap?item=` | Progress on [profitability-roadmap.md](profitability-roadmap.md): overall percentage, per-phase progress bar, next item, success criteria, every checklist item with a check button. The markdown file is the source of truth; ticking an item here rewrites its `- [ ]` / `- [x]` box. Overview shows a compact version |

The kill switch sits in the top bar on every page and opens a confirmation dialog: halt and close all, or
halt and keep positions. Next to it, **Pause bots / Wake bots** puts the whole engine in standby (see
[risk.md](risk.md#standby-pause-all-bots)): no price polling, scanners, forecasts or Claude news scoring, so no API
tokens are used; a "Bots paused" chip shows in the status row and agent badges read "Standby". The dialog warns when
open positions would go unmonitored. The top bar also shows the market clock, regime, breaker state, equity, today's
P&L and the mode (Paper / IBKR paper / LIVE money).

## Optimizer

`auto_invest/backtest/optimize.py`, started from a bot's Settings tab. It backtests combinations of the
2–3 parameters marked `opt` in `param_meta.py` (plus the current settings), in a process pool, over one
load of bars. Metrics are split by date: first 70% in-sample (used for ranking), last 30% out-of-sample.
The recommendation is the best in-sample candidate that has a positive Sharpe in both halves, an out-of-sample Sharpe at least as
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
| POST | /api/standby `{"on": true}` | pause (true) or wake (false) every agent; persisted |
| GET | /api/watchlist, /news, /sentiment/{symbol}, /forecast/{symbol}, /bars/{symbol}?interval=1d\|5m\|1m | research/data |
| GET | /api/intraday | fast layer: stocks in play, per-agent day stats, stream health |
| GET | /api/backtests?summary=true (with a 48-point `spark` and `benchmarks`) · /api/backtests/{name} (adds `benchmark_equity` curves on the same points as `equity`) · POST /api/backtests/run | backtests; every payload has `benchmarks` = {bot, spy, sixty_forty} with total_return, cagr, sharpe, max_drawdown, return_per_dd and excess_return / excess_cagr, and metrics with `interest_earned`, `total_return_ex_interest`, `return_per_dd`. Infinite values (a profit factor with no losers) are sent as null |
| GET | /api/roadmap · PUT /api/roadmap/{item_id} `{done}` | roadmap checklist parsed from docs/profitability-roadmap.md; PUT ticks an item in the file |
| GET | /api/health | stale-agent and broker check |
| WS | /ws | pushes the /api/status payload every 3 s |

## Frontend layout

```
web/src/
  main.tsx, App.tsx          entry, hash router switch, error boundary, lazy pages
  lib/                       types, api (React Query), live (WebSocket store), format, router, glossary,
                             indicators (SMA/EMA/BB/Keltner/Donchian/VWAP/RSI), params (value formatting)
  components/                Shell (island nav + dock), visual (Card, Figure, DeltaPill, SymbolTile, Sparkline, ArcGauge), ui primitives, DataTable, CandleChart, EquityChart,
                             LogList, PositionsTable, Meter, KillDialog, toast, ErrorBoundary
  pages/                     Overview, Bots, bot/* (BotPage, BotChart, Settings, Optimize, Performance,
                             BotLog), Charts, Activity, Risk, Research
  styles/                    tokens, base, components, pages, per-page css
```
