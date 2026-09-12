# Dashboard Redesign Implementation Plan

> **For agentic workers:** execute task-by-task; steps use checkbox syntax. Compact form by user request
> (usage budget): interfaces and tests are exact, UI code follows the spec's visual system.

**Goal:** Replace the plain dashboard with an organised, explained control room (bots, logs, charts,
per-bot settings and an optimizer).

**Architecture:** FastAPI gains explanation/param-metadata modules, editable persisted params, a logs
endpoint, a market clock and a background optimizer. A Vite + React + TS app in `web/` builds into
`auto_invest/dashboard/`, which FastAPI already serves.

**Tech Stack:** Python 3.12, FastAPI, pandas, pytest · Vite 8, React 19, TypeScript, @tanstack/react-query 5,
lightweight-charts 5, @phosphor-icons/react 2, @fontsource-variable/geist + geist-mono.

**Spec:** `docs/superpowers/specs/2026-09-12-dashboard-redesign-design.md`

## Global Constraints

- Paper by default; nothing in this work changes broker gating or places orders.
- Existing API routes keep their shapes; only additive fields/routes.
- Every strategy parameter must have metadata (label, help, kind, group); a test enforces it.
- The optimizer never changes live params; applying is a separate explicit PUT.
- Palette, type and motion exactly as the spec's "Graphite" table. One accent (`#f0993e`). Candle colors
  `#26a69a` / `#ef5350`. Geist + Geist Mono, tabular numbers. No eyebrow labels, no gradient text, no
  card grids of icon+title+text, no emoji as icons.
- Built dashboard committed under `auto_invest/dashboard/` so `python run.py` needs no Node.

---

### Task 1: Explanations and parameter metadata

**Files:** Create `auto_invest/strategies/explain.py`, `auto_invest/strategies/param_meta.py`;
Test `tests/test_explain_meta.py`.

**Produces:**
- `explain.STRATEGIES: dict[str, dict]` keys `summary, buys_when: list[str], sells_when: list[str], risk,
  edge, fails_when, holding`; `explain.AGENTS: dict[str, dict]` for manager, scanner, research, forecast,
  stream, intraday_scanner with `summary, does: list[str], produces`; `explain.EVIDENCE: dict[str,str]`.
- `explain.overlays(key: str, params: dict) -> list[dict]` items `{type: "sma"|"ema"|"donchian"|"bb"|
  "vwap"|"rsi", length?: int, k?: float, label: str}`.
- `param_meta.meta_for(key: str) -> dict[str, dict]` items `{label, help, kind: "int"|"float"|"pct"|"bool"|
  "choice"|"time"|"symbols"|"money"|"optional_float", min?, max?, step?, unit?, choices?, group:
  "Entry"|"Exit"|"Risk"|"Filters"|"Timing", opt?: list}`.
- `param_meta.validate(key: str, updates: dict) -> dict` (coerced values; raises `ValueError` naming the
  bad param).

- [ ] Tests: every registered strategy has an explanation and meta for **every** default param; every
  `opt` list lies within min/max; `validate` rejects unknown keys, out-of-range values and wrong types,
  and coerces `"12"` → 12 for int; overlays for rsi2 include `sma` 200 and `rsi` 2 and follow params.
- [ ] Implement shared meta for common names (atr_len, min_adv, sma_trend, stop_atr, trail_atr,
  exit_at_close, entry_from/until, min_stop_pct, min_price, …) plus per-strategy entries; 2–3 `opt`
  params per strategy.
- [ ] `uv run pytest tests/test_explain_meta.py -q` passes; commit.

### Task 2: Editable params, symbols, logs, market clock API

**Files:** Modify `auto_invest/agents/orchestrator.py` (load `strategy_params` at init; add
`set_strategy_params(key, updates) -> dict`, `reset_strategy_params(key) -> dict`; snapshot gains
`market: {open, next_open, minutes_to_close}`), `auto_invest/api/routes.py`, `auto_invest/store/repo.py`
(`latest_logs(n, agent, level)`, `recent_signals(n, strategy)`); Test `tests/test_api_bots.py`.

