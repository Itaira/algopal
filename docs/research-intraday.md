# Intraday Strategy Research (v2): Evidence Review and Implementation Rules

Compiled 2026-09-12 for the fast-trading layer. Scope: 1-minute and 5-minute bars, real-time feed, holds of
minutes to hours, flat by 16:00 ET. Evidence: **strong / moderate / weak**. Parameters are as published;
where a number could not be verified from a primary source it is marked as such. The v1 review is in
[research.md](research.md).

---

## 1. Intraday candlestick patterns with confirmation

**Evidence.** Duvinage, Mazza & Petitjean (2013, *Quantitative Finance*) tested 83 candlestick rules on
5-minute bars of the 30 DJIA stocks: about a third beat buy-and-hold before costs, but **after transaction
costs and data-snooping correction none did** ([SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2125889)).
Fock, Klein & Zwergel (2005) on 5-min DAX/Bund futures: no improvement; slight gain only when combined with
oscillators ([J. Derivatives](https://www.pm-research.com/content/iijderiv/13/1/28)). Bulkowski's reversal rates
(engulfing ~63%, doji ~50-55%) are daily-bar statistics; QuantifiedStrategies states daily bars are far more
reliable than intraday ([QS](https://www.quantifiedstrategies.com/do-candlesticks-work-as-quantitative-test/)).
Hook / two-bar / three-bar reversals: no quantitative intraday evidence ([tradingsetupsreview](https://www.tradingsetupsreview.com/three-bar-reversal-pattern-day-trading/)).

**Implementation rules** (patterns are entry *triggers inside a context filter*, never the signal):
```
pin_bar: body <= 0.33*range and lower_wick >= 0.6*range;  engulfing: bull bar covering prior bear body
inside_bar, doji (body <= 0.1*range)
context gate (ALL): location = bar low within 0.25*ATR14_daily of VWAP (continuation) or of session low (reversal)
                    volume  = bar volume >= 1.5 * mean(same minute-of-day, prior 14 sessions)
                    time    = 09:35-11:30 or 14:00-15:45 ET
                    trend   = price > VWAP and VWAP slope(10 bars) > 0 for longs
entry: stop 1 tick above trigger-bar high, valid 3 bars; stop = trigger-bar low - 0.05*ATR14_daily
```
**Evidence quality: weak.** Any value comes from the context (VWAP side, RVOL, time of day).

---

## 2. VWAP-based strategies

**Evidence.** Zarattini, Aziz & Barbon "Beat the Market" ([SSRN 4824172](https://ssrn.com/abstract=4824172)):
SPY intraday momentum with a "noise area" around the open and a trailing stop at max(VWAP, upper band),
2007-2024: 19.6%/yr, Sharpe 1.33, hit ~43%. Independent replications are sobering: QuantConnect found 37% win
rate, costs eating ~17% of returns, observed slippage $0.005/share vs $0.001 assumed
([thread](https://www.quantconnect.com/forum/discussion/17091/)); Quantitativo's ES/NQ replication with real
fees: Sharpe 0.91-1.25 (ES) and 1.67 (NQ) with a 90-day lookback ([Quantitativo](https://www.quantitativo.com/p/intraday-momentum-for-es-and-nq)).
Concretum's "price > VWAP long / < VWAP short" on QQQ 2018-2023: Sharpe 2.1, no slippage detail. The widely
quoted VWAP-band reversion win rates (63%/61%) exist only in secondary blogs: unverified.

**Implementation rules**
```
vwap = cumsum(tp*vol)/cumsum(vol); sd = sqrt(cumsum(vol*(tp-vwap)^2)/cumsum(vol)); bands at ±1sd, ±2sd
noise area: sigma_t = mean over last L sessions of |close_t/open_day - 1| per minute-of-day (L=14 paper, 90 better)
            upper_t = max(open, prev_close)*(1+sigma_t); lower_t = min(open, prev_close)*(1-sigma_t)
            long if close > upper_t (5-min checks); exit if close < max(vwap, upper_t); flat 15:59
            size = min(4x, target_daily_vol / realized_vol_14)
trend-day classifier at 10:00: OR30 >= 0.5*ATR14 and (gap >= 0.5*ATR14/prev_close or RVOL_30 >= 2) -> trend
                              OR30 <= 0.3*ATR14 and gap < 0.25*ATR14/prev_close -> range
pullback (trend day): buy near vwap + 0.1*ATR when price > vwap and last pullback low held >= vwap - 0.1*ATR;
                      stop vwap - 0.3*ATR; partial at 1R then trail to vwap
reversion (range day, 10:00-15:30): fade touch of ±2sd toward vwap; stop 0.5*sd beyond; target vwap; 30-bar time stop
```
**Evidence quality: moderate** for VWAP as trend filter/trailing stop; **weak** for band reversion.

---

## 3. Opening range breakout (ORB)

**Primary sources.** Zarattini, Barbon & Aziz (2024, [SSRN 4729284](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4729284)),
7,000+ US stocks 2016-2023: universe open > $5, 14-day ADV >= 1M shares, ATR14 > $0.50; OR = 09:30-09:35;
stop-entry at OR high/low in the direction of the first candle; **stop = 10% of ATR14; no target; exit 16:00**;
1% risk; commissions only, no slippage. All stocks: Sharpe 0.48, hit 41%. **Top-20 by opening RVOL**:
41.6%/yr, Sharpe 2.81, hit 48.4%, MDD 12%. PnL/trade by RVOL: <1x −0.02R, >1x +0.08R, >30x +0.38R. Other OR
lengths: 15-min Sharpe 1.43, 30-min 0.21. Zarattini & Aziz (2023, [SSRN 4416622](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4416622)),
QQQ: enter 09:35 in the first candle's direction, stop = opposite extreme, target 10R/EOD: 33%/yr, Sharpe 1.13,
**win rate 24%**, avg +0.13R. Retail stats on QQQ 2024-2026 ([orbsetups](https://orbsetups.com/orb-stats/qqq-opening-range-breakout/)):
30-min long 58% win / +0.16 expectancy, 5-min long about break-even. QuantConnect replication (1.5×ATR stop):
Sharpe 2.40 ([QC](https://www.quantconnect.com/research/18444/opening-range-breakout-for-stocks-in-play/)).
Prior work cited by the paper: profit targets were detrimental, stops enhanced profitability.

**Implementation rules**
```
09:35 RVOL5 = vol[09:30-09:35] / mean(same window, prior 14 sessions); candidates: open > 5, adv14 >= 1e6,
      atr14 > 0.50, RVOL5 >= 1.0; top 20 by RVOL5; direction = sign(first candle); doji -> skip
entry stop order at OR high (long), valid until 15:30; stop = entry - k*ATR14 (k: test 0.05/0.10/0.25/0.50/1.0
      and OR-low; keep two variants live); shares = min(1% equity / stop_dist, 4x cap); MOC 16:00
costs: add 5-10 bps/side slippage; in-play names are often small/mid caps
```
**Evidence quality: moderate-to-strong** for 5-min ORB + RVOL filter; the stop grid is untested beyond the paper.

---

## 4. Momentum bursts, first pullback, relative volume

Stockbee 4% burst, SMB "stocks in play" (catalyst, gap >= 3% with pre-market volume >= 10% ADV, RVOL > 2 in
play, > 5 very in play), Raschke Holy Grail (ADX(14) > 30, first pullback to 20-EMA, buy stop above the tag bar),
Connors/Raschke 80-20. No cost-inclusive intraday backtests published
([SMB RVOL](https://www.smbtraining.com/blog/relative-volume-rvol-defined-and-how-we-use-it),
[Raschke](https://tradersmastermind.com/linda-raschke-trading-strategy/)). Relative strength vs SPY: no
quantitative intraday study; use as a tie-breaker.

**Implementation rules**
```
RVOL_t = cumvol(09:30..t) / mean_{14 sessions}(cumvol(09:30..t))
first_pullback (5-min): impulse = close > OR_high and >= 3 consecutive closes > EMA20 and ADX14 > 30
   pullback = first bar with low <= EMA20 (or vwap); entry stop 1 tick above its high, valid 3 bars
   stop = min(pullback low, entry - 0.25*ATR14_daily); partial at impulse high, then trail below EMA20
   filters: RVOL_t >= 2, price > vwap, RS_10min vs SPY > 0
```
**Evidence quality: weak** (practitioner rules); the RVOL component is **moderate**.

---

## 5. Intraday mean reversion (RSI(2), Bollinger, Keltner, gap fill)

All robust RSI(2) evidence is daily. No primary 5-minute RSI(2) backtest with costs exists. Gap-fill statistics
(NQ 2015-2025, [tradingstats](https://tradingstats.net/gap-fill-strategy/)): fill rate 78% for gaps < 0.3×ATR,
42% for 0.3-0.7×ATR, 26% for 0.7-1.2×, 8% above; tiny gap plus first 15-min candle toward the fill: 93%; median
MAE 0.34×ATR. Stocks: ~59-78% fill for 0.5-1% gaps; earnings gaps rarely fill
([QS](https://www.quantifiedstrategies.com/gap-fill-trading-strategies/)). Lunch-hour false breakouts 45-55%
vs 25-30% at the open ([tosindicators](https://tosindicators.com/research/should-you-trade-during-the-lunch-time-hour)).

**Implementation rules**
```
gap_fade: |gap| <= 0.3*ATR14_daily, no earnings/news, first 15-min candle closes toward prior close ->
          enter toward the fill; stop 0.6*ATR14 beyond; target prior close; time stop 11:00
bb_snap (range days only, RVOL_t < 1.5): close < BB(20,2σ) lower -> target BB mid; stop 1×BB width
cost gate: trade only if distance to target >= 4 × (spread + 2×slippage)
```
**Evidence quality: weak** for RSI/Bollinger intraday; **moderate** for small-gap fills.

---

## 6. Time-of-day effects

Gao, Han, Li & Zhou (2018, *JFE*): the first half-hour return predicts the last half-hour return on SPY
(R² 1.6%), stronger on volatile/high-volume days ([SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2440866)).
Cooper, Cliff & Gulen (2008) and Lou, Polk & Skouras (2019): the equity premium is earned overnight; intraday
returns are ~0 ([Tug of War](https://personal.lse.ac.uk/polk/research/TugOfWar.pdf)). Bogousslavsky (2021):
size/illiquidity premia realized in the last 30 minutes. U-shape: volatility highest 09:30-10:30, trough
11:30-13:30, rising into the close.

**Implementation rules**
```
sessions: OPEN 09:30-10:30 breakouts; MID 10:30-11:30 pullbacks; LUNCH 11:30-13:30 no new entries;
          PM 13:30-15:30 pullbacks/reversion; CLOSE 15:30-15:59 momentum only
last30_momentum (SPY/QQQ): r1 = close_10:00/prev_close - 1; at 15:30 long if r1 > 0 (stronger: and r12 > 0);
          MOC 16:00; size by 14-day realized vol; skip if |r1| < 0.5*sigma_daily/sqrt(13)
```
**Evidence quality: strong** for existence; **moderate** for tradability after retail costs (1-3 bps/day).

---

## 7. Exits for fast trading

Paper evidence favors **tight fixed stop + no target + EOD or VWAP trail**; a profit target was detrimental in
the ORB literature. Maróy (2025) found VWAP/ladder exits best on the SPY strategy (in-sample optimized,
[SSRN 5095349](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5095349)). Retail ATR-trailing studies
(non-equity) show trailing lowers win rate ~10 points; fixed 2×ATR stops performed best. No credible study shows
1R-partial + breakeven improves expectancy; it lowers variance and average win.

**Implementation rules**
```
default: initial stop k×ATR14_daily (0.10 ORB, 0.25 pullbacks); no target; trail = max(vwap, band) on closes; MOC
variance-reduction option (measure before enabling): at +1R sell 33-50%, stop to entry, keep trail
time stop: if MFE < +0.5R after N bars (12 on 5-min, 30 on 1-min) exit; never widen stops
cancel unfilled entry stops after 3 bars (pullbacks) or 15:30 (ORB); MOC at 15:58:30
```
**Evidence quality: moderate** for tight stop + trail + EOD; **weak** for scaled exits and time stops.

---

## 8. Execution and costs (retail, 2026)

- Slippage: 5-20 bps per trade for US equities; use ~3 bps + half spread for large caps, 10-20 bps for
  in-play small caps ([ITG/Virtu via EST](https://enlightenedstocktrading.com/slippage-in-trading/)).
- IBKR commissions: **Pro Fixed $0.005/share, min $1**, max 1% of value; Pro Tiered from $0.0035; **Lite $0**
  on US stocks (US residents only) ([IBKR](https://www.interactivebrokers.com/en/pricing/commissions-stocks.php),
  [Lite vs Pro](https://www.interactivebrokers.com/en/general/compare-lite-pro.php)).
- Regulatory: SEC Section 31 $20.60 per $1M sold (from 4 Apr 2026); FINRA TAF $0.000195/share on sells.
- **PDT rule eliminated**: FINRA Rule 4210 amendment effective 4 Jun 2026 removes the $25k day-trader minimum;
  brokers have until Oct 2027 to implement, some still enforce it ([FINRA 26-10](https://www.finra.org/rules-guidance/notices/26-10)).
- IBKR market data: Cboe One and IEX real-time are free (non-consolidated); NYSE/Network B/NASDAQ ≈ $1.50/mo
  each; consolidated bundles $4.50-14.50/mo ([IBKR data pricing](https://www.interactivebrokers.com/en/pricing/market-data-pricing.php)).
- Alpaca: free IEX websocket (~2.5% of volume, 30 symbols); full SIP $99/mo.

---

## 9. Data and backtesting

- IBKR `reqHistoricalData`: 1-min bars ~1 day per request, ≤ 60 requests per 10 min; years of history for
  liquid names ([limits](https://interactivebrokers.github.io/tws-api/historical_limitations.html)).
- Alpaca: 1-min SIP bars from 2016, 10,000 bars/request, includes delisted symbols.
- yfinance: 1-min for 7 days, 5-min for 60 days.
- Sample size: ~100 trades for Sharpe ≈ 1 significance; ≥ 500 convincing; deflate Sharpe for parameter search.
- Fill realism: resolve stop and target with sub-bars; when both touch in one bar assume the **stop** fills;
  stop-entries fill at max(trigger, next open) + slippage; MOC at the close ± 2 bps.

---

## 10. "Stocks in play" scanner at 09:30-09:35

```
liquidity: price > 5; adv14 >= 1e6 shares; atr14 >= 0.50
activity:  RVOL5 >= 1.0, rank desc, top 20 (paper); SMB: RVOL_t >= 2 in play, >= 5 very in play
gap:       |open/prev_close - 1| >= 3% with pre-market volume >= 10% ADV
catalyst:  earnings/guidance/FDA/M&A flag from the news feed (earnings gaps: never fade)
exclusions: halts, spread > 0.3% of price, ETFs for stock strategies
score = z(RVOL5) + 0.5*z(|gap|/ATR%) + 0.5*catalyst
```

---

## Recommended fast strategy set for v2 (ranked by evidence × implementability)

| # | Strategy | Core rule | Evidence |
|---|---|---|---|
| 1 | 5-min ORB on top-20 RVOL stocks | stop-entry at OR high, stop k×ATR14 (two variants), no target, MOC | moderate-strong |
| 2 | Noise-band intraday momentum, SPY/QQQ, VWAP trail | §2 rules, vol-target sizing | moderate |
| 3 | 5-min QQQ ORB, OR-extreme stop, run to close | enter 09:35 in first-candle direction | moderate |
| 4 | Last-30-min market momentum, SPY/QQQ | trade the sign of the first half-hour at 15:30, MOC | strong existence / moderate tradability |
| 5 | Small-gap fill (≤ 0.3×ATR, no catalyst), 15-min confirmation | §5 gap_fade | moderate |
| 6 | VWAP first-pullback on trend days, RVOL ≥ 2, candle trigger | §2 pullback + §4 + §1 gate | weak-moderate |

Deprioritized: standalone intraday candlestick patterns, intraday RSI(2)/Bollinger/Keltner reversion, 30/60-min
stock ORB, ATR trailing on 1-minute bars.

**Go-live gates:** ≥ 500 paper or backtest trades over ≥ 3 years of 1-min data including 2020 and 2022,
walk-forward with ≥ 30 OOS trades per slice, deflated Sharpe > 0 after 10-20 bps/side, sub-bar fill resolution.

**Update, 2026-09-14.** Massive (ex-Polygon) backfilled 2 years of 5-minute bars for the intraday universe
(see [data-sources.md](data-sources.md#backfill-done-2026-0913-14-2-years-of-5-minute-bars)), and all 6 v2
strategies were re-run on ~500 sessions instead of the original 7-59: results and a first-half/second-half
split are in [strategies.md](strategies.md#intraday-backtest-results-real-data-5-minute-bars-500-sessions-massive).
This clears the ≥ 500-trade bar for 5 of the 6 strategies (not `intraday_reversal`, 189 trades) but is still
2 years of 5-minute bars, not 3+ years of 1-minute bars. It is nonetheless a large step up from the original
evidence, and the answer at this sample size is negative for all six, in both halves: no walk-forward or
deflated-Sharpe analysis is likely to rescue a strategy whose profit factor is already below 1 on 500+ trades
split two ways. Treat the go-live gates above as not met, and unlikely to be met by these six rule sets without
a redesign (tighter fills, a real edge source, or both) — not merely by collecting more paper data.

## Sources

See the linked URLs above; primary papers: SSRN 4729284, 4416622, 4824172, 5095349, 2440866, 2125889;
Lou/Polk/Skouras 2019; Cooper/Cliff/Gulen 2008; Bogousslavsky 2021; FINRA 26-10; IBKR pricing pages.
