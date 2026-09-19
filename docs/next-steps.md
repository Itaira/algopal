# Next steps (session handoff, updated 2026-09-19, evening)

Read this first in a new session. It says where the work stopped, what is decided, and what to do next.
Details live in the linked docs; the checklist of record is [profitability-roadmap.md](profitability-roadmap.md)
(also shown on the dashboard's Roadmap page).

## State on 2026-09-19 (latest)

- **`dual_momentum` (Approach A) is built, tested, and fails its gate.** Full write-up: [dual-momentum.md](dual-momentum.md).
  8 years (trading 2019-09-30 → 2026-09-11): Sharpe **0.39 vs SPY 0.72**, return +60% vs +185%, drawdown −22% vs −34%.
  5 years: Sharpe 0.62 vs 1.06. **0 of 288** parameter combinations beat SPY's Sharpe in either window; walk-forward
  trails SPY in all four test years. It is registered at **0% weight** and no allocation is proposed. Because its
  Sharpe is below SPY's, **leverage would make it worse, not better**; the "lever later" step is off.
- **Approach B is not built.** A rough frictionless pre-check (hold everything above the hurdle, inverse-vol) gives at
  best Sharpe 0.62 vs SPY 0.72 over 8 years with drawdown −13% (helped by gold's 2024–26 run). It is a drawdown
  reducer, not a way to beat SPY. Building it is the user's call; recommendation: no.
- **What the build left behind (useful regardless):** `Signal.target_weight` (weight-based sizing instead of the 7.5%
  per-name cap), `Context.history(symbol)`, `Strategy.respects_regime`; EFA / AGG / IEF in the ETF universe; parity
  replay for the rotator with **0 differences** over 8 years (it found and fixed a live "insufficient cash" rejection
  at 100% weight). Branch **`feat/dual-momentum`**, not merged into `main`, not pushed.
- **Found while building, not fixed (needs a decision):** live, the circuit breaker blocks **every** bot's new entries
  while the regime is risk-off (`risk/circuit_breaker.py`), but the backtester only passes the flag in `Context` and
  no daily bot except `anomaly_scanner` reads it; the parity replay neutralises the breaker. So the official
  backtests of xs_momentum, rsi2, donchian etc. take entries in risk-off periods that live trading would refuse.
  Either model the block in the engine (and re-run the table) or drop it live.
- The main database still has no EFA / AGG / IEF / ^IRX daily bars (the study ran on a copy because the engine was
  running). They backfill on first use.
- Engine / kill-switch / standby state is unchanged from 2026-09-15 below.

## State on 2026-09-15

- **Engine**: running locally (`nohup uv run python run.py >> data/bot.log 2>&1 &`, ready after ~60 s on
  http://localhost:8000). Paper money only (SimBroker, $100,000, flat). **Kill switch engaged since 13:41 by the
  user** and persists across restarts; do not resume it unless the user asks. Since 2026-09-13 the top bar also has
  **Pause bots** (standby: all agents held, no Claude tokens, persisted); it is on (standby) as of the evening.
  **The engine process still runs pre-Phase-0 code**: restart it (the user's call; an automated restart was
  blocked) so the backend matches the rebuilt dashboard. Kill switch and standby persist across the restart.
- **Git**: `main` is well ahead of `origin/main` (git@github.com:Itaira/algopal.git). **Not pushed**; push
  only when the user asks. The push will include `auto_invest/data/`, which was never on GitHub before (a
  `.gitignore` rule hid it; fixed).
- **Bots**: 15 strategies (8 daily, 6 intraday, plus the research-only anomaly scanner at 0%) and the behavior
  watchdog. Allocations still sum to 123% (roadmap Phase 1, not changed).
- **Keys** in `.env` (git-ignored, never print or commit): `ANTHROPIC_API_KEY`, `MASSIVE_API_KEY` (free plan).
- **Official backtests** re-run on 2026-09-13 after Phase 0 (cash interest, SPY and 60/40 on the same dates,
  parity fixes): table in [strategies.md](strategies.md). No daily bot beats SPY's return (+82.6% over 5 years).
  The 2026-09-15 optimizer re-run found some rows stale (xs_momentum sample B is 0.61, not 0.80) and that the bots'
  first year is warm-up in cash; over the tradable period SPY's Sharpe is 1.06 and no bot beats SPY or 60/40.

## Done on 2026-09-13 (what not to redo)

| Work | Outcome | Doc |
|---|---|---|
| anomaly detection bot behavior watchdog | Live; alerts at 0.75, pauses at 0.9; 0 false alarms on held-out history | [anomaly-watchdog.md](anomaly-watchdog.md) |
| anomaly detection anomaly scanner, pre-rally matching, entry veto | No edge: anomaly predicts move size, not direction. Scanner 0%, veto off | [anomaly-scanner.md](anomaly-scanner.md) |
| Freqtrade ideas: protections, bias check, Calmar objective | Protections off (mostly hurt); bias check and Calmar kept; window parity fix | [github-research.md](github-research.md) |
| ML ranker (scikit-learn, tuned LightGBM) and ETF grid bot | No edge vs momentum / buy-and-hold; not built | [github-research.md](github-research.md) |
| Massive (ex-Polygon) API | Free plan: same prices as yfinance; value = 2 years of intraday bars | [data-sources.md](data-sources.md) |
| Smart-money sites (HedgeFollow, TIKR) and TipRanks | Repackaged SEC / analyst data; plan to test the free sources instead | [data-sources.md](data-sources.md) |
| Data fixes | Representative sample, history backfill, data package committed | roadmap Phase 0 |
| Insider cluster buying (SEC Form 4, 2006–2026) | No reliable edge: 60-day drift fades after 2016, negative since 2021. Not built | [insider-buying.md](insider-buying.md) |
| Analyst rating changes (Yahoo, 166,770 ratings, 2012–2026) | No edge: priced on the rating day; "star" firms don't persist. Not built | [analyst-ratings.md](analyst-ratings.md) |
| Massive 2-year 5-minute backfill, 6 intraday bots re-tested on ~500 sessions | No edge: all six lose after costs in both halves | [strategies.md](strategies.md) |
| Phase 0 finished: NYSE calendar, cash interest, SPY / 60-40 benchmarks, backtest ↔ live parity, faster engine | 14 parity divergences fixed; 0 trade differences on 823 real trades; 920 s → 37 s | [strategies.md](strategies.md), [architecture.md](architecture.md) |

## In flight (started 2026-09-13, parallel agents in `.claude/worktrees/`)

Each agent works on its own branch and a private DB copy; merge each branch into `main` after review.

- None. Every agent branch is merged. Leftover worktrees in `.claude/worktrees/` can be removed after the intraday
  bars are copied into the main DB (item 3).
- SEC downloads need `SEC_USER_AGENT` (the user's email, approved for sec.gov only) in `.env`.

## Next steps, in priority order

0. ~~Build `dual_momentum` (Approach A)~~: done 2026-09-19, **fails the gate** ([dual-momentum.md](dual-momentum.md)).
   Open follow-ups, in order of value: (a) decide the risk-off backtest ↔ live gap above; (b) the Phase 1 allocation
   decisions (item 4), which are now the most direct way to improve results: the honest summary is that nothing we
   have tested beats SPY, so the realistic goal is a lower-drawdown book, or simply holding SPY / 60-40;
   (c) optional: a 20-year GEM run (EFA and AGG exist from 2003) to see whether the rule works across 2008, as a
   fairness check, not as a reason to fund it; (d) merge `feat/dual-momentum` into `main`.
1. ~~Analyst rating changes, TipRanks-style~~: done 2026-09-13, no edge ([analyst-ratings.md](analyst-ratings.md)).
   Priced on the rating day; star firms don't persist. Weak lead: small target raises (< 10%) as an entry veto.
2. ~~Insider cluster buying (SEC Form 4)~~: done 2026-09-13, no reliable edge ([insider-buying.md](insider-buying.md)).
   Neither signal holds on its own, so the "smart score" combination is off.
3. ~~Two years of intraday history from Massive~~: done 2026-09-15. All 6 intraday bots lose after costs in both
   halves of ~500 sessions ([strategies.md](strategies.md)). **Pending:** copy the 3.1 M bars from the agent worktree
   into the main DB while the engine is stopped (ATTACH command in [data-sources.md](data-sources.md)), then remove
   `.claude/worktrees/agent-a761a97b34d1e6c05`. Note: `MassiveProvider.get_intraday()` also triggers a live yfinance
   refresh that can hang; offline scripts should read `Repo.get_bars` directly.
4. **Roadmap Phase 1 decisions for the user**: normalize allocations (123% → ≤100%), turn the intraday bots off
   (the 2-year test found no edge), demote weak swing bots, apply the regime ETF 2× ATR stop. Earnings gap's trades
   lose money; its whole backtest return is cash interest.
5. ~~Phase 0 leftovers~~: done 2026-09-13. Remaining Phase 0 item: survivorship bias (point-in-time S&P 500
   membership). Parity replay does not cover the intraday bots yet.
6. ~~Re-run the optimizer~~: done 2026-09-15 for the 7 daily bots (1,290 backtests; [strategies.md](strategies.md#optimizer-re-run-after-phase-0-2026-09-15)).
   Only regime_etf 2× ATR survives (small gain); thorough mode's other picks don't hold on sample B. Demote
   earnings_gap and ttm_squeeze; reset xs_momentum's saved settings. Over the tradable period (after the warm-up year)
   no daily bot beats SPY or 60/40. Follow-ups: measure vs SPY from the end of warm-up (or load a year of extra history),
   refresh the stale rows of the official table, combined multi-bot backtest, walk-forward test of rsi2 entry 20–30.

## Open questions for the user

- Push the local commits to GitHub? Merge `feat/dual-momentum` into `main`?
- Build Approach B (risk-parity rotator) anyway as a low-drawdown sleeve? Recommendation: no.
- Risk-off entry block: model it in the backtester, or remove it live?
- Phase 1: adopt the proposed allocations (item 4 / roadmap), intraday bots, earnings_gap and ttm_squeeze to 0%,
  regime_etf `stop_atr=2.0`, reset xs_momentum's saved settings?
- Resume trading after the kill switch (paper) once the allocations are decided?

## Working notes (gotchas)

- Research scripts need `uv run --group research ...` (scikit-learn, LightGBM).
- Background shell loops: pass `--params "$p"` quoted; a zsh `${p:+...}` expansion broke one batch once.
- Parallel backtests: at most 4 at a time (SQLite writes); `research/README.md` lists every study.
- `representative_sample(universe, 80)` (seed 13) = sample A; seed 29 on the remaining names = sample B.
- `` is git-ignored reference source (copying allowed for private testing; never commit it).
- Regime ETF trades only SPY and QQQ, so a stock sample B does not apply to it.
