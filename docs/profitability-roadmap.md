# Profitability roadmap (checklist)

Written 2026-09-13 after the first optimization pass. Goal: turn the platform from "profitable but below
buy-and-hold" (best swing bot +4.9%/yr vs SPY +12.8%/yr over 2021-09 → 2026-09) into a portfolio with a
better risk-adjusted return than simply holding the index, proven on paper before any real money.

Progress is tracked on the dashboard's Roadmap page, which reads and ticks the boxes in this file.

Order matters: first make the measurements trustworthy, then stop the known losses, then improve realism,
then add edges, then tune. Tuning on broken measurements just fits noise.

**Success criteria (portfolio level, out of sample):** Sharpe ≥ 0.8, max drawdown ≤ 15%, return per unit of
drawdown better than SPY buy-and-hold, and 3 months of paper results inside the backtest's expected range.

## Phase 0 — Make the numbers trustworthy (do first)

- [x] **Representative backtest universe.** Backtests took the first 80 names of the S&P 500 list, which is
  sorted by company name: 71 of 80 started with A or B. Now a seeded random sample across the whole index
  (`representative_sample`), used by backtests and the optimizer. Daily bots re-run on 2026-09-13; optimizations
  still to re-run (Phase 4).
- [x] **Full history in backtests.** The bar cache only extended forward, so stocks first cached with 1 year stayed at
  1 year inside 5-year backtests. The provider now backfills short histories (2026-09-13).
- [x] **Cash earns interest.** Done 2026-09-13: backtests use the daily 13-week T-bill rate (^IRX); SimBroker pays
  `CASH_YIELD` (default 4%) or the live T-bill rate; interest is shown separately. Sharpe, Sortino and the optimizer
  now measure returns above T-bills (a plain Sharpe rewarded sitting in cash).
- [x] **Benchmark everywhere.** Done 2026-09-13: SPY buy-and-hold and 60/40 SPY/AGG on the same dates in every
  backtest, with excess return and return/drawdown, on the Performance and Research pages. Result: no daily bot
  beats SPY's return over 2021-09 → 2026-09 (+82.6%); xs_momentum and candle confluence beat 60/40. See
  [strategies.md](strategies.md).
- [ ] **Survivorship bias.** The universe is today's index members. Use point-in-time membership (historical
  S&P 500 constituent changes) or at minimum report the bias size on a sample.
