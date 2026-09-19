# Strategies

All strategies live in `auto_invest/strategies/`, implement the `Strategy` interface (`signals()` on
completed bars, `manage()` per open position) and are registered in `registry.py`. Every rule and
parameter traces to `research.md`; the evidence rating is the honest one from that review. Default
capital allocation is the share of equity the agent may deploy; the dashboard can change it.

| Key | Name | Timeframe | Evidence | Default slice | Research |
|---|---|---|---|---|---|
| regime_etf | Regime ETF Trend | daily | strong | 15% | §1 |
| xs_momentum | 12-1 Cross-Sectional Momentum | daily | strong | 25% | §3 |
| rsi2_reversion | Connors RSI(2) Mean Reversion | daily | moderate | 12% | §2 |
| orb_stocks_in_play | Opening Range Breakout, 5-minute (superseded by orb_v2) | 5-min | moderate | 0% | §5 |
| donchian_breakout | Donchian 20/10 Breakout | daily | moderate | 15% | §1 |
| earnings_gap | Earnings Gap-and-Go | daily | moderate | 0% (Phase 1) | §7 |
| ttm_squeeze | TTM Squeeze Volatility Breakout | daily | weak | 0% (Phase 1) | §6 |
| candle_confluence | Candlestick Confluence | daily | weak | 8% | §4 |
| anomaly_scanner | Anomaly Scanner (anomaly detection), research only | daily | weak | 0% | [anomaly-scanner.md](anomaly-scanner.md) |
| trend_core | **Trend Core** (SPY above its 200-day average with a 3% band, else T-bills); the live core at 80% | daily | strong | 0% (80% live) | [drawdown-study.md](drawdown-study.md) |
| core_holding | Core Holding (buy and hold SPY or 60/40 with idle capital), off | daily | strong | 0% | [portfolio-book.md](portfolio-book.md) |
| dual_momentum | Dual Momentum Rotator (GEM: SPY / EFA, else AGG, else cash), failed its gate | daily | strong (literature), none (our test) | 0% | [dual-momentum.md](dual-momentum.md) |

