# Next steps (session handoff, updated 2026-09-13)

Read this first in a new session. It says where the work stopped, what is decided, and what to do next.
Details live in the linked docs; the checklist of record is [profitability-roadmap.md](profitability-roadmap.md)
(also shown on the dashboard's Roadmap page).

## State at the end of 2026-09-13

- **Engine**: running locally (`nohup uv run python run.py >> data/bot.log 2>&1 &`, ready after ~60 s on
  http://localhost:8000). Paper money only (SimBroker, $100,000, flat). **Kill switch engaged since 13:41 by the
  user** and persists across restarts; do not resume it unless the user asks. Since 2026-09-13 the top bar also has
  **Pause bots** (standby: all agents held, no Claude tokens, persisted); it was left awake, the user decides.
- **Git**: `main` is 24 commits ahead of `origin/main` (git@github.com:Itaira/algopal.git). **Not pushed**; push
  only when the user asks. The push will include `auto_invest/data/`, which was never on GitHub before (a
  `.gitignore` rule hid it; fixed).
- **Bots**: 15 strategies (8 daily, 6 intraday, plus the research-only anomaly scanner at 0%) and the behavior
  watchdog. Allocations still sum to 123% (roadmap Phase 1, not changed).
- **Keys** in `.env` (git-ignored, never print or commit): `ANTHROPIC_API_KEY`, `MASSIVE_API_KEY` (free plan).
- **Official backtests** re-run on 2026-09-13 with the fixed sample, full history and the live 504-bar window:
  table in [strategies.md](strategies.md#backtest-results-real-data-yfinance). Intraday bots were not re-run.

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

## In flight (started 2026-09-13, parallel agents in `.claude/worktrees/`)

Each agent works on its own branch and a private DB copy; merge each branch into `main` after review.

- Analyst ratings study (item 1 below), Opus 5 (Fable 5.1 was over its usage limit).
- Massive intraday backfill and re-test of the 6 intraday bots (item 3), Sonnet 5. Provider committed; the 2-year
  download runs in its worktree. Its bars must be copied into the main DB with the ATTACH command in its report.
- Phase 0 leftovers (item 5), Opus 5: holidays, cash interest, benchmarks, parity test, faster engine.
- Item 6 (optimizer re-run) waits for items 3 and 5 to merge.
- SEC downloads need `SEC_USER_AGENT` (the user's email, approved for sec.gov only) in `.env`.

## Next steps, in priority order

1. **Analyst rating changes, TipRanks-style** (user asked about TipRanks on 2026-09-13; offered, awaiting a go).
   - Data: `yf.Ticker(s).upgrades_downgrades` (free, 2012 onward: firm, from/to grade, action up/down/init/main/reit,
     price target). Verified for AAPL, ZBRA, KIM.
   - Study (same method as `research/event_study.py`): samples A and B; excess return vs SPY from the next open
     after the rating date, 1/5/20 days, date-clustered t-stats; split by action and by price-target change.
   - "Star" analysts without look-ahead: rank each firm by the excess return after its past calls, recomputed each
     year from earlier data only; test calls from top-ranked firms separately.
   - Build a filter or bot only if it beats SPY and holds on both samples and in the recent years.
2. ~~Insider cluster buying (SEC Form 4)~~: done 2026-09-13, no reliable edge ([insider-buying.md](insider-buying.md)).
   Only reuse: a CEO/CFO-buy point in a "smart score", if the analyst-ratings signal holds on its own.
3. **Two years of intraday history from Massive**: backfill 5-minute bars for the intraday universe (free plan:
   5 requests/min, ~2 requests per symbol, ~35 min for 80 symbols; cache in SQLite), then re-run the 6 intraday bots
   on ~500 sessions instead of 7–26. Needs a small `MassiveProvider` (`GET /v2/aggs/ticker/{sym}/range/5/minute/
   {from}/{to}`, bearer auth, `adjusted=true`, `limit=50000`, regular hours only).
4. **Roadmap Phase 1 decisions for the user**: normalize allocations (123% → ≤100%), put the intraday bots on
   probation, demote weak swing bots, apply the regime ETF 2× ATR stop. Earnings gap is negative on the new sample.
5. **Phase 0 leftovers**: cash interest in SimBroker/backtests, SPY benchmark next to every backtest, backtest ↔
   live replay test, holidays/half days, faster engine.
6. **Re-run the optimizer** for every bot on the new sample (thorough mode), now with Sharpe or Calmar ranking.

## Open questions for the user

- Push the local commits to GitHub?
- Resume trading after the kill switch (paper), and with which allocations?

## Working notes (gotchas)

- Research scripts need `uv run --group research ...` (scikit-learn, LightGBM).
- Background shell loops: pass `--params "$p"` quoted; a zsh `${p:+...}` expansion broke one batch once.
- Parallel backtests: at most 4 at a time (SQLite writes); `research/README.md` lists every study.
- `representative_sample(universe, 80)` (seed 13) = sample A; seed 29 on the remaining names = sample B.
- `` is git-ignored reference source (copying allowed for private testing; never commit it).
- Regime ETF trades only SPY and QQQ, so a stock sample B does not apply to it.
