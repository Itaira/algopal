# Dashboard redesign — design spec (2026-09-12)

## Goal

Replace the single-page plain dashboard with an organised, explained control room. The user must be able to:

1. Understand exactly what each bot does, in plain English, with the rules it follows.
2. Read the log, globally and per bot.
3. See candle charts of the stocks each bot monitors, with that bot's indicators, trades, stops and targets.
4. Control every option of every bot (parameters, capital, run/pause/enable) and press **Optimize**.
5. Trust the numbers: every metric and control carries an explanation.

References: AlgoBuilder (dark palette only), Tradetron (strategy-as-product, deploy controls), TradingView
(chart layout, watchlist + chart + detail panel, candle colors). Anti-reference: generic AI dashboard
templates (card grids of icon+title+text, purple gradients, hero metrics, glass everywhere).

## Stack

- `web/`: Vite 8 + React 19 + TypeScript. Build output goes to `auto_invest/dashboard/` (committed, so
  `python run.py` works without Node; the Railway Dockerfile will build it later).
- Dependencies, deliberately few: `@tanstack/react-query` (fetch/cache/poll), `lightweight-charts` v5
  (TradingView's own chart library), `@phosphor-icons/react` (one icon family, one weight),
  `@fontsource-variable/geist` + `geist-mono` (self-hosted fonts). No UI kit; hand-written CSS with tokens.
- Tiny hash router (`#/bots/rsi2_reversion`), no router dependency. Live data: existing `/ws` push every
  3 s updates the status cache; other views poll through React Query.

## Visual system — "Graphite"

Operate-mode product UI: familiar affordances, dense but calm, one accent.

| Token | Value | Use |
|---|---|---|
| `--bg-0` | `#141518` | app ground |
| `--bg-1` | `#1a1b1f` | panels |
| `--bg-2` | `#212227` | raised rows, hover |
| `--bg-3` | `#2a2b31` | inputs, active |
| `--line` | `#2c2e34` | hairlines |
| `--line-2` | `#3a3c44` | strong borders, focus base |
| `--text-1` | `#e7e7ea` | primary text |
| `--text-2` | `#a3a5ad` | secondary |
| `--text-3` | `#71737b` | tertiary, captions |
| `--accent` | `#f0993e` | primary action, selection, focus ring (AlgoBuilder amber) |
| `--up` / `--down` | `#26a69a` / `#ef5350` | P&L, candles (TradingView convention) |
| `--warn` | `#e5c04b` | breaker warnings (always with icon + words) |
| `--info` | `#7aa7f5` | links, neutral info |

- Grays share one faint cool tint. No pure black, no gradients on text, shadows only on overlays
  (popovers, dialog) with offset + blur tinted to the ground.
- Type: Geist for UI, Geist Mono for tickers, prices, numbers and parameters (tabular figures). Fixed rem
  scale 11/12/13/14/16/20/24; tables at 13 px. Sentence case everywhere; no eyebrow labels.
- Radius 6 px on controls, 8 px on panels. 1 px hairline borders separate regions; panels are not cards
  in a grid — pages are composed as split panes and tables, TradingView-style.
- Motion 150–200 ms, state only (hover, expand, value flash on price change). Themed scrollbars,
  selection color, focus rings.
- Every metric label has an info affordance (hover/focus tooltip) from one glossary.

## Information architecture

Left rail (collapsible to icons) + top bar. Top bar: page title, market clock ("Closed · opens Mon
09:30 ET · in 1d 20h"), regime chip, breaker chip, equity and day P&L, PAPER/LIVE badge, **Kill switch**
(opens a confirm dialog: "Halt and flatten all" or "Halt, keep positions").

| Page | Purpose | Content |
|---|---|---|
| **Overview** | "Is everything OK and what happened?" | Equity curve with drawdown band; account strip; drawdown gauge showing halve/halt/hard-off thresholds; "How the bot works" pipeline (Scanner → Research → Strategy bots → Risk manager → Broker) with live status per stage; bots table (state, capital, today P&L, open, last action in words); open positions; latest activity. |
| **Bots** | Pick a bot | Grouped table: Swing bots (daily), Intraday bots (1-minute), Support agents. Columns: name + one-line summary, evidence, state, capital %, trades, win rate, P&L, open, last action. Row → bot page. |
| **Bot page** `#/bots/:key` | Everything about one bot | Header: name, one-sentence summary, state, capital, Run now / Pause / Enable controls. Tabs: **How it works** (buys when / sells when / risk / why it can work / when it fails / evidence meaning, live stats, open positions), **Chart** (symbols it monitors on the left, candle chart with the bot's own indicators, trade markers, stop/target lines; RSI pane where relevant), **Settings** (every parameter grouped Entry/Exit/Risk/Filters/Timing, with explanation, range, default, reset; **Optimize** panel), **Performance** (latest backtest: metrics, equity curve, walk-forward years, Monte Carlo drawdown; live closed trades), **Log** (this bot's log + its signals, taken or rejected with reason). Support agents get How it works + Log. |
| **Charts** | TradingView-like market view | Watchlist rail (Scanner picks / Stocks in play / Positions), chart with interval 1m/5m/1D and overlay toggles, side panel: which bots watch or hold it, sentiment and headlines, volatility forecast. |
| **Activity** | Audit trail | Tabs: Log (all agents; filter by agent/level; search), Trades, Orders, Signals. |
| **Risk** | Portfolio guard rails | Profile presets with a comparison, every limit as a slider with explanation and current value vs limit, circuit breaker ladder, capital allocation bar across bots with a cash reserve. |
| **Research** | Compare bots on history | Backtest comparison table for all bots, run backtests, links to each bot's Performance tab. |

Empty states teach: e.g. the fast layer on a weekend says when the scanner next runs and why.

## Backend additions (API stays backward compatible)

1. **Strategy explanations** — `auto_invest/strategies/explain.py`: per strategy `summary`, `buys_when[]`,
   `sells_when[]`, `risk`, `edge`, `fails_when`, `holding`, `overlays(params)`; plus entries for the six
   support agents. Evidence levels explained once.
2. **Parameter metadata** — `auto_invest/strategies/param_meta.py`: for every parameter of every strategy a
   label, plain explanation, kind (int/float/pct/bool/choice/time/symbols/money), min/max/step, unit,
   group, and for 2–3 key parameters per strategy an `opt` list of values to search. A test asserts full
   coverage so new params cannot ship unexplained.
3. **Editable, persisted parameters** — setting `strategy_params` holds overrides; the orchestrator applies
   them at start. `GET /api/strategies/{key}` (describe + explanation + meta + params + defaults + overlays),
   `PUT /api/strategies/{key}/params` (validated against meta; applies live to the running agent),
   `POST /api/strategies/{key}/params/reset`.
4. **What a bot monitors** — `GET /api/strategies/{key}/symbols`: the agent's current symbol list with
   held flag and last signal per symbol.
5. **Logs** — `GET /api/logs?agent=&level=&n=` (up to 1000).
6. **Market clock** in `/api/status`: open flag, next open, minutes to close.
7. **Optimizer** — `auto_invest/backtest/optimize.py`, background job, one at a time:
   - Candidates: cartesian product of the `opt` lists, sampled (seeded) down to the cap, plus the current
     parameters as baseline. Quick = 30 symbols, ≤ 12 candidates; Thorough = 80 symbols, ≤ 24.
   - Bars load once; candidates run in a process pool (≤ 6 workers). One run per candidate over the full
     history; metrics are computed separately for the first 70 % (in-sample) and last 30 %
     (out-of-sample) by date. Entries only use past bars, so the split is honest.
   - Ranking and recommendation are transparent: rank by in-sample Sharpe; recommend the best
     in-sample candidate whose out-of-sample Sharpe is positive and at least the baseline's, with ≥ 20
     in-sample trades. Otherwise recommend keeping current settings. Intraday bots carry a short-history
     warning (≈ 59 days of 5-minute bars).
   - `POST /api/strategies/{key}/optimize {mode}` → job id; `GET /api/optimize/{job_id}` → progress, ETA,
     rows, recommendation, notes; `GET /api/strategies/{key}/optimize/latest`. Applying is an explicit
     user action through the params endpoint; the optimizer never changes live settings itself.

## Testing

- pytest: meta/explain coverage for every strategy parameter; params validation, persistence and live
  application; logs filter; symbols endpoint; optimizer end-to-end on FakeProvider with a tiny grid.
- Frontend: `tsc --noEmit` and production build; one batched browser pass (desktop + narrow) over every
  page against the running bot, fix, one confirmation pass.

## Delivery

Backend and design system first (shared components: panel, table, stat, tabs, tooltip, slider, chart),
then pages. Pages that only compose shared components are built by parallel subagents on a cheaper
model to save usage; the bot page and chart are built directly.