News sentiment (Claude or rule scorer) is a filter on all of them: a symbol with two or more negative
headlines in three days, or sentiment ≤ −0.5, is vetoed for new longs (when the profile's veto is on),
and a ±25% sizing tilt follows the score.

## The combined book (2026-09-19)

**Superseded the same night: the live core is now `trend_core` at 80% with the stock bots at 20%
([drawdown-study.md](drawdown-study.md)); regime_etf is at 0%.** What follows is the path that led there.

Phase 1 allocations are the code defaults (table above; the 6 intraday bots are at 0% too) and regime_etf's stop is
2× ATR. **Live since 2026-09-19 the paper account runs the timed core:** regime_etf 60% on SPY with
`position_weight=1.0`, xs_momentum 17%, donchian 10%, rsi2 8%, candle 5% (saved settings, not code defaults).
All bots can now be backtested together on one account (`backtest/portfolio.py` `Book`), and the backtester applies
the live risk-off entry block. Result: the stock-bot book's Sharpe depends on the position-slot limit (0.43–1.11) and
is not a stable edge; a buy-and-hold SPY core never beats SPY; a **regime-timed core** (`regime_etf` with
`position_weight`) gives +118%, Sharpe 0.90, drawdown −10.6% over 8 years against SPY's +185%, 0.72, −33.7%, with or
without the stock bots. Details and the decisions for the user: [portfolio-book.md](portfolio-book.md).
**The results table further down predates the risk-off block and the 2× stop and needs a re-run.**

**32-year check (2026-09-19, [leverage-study.md](leverage-study.md)):** on SPY since 1994 the timed core as deployed
earns 5.7% a year (Sharpe 0.37) vs 10.9% (0.51) held; without the trail and the stop the same regime rule earns
7.7–8.6% (0.49–0.54) with a −24% drawdown vs −55%. Leverage on it (2×, 3×, real and synthetic funds) never
approaches the 40% goal and brings −52% to −90% drawdowns.

## Dual-momentum rotator: built 2026-09-19, failed its gate

`dual_momentum` holds the better of SPY and EFA by 12-1 return if it beats the T-bill hurdle, else AGG, else cash;
monthly; sized by portfolio weight (`Signal.target_weight`), not by the 7.5% per-name cap. Over 8 years its active
Sharpe is 0.39 against SPY's 0.72 (return +60% vs +185%, drawdown −22% vs −34%), and none of 288 parameter
combinations beats SPY's Sharpe over 5 or 8 years. It stays at 0% and should not be levered. Rules, the three engine
hooks it needed, parity (0 differences), the robustness map, walk-forward and the Approach B pre-check are in
[dual-momentum.md](dual-momentum.md).

## Rules (long only in v1)

**regime_etf** — SPY/QQQ. Long when close > SMA(200) and 12-month return > T-bill hurdle (4.5%),
evaluated monthly or when the condition turns on; stop 3×ATR(14), chandelier trail 4×ATR; exit when the
regime turns off. Also publishes the risk-on/off flag every other long strategy respects.

**xs_momentum** — S&P 500 stocks (ETFs excluded), price ≥ $10, ADV ≥ $10M, above SMA(200). On the
first bar of each month rank by `close[t−21]/close[t−252] − 1`, take the top 20 with inverse-vol weights
(target 15% vol), stop 3×ATR, chandelier 4×ATR, minimum 20-bar hold; rebalance out when the score turns
negative or price drops below SMA(200). Absolute-momentum gate via the regime flag.

**rsi2_reversion** — above SMA(200), RSI(2) < 10, ADX(14) < 30, no earnings within 5 days, ADV ≥ $5M.
Exit when close > SMA(5) or RSI(2) > 70, time stop 7 bars, disaster stop 3×ATR. Deeper oversold sizes
bigger.

**donchian_breakout** — close above the prior 20-bar high with rising ATR(20) (vs 5 bars ago), above
SMA(200), ADV ≥ $5M. Stop 2×ATR, chandelier 3×ATR, exit on close below the prior 10-bar low. No short
breakdowns.

**ttm_squeeze** — Bollinger(20, 2σ) inside Keltner(20, 1.5×ATR) for ≥ 6 bars, then the first bar the
squeeze releases with a positive momentum histogram, above SMA(200). Stop 1.5×ATR, chandelier 3×ATR, exit
after two negative histogram bars.

**candle_confluence** — bullish engulfing / hammer / morning star / three white soldiers (weighted score
≥ 0.6) only with confluence: pullback below SMA(20) inside an uptrend (above SMA(200)), volume > 1.5×
20-day average, low within 1×ATR of the 20-day low. Buy-stop above the pattern high, stop below the
pattern low, target 2R, breakeven after +1R, RSI(2) > 70 exit, 10-bar time stop. Inside-bar breakout
variant above EMA(200) with chandelier trail. Patterns never trade without the context filters.

**anomaly_scanner** — anomaly detection anomaly score of each stock's last 5 daily candles against its own prior year.
Breakout mode: anomaly ≥ 0.6 on a strong up day with ≥ 1.5× volume above the 50-day average; dip mode: anomaly ≥ 0.6
on a sharp down day above the 200-day average. Tested against control groups and SPY; it predicts the size of the
next move, not its direction, so it holds 0% ([anomaly-scanner.md](anomaly-scanner.md)).

**orb_stocks_in_play** — at 9:35 ET rank the watchlist by opening-range relative volume (vs the prior 14
sessions), keep the top 20 with RVOL ≥ 1, price ≥ $5, daily ATR ≥ 1% of price, opening candle green and
not a doji. Buy-stop at the opening-range high, stop 0.10×daily ATR below (min 0.2%), no target, optional
VWAP-loss exit, flatten at 15:55 ET. Entries allowed 9:35–10:30 only.

**earnings_gap** — gap up ≥ 5% on ≥ 3× average volume, close in the top 25% of the day's range, price
≥ $10, ADV ≥ $10M, not vetoed by sentiment. Enter next open, stop at the gap-day low (max 15%), chandelier
3×ATR, exit if price closes below the gap-day low, 20-bar time stop.

## Fast intraday strategies (v2, 1-minute bars, flat by 15:55 ET)

Rules from [research-intraday.md](research-intraday.md). All long-only. Candle patterns (pin bar, two-bar and
three-bar reversals, engulfing, hammer, morning star) are entry *triggers* used only inside a VWAP / relative
volume / time-of-day context gate, because the intraday evidence for patterns on their own is negative.

| Key | Name | Evidence | Default slice | Research |
|---|---|---|---|---|
| orb_v2 | Opening Range Breakout v2 (stocks in play) | moderate | 10% | §3 |
| noise_band_momentum | Intraday noise-band momentum on SPY/QQQ, VWAP trail | moderate | 10% | §2 |
| last30_momentum | Last-30-minute market momentum on SPY/QQQ | moderate | 5% | §6 |
| gap_fill | Small gap fill with 15-minute confirmation | moderate | 5% | §5 |
| vwap_pullback | VWAP first pullback on active names, candle trigger | weak | 5% | §2, §4, §1 |
| intraday_reversal | Reversal candle at the −2σ VWAP band on range days | weak | 3% | §1 |

**orb_v2** — universe from the stocks-in-play scanner (price ≥ $5, ADV ≥ 1M shares, ATR14 ≥ $0.50); opening
range = first 5 minutes; opening candle must be green and not a doji; opening RVOL ≥ 1 vs the prior 14
sessions; top 20 by RVOL. Buy-stop at OR high + $0.01, valid until 15:30; stop = entry − 0.10×ATR14
(`stop_mode="or_low"` puts it under the opening-range low); no target; market-on-close. Partial/breakeven/
trailing are available as parameters and off by default, following the research on exits.

**noise_band_momentum** — SPY/QQQ. For each minute of day, σ = mean absolute move from the open over the
prior sessions; upper band = max(open, prior close) × (1 + σ). Long when a 5-minute check closes above the
band (09:35–15:30); stop at max(VWAP, lower band); size scaled to a 2% daily volatility target; exit when the
close falls back below max(VWAP, band) or at the close; stop trails to VWAP.

**last30_momentum** — SPY/QQQ. At 15:30 go long if the first half-hour return (10:00 close vs prior close)
is positive and larger than half of the expected half-hour noise; stop 0.3%; market-on-close.

**gap_fill** — gap down of at most 0.30×ATR14 (and at least 0.1%), no earnings within a day, no negative
news, first 15-minute candle closes back toward the prior close. Market entry, target = prior close, stop
0.6×ATR14 below, time stop 11:00 ET.

**vwap_pullback** — cumulative RVOL ≥ 2, price above a rising VWAP, ADX(14) > 25 on 1-minute bars, a pullback
to within 0.10×ATR14 of VWAP that held, and a bullish reversal candle on the last bar (score ≥ 0.6). Buy-stop
above the trigger bar, valid 3 bars; stop under the trigger low (or 0.30×ATR); half off at +1R and stop to
breakeven; stop trails to VWAP; exit after 3 closes below VWAP; no-progress time stop (0.5R in 30 bars).
Skips 11:30–13:30.

**intraday_reversal** — range day only (opening-range and gap small vs ATR), cumulative RVOL ≤ 1.5, last bar
pierces the −2σ VWAP band and closes back above it, bullish reversal candle, volume ≥ 1.5× the prior 20
bars. Market entry, target VWAP, stop 0.5σ beyond the band, 30-bar time stop, at most 2 trades per name
per session.

Fast-layer risk (per profile): 0.5% risk per trade, 3 open positions and 25 entries per agent per day, a
per-agent daily loss cap of 1.5% of equity that pauses entries for the session. The previous `orb_stocks_in_play`
(5-minute) agent stays registered at 0% weight for comparison backtests.

### Intraday backtest results (real data, 5-minute bars, 59 sessions)

Generated 2026-09-12 with `python -m auto_invest.backtest run --strategy <key> --interval 5m` on 42 sessions
(2026-07-15 to 2026-09-11) of 5-minute yfinance bars, moderate profile, 0.05% slippage + $0.005/share.
Stops are evaluated on bar lows, so on 5-minute bars tight stops are hit more often than they would be on a
1-minute stream; treat these as a stress test, not the live expectation.

| Strategy (variant) | Trades | Trades/day | Win % | Profit factor | Avg R | Profitable days | Total return |
|---|---|---|---|---|---|---|---|
| orb_v2, stop 0.10×ATR (paper) | 70 | 2.8 | 11% | 0.37 | −0.93 | 8/25 | −1.6% |
| orb_v2, stop at OR low (**new default**) | 70 | 2.8 | 41% | 0.82 | −0.13 | 8/25 | −0.6% |
| orb_v2, stop 1.0×ATR | 70 | 2.8 | 44% | 0.66 | −0.10 | 8/25 | −1.4% |
| noise_band_momentum | 15 | 2.1 | 13% | 0.06 | −0.29 | 0/7 | −0.2% |
| last30_momentum | 27 | 1.5 | 15% | 0.05 | −0.33 | 2/18 | −0.3% |
| gap_fill | 87 | 3.3 | 45% | 0.37 | −0.05 | 9/26 | −0.9% |
| vwap_pullback | 22 | 1.4 | 64% | 1.43 | 0.00 | 10/16 | +0.2% |
| intraday_reversal | 10 | 1.4 | 40% | 0.84 | 0.00 | 4/7 | −0.0% |

### Reading the intraday results

- **Nothing here is proven yet.** Six weeks of 5-minute bars is far below the research go-live gate
  (≥ 500 trades over ≥ 3 years of 1-minute data). Only `vwap_pullback` was positive, on 22 trades.
- **Tight stops are the killer on coarse bars.** The paper's 0.10×ATR ORB stop produced an 11% win rate;
  moving the stop under the opening-range low lifts it to 41% with a profit factor near 0.8. The OR-low stop
  is now the default; both variants stay one parameter away (`stop_mode`, `stop_atr_mult`).
- **Index-ETF strategies (noise band, last-30) lost on almost every trade** in this window. Their published
  edge is a few basis points per day and needs sub-minute fills; with 5-minute bars and 0.05% slippage the
  costs dominate. They stay at small slices for paper collection only.
- **Costs and sample size**: at 1–3 trades per day per agent, the fast layer can produce the 500-trade sample
  the research demands within a few months of paper trading; the dashboard's fast-layer panel tracks it.
- **Recommendation**: run the fast layer on paper with the default 3–10% slices, connect IBKR streaming for
  1-minute (or 5-second) bars, and re-run `--interval 1m` backtests once IBKR history is available. Do not
  give any intraday agent more capital until its live paper expectancy after costs is positive over ≥ 200
  trades.

### Intraday backtest results (real data, 5-minute bars, ~500 sessions, Massive)

Generated 2026-09-14 with `python -m auto_invest.backtest run --strategy <key> --provider massive --interval 5m
--days 800 --tag massive_5m_2y` on the Massive-backed cache (2024-09-13 to 2026-09-11, see
[data-sources.md](data-sources.md#backfill-done-2026-0913-14-2-years-of-5-minute-bars)), moderate profile, same
costs as the 59-session run (0.05% slippage + $0.005/share). "Sessions" is trading days on which the strategy
placed at least one trade, not the full 500-session calendar. Same caveat as before: stops resolve on bar lows,
so 5-minute bars trigger tight stops more than a 1-minute stream would.

| Strategy | Trades | Trades/day | Win % | Profit factor | Avg R | Sharpe | Max DD | Profitable days | Total return |
|---|---|---|---|---|---|---|---|---|---|
| orb_v2 (OR-low stop) | 1363 | 3.18 | 37% | 0.72 | −0.13 | −4.95 | −14.7% | 158/429 | −14.5% |
| noise_band_momentum | 620 | 3.43 | 15% | 0.36 | −0.29 | −9.51 | −4.7% | 26/181 | −4.7% |
| last30_momentum | 438 | 1.74 | 19% | 0.14 | −0.31 | −15.12 | −4.3% | 46/252 | −4.3% |
| gap_fill | 1158 | 2.98 | 43% | 0.34 | −0.07 | −13.14 | −11.8% | 151/389 | −11.8% |
| vwap_pullback | 557 | 2.02 | 45% | 0.84 | −0.06 | −2.26 | −3.3% | 115/276 | −2.3% |
| intraday_reversal | 189 | 1.56 | 39% | 0.54 | −0.23 | −4.81 | −1.6% | 50/121 | −1.6% |

First half (2024-09-13 to ~2025-09-15) vs second half (~2025-09-15 to 2026-09-11), full trade set (not the
300-trade JSON truncation), same costs:

| Strategy | Half | Trades | Win % | Profit factor | Avg R | Profitable days | Total return |
|---|---|---|---|---|---|---|---|
| orb_v2 | 1st | 651 | 39% | 0.74 | −0.11 | 80/206 | −6.2% |
| orb_v2 | 2nd | 713 | 36% | 0.71 | −0.14 | 79/224 | −8.7% |
| noise_band_momentum | 1st | 291 | 17% | 0.48 | −0.27 | 13/81 | −1.8% |
| noise_band_momentum | 2nd | 329 | 14% | 0.26 | −0.31 | 13/100 | −3.0% |
| last30_momentum | 1st | 208 | 22% | 0.19 | −0.30 | 25/118 | −2.0% |
| last30_momentum | 2nd | 230 | 16% | 0.09 | −0.32 | 21/134 | −2.3% |
| gap_fill | 1st | 528 | 43% | 0.32 | −0.07 | 68/182 | −5.9% |
| gap_fill | 2nd | 632 | 43% | 0.37 | −0.07 | 84/208 | −6.2% |
| vwap_pullback | 1st | 307 | 43% | 0.83 | −0.06 | 54/135 | −1.3% |
| vwap_pullback | 2nd | 251 | 47% | 0.87 | −0.06 | 62/142 | −0.9% |
| intraday_reversal | 1st | 121 | 40% | 0.56 | −0.22 | 30/67 | −0.9% |
| intraday_reversal | 2nd | 68 | 37% | 0.51 | −0.25 | 20/54 | −0.7% |

Full data behind both tables: `reports/massive_intraday_halves.json` (git-ignored; regenerate with the script referenced in
data-sources.md if needed) and `reports/backtests/*__massive_5m_2y.json`.

**Verdict, ~500 sessions vs the old 42-session (59-day) run:**

- **All six lose money after costs at this sample size, and all six stay negative in both halves** — this is
  not a regime-specific fluke or a small-sample illusion. Profit factor is below 1.0 for every strategy in
  every half.
- **The two that looked closest to working on 6 weeks of data now clearly do not.** `vwap_pullback` was
  +0.2% (profit factor 1.43, 22 trades) and `intraday_reversal` was ~0.0% (profit factor 0.84, 10 trades) in
  the old run; on 500+ trades both are firmly negative (profit factor 0.84 and 0.54). They are still the
  *least bad* of the six and the only two with a win rate near or above 40%, but "least bad" is not an edge.
- **orb_v2 got worse with more data**, not better: −0.6% on 70 trades became −14.5% on 1363 trades, with the
  loss concentrated in more sessions (429 vs 25) rather than a few outliers (avg loss per trade is close to
  the old run's; it is simply losing consistently at scale). Second half is worse than the first (−8.7% vs
  −6.2%, profit factor 0.71 vs 0.74).
- **noise_band_momentum and last30_momentum remain the weakest** (profit factor 0.36 and 0.14, win rate 15%
  and 19%), consistent with the old run's read that these SPY/QQQ momentum edges need sub-minute fills that
  5-minute bars and 0.05% slippage erase. Both deteriorate in the second half.
- **gap_fill** is stable but negative across both halves (−5.9% then −6.2%): a real, consistent cost drag
  rather than noise.
- **Reading the go-live gate**: ≥ 500 trades is now met for every strategy except `intraday_reversal` (189).
  The research gate (§ [research-intraday.md](research-intraday.md#recommended-fast-strategy-set-for-v2-ranked-by-evidence--implementability))
  also wants ≥ 3 years of 1-minute data; this is 2 years of 5-minute bars, so it is a large step up from the
  old evidence but still short of the full gate. It is enough evidence to act on now: **none of the six show
  a costed edge, in either half of the sample.**
- **Recommendation**: this supersedes the old "give paper trading a few months to build a sample" plan —
  the sample now exists and the answer is no. Do not raise intraday allocations; the roadmap Phase 1
  "intraday bots on probation" call was directionally right and should move to **demote further / cut**
  rather than "wait and see," pending the user's roadmap decision (see next-steps.md item 4).

## Backtest vs live (parity)

The backtester (`backtest/engine.py`) and the live `StrategyAgent` are separate code paths. `backtest/replay.py`
replays the real live agent over historical daily bars, one session at a time with a frozen clock
(`auto_invest/clock.py`), through a real SimBroker: at 09:31 queued exits and entries execute at the open, during the
session buy-stops trigger and the SimBroker checks every stop and target on the day's bar, at 16:05 the agent manages
positions on the completed bar and computes the next signals. `tests/test_parity.py` requires identical trades
(symbol, entry and exit day, quantity, entry and exit price, P&L after costs, exit reason) and the same equity curve
for rsi2_reversion, donchian_breakout, candle_confluence, ttm_squeeze, xs_momentum and regime_etf on synthetic data;
`python -m auto_invest.backtest parity [--strategy k --symbols 20 --years 3]` does the same on real bars and writes
`reports/parity.json`.

Divergences the replay found (2026-09-13) and how they were resolved, the live agent being the reference unless a
broker could not do what it did:

| Divergence | Before | Now (both paths) |
|---|---|---|
| Regime gate | Backtests: SPY 12-month return > 0%. Live: > 4.5% T-bill hurdle | The live rule (`regime_etf.regime_series`) everywhere |
| Exits decided after the close (signal exits, time stops) | Live SimBroker filled them at the close, after hours; the backtest used the next open for signal exits and the bar's close for time stops | Daily bots queue them and exit at the next open (a broker would not fill a market order after the close) |
| Management on the entry bar | Backtest skipped `manage()`, trailing and the entry bar's high; live managed after the entry day's close | Managed on the entry bar in both |
| Stop and target fills on a bar | Backtest: stop at the stop, but at the close on the entry bar; SimBroker: at the close whenever the low went through, target always at the level | One rule (`broker/fills.py`): the level, or the open on a gap; stop first when both are hit; only the stop on the entry bar |
| Sizing equity at the open | Backtest marked open positions at that day's close (look-ahead) | Marked at the open, as the live agent sees it |
| Size and R of a buy-stop gapping above its trigger | Backtest sized at the fill; live at the trigger | The trigger (the live agent's reference price) |
| Highest high for trailing stops | Live used the stored high (only saved when the stop moved) and the last bar | Highest high since the entry bar, from the bars |
| Signal window | Live 2 calendar years (~502 bars) vs backtest 504 bars: long EMAs differ | Live trims to the backtester's 504 completed bars |
| Daily buy-stops | Live cancelled them at 15:30 like intraday orders | Day orders valid for the whole session, cancelled after the close |
| Stop raised above the last price after the close | Live clamped it to 0.1% under the price | Clamped only during the session; after the close it is set as computed and fills at the next open, as in the backtester |
| Realized P&L | Live excluded commissions (win rate, profit factor and half-Kelly counted small losers as winners) | After both commissions |
| Costs | The SimBroker ignored `SLIPPAGE_PCT` / `COMMISSION_*` settings (same defaults) | Built from the same settings as the backtester |
| Order at the open | Backtest entered before it executed queued exits (less cash for new positions) | Queued exits first, then entries, as live |
| Entries allowed per signal run (`ctx.max_new`) | Backtest told strategies 5 even with fewer free slots, so ranking bots (xs_momentum) picked a different subset | min(5, free position slots), as live (found on real bars) |

Before these fixes every one of the 382 trades in the synthetic replay differed (at least by the commissions); after
them all match. On real bars (`parity`, 20-stock sample, 3 years, all 8 daily bots, 823 trades) the last two rows
were found after the synthetic test passed: xs_momentum then had 13 differing trades, now 0.

Intended differences (live-only portfolio guards, neutral in the replay and absent from backtests): the circuit breaker
(drawdown ladder, daily loss, losing streak), sector and correlation caps, the news veto and sentiment sizing tilt,
half-Kelly sizing, the per-bot 10% drawdown pause and capital slices (a backtest gives one bot the whole account),
earnings-date filters (no history of earnings dates), and fills from real quotes instead of daily bars. When cash runs
out, the live agent caps an order at the bot's free capital and the broker rejects one it cannot pay, while the
backtester buys as many shares as the cash allows. Intraday
bots are not covered by the replay: live they act on each completed 1-minute bar from the stream.

## Adding a strategy

1. Subclass `Strategy` in a new module; set `key`, `name`, `timeframe`, `default_weight`, `evidence`,
   `doc_ref`, `warmup_bars`; implement `signals()` and `manage()` with parameters in `default_params()`.
   Read indicators through `strategies/features.py` (`F.last(df, "atr", 14)`, `F.last(df, "sma", "close", 200,
   back=1)`), not by computing them on `df`: live that is the same computation, in a backtest it is read from a
   per-symbol cache computed once. Add new indicators to `FEATURES` only if their value does not depend on where the
   504-bar window starts (rolling windows, short Wilder/EMA periods); compute long EMAs on the window directly.
   `tests/test_features.py` must still show identical backtests with and without the cache.
   Optional hooks (see [dual-momentum.md](dual-momentum.md)): `Signal.target_weight` sizes a position as a fraction
   of the bot's capital instead of by stop risk under the per-name cap; `ctx.history(symbol)` returns any symbol's
   bars up to now (also held ones, which `signals()` does not receive); `respects_regime = False` exempts a bot that
   manages its own defensive rotation from the live risk-off entry block.
2. Decorate with `@register` and add the module name to `registry._load_all`.
3. Add fire / no-fire tests on synthetic bars plus a backtest smoke test (see `tests/test_strategies_*.py`).
4. Backtest: `python -m auto_invest.backtest run --strategy <key>`; review with the vendored
   `backtest-expert` and `edge-strategy-reviewer` skills before giving it capital.
5. Document it here and in `research.md`.

## Backtest results (real data, yfinance)

Every backtest also reports (`auto_invest/backtest/benchmark.py`, `cash.py`):

- **Cash interest.** Idle cash earns the 13-week T-bill yield of each day (Yahoo `^IRX`, about 0% in 2021 and 5% in
  2023; constant `CASH_YIELD` when the history is unavailable), compounded per calendar day. Metrics:
  `interest_earned`, `interest_return`, `total_return_ex_interest` (what trading alone added) and `cash_yield_avg`.
  Sharpe and Sortino are computed on returns in excess of that same T-bill rate (the textbook definition), so interest
  on idle cash does not show up as skill; the optimizer and the benchmarks use the same convention.
- **Benchmarks on the same dates.** SPY bought at the first close and held, and 60/40 SPY/AGG rebalanced at each new
  month, both frictionless with dividends. `benchmarks.spy` / `benchmarks.sixty_forty` hold their total return, CAGR,
  Sharpe, max drawdown and return per drawdown (CAGR / |max DD|, the Calmar ratio), plus the bot's `excess_return`
  over each; `benchmarks.bot` has the bot's own values on the same convention. Intraday bots are compared on
  end-of-day values.

Generated by `python -m auto_invest.backtest run --strategy <key> --years 5` on 2026-09-13 after the Phase 0 fixes
(anomaly scanner: 6 years, the first is learning), window 2021-09-15 to 2026-09-11, with the moderate profile (1% risk
per trade, max 10 positions, 7.5% max notional per name), 0.05% slippage + $0.005/share, next-open execution, the
live regime rule (SPY above its 200-day SMA and 12-month return above 4.5%), idle cash at the daily 13-week T-bill
yield (3.7% a year on average over the window), on a seeded random 80-stock sample of each strategy's universe
(`representative_sample`) with full history and the live agent's 504-bar signal window. "Sharpe, 2nd sample" is the
same bot on 80 different stocks (seed 29). Sharpe is on returns above the T-bill rate. Universe = today's S&P 500
constituents + ETFs (survivorship bias). Returns are on the whole $100k account; the risk rules keep most of it in
cash, which now earns interest ("of which cash interest"). SPY and 60/40 are measured over exactly the same dates
(SPY: +82.6%, 12.9% a year, max drawdown −24.5%, Sharpe 0.57, return/DD 0.53; 60/40 SPY/AGG: +43.5%, 7.5% a year,
−20.7%, Sharpe 0.37, return/DD 0.36). Descriptive, not predictive.

| Strategy | Trades | Win % | Profit factor | Avg R | Sharpe | Sharpe, 2nd sample | Max DD | Total return | of which cash interest | Excess vs SPY | Excess vs 60/40 | Return/DD (SPY 0.53) | MC p95 DD | Walk-forward OOS years (+/−) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| regime_etf | 39 | 49% | 3.30 | 0.47 | 0.81 | n/a (SPY, QQQ only) | -1.0% | +27.5% | +19.0% | -55.1% | -16.0% | 5.02 | -0.5% | 2/0 |
| xs_momentum | 218 | 38% | 1.86 | 0.36 | 0.74 | 0.80 | -5.8% | +52.3% | +15.8% | -30.3% | +8.8% | 1.51 | -2.4% | 2/0 |
| rsi2_reversion | 1341 | 62% | 1.11 | 0.02 | 0.21 | 0.37 | -8.3% | +28.2% | +13.7% | -54.4% | -15.3% | 0.62 | -4.1% | 2/0 |
| donchian_breakout | 497 | 38% | 1.21 | 0.07 | 0.20 | 0.68 | -11.4% | +29.2% | +8.4% | -53.4% | -14.3% | 0.46 | -4.8% | 2/0 |
| earnings_gap | 41 | 24% | 0.61 | -0.33 | -0.56 | -0.01 | -1.5% | +15.0% | +19.4% | -67.6% | -28.5% | 1.86 | -2.7% | 2/0 |
| ttm_squeeze | 255 | 36% | 1.55 | 0.19 | 0.61 | 0.07 | -6.5% | +40.3% | +15.7% | -42.3% | -3.2% | 1.09 | -2.6% | 2/0 |
| candle_confluence | 883 | 36% | 1.23 | 0.16 | 0.48 | 0.33 | -8.6% | +44.5% | +10.3% | -38.1% | +1.0% | 0.89 | -4.6% | 2/0 |
| anomaly_scanner (6 years; SPY +144%) | 341 | 41% | 1.14 | 0.08 | 0.11 | n/a | -5.7% | +23.7% | +14.5% | -120.3% | -47.3% | 0.64 (SPY 0.66) | -3.7% | 3/0 |

Reading it against the market:

- **Nothing beats holding SPY on return.** Every bot trails SPY by 30 to 68 points over the same five years; only
  xs_momentum (+8.8) and candle_confluence (+1.0) beat a 60/40 portfolio.
- **Return per unit of drawdown flatters cash.** Most bots beat SPY's 0.53 because they hold little stock and earn
  T-bill interest. earnings_gap scores 1.86 while its trades lost money (+15.0% total, +19.4% from interest). Judge the
  trading with Sharpe above T-bills: regime_etf 0.81, xs_momentum 0.74 and ttm_squeeze 0.61 beat SPY's 0.57 on this
  sample; on the second sample only xs_momentum (0.80) and donchian_breakout (0.68) do.
- **Interest is a large share of the totals.** Before cash earned interest the table showed −3.7% to +39.9%;
  now 8 to 19 points of each total come from T-bills. Walk-forward years include interest, so they look better than
  the trading alone (earnings_gap went from 0/2 to 2/0 on interest only).
- Compared with the table this replaces (0% cash, a 0% regime hurdle and the pre-parity engine), trade counts moved by
  a few percent (the 4.5% T-bill regime gate, next-open time stops, entry-bar management) and Sharpe fell for most bots
  because it is now measured above the T-bill rate.
- **Re-checked 2026-09-15 on the current engine** (optimizer re-run below): regime_etf, xs_momentum, donchian_breakout,
  earnings_gap and ttm_squeeze reproduce this table exactly. rsi2_reversion is 0.20 / +27.7% (not 0.21 / +28.2%) and
  candle_confluence 0.51 / +45.9% (not 0.48 / +44.5%); in the "2nd sample" column xs_momentum is **0.61** (not 0.80)
  and candle_confluence 0.45 (not 0.33). Those rows were probably generated just before the last parity fix (queued
  exits before entries, live `max_new`), which changes the bots that fill all 10 slots.
- **The first year is warm-up.** Daily bots need ~260 bars before their first signal, so over this 5-year window they
  sit in cash from 2021-09 to 2022-09, a year in which SPY lost money. Over the period in which they can trade
  (2022-09-27 → 2026-09-11) SPY returned +120.4% with a Sharpe of 1.06 and 60/40 +71.4% / 0.95: **no daily bot beats
  SPY or 60/40 on Sharpe there** (best: regime_etf 0.91, xs_momentum 0.83). The "beats SPY's 0.57" reading above is
  mostly the warm-up year.

## Optimizer re-run after Phase 0 (2026-09-15)

Roadmap Phase 4 "thorough optimization" and "robustness maps" (next-steps item 6) for the 7 daily bots. The 6 intraday
bots (no edge on 2 years) and the research-only anomaly scanner are excluded. Scripts: `research/optimizer_rerun.py`
(runs), `research/optimizer_rerun_analyze.py` (verdicts), `research/allocation_study.py` (Phase 1 allocation); outputs
in `reports/optimizer_rerun/` (git-ignored). Nothing was applied: these are recommendations for the user.

**Method.**

- Same engine, costs, cash interest, Sharpe above T-bills and 70 / 30 in-sample / out-of-sample split as the dashboard
  optimizer, on the official table's window (bars read from the cache, so the defaults reproduce it).
- Every combination of a grid of the optimizer's `opt` values plus neighbours: 430 settings on sample A (per bot in
  the table), each also run on sample B and on an 8-year window, **1,290 backtests** in total. The dashboard's
  thorough mode (80 stocks, 24 candidates including the baseline, seed 7) is a subset and was scored exactly as the
  dashboard would, ranking by Sharpe and, separately, by Calmar.
- **Robust pick** (sample A only): passes the dashboard's gate (20+ in-sample trades, positive Sharpe in-sample and out
  of sample, out-of-sample objective at least the default's), has a positive Sharpe in both calendar halves of the
  active period, and at least half of its grid neighbours (one step in one parameter) pass the same; ranked by the
  in-sample objective averaged over itself and its neighbours, so a single sharp peak loses to a good plateau.
- **Checks**, never used for selection: sample B (seed 29 on the remaining names), both halves (split 2024-09-18),
  and an 8-year window on the sample-A stocks (2018-09 → 2026-09, trading from 2019-09, so it includes the 2020 crash
  and the whole 2022 bear market; run on a separate database copy with 8 years of bars). regime_etf trades only SPY and
  QQQ, so its "B" is the same rules on DIA and IWM.
- **Adopt** a setting only if it beats the default on A, on B and on the 8-year window with a positive Sharpe in every
  half. **Demote** when the default and every A-selected candidate lose to T-bills on A, B, the 8-year window or a half.

Benchmarks on the same dates. Full window (2021-09-15 → 2026-09-11): SPY +82.6%, Sharpe 0.57; 60/40 +43.5%, 0.37.
Active period (2022-09-27 → 2026-09-11, after the bots' warm-up): SPY +120.4%, Sharpe 1.06, max drawdown −18.8%;
60/40 +71.4%, 0.95. Halves of the active period: SPY Sharpe 1.29 / 0.86, 60/40 1.19 / 0.70. 8-year window (active
2019-09-30 → 2026-09-11): SPY Sharpe 0.72, 60/40 0.61. rsi2_reversion (warm-up 220 bars) and earnings_gap (60) start
earlier, when SPY's Sharpe was lower (0.82 and 0.53 over their own active periods).

Sharpe is above T-bills over the whole window, with the active-period value in brackets; IS / OOS is the 70 / 30
split; halves are the calendar halves of the active period; "8 years" shows the whole window and its two halves.

| Bot | Setting | Combos per sample | A Sharpe | A return | A IS / OOS | A halves | B Sharpe | B return | B halves | 8 years | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|
| regime_etf | default (stop 3× ATR) | 180 | 0.81 (0.91) | +27.5% | 0.87 / 0.66 | 1.08 / 0.76 | 0.48 (DIA/IWM) | +24.4% | 0.37 / 0.68 | 0.79 (0.73 / 0.97) | |
| regime_etf | **stop_atr 2.0** (thorough-mode pick) | | 0.88 (0.99) | +28.0% | 0.93 / 0.78 | 1.14 / 0.86 | 0.35 (DIA/IWM) | +23.2% | −0.21 / 0.82 | 0.88 (0.82 / 1.07) | **Adopt** (small) |
| xs_momentum | default (lookback 252, stop 3, top 20) | 48 | 0.74 (0.83) | +52.3% | 0.52 / 1.37 | 0.78 / 0.89 | 0.61 | +46.3% | 1.00 / 0.33 | 0.55 (0.12 / 0.97) | **Keep** |
| xs_momentum | stop_atr 2.0 (thorough-mode pick) | | 0.81 (0.91) | +62.5% | 0.56 / 1.41 | 0.78 / 1.04 | 0.59 | +46.9% | 0.84 / 0.47 | 0.64 (0.21 / 1.07) | not adopted: no gain on B |
| xs_momentum | **live saved: lookback 126, stop 2** | | 0.27 (0.31) | +31.0% | 0.09 / 0.69 | 0.03 / 0.58 | 0.04 | +20.6% | 0.17 / −0.10 | 0.34 (0.29 / 0.43) | **revert to default** |
| rsi2_reversion | default | 36 | 0.20 (0.22) | +27.7% | −0.01 / 0.72 | 0.05 / 0.36 | 0.37 | +35.5% | 0.71 / 0.14 | 0.21 (0.23 / 0.22) | **Keep**, weak |
| rsi2_reversion | disaster 4, exit 60 (thorough and robust pick) | | 0.40 (0.44) | +36.1% | 0.25 / 0.77 | 0.22 / 0.61 | 0.39 | +35.6% | 0.74 / 0.15 | 0.27 (0.18 / 0.38) | not adopted: peak on A |
| donchian_breakout | default | 48 | 0.20 (0.23) | +29.2% | 0.16 / 0.31 | 0.26 / 0.20 | 0.68 | +61.2% | 0.81 / 0.73 | 0.47 (0.61 / 0.39) | **Keep** |
| donchian_breakout | entry 40, exit 20, stop 1.5 (thorough pick) | | 0.63 (0.71) | +55.2% | 0.78 / 0.34 | 0.75 / 0.68 | 0.56 | +51.1% | 0.77 / 0.51 | 0.54 (0.30 / 0.87) | not adopted: worse on B |
| earnings_gap | default | 27 | −0.56 (−0.58) | +15.0% | −0.24 / −1.40 | 0.18 / −1.41 | −0.01 | +20.3% | 0.51 / −0.50 | −0.11 (0.20 / −0.51) | **Demote (0%)** |
| ttm_squeeze | default | 64 | 0.61 (0.69) | +40.3% | 0.72 / 0.47 | 0.76 / 0.65 | 0.07 | +21.5% | 0.30 / −0.14 | 0.31 (−0.21 / 0.81) | **Demote (0%)** |
| ttm_squeeze | min squeeze 8 (full-grid and robust Sharpe pick) | | 0.89 (1.00) | +47.5% | 1.05 / 0.70 | 1.14 / 0.93 | −0.08 | +18.4% | −0.22 / 0.03 | 0.50 (−0.16 / 1.11) | fails B and the 2019–23 half |
| candle_confluence | default | 27 | 0.51 (0.57) | +45.9% | 0.56 / 0.36 | 0.39 / 0.73 | 0.45 | +42.7% | 1.05 / 0.04 | 0.48 (0.37 / 0.66) | **Keep**, weak |
| candle_confluence | target 3R (thorough pick) | | 0.51 (0.58) | +46.4% | 0.57 / 0.37 | 0.40 / 0.74 | 0.44 | +42.2% | 1.06 / 0.01 | 0.44 (0.30 / 0.67) | no gain anywhere |

The dashboard's thorough mode recommended a change for 6 of the 7 bots under at least one ranking (Sharpe: the picks in
the table for regime_etf, xs_momentum, rsi2, donchian and candle; Calmar: the same for rsi2, donchian and candle, sma
150 with the 2× stop for regime_etf, min squeeze 10 for ttm_squeeze, and keep for xs_momentum; nothing passes for
earnings_gap). Only regime_etf's survives the checks: for
the stock bots, none of the picks improved sample B (xs_momentum 0.61 → 0.59, donchian 0.68 → 0.56, rsi2 0.37 → 0.39,
candle 0.45 → 0.44, ttm Calmar pick 0.07 → 0.02).

**regime_etf: 2× ATR stop confirmed, but it is a small tune, not an edge.** On SPY/QQQ it is better than 3× in
every cut: in-sample 0.93 vs 0.87, out of sample 0.78 vs 0.66, both halves, and over 8 years 0.88 vs 0.79 (both halves,
max drawdown −2.3% vs −2.7%). The stop surface is smooth (Sharpe on A for 1.5 / 2 / 2.5 / 3 / 4× ATR: 0.87 / 0.80 /
0.74 / 0.72 / 0.74 median across the other parameters; 8 years 0.80 / 0.79 / 0.74 / 0.67 / 0.67), so 2× sits on a
plateau with good neighbours on both sides; 1.5× scores higher on A but is the grid edge. The gain is +0.07 to +0.09
Sharpe and +0.5 to +1.6 points of return over 5 to 8 years, and it does not carry over to DIA/IWM (0.48 → 0.35, first
half negative), so treat it as a SPY/QQQ setting. Other parameters: a 126-day momentum lookback is clearly worse
everywhere (A 0.57, DIA/IWM −0.16, 8 years 0.63 vs ~0.8); SMA length does not matter; keep the defaults.
Exact change: `stop_atr=2.0` (sma_len 200, mom_lookback 252, trail_atr 4.0 unchanged).

**Other findings.**

- **The saved live xs_momentum settings are the worst tested region.** `strategy_params` in the database holds
  `lookback=126, stop_atr=2.0` for xs_momentum (not the defaults the backtest table uses): Sharpe 0.27 on A, 0.04 on B
  (second half negative), 0.34 over 8 years, against 0.74 / 0.61 / 0.55 for the defaults. Lookback is the one
  parameter with a large, consistent effect in the whole study (median Sharpe for 126 / 189 / 252 days: A 0.28 / 0.36 /
  0.71, B 0.13 / 0.39 / 0.60, 8 years 0.33 / 0.36 / 0.55). Recommendation: reset xs_momentum to its defaults.
- **xs_momentum's `top_n` has no effect.** The moderate profile allows 10 positions and 5 new entries per signal run,
  so the bot holds at most 10 names and adds at most 5 a month; top 10, 15, 20 and 30 give identical results. The
  "top 20" in its rules only happens with a 20-position profile.
- **Grid rankings on A barely predict B** for the stock bots except xs_momentum: rank correlation of full-period
  Sharpe between A and B over the grid is 0.76 for xs_momentum, 0.46 rsi2, 0.25 candle, 0.21 donchian, −0.02 ttm and
  −0.58 earnings_gap; in-sample vs out-of-sample on A is 0.03 to 0.38 (−0.21 donchian). Parameter differences inside
  these grids are mostly noise, which is why the defaults stand.
- **ttm_squeeze sits on a knife edge.** On A its Sharpe is 0.48 at a Keltner width of 1.5 and 0.12 / 0.17 at 1.25 /
  1.75; on B it is 0.07 with a losing second half, and over 8 years it lost to T-bills in 2019–2023 for every setting
  picked on A. Only 4 of 64 settings are positive on A and B in every half, scattered across the grid (chance).
- **earnings_gap's trades lose money in every setting on A** (0 of 27 positive; median −0.67), and over 8 years;
  its positive total return is T-bill interest.
- **candle_confluence and donchian are sensitive to data noise.** Re-downloading the same 5 years of bars from Yahoo
  (prices and volumes differing in the 5th decimal) moved candle_confluence's Sharpe on A from 0.51 to 0.43 and
  donchian's from 0.20 to 0.19; xs_momentum, rsi2 and regime_etf did not move. Their results depend on exact threshold
  crossings, one more reason not to tune them. The 8-year runs use such a re-downloaded copy, so their 2021–2026 part
  is not bar-for-bar the same as the 5-year runs.
- **A lead, not a change: rsi2_reversion with a looser entry.** RSI(2) < 20 has the best median Sharpe of the four
  entry levels on A, B and 8 years (0.35 / 0.44 / 0.30 vs 0.20 / 0.43 / 0.21 at 10), but it is the edge of the grid
  and did not pass the robust rule on A; test 20–30 with a walk-forward before using it.

### Phase 1 capital allocation (recommendation for the user to decide)

Live, a bot sizes trades on total equity (1% risk per trade, 7.5% max per name) and its allocation only caps its open
notional, so a slice at least as large as the bot's peak exposure lets it trade exactly as in its backtest. Measured
exposure of the kept bots (open notional / equity, active period, sample A): regime_etf mean 9%, 95th percentile 16%
(two ETFs at 7.5% each, so more than ~16% is never used); xs_momentum 32% / 60%; rsi2_reversion 32% / 71%; donchian
62% / 78%; candle 55% / 76%. Together they would need ~300% of the account, so every slice below that clips trades.
Correlations of daily returns above T-bills: 0.28 to 0.64 between bots (donchian–candle highest at 0.64,
rsi2_reversion lowest against everything at 0.25–0.35), about 0.5 with SPY.

Portfolio model (`research/allocation_study.py`): the account earns T-bills plus each bot's trading return above
T-bills, scaled by min(1, slice / 95th-percentile exposure). Not modelled: the moderate profile's 10-position limit is
**global** live (all bots share 10 slots), the sector and correlation caps and the circuit breaker.

Portfolios of the 5 kept bots (regime_etf with the 2× stop, the others at defaults), slices summing to 90% except the
suggestion; A and B are the stock samples (regime_etf is SPY/QQQ in both). Active period 2022-09-27 → 2026-09-11,
where SPY returned +121.0% with a Sharpe of 1.07, max drawdown −18.8% and return/drawdown 1.19, and 60/40 +71.9%,
0.96, 1.31.

| Weighting | Slices (regime / xs / rsi2 / donchian / candle) | Active return A / B | Active Sharpe A / B | Max DD A / B | Return/DD A / B |
|---|---|---|---|---|---|
| Each bot's need, scaled to 90% | 5 / 18 / 21 / 23 / 23% | +45.4% / +54.8% | 0.65 / 0.84 | −7.8% / −8.4% | 1.28 / 1.40 |
| Inverse volatility (per unit of exposure) | 20 / 14 / 14 / 21 / 20% | +47.0% / +55.4% | 0.73 / 0.91 | −6.8% / −7.4% | 1.50 / 1.60 |
| Out-of-sample Sharpe on A | 20 / 35 / 18 / 8 / 9% | +53.7% / +54.4% | 0.87 / 0.90 | −7.5% / −7.8% | 1.53 / 1.49 |
| **Suggested** (75%, 25% reserve) | **15 / 25 / 12 / 15 / 8%** | +46.9% / +51.0% | 0.82 / 0.94 | −6.4% / −6.3% | 1.61 / 1.74 |
| Concentrated (90%) | 16 / 40 / 14 / 20 / 0% | +54.0% / +59.1% | 0.81 / 0.93 | −8.6% / −7.9% | 1.35 / 1.58 |

The weighting schemes land within noise of each other (Sharpe 0.65–0.94); what matters more is leaving out the
losers and not over-allocating.

Suggested Phase 1 allocation: **regime_etf 15%, xs_momentum 25%, donchian_breakout 15%, rsi2_reversion 12%,
candle_confluence 8% (75% in total, 25% cash reserve), and 0% for earnings_gap, ttm_squeeze, the 6 intraday bots and
the anomaly scanner**. It is the inverse-volatility weighting tilted toward evidence: regime_etf capped at the ~15% it
can use, xs_momentum largest (the only stock bot whose parameter effects agree across samples), candle smallest (weak
second half on B, 0.64 correlated with donchian). Over the active period it has a Sharpe of 0.82 / 0.94 (just below
60/40's 0.96), a third of SPY's drawdown and a better return per unit of drawdown than both benchmarks, but it does
**not** beat SPY's Sharpe (1.07) or return (+47–51% vs +121%); the Phase 1 goal is to stop the
known losses (123% allocated, intraday bots at 38%), not to claim an edge. Before relying on it: raise the global
position limit or accept that bots compete for 10 slots, and check it with a combined multi-bot backtest (Phase 1
"correlation-aware allocation").
