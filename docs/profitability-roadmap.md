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
- [ ] **Cash earns interest.** SimBroker and the backtester pay 0% on idle cash; the bots sit mostly in cash,
  and T-bills pay ~4–5%. Add a cash yield (setting, default the T-bill rate) or park idle cash in a T-bill ETF.
  This alone changes the comparison with SPY materially.
- [ ] **Benchmark everywhere.** Show SPY buy-and-hold (and a 60/40 portfolio) next to every backtest, plus
  excess return and return/drawdown, on the Performance and Research pages.
- [ ] **Survivorship bias.** The universe is today's index members. Use point-in-time membership (historical
  S&P 500 constituent changes) or at minimum report the bias size on a sample.
- [x] **Look-ahead and warm-up bias check** (after freqtrade's analysis tools): `python -m auto_invest.backtest bias`.
  No indicator looks ahead; the one warm-up mismatch (candlestick bot's 200-day EMA on a 320-bar window) was fixed by
  giving daily backtests the live agent's 2 years of history. See [github-research.md](github-research.md).
- [ ] **Backtest ↔ live parity test.** The backtester and the live StrategyAgent are separate code paths.
  Replay the live agent over historical bars through SimBroker and require the same trades as the engine.
- [ ] **Exchange holidays and half days.** Market hours ignore holidays and 13:00 early closes (the 15:55
  intraday flatten is wrong on half days). Use an exchange calendar.
- [ ] **Faster engine.** One daily backtest takes 60–75 s on 80 stocks. Precompute indicators per symbol
  (vectorized) so full-universe tests, thorough optimization and rolling walk-forward become practical.

## Phase 1 — Stop the known losses

- [ ] **Capital adds up to 123%.** Normalize allocations to ≤ 100% (with a cash reserve).
- [ ] **Intraday bots hold 38% of capital with negative results after costs.** Put them on probation at
  0–2% each until real intraday data (Phase 2) shows an edge after costs.
- [ ] **Demote weak swing bots.** TTM squeeze and candlestick confluence are near zero in every variant:
  minimal capital until they pass Phase 4 checks. Earnings gap needs a fair test first (too few trades).
- [ ] **Apply the one clean optimization.** Regime ETF trend: stop 2× ATR instead of 3× (better in both halves).
- [ ] **Correlation-aware allocation.** Most swing bots are long US large caps and move together. Weight bots by
  inverse volatility / risk parity using backtest return correlations instead of fixed percentages.
- [ ] **Capital efficiency.** 1% risk per trade on 5–20% slices leaves most equity idle. Add portfolio-level
  volatility targeting (e.g. 10% annual), with the regime ETF bot as a larger core holding.

## Phase 2 — Data and execution realism

- [ ] **Real intraday data.** yfinance polling is delayed and only 60 days of 5-minute history exist. The Massive
  free plan (key in `.env`) has 2 years of minute bars: backfill them so intraday backtests cover ~500 sessions instead
  of 7–26. Live real-time: IBKR paper account, Alpaca's free IEX feed, or Massive's $199 plan. See
  [data-sources.md](data-sources.md).
- [ ] **Slippage model.** Replace the flat 0.05% with spread × liquidity × volatility; measure real slippage on
  paper fills and calibrate.
- [ ] **Better order types.** Market-on-open or limit orders for swing entries instead of plain market orders.
- [ ] **Connect the IBKR paper account** (still paper money) for realistic fills, borrow and fees.

## Phase 3 — Add edges that diversify

- [ ] **Multi-asset trend following** (SPY, international, bonds, gold, commodities ETFs): decades of evidence
  and low correlation to the stock bots. Highest expected value of any new bot.
- [ ] **Dual momentum / sector rotation** on ETFs, monthly, low cost.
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
