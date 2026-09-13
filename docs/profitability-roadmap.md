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

- [ ] **Representative backtest universe.** Backtests take the first 80 names of the S&P 500 list, which is
  sorted by company name: 71 of 80 start with A or B; the optimizer's quick mode (30) is almost only "A".
  Fix: a liquidity-ranked or seeded-random sample across the whole index (and the full index once the engine
  is faster). Re-run every backtest and optimization afterwards.
- [ ] **Cash earns interest.** SimBroker and the backtester pay 0% on idle cash; the bots sit mostly in cash,
  and T-bills pay ~4–5%. Add a cash yield (setting, default the T-bill rate) or park idle cash in a T-bill ETF.
  This alone changes the comparison with SPY materially.
- [ ] **Benchmark everywhere.** Show SPY buy-and-hold (and a 60/40 portfolio) next to every backtest, plus
  excess return and return/drawdown, on the Performance and Research pages.
- [ ] **Survivorship bias.** The universe is today's index members. Use point-in-time membership (historical
  S&P 500 constituent changes) or at minimum report the bias size on a sample.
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

- [ ] **Real intraday data.** yfinance polling is delayed and only 60 days of 5-minute history exist. Use
  Interactive Brokers (paper account: real-time bars + years of 1-minute history) or Alpaca's free minute data.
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
- [ ] **Retire what fails.** Any bot that fails Phase 4 on the fixed universe goes to 0%.

## Phase 4 — Robust validation and tuning

- [ ] **Thorough optimization** (80+ stocks) for momentum and earnings gap after Phase 0.
- [ ] **Robustness maps.** A setting is only accepted if its neighbors also work (no isolated peaks).
- [ ] **Rolling walk-forward.** Re-optimize on a rolling window and score only the following unseen year.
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
