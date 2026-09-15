# Strategies

All strategies live in `auto_invest/strategies/`, implement the `Strategy` interface (`signals()` on
completed bars, `manage()` per open position) and are registered in `registry.py`. Every rule and
parameter traces to `research.md`; the evidence rating is the honest one from that review. Default
capital allocation is the share of equity the agent may deploy; the dashboard can change it.

| Key | Name | Timeframe | Evidence | Default slice | Research |
|---|---|---|---|---|---|
| regime_etf | Regime ETF Trend | daily | strong | 20% | §1 |
| xs_momentum | 12-1 Cross-Sectional Momentum | daily | strong | 20% | §3 |
| rsi2_reversion | Connors RSI(2) Mean Reversion | daily | moderate | 15% | §2 |
| orb_stocks_in_play | Opening Range Breakout, 5-minute (superseded by orb_v2) | 5-min | moderate | 0% | §5 |
| donchian_breakout | Donchian 20/10 Breakout | daily | moderate | 10% | §1 |
| earnings_gap | Earnings Gap-and-Go | daily | moderate | 10% | §7 |
| ttm_squeeze | TTM Squeeze Volatility Breakout | daily | weak | 5% | §6 |
| candle_confluence | Candlestick Confluence | daily | weak | 5% | §4 |
| anomaly_scanner | Anomaly Scanner (anomaly detection), research only | daily | weak | 0% | [anomaly-scanner.md](anomaly-scanner.md) |

News sentiment (Claude or rule scorer) is a filter on all of them: a symbol with two or more negative
headlines in three days, or sentiment ≤ −0.5, is vetoed for new longs (when the profile's veto is on),
and a ±25% sizing tilt follows the score.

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

Full data behind both tables: `reports/massive_intraday_halves.json` (this worktree; not committed — regenerate
with the script referenced in data-sources.md if needed) and `reports/backtests/*__massive_5m_2y.json`.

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

## Adding a strategy

1. Subclass `Strategy` in a new module; set `key`, `name`, `timeframe`, `default_weight`, `evidence`,
   `doc_ref`, `warmup_bars`; implement `signals()` and `manage()` with parameters in `default_params()`.
2. Decorate with `@register` and add the module name to `registry._load_all`.
3. Add fire / no-fire tests on synthetic bars plus a backtest smoke test (see `tests/test_strategies_*.py`).
4. Backtest: `python -m auto_invest.backtest run --strategy <key>`; review with the vendored
   `backtest-expert` and `edge-strategy-reviewer` skills before giving it capital.
5. Document it here and in `research.md`.

## Backtest results (real data, yfinance)

Generated by `python -m auto_invest.backtest run --strategy <key> --years 5` on 2026-09-13 (anomaly scanner: 6 years,
the first is learning) with the moderate profile (1% risk per trade, max 10 positions, 7.5% max notional per name),
0.05% slippage + $0.005/share, next-open execution, on a seeded random 80-stock sample of each strategy's universe
(`representative_sample`; before 2026-09-13 it was the alphabetically first 80, mostly A and B names) with full
history (the cache backfill fix) and the live agent's 2-year signal window. "Sharpe, 2nd sample" is the same bot on
80 different stocks: the gap between the two columns shows how much one sample can mislead. Universe = today's S&P
500 constituents + ETFs (survivorship bias). Returns are on the whole $100k account, so they look small: the risk rules
keep most equity in cash. Read Sharpe, drawdown, profit factor and trade count, not CAGR. Descriptive, not predictive.

| Strategy | Trades | Win % | Profit factor | Avg R | Sharpe | Sharpe, 2nd sample | Max DD | Total return | MC p95 DD | Walk-forward OOS years (+/−) |
|---|---|---|---|---|---|---|---|---|---|---|
| regime_etf | 37 | 51% | 3.39 | 0.49 | 1.05 | n/a (SPY, QQQ only) | -1.6% | +7.8% | -0.5% | 2/0 |
| xs_momentum | 216 | 41% | 2.01 | 0.40 | 1.03 | 0.63 | -6.5% | +39.9% | -2.3% | 2/0 |
| rsi2_reversion | 1320 | 60% | 1.08 | 0.01 | 0.29 | 0.58 | -10.4% | +9.6% | -4.6% | 2/0 |
| donchian_breakout | 496 | 38% | 1.20 | 0.07 | 0.43 | 0.88 | -11.7% | +19.0% | -4.9% | 2/0 |
| earnings_gap | 41 | 24% | 0.63 | -0.33 | -0.46 | 0.02 | -5.5% | -3.7% | -2.6% | 0/2 |
| ttm_squeeze | 255 | 36% | 1.51 | 0.17 | 0.76 | 0.22 | -7.4% | +21.4% | -2.7% | 2/0 |
| candle_confluence | 891 | 35% | 1.24 | 0.13 | 0.76 | 0.72 | -10.4% | +34.5% | -4.6% | 2/0 |
| anomaly_scanner | 345 | 41% | 1.14 | 0.08 | 0.29 | n/a | -6.2% | +8.7% | -3.7% | 3/0 |