- [x] **Look-ahead and warm-up bias check** (after freqtrade's analysis tools): `python -m auto_invest.backtest bias`.
  No indicator looks ahead; the one warm-up mismatch (candlestick bot's 200-day EMA on a 320-bar window) was fixed by
  giving daily backtests the live agent's 2 years of history. See [github-research.md](github-research.md).
- [x] **Backtest ↔ live parity test.** Done 2026-09-13 for the daily bots: the live agent replayed through SimBroker
  matches the backtester trade for trade (0 differences on synthetic data and on 823 real-price trades); 14
  divergences fixed on the way (regime gate, exit timing, stop fills, sizing look-ahead, trailing stops, costs…).
  Intraday bots are not covered by the replay yet. See [architecture.md](architecture.md).
- [x] **Exchange holidays and half days.** Done 2026-09-13: NYSE calendar (`exchange_calendars`) in the live clock,
  agents and intraday backtests; on 13:00 early closes the flatten moves to 12:55.
- [x] **Faster engine.** Done 2026-09-13: indicators computed once per stock; identical trades and equity; 8 daily
  bots on 80 stocks 920 s → 37 s.

## Phase 1 — Stop the known losses

- [x] **Capital adds up to 123%.** Normalize allocations to ≤ 100% (with a cash reserve). Proposal from the
  2026-09-15 optimizer re-run, awaiting the user: regime_etf 15%, xs_momentum 25%, donchian_breakout 15%,
  rsi2_reversion 12%, candle_confluence 8% (75%, 25% cash); everything else 0%. Modelled Sharpe 0.82 / 0.94 on
  samples A / B, max drawdown −6.4%: lower risk, not an edge (SPY 1.07 over the same tradable period). The global
  10-position limit is shared by all bots, so raise it or build a combined multi-bot backtest before relying on it.
  **Done 2026-09-19** (user approved): the proposal is applied live and is the code default; allocations sum to 75%.
- [x] **Intraday bots hold 38% of capital with negative results after costs.** Put them on probation at
  0–2% each until real intraday data (Phase 2) shows an edge after costs. Update 2026-09-15: the 2-year Massive test
  shows none of the six has an edge in either half, so the case is now for 0% (off) rather than probation.
  **Done 2026-09-19:** all six at 0%.
- [x] **Demote weak swing bots.** TTM squeeze and candlestick confluence are near zero in every variant:
  minimal capital until they pass Phase 4 checks. Earnings gap needs a fair test first (too few trades).
  Update 2026-09-15 (optimizer re-run): earnings_gap (0 of 27 settings positive) and ttm_squeeze (fails sample B and
  the 8-year check) → 0%; candle_confluence and rsi2_reversion keep small slices. Also reset xs_momentum's saved live
  settings (lookback 126, stop 2: the worst tested, Sharpe 0.27 vs 0.74) to the defaults. Awaiting the user.
  **Done 2026-09-19:** earnings_gap and ttm_squeeze at 0%, xs_momentum's saved settings reset to the defaults.
- [x] **Apply the one clean optimization.** Regime ETF trend: stop 2× ATR instead of 3× (better in both halves).
  Re-confirmed 2026-09-15 under the new engine (every cut on SPY/QQQ, 8 years 0.88 vs 0.79) but small (+0.07–0.09
  Sharpe) and worse on DIA/IWM. Change: `stop_atr=2.0`. Awaiting the user.
  **Done 2026-09-19:** `stop_atr=2.0` live and as the default.
- [ ] **Correlation-aware allocation.** Most swing bots are long US large caps and move together. Weight bots by
  inverse volatility / risk parity using backtest return correlations instead of fixed percentages.
- [x] **Capital efficiency.** 1% risk per trade on 5–20% slices leaves most equity idle. Add portfolio-level
  volatility targeting (e.g. 10% annual), with the regime ETF bot as a larger core holding.
  **Tested 2026-09-19 ([portfolio-book.md](portfolio-book.md)):** a combined multi-bot backtest now exists. A
  buy-and-hold SPY core never beats SPY and breaks the live drawdown limits; `regime_etf` sized by weight (a
  regime-timed core) gives +118%, Sharpe 0.90, drawdown −10.6% over 8 years vs SPY +185%, 0.72, −33.7%, and
  the stock bots add nothing reliable on top (their Sharpe swings 0.43–1.11 with the slot limit). Making it the
  centre of the book: **approved and applied to the paper account 2026-09-19** (regime_etf 60% on SPY by weight, stock
  bots 40%). Next: 60–90 days of paper results, then decide on leverage.
  **32-year check the same day ([leverage-study.md](leverage-study.md)):** as deployed the core earns 5.7% a year
  (Sharpe 0.37) on SPY since 1994 vs 10.9% (0.51) held; dropping the trail and the tight stop gives ~8% at 0.5 with
  a −24% drawdown. Leverage on it is off the table. Proposed: remove the trail and widen the stop (awaiting the user).
  **Resolved the same night ([drawdown-study.md](drawdown-study.md)):** the user set a −30% drawdown limit and asked for
  the best approach to be chosen. `trend_core` (200-day average with a 3% band, unlevered) replaces the timed core:
  10.2% a year, Sharpe 0.64, −22.8% since 1994 (SPY 10.8%, 0.51, −55%), robust across settings and both halves,
  parity 0 differences. Live at 80%, stock bots 20%, breaker −20/−25/−30%.

## Phase 2 — Data and execution realism

- [x] **Real intraday data.** Done 2026-09-15 for history: `MassiveProvider` backfilled 2 years of 5-minute bars
  (82 symbols, 3.1 M bars, prices match yfinance) and the 6 intraday bots were re-run on ~500 sessions (`--provider
  massive`). Result: **all six lose after costs, in both halves** (profit factor 0.14–0.84; orb_v2 −14.5%, gap_fill
  −11.8%); the old "vwap_pullback is positive" read was small-sample noise. Live real-time data (IBKR paper, Alpaca
  IEX or Massive's $199 plan) is still open but only matters if an intraday edge appears. See
  [strategies.md](strategies.md) and [data-sources.md](data-sources.md).
- [ ] **Slippage model.** Replace the flat 0.05% with spread × liquidity × volatility; measure real slippage on
  paper fills and calibrate.
- [ ] **Better order types.** Market-on-open or limit orders for swing entries instead of plain market orders.
- [ ] **Connect the IBKR paper account** (still paper money) for realistic fills, borrow and fees.

## Phase 3 — Add edges that diversify

- [ ] **DECISION NEEDED (by 2026-10-15): paid survivorship-free data for small caps.** Norgate Data Platinum ($346.50 /
  6 months; delisted stocks and index membership from 1990) or EODHD Fundamentals ($59.99 / month). Until it is ruled,
  small-cap research runs on free data and none of its results may be given capital
  ([data-sources.md](data-sources.md#survivorship-free-data-for-small-caps-decision-pending)).
- [ ] **Small and mid caps, concentrated momentum** (Stage 2 of [goal-40-plan.md](goal-40-plan.md)). The untested
  small-account advantage: every earlier "no edge" result was on S&P 500 large caps. Started 2026-09-20 on free data.
  Gate: out-of-sample Sharpe ≥ 0.8 after 0.2–0.5% costs on survivorship-free data, two samples, both halves; sleeve
  capped at about a third of the account (user's drawdown limit −30%).
  **First look on free data, 2026-09-20 ([smallcap-momentum.md](smallcap-momentum.md)):** no momentum spread in small and
  mid caps (top 50 11.9% vs bottom 50 11.1%); on today's S&P 1500 members top-20 momentum earns 22.6% a year but only
  9.9% in 2001–2013 (universe 12.2%), and the 2014–2026 strength cannot be separated from hindsight in the member
  list; drawdowns −47% to −80%. Gate not met and not testable on this data. Open: one clean run on paid data.

- [ ] **Multi-asset trend following** (SPY, international, bonds, gold, commodities ETFs): decades of evidence
  and low correlation to the stock bots. Highest expected value of any new bot. **Designed 2026-09-19** as
  Approach B (broad risk-parity rotator) — the same engine as the dual-momentum item below, with a
  `select_mode` flip. **Not built: Approach A failed (below), and a frictionless pre-check of B on 2019–2026 gives
  Sharpe ≤ 0.62 vs SPY's 0.72 (drawdown −13%, mostly thanks to gold). A drawdown reducer, not a way to beat SPY;
  the user decides whether to build it** ([dual-momentum.md](dual-momentum.md)). Spec:
  [superpowers/specs/2026-09-19-dual-momentum-rotator-design.md](superpowers/specs/2026-09-19-dual-momentum-rotator-design.md).
- [x] **Dual momentum / sector rotation** on ETFs, monthly, low cost. **Built and tested 2026-09-19: fails the gate**
  (`dual_momentum`, Approach A, Antonacci GEM shape: SPY / EFA, else AGG, else cash). 8 years: Sharpe 0.39 vs SPY
  0.72, return +60% vs +185%, drawdown −22% vs −34%; 0 of 288 parameter combinations beat SPY's Sharpe over 5 or 8
  years; walk-forward trails SPY in all 4 test years. Stays registered at 0%; do not lever it. It did add reusable
  engine hooks (weight-based sizing, cross-symbol history, regime exemption) with 0 parity differences. Results:
  [dual-momentum.md](dual-momentum.md). Spec:
  [superpowers/specs/2026-09-19-dual-momentum-rotator-design.md](superpowers/specs/2026-09-19-dual-momentum-rotator-design.md).
- [ ] **Something useful to hold in risk-off.** Bonds or T-bills instead of idle cash when the regime flag is off.
- [ ] **Quality or low-volatility tilt** inside the momentum book to cut its crash risk.
- [x] **Analyst rating changes, TipRanks-style.** Tested 2026-09-13 on 166,770 Yahoo ratings (300 firms, 2012–2026,
  whole S&P 500): no edge. The reaction is priced on the rating day (+1.5% / −1.6%); the lift after the next open is
  ≤ 0.09% at 20 days, below the 0.12% round-trip cost, and inconsistent across samples A, B and 2021+. Ranking firms
  by past calls does not persist (correlation ≈ 0). Not built. One weak lead for later: small target raises (< 10%)
  precede −0.2% to −0.5% over 20 days in every sample, a possible entry veto. See [analyst-ratings.md](analyst-ratings.md).
- [x] **Insider cluster buying (SEC Form 4).** Tested 2026-09-13 on SEC data 2006–2026 (~50 clusters a year across the
  S&P 500, ~7 a year on an 80-stock sample): no reliable edge. Nothing at 5/20 days; the 60-day drift over the
  universe is +1.4% (t 2.6) overall but +1.0% (t 1.5) after 2016 and negative since 2021. CEO/CFO buys are strongest
  but fading too. Not built; at most a small "smart score" add-on later. See [insider-buying.md](insider-buying.md).
- [x] **Machine-learning ranker (freqtrade FreqAI style).** Gradient boosting and tuned LightGBM, walk-forward, two
  samples: no edge over simple 12-1 momentum; the "big rise" model only learned volatility. Not built.
- [x] **Grid bot (GitHub grid-bot projects).** Long-only ETF grid vs buy-and-hold: lower Sharpe out of sample
  (0.85 vs 0.99) and a fraction of the return. Not built.
- [ ] **Retire what fails.** Any bot that fails Phase 4 on the fixed universe goes to 0%.

## Phase 4 — Robust validation and tuning

- [ ] **Thorough optimization** (80+ stocks) for momentum and earnings gap after Phase 0.
- [ ] **Robustness maps.** A setting is only accepted if its neighbors also work (no isolated peaks).
- [ ] **Rolling walk-forward.** Re-optimize on a rolling window and score only the following unseen year.
- [x] **Calmar objective in the optimizer** (freqtrade loss function): rank by return per unit of drawdown.
- [ ] **Re-test RSI(2) with the low-profit lock.** Freqtrade-style protections are in the engine
  (`--protections`); they hurt most bots, but RSI(2) + low-profit lock improved on both samples, just not in the
  latest walk-forward year. Re-test after the Phase 0 fixes; if it holds, add the lock to the live agent (it is
  backtest-only today).
- [ ] **Evidence gates before capital.** Minimum trades, Monte Carlo drawdown, positive out-of-sample years.

## Phase 5 — Prove it live on paper, then operate

- [ ] **Paper probation: 3 months** per bot, tracking live vs backtest (return, win rate, slippage). Kill rule
  when live results fall outside the expected range.
- [ ] **Keep the engine running.** Auto-start on login (launchd); later Railway with authentication.
- [ ] **Alerts** on breaker trips, agent errors and fills (email or Telegram).
- [ ] **Monthly review** of each bot against its expected range; rebalance capital by evidence.

## Phase 6 — Anomaly detection (ported from an anomaly detector 2.11)

Watch the bots, the data and the market for behaviour that does not look normal. Method and results:
[anomaly-watchdog.md](anomaly-watchdog.md).

- [x] **Bot behavior watchdog.** anomaly detection port in `auto_invest/anomaly/`: each bot's normal days (intraday) or weeks
  (swing) learned from its backtest, the current period scored every 15 minutes, alert at 0.75, automatic pause at 0.9,
  shown on the Overview and each bot's Log section. Zero false alarms on held-out history for all 14 bots.
- [x] **Anomaly scanner (stock prices).** Tested whether unusual candle patterns predict rises: event study on 160
  stocks, walk-forward pre-rally pattern matching, and four backtests against control groups. Result: anomaly predicts
  bigger moves, not direction; nothing beat SPY. Bot kept at 0% for reproducibility. See
  [anomaly-scanner.md](anomaly-scanner.md).
- [x] **Anomaly veto for other bots.** Skipping entries in abnormal stocks, backtested on all 7 daily bots: see
  [anomaly-scanner.md](anomaly-scanner.md). Not enabled.
- [ ] **Live-vs-backtest drift.** As paper trades accumulate, flag bots whose sessions keep landing in the watch band
  and feed the Phase 5 kill rule.
- [ ] **Full-history baseline.** Stored backtests keep only the last 300 trades; keep all of them, and add clean live
  sessions to the baseline over time with the anomaly detector's FIFO window.
- [ ] **Abnormal-market-day filter.** A symbol's trading day as a session of 5-minute bar tokens (direction, range vs
  ATR, volume vs normal); mean-reversion bots stand aside on anomalous days, breakout bots prefer them. Prove it with
  a backtest before it gates any trade.
- [ ] **Data-quality guard.** Score each day's bars for gaps, zero volume and stale prices; block trading on bad data.
- [ ] **Time decay and smooth scores.** Weight recent sessions more and replace the all-or-nothing per-category
  probability with a continuous score, so risk ranks unusual days better.

Real money only after Phase 5 passes, and only with explicit instruction (IBKR live gates stay closed).