**Produces routes:** `GET /api/strategies/{key}` → `{key,name,timeframe,evidence,description,doc_ref,
params, defaults, meta, explain, overlays, weight, enabled}`; `PUT /api/strategies/{key}/params` body
`{params: {...}}` → same shape (400 with message on invalid); `POST /api/strategies/{key}/params/reset`;
`GET /api/strategies/{key}/symbols` → `[{symbol, held, last_signal|null}]`; `GET /api/agents/{name}/explain`;
`GET /api/logs?agent=&level=&n=`; `GET /api/signals?strategy=`.

- [ ] Tests (FastAPI TestClient with FakeProvider + SimBroker, AUTO_START off): PUT persists to the repo,
  mutates the live `orch.strategies[key].params`, survives a new Orchestrator on the same repo; invalid
  value → 400; reset restores defaults; logs filter by agent and level; status has `market`.
- [ ] Implement; full suite passes; commit.

### Task 3: Optimizer

**Files:** Create `auto_invest/backtest/optimize.py`; Modify `auto_invest/api/routes.py`,
`auto_invest/app.py` (job registry on `app.state.optimizer`); Test `tests/test_optimize.py`.

**Produces:** `optimize.candidates(key, current: dict, cap: int, seed=7) -> list[dict]` (baseline first);
`optimize.split_metrics(equity: pd.Series, trades: pd.DataFrame, split_ts) -> {"is": m, "oos": m}` with
m = `{ret, sharpe, max_dd, trades, win_rate, profit_factor}`; `optimize.recommend(rows, baseline) ->
(index|None, reason: str)`; `class OptimizerJobs` with `start(key, mode, orch) -> job_id`,
`get(job_id) -> dict`, `latest(key) -> dict|None`. Routes: `POST /api/strategies/{key}/optimize
{mode:"quick"|"thorough"}` (409 if a job runs), `GET /api/optimize/{job_id}`,
`GET /api/strategies/{key}/optimize/latest`.

- [ ] Tests: candidates include baseline, respect cap, stay deterministic by seed; split_metrics on a
  synthetic equity curve; recommend rules (needs OOS sharpe > 0 and ≥ baseline, ≥ 20 IS trades, else None
  with reason); end-to-end job on FakeProvider with cap 3 and 2 workers finishes with rows.
- [ ] Implement with a process pool (initializer receives bars once, ≤ 6 workers), progress + ETA,
  result persisted to setting `optimize:{key}`; commit.

### Task 4: Web scaffold, design system, shell

**Files:** `web/` (package.json, vite.config.ts → outDir `../auto_invest/dashboard`, tsconfig, index.html),
`web/src/styles/tokens.css`, `base.css`; `web/src/lib/{api.ts,ws.ts,format.ts,router.ts,glossary.ts,
indicators.ts}`; `web/src/components/{Shell,TopBar,SideNav,Panel,DataTable,Stat,Tabs,Tooltip,InfoTip,
Pill,Button,Slider,Field,Empty,Skeleton,KillDialog,CandleChart,LineChart}.tsx`; `web/src/pages/*`;
modify `auto_invest/app.py` to mount `/assets`.

- [ ] `npm run build` succeeds, `tsc --noEmit` clean; `/` serves the new app with shell + router and
  Overview page wired to live data; commit (including built output).

### Task 5: Bot pages (direct)

**Files:** `web/src/pages/Bots.tsx`, `web/src/pages/bot/{BotPage,HowItWorks,BotChart,Settings,Optimize,
Performance,BotLog}.tsx`.

- [ ] Build; verify against running bot; commit.

### Task 6: Charts + Activity pages (subagent, sonnet) · Task 7: Risk + Research pages (subagent, sonnet)

- [ ] Each subagent uses only shared components and `lib/*`; builds clean; no new dependencies.

### Task 8: Verification, docs

- [ ] One batched browser pass over every page (desktop + ~420 px), fix, one confirmation pass.
- [ ] Update `docs/dashboard.md`, `docs/main.md`, `docs/runbook.md` (web dev/build commands); commit.
