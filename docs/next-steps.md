# Next steps (session handoff, updated 2026-09-20, early morning)

Read this first in a new session. It says where the work stopped, what is decided, and what to do next.
Details live in the linked docs; the checklist of record is [profitability-roadmap.md](profitability-roadmap.md)
(also shown on the dashboard's Roadmap page).

> ## ⚠ DECISION NEEDED SOON: paid survivorship-free data for Stage 2
> Stage 2 of the 40% plan (small and mid caps, concentrated momentum) was **started on free data on 2026-09-20 at the
> user's instruction**. Free data (yfinance, today's index members) has no delisted companies and no historical index
> membership, which in small caps can overstate returns by several points a year, so **no Stage 2 result on free
> data may be given capital**: it can only kill an idea or justify buying data. The ruling needed: buy **Norgate
> Data Platinum, US stocks** ($346.50 for 6 months / $630 a year; delisted stocks and Russell 2000 / S&P 600 membership
> back to 1990; Windows updater, check the free trial on the Mac first) or the fallback **EODHD Fundamentals plan**
> ($59.99 a month; delisted from ~2000, no index membership). Details: [data-sources.md](data-sources.md#survivorship-free-data-for-small-caps-decision-pending).
> **Rule by: the first Stage 2 result that looks worth funding, or 2026-10-15, whichever comes first.**

## State on 2026-09-20 (morning): Stage 2 first look done on free data

- Write-up: [smallcap-momentum.md](smallcap-momentum.md). Today's S&P 600 / 400 / 500 members, 26 years, monthly top-N
  12-1 momentum, 0.3% costs. **No small-cap advantage** (top 50 11.9% vs bottom 50 11.1%). Today's S&P 500 list gives
  top-5 momentum 33% a year: hindsight (the list contains every eventual winner). On the combined S&P 1500 list top-20
  earns 22.6% a year but **9.9% in 2001–2013, below the universe's 12.2%**; all the edge is in 2014–2026, where the
  list's hindsight is strongest. Drawdowns −65% to −80%, −47% to −52% with the market filter. Measured bias of the
  free lists: about 2.5–3.5 points a year before any strategy.
- **No allocation proposed; nothing on free data may be funded.** The paid-data ruling (box above) now decides whether
  Stage 2 continues: one clean run answers whether concentrated momentum after 2014 is real. If yes: a sleeve of
  about a quarter of the account. If no: Stage 2 closes, move to Stage 4 ideas.
- Live account unchanged: trend_core 80%, stock bots 20%.

## State on 2026-09-20 (early morning): trend core live, −30% limit

- **User's limit: the largest drawdown they will sit through is −30%.** They asked for all ways of cutting drawdown
  and raising return to be researched and the best chosen without further questions.
- **Chosen and live (paper): `trend_core` at 80%**: SPY while more than 3% above its 200-day average, until more than
  3% below, else T-bills; unlevered; no trail; crash stop 25%. Engine, 1994 → 2026: **10.2% a year, Sharpe 0.64, worst
  drawdown −22.8%** (SPY 10.8%, 0.51, −55.1%; the old timed core 5.7%, 0.37, −27%). Plateau across 150–250 days × 3–6%
  bands, works in both halves, parity 0 differences over 30 years. Write-up: [drawdown-study.md](drawdown-study.md).
- **Stock bots kept small at 20%** (xs 9 / donchian 5 / rsi2 4 / candle 2); regime_etf 0%, overrides reset.
- **Breaker aligned with the limit** (custom profile): halve −20%, halt −25%, flatten −30%.
- **Bug fixed:** a bot past its own −10% drawdown used to be paused and stopped managing its positions; it now only
  stops buying. `trend_core` has no per-bot limit (its rule is the exit).
- **Expect on Monday 2026-09-21:** the trend is on (SPY +6.9% above its average), so the core buys SPY with ~80% of equity.
- Rejected with evidence: leverage (1.25× already −29%), volatility targeting, account drawdown control, bonds in
  risk-off, multi-asset trend, a Nasdaq core, monthly-checked rules (−35% in 2020).
- Everything is merged into `main` and **pushed to GitHub** (2026-09-20).
- **Stage 2 started on free data** (user's instruction, 2026-09-20); see the decision box above.

## State on 2026-09-19 (late night): the 40% goal, and a correction to the timed core

- **The plan toward the goal is [goal-40-plan.md](goal-40-plan.md)** (stages 0–4 with gates). It needs one input from the
  user: the largest account drawdown they would sit through.
- **Goal set by the user: 40% a year**, pursued with stop-losses and watchdogs. They were told plainly it is far above
  anything tested. Treat it as the direction; report every idea's return next to its worst loss.
- **Leverage study done** ([leverage-study.md](leverage-study.md)), on 32 years of SPY and real + synthetic 2× / 3× funds.
  **Correction:** the timed core as deployed earns 5.7% a year (Sharpe 0.37) since 1994 vs 10.9% (0.51) for holding
  SPY; the 8-year study flattered it. The 4× ATR trail and the 2× ATR stop cost ~2–3 points a year; without them the
  rule earns 7.7–8.6% at Sharpe ~0.5, drawdown −24% vs −55%. Leverage on the rule: 2× timed 7.9% / −52%, 3× timed
  9.2% / −73%, UPRO timed 16.4% / −61%, TQQQ timed 12.2% / −63%. The only 40% in the data is TQQQ held from 2010
  (−82% drawdown); 3× Nasdaq from 2000 is wiped out. Stops do not cap gap losses (worst days −15% to −35%).
- **Live account unchanged so far:** regime_etf 60% on SPY with stop 2 / trail 4. It does not trade before 2026-10-01.
  **Proposed and awaiting the user:** trail off, wide stop (see Open questions).
- New code: `regime_etf.signal_symbol` (time a leveraged ETF on its index). Branch **`feat/leverage-study`**, not
  merged, not pushed.

## State on 2026-09-19 (night): paper trading resumed, combined book tested

- **Paper trading is running again** (user approved): engine restarted on current code, kill switch released,
  standby off, SimBroker $100,000 flat. It was a Saturday; first orders possible Monday 2026-09-21. The news agent
  uses Claude tokens again. Let it run 60–90 days and compare with the backtest.
- **Phase 1 is applied** (user approved): regime 15 / xs 25 / donchian 15 / rsi2 12 / candle 8 = 75%; everything else
  0%; regime_etf `stop_atr=2.0`; xs_momentum overrides reset. Live (persisted) and code defaults.
- **Combined multi-bot backtest built** (`backtest/portfolio.py` `Book`), the **risk-off entry block is now modelled**
  in the backtester and the replay (the gap found earlier is closed; parity 0 differences), new `core_holding` bot
  (0%), `regime_etf.position_weight`. Full write-up: [portfolio-book.md](portfolio-book.md).
- **Result:** the stock-bot book is not a stable edge (Sharpe 0.43–1.11 depending only on 10/20/30 position slots,
  ordering flips between samples). A buy-and-hold SPY core never beats SPY and breaks the live drawdown limits. A
  **regime-timed core** (`regime_etf` by weight, SPY only) gives **+118%, Sharpe 0.90, drawdown −10.6%** over 8 years
  vs SPY +185%, 0.72, −33.7%; adding the stock bots on top changes nothing on average. Nothing beats SPY's return
  unlevered. Caveats: 7 years cannot separate Sharpe 0.90 from 0.72; the 2× stop was picked on the same data (3× gives
  0.74); in the 5-year bull window the timed core only matches SPY's Sharpe.
- **Timed core applied live (user approved):** regime_etf 60% on SPY with `position_weight=1.0`, stock bots kept small
  at 40% (xs 17 / donchian 10 / rsi2 8 / candle 5), 10 position slots. Lives in the database settings; code defaults
  are still the Phase 1 book. The core enters at a month start, so its first buy is expected **2026-10-01**.
- `feat/portfolio-book` is merged into `main` and `main` is pushed to GitHub (2026-09-19).
- **Stale:** the official results table in strategies.md predates the risk-off block and the 2× stop. Re-run it
  (`python -m auto_invest.backtest run --strategy all`) with the engine stopped or on a database copy.
- The main database still lacks 8-year history, EFA / AGG / IEF and ^IRX (studies ran on a scratch copy).

## State on 2026-09-19 (evening): dual momentum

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
  at 100% weight). Merged into `main` 2026-09-19; not pushed.
- **Found while building (fixed later the same day, see above):** live, the circuit breaker blocks **every** bot's new entries
  while the regime is risk-off (`risk/circuit_breaker.py`), but the backtester only passes the flag in `Context` and
  no daily bot except `anomaly_scanner` reads it; the parity replay neutralises the breaker. So the official
  backtests of xs_momentum, rsi2, donchian etc. take entries in risk-off periods that live trading would refuse.
  Either model the block in the engine (and re-run the table) or drop it live.
- The main database still has no EFA / AGG / IEF / ^IRX daily bars (the study ran on a copy because the engine was
  running). They backfill on first use.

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
   fairness check, not as a reason to fund it.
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

- **Paid data for Stage 2: see the decision box at the top. Needs a ruling by 2026-10-15 at the latest.**

## What to do next (no decision needed)

1. Monday 2026-09-21: check that the core bought SPY with ~80% of equity and a stop 25% below the fill.
2. Re-run the official results table in strategies.md (stale) with the engine stopped or on a database copy.
3. Put the live breaker (halve / halt / flatten) into the backtester and the Book, then re-run the 80/20 book on full
   history as one account.
4. Stage 2 groundwork: a small/mid-cap universe with a liquidity floor and 0.2–0.5% costs; start with concentrated
   momentum. Sleeve capped at about a third of the account.
5. Housekeeping: copy the intraday bars from the old agent worktree into the main DB (engine stopped), remove leftover
   worktrees; backfill long history and ^IRX into the main DB.

## Working notes (gotchas)

- Research scripts need `uv run --group research ...` (scikit-learn, LightGBM).
- Background shell loops: pass `--params "$p"` quoted; a zsh `${p:+...}` expansion broke one batch once.
- Parallel backtests: at most 4 at a time (SQLite writes); `research/README.md` lists every study.
- `representative_sample(universe, 80)` (seed 13) = sample A; seed 29 on the remaining names = sample B.
- `` is git-ignored reference source (copying allowed for private testing; never commit it).
- Regime ETF trades only SPY and QQQ, so a stock sample B does not apply to it.
