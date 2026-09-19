# Strategy Research: Evidence Review and Implementation Rules

Compiled 2026-09-11 for the auto-invest platform. Scope: US equities, daily + intraday OHLCV plus news, implementable in Python.

Evidence ratings: **strong** = peer-reviewed and replicated out of sample; **moderate** = published backtests with a plausible mechanism but fragile or decaying; **weak** = folklore or single-source backtests.

The v1 strategy set derived from this report is at the bottom. Each strategy in `auto_invest/strategies/` links back to its section here.

---

## 1. Trend following (MA crossovers, 200-day filter, Donchian/Turtle)

**Evidence.** Faber's 10-month SMA timing rule (roughly the 200-day) is the best-documented: across 13 assets 1973-2012 it produced ~12.0% annualized, 7.1% vol, Sharpe 0.94, max annual drawdown -10.7% ([Faber](https://www.trendfollowing.com/whitepaper/CMT-Simple.pdf), [CXO](https://www.cxoadvisory.com/technical-trading/long-term-outperformance-from-trends-defined-by-moving-averages/)). On the S&P 500 the 200-day rule and the 50/200 golden cross reduce drawdowns sharply (golden cross since 1960: ~79% win rate, 33% max DD vs 56% buy-and-hold) but roughly match or slightly trail buy-and-hold on raw return ([QuantifiedStrategies](https://www.quantifiedstrategies.com/golden-cross-trading-strategy/), [TOS Indicators](https://tosindicators.com/research/golden-cross-trading-strategy-20-year-backtest-results)). Honest framing: trend filters are a **risk reducer**, not an alpha source, on US indices.

Donchian/Turtle breakouts on single US stocks are weaker. A 1,188-variant sweep on SPY 1993-2026 found the classic 40-in/20-out earned 2.69% CAR (26% max DD), 20/10 earned 2.90% CAR with 42% DD; buy-and-hold was 8.8%. Every unfiltered short-side breakdown variant lost money, and the average 20-day post-breakout return decayed from +0.85% (1993-99) to +0.02% (2020-26). A rising-ATR(20) filter halved drawdown without hurting profit ([StatOasis](https://statoasis.com/overfit/research/40-in-20-out-the-hedge-fund-trend-strategy-still-in-use-today)). ADX(14) > 25 as a crossover filter is widely reported to cut whipsaws (one test: win rate 64% vs 51%), but these are vendor backtests ([QuantifiedStrategies ADX](https://www.quantifiedstrategies.com/adx-trading-strategy/)).

**Original Turtle parameters** ([TheTurtleTrader](https://www.theturtletrader.com/turtle-trading-rules/)): N = 20-day EMA of true range; unit = (1% of equity) / N; System 1: enter 20-day high, exit 10-day low; System 2: enter 55-day, exit 20-day; stop 2N; pyramid every 0.5N to 4 units; limits 4 units/market, 6 correlated, 12 per direction.

**Implementation rules**
- Regime filter for all long strategies: `close > SMA(200)`. Recompute daily.
- Crossover: long when `EMA(50) > EMA(200)` and `ADX(14) > 25`; exit when `EMA(50) < EMA(200)` or ADX < 20 for 5 bars. Long only.
- Donchian: entry `close > max(high, 20)`, exit `close < min(low, 10)`, initial stop = entry − 2×ATR(20). Rising-ATR filter (ATR(20) > ATR(20) five bars ago). Do not short breakdowns.
- Size = (0.01 × equity) / (2 × ATR(20)) shares.
- Expect win rate 40-50%, holding 20-60 days, CAR below buy-and-hold on a single index, drawdown about half.

**Evidence quality:** strong (drawdown control on indices/diversified portfolios); weak (alpha on single US stocks).

---

## 2. Mean reversion (Connors RSI(2), Bollinger reversion)

**Rules as published** ([StockCharts](https://chartschool.stockcharts.com/table-of-contents/trading-strategies-and-models/trading-strategies/rsi-2), [QuantifiedStrategies](https://www.quantifiedstrategies.com/rsi-2-strategy/)): (1) price above SMA(200); (2) RSI(2) < 10 (Connors found < 5 better); (3) enter at/near close; (4) exit on close above SMA(5) or RSI(2) > 70. Connors recommended no stop. Typical hold 2-4 days. Reported win rates 65-85% on indices/ETFs with small average gains ([Swingfolio](https://swingfolio.com/education/level-6-advanced-strategies/rsi-2-strategy)). The cumulative-RSI variant increases selectivity ([Quantitativo](https://www.quantitativo.com/p/squeezing-more-profits-with-cumulative)). Bollinger reversion depends entirely on regime: profit factor 1.62 with ADX < 20 but negative when ADX > 30 ([Coinquant](https://www.coinquant.ai/blog/building-a-mean-reversion-strategy-in-cryptocurrency-markets-evidence-from-78-backtests)). Short-term reversal is a long-established academic effect, but much of it is bid-ask bounce; net of costs it works best on liquid ETFs/large caps. No peer-reviewed study of RSI(2) specifically exists.

**Implementation rules**
- Universe: SPY/QQQ and S&P 500 constituents, `close > SMA(200)`.
- Entry: `RSI(2) < 10` (aggressive: < 5), at close.
- Exit: `close > SMA(5)` or `RSI(2) > 70`, or time stop after 7 bars.
- Stop: a tight hard stop degrades expectancy; use the portfolio daily-loss limit plus a 3×ATR(14) disaster stop.
- Filter: skip if `ADX(14) > 30`; skip earnings week.
- Expect 65-75% win rate, +0.5-1.0% per trade, profit factor 1.3-1.8 pre-cost; assume 0.1% round-trip cost.

**Evidence quality:** moderate.

---

## 3. Momentum (cross-sectional 12-1, dual momentum)

Jegadeesh-Titman (1993) document ~1%/month abnormal returns from buying past 3-12 month winners; the effect survived 30 years out of sample ([J-T](https://www.bauer.uh.edu/rsusmel/phd/jegadeesh-titman93.pdf), [Alpha Architect](https://alphaarchitect.com/momentum-factor-investing-30-years-of-out-of-sample-data/), [30-year review](https://link.springer.com/article/10.1007/s11408-022-00417-8)). Caveats: (a) momentum crashes — long-short loses heavily after market bottoms; volatility-scaled momentum roughly doubles Sharpe (Daniel & Moskowitz, [NBER](https://www.nber.org/papers/w20439)); (b) time-series momentum is a separate robust effect (Moskowitz-Ooi-Pedersen, [AQR](https://www.aqr.com/Insights/Research/Journal-Article/Time-Series-Momentum)). Antonacci's GEM: monthly, if SPY 12-month return < T-bill return hold bonds, else hold whichever of US/ex-US is higher ([BestFolio](https://bestfolio.app/strategies/gem)); backtests ~14.5% CAGR, Sharpe ~0.79 ([PortfolioDB](https://www.portfoliodb.com/portfolios/gem-dual-momentum)). **Our test (2026-09-19, [dual-momentum.md](dual-momentum.md)):** GEM on SPY/EFA/AGG over 2019–2026 had Sharpe 0.39 vs SPY's 0.72 and no parameter set beat SPY; the 2020 V-shaped recovery and the 2022 joint stock-and-bond fall are exactly its weak spots. Rebalancing faster than monthly raises costs dramatically ([Wright Research](https://www.wrightresearch.in/blog/optimal-rebalancing-frequency-how-often-rebalance-momentum-portfolio/)).

**Implementation rules**
- Universe: S&P 500 constituents, price > $10, ADV > $10M.
- Score = `close[t-21] / close[t-252] − 1` (skip the last month).
- Rank monthly; buy top 20 names, inverse-vol weight. Long only.
- Absolute-momentum gate: hold only if `SPY 12-month return > T-bill 12-month return`; else cash.
- Crash guard: scale exposure by `15% / realized_vol(60d)` capped at 1.0; halve exposure if SPY drawdown from 52-week high > 15%.
- Hold minimum 1 month; 200-SMA regime gate; turnover under ~100%/yr.

**Evidence quality:** strong (monthly, cross-sectional); moderate (retail long-only trading adaptation).

---

## 4. Candlestick patterns

Marshall, Young & Rose (2006, *J. Banking & Finance*) tested candlestick strategies on DJIA stocks 1992-2002 with a bootstrap and found **no value** ([ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S0378426605002116)). Bulkowski's *Encyclopedia of Candlestick Charts* reports reversal rates such as three white soldiers 82%, morning star 78%, bullish engulfing 63%, hammer 60% ([Wiley](https://onlinelibrary.wiley.com/doi/book/10.1002/9781119202288), [Fidelity summary](https://www.fidelity.com/bin-public/060_www_fidelity_com/documents/EightBestCandles.pdf)); rising volume within the pattern improves results. A reversal rate in a drifting-up market is not an edge. A mechanical test on 153 S&P 500 names 2005-2025 (8,426 bullish engulfings) found a real but tiny effect: 56.0% up after 5 days vs 54.7% baseline, p = 0.019 ([Read the Tape](https://readthetape.cc/tested/bullish-engulfing)). Inside bars continue the trend ~62% of the time and improve with a 200-EMA filter ([StrategyQuant](https://strategyquant.com/blog/inside-bar-breakout-strategy-price-action-trading/)). Hammer/hanging man are the best single-candle patterns on the S&P 500 but with low expectancy ([QuantifiedStrategies](https://www.quantifiedstrategies.com/single-candlestick-patterns-backtest/)).

**Implementation rules** (use only as confluence, never standalone)
- Detect: engulfing, hammer, morning/evening star, three white soldiers, doji; inside bar = `high < high[1] and low > low[1]`.
- Require context: bullish patterns only when `close < SMA(20)` (pullback) AND `close > SMA(200)` (uptrend) AND pattern-bar volume > 1.5 × avg volume(20) AND low within 1×ATR(14) of a 20-day low.
- Entry: buy stop above pattern high next bar; stop below pattern low; target 2R or exit on `RSI(2) > 70`.
- Inside bar breakout: buy stop at mother-bar high if `close > EMA(200)`; stop at mother-bar low; chandelier trail.
- Treat any candlestick-only signal as a score component (weight ≤ 0.2), not a trigger.

**Evidence quality:** weak (standalone); weak-to-moderate (with trend + volume context).

---

## 5. Intraday: opening range breakout and VWAP

Zarattini & Aziz (2023, [SSRN 4416622](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4416622)) tested a 5-minute ORB on QQQ/TQQQ 2016-2023: at 9:35 trade in the direction of the first 5-min candle, stop at its opposite extreme, target 10R or exit at close, 1% risk per trade. QQQ: 33% annualized, Sharpe 1.13, **win rate 24%**, 22% DD. Critiques: no slippage, parameter-searched, no out-of-sample split. The follow-up on 7,000 US stocks (Zarattini, Barbon & Aziz 2024, [SSRN 4729284](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4729284)) found plain ORB weak (Sharpe 0.48) but restricting to the **top 20 stocks by opening relative volume** produced 41.6% annualized, Sharpe 2.81, win rate 48.4%, 12% DD; the [QuantConnect replication](https://www.quantconnect.com/research/18444/opening-range-breakout-for-stocks-in-play/) reports Sharpe 2.40. Note the stop-distance disagreement: 0.1 × ATR(14) in one summary vs 2 × ATR(14) in the replication. VWAP reversion is practitioner lore with no peer-reviewed support ([QuantifiedStrategies VWAP](https://www.quantifiedstrategies.com/vwap-trading-strategy/)).

**Implementation rules (stocks-in-play ORB)**
- Universe at 9:35: price > $5, top 1,000 by liquidity, ATR(14) > 1% of price.
- RVOL = volume(9:30-9:35 today) / mean(same window, prior 14 days); select top 20 with RVOL > 1.0.
- Skip if first 5-min candle is a doji (|close-open| < 0.05×range).
- Long: buy-stop at OR high if candle green. Long-only in v1. Enter 9:35 to 10:30 ET.
- Stop: entry − 0.10×ATR(14) (paper) — validated in-house against 1×ATR; no target; exit MOC at 15:55.
- Size: risk 1% of equity per trade, max 20 positions.
- Model 0.05-0.10% slippage per side.

**Evidence quality:** moderate (multiple papers, same authors, no independent OOS). VWAP reversion: weak.

---

## 6. Volatility breakout (TTM squeeze, ATR channels)

TTM squeeze: squeeze "on" when Bollinger(20, 2σ) lies inside Keltner(20 EMA, 1.5×ATR(20)); "fires" when the bands re-emerge; direction from a momentum histogram ([StockCharts](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/ttm-squeeze)). Fires 3-7 times/year per large-cap on dailies ([TOS Indicators](https://tosindicators.com/backtesters/ttm-squeeze-backtester)). No peer-reviewed tests; volatility clustering is well established, direction prediction is not.

**Implementation rules**
- Squeeze = `BB_upper < KC_upper and BB_lower > KC_lower` for ≥ 6 consecutive bars.
- Fire = first bar where squeeze is off; direction = sign of `linreg(close − avg(Donchian mid(20), SMA(20)), 20)`.
- Enter next open; stop = entry − 1.5×ATR(20); chandelier trail (22, 3×ATR); exit if histogram flips sign for 2 bars.
- Require `close > SMA(200)` for longs; ADV > $5M.

**Evidence quality:** weak-to-moderate.

---

## 7. News / sentiment (PEAD, media sentiment, LLM sentiment)

PEAD was ~2% drift over 60 days per side ([Wikipedia](https://en.wikipedia.org/wiki/Post%E2%80%93earnings-announcement_drift)); Martineau (2022, "Rest in Peace PEAD") shows it vanished for large caps by ~2006 ([SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3111607)). Tetlock (2007) showed high media pessimism predicts short-term downward pressure then reversal ([Columbia](https://business.columbia.edu/sites/default/files-efs/pubfiles/3097/Tetlock_Media_Sentiment_JF.pdf)). Lopez-Lira & Tang (2023/2024): GPT-4 headline scoring over 4,123 stocks: tradable next-day long-short 34 bp/day, Sharpe 2.97 pre-cost, but ~190% daily turnover, concentrated in small caps and the short leg, decaying from Sharpe 6.54 (late 2021) to 1.22 (early 2024) ([arXiv](https://arxiv.org/abs/2304.07619), [Swedroe](https://larryswedroe.substack.com/p/can-chatgpt-forecast-stock-price)).

**Implementation rules**
- Use LLM sentiment as a **filter/tilt**, not a standalone signal: score each headline −1/0/+1 with a fixed prompt; aggregate by ticker per day with decay.
- Only act on liquid names (ADV > $20M); use the negative side as a veto (drop a name from long candidates for 3 days if score ≤ −1 on ≥ 2 headlines).
- Do not run PEAD. Treat earnings-day gaps as a momentum trigger: long if gap > +5% on volume > 3× ADV and close in top 25% of range; stop at day low; hold ≤ 20 days.
- Trade at next open after news; require gross expectancy > 3× modeled cost.

**Evidence quality:** strong that PEAD is dead for large caps; moderate for LLM sentiment (decaying); weak for retail news trading.

---

## 8. Risk management

Van Tharp: risk ~1% of equity per trade until a system is proven; measure in R-multiples; random entries were profitable only because of exits like the chandelier ([Van Tharp](https://vantharpinstitute.com/van-tharp-teaches-position-sizing-strategies-and-risk-management/)). Chandelier exit: highest high(22) − 3×ATR(22) ([StockCharts](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/chandelier-exit)). Kelly/optimal f: full Kelly produces ≥ f% drawdowns; half-Kelly keeps ~75% of growth with ~half the variance ([Quantpedia](https://quantpedia.com/beware-of-excessive-leverage-introduction-to-kelly-and-optimal-f/), [Frontiers](https://www.frontiersin.org/journals/applied-mathematics-and-statistics/articles/10.3389/fams.2020.577050/full)). Monte Carlo reshuffling reveals drawdowns up to ~3× the backtest's ([Quant Trading Tools](https://quanttradingtools.com/monte-carlo-simulation-trading/)).

**Implementation rules**
- Per trade: risk = 1% of equity (0.5% while a strategy has < 100 live trades); shares = risk / (entry − stop).
- Stops: initial = max(structure stop, 2×ATR(14)); trailing = chandelier(22, 3×ATR) for trend systems; time stop for mean reversion.
- Kelly cap: size ≤ 0.5 × Kelly on last 100 trades; never exceed the 1% rule.
- Daily loss limit: stop new entries at −2% of equity; flatten intraday at −3%.
- Drawdown kill switch: −10% from peak halve sizes; −15% stop trading, manual review; −20% hard off.
- Position limits: max 5% per name, max 20 positions, max 25% per sector, net long ≤ 100%.
- Correlation limit: reject a new long if 60-day correlation with the book > 0.7 and ≥ 3 such names already held.
- 5,000-path Monte Carlo before go-live; 95th-percentile DD < 2× kill-switch level.

**Evidence quality:** strong (fractional Kelly math, drawdown control); thresholds are convention.

---

## 9. Forecasting for a dashboard

ARIMA on daily returns has marginal, unstable predictive power ([J. Asset Management](https://link.springer.com/article/10.1057/s41260-020-00184-z)); ARIMA+GARCH sign forecasts rarely beat buy-and-hold after costs ([QuantStart](https://www.quantstart.com/articles/ARIMA-GARCH-Trading-Strategy-on-the-SP500-Stock-Market-Index-Using-R/)). Prophet collapses to the mean on prices ([Market Observatory](https://market-observatory.com/posts/LimitsOfProphet.html)). GARCH-family models genuinely forecast *volatility* ([ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S1062976915000800)).

**Implementation rules**
- Never display a point price forecast as a signal. Show: (a) GARCH(1,1) 1-10 day vol forecast, used for sizing and stop width; (b) Monte Carlo fan chart with bootstrapped daily returns, 1,000 paths, 5/25/50/75/95 percentiles; (c) drift reference with confidence bands.
- Label all forecast panels "descriptive, not predictive".

**Evidence quality:** strong for volatility; weak/none for return-level forecasting.

---

## 10. Backtesting pitfalls

Bailey & López de Prado: the expected max Sharpe from N trials grows as √(2 ln N); the Deflated Sharpe Ratio corrects for it ([Bailey](https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf)). Survivorship bias and lookahead inflate results ([Apollo-8](https://www.apollo-8.ch/post/why-backtests-lie), [taxonomy](https://www.susanpotter.net/quant/backtest-bias-taxonomy/)). Walk-forward analysis is the standard ([Wikipedia](https://en.wikipedia.org/wiki/Walk_forward_optimization)). Sample size: ≥ 100 trades, 200-500 preferred ([BacktestBase](https://www.backtestbase.com/education/how-many-trades-for-backtest)). Costs: 0.08-0.10% per side is reasonable for liquid US large caps ([QuantifiedStrategies](https://www.quantifiedstrategies.com/commission-trading/)).

**Implementation rules**
- Signals on bar t execute at open of t+1 (daily) or the next bar (intraday). No feature uses future data.
- Universe survivorship: current constituents are used in v1; this bias is noted on every backtest report.
- Costs: 0.05% slippage + $0.005/share per side; 0.03% for SPY/QQQ.
- Walk-forward: 3-year in-sample / 1-year out-of-sample, rolling, ≥ 5 folds; report OOS stitched equity.
- Require ≥ 100 OOS trades, profit factor > 1.3 after costs.
- "Proven" means: published mechanism + independent replication + positive OOS walk-forward after costs + Monte Carlo DD within limits.

**Evidence quality:** strong.

---

## 11. Python library landscape (2026)

- **ib_async** 2.1.0 (Python ≥ 3.10): maintained successor of ib_insync for Interactive Brokers.
- **yfinance**: maintained but rate-limited; fine for daily bars and 60 days of 5-min bars; cache aggressively.
- **pandas-ta**: 150+ indicators, easy install. TA-Lib has the reference candlestick codes but a C dependency; v1 implements the needed patterns in pure pandas.
- **vectorbt** (OSS): maintenance-only but fastest for sweeps. **backtesting.py**: actively maintained, simplest.
- **arch**: GARCH.
- v1 uses its own small vectorized backtester (transparent, testable) with the rules above; vectorbt is available via the vendored skill for sweeps.

---

## Recommended strategy set for v1 (ranked by evidence × implementability)

1. **Regime / ETF trend** (SPY/QQQ 200-day SMA + 12-month absolute momentum). Strongest evidence; also the "risk-off" signal every other agent respects.
2. **Cross-sectional 12-1 momentum**, top-20 S&P 500 names, monthly, vol-scaled, absolute-momentum gate.
3. **Connors RSI(2) mean reversion** on ETFs and large caps above SMA(200), ADX < 30, earnings filter.
4. **Stocks-in-play 5-minute ORB** (top-20 RVOL, 1% risk, MOC exit). Paper-only until 200 trades confirm expectancy.
5. **Donchian 20/10 breakout** with rising-ATR filter and 2×ATR stop, long only.
6. **TTM squeeze volatility breakout** with 200-SMA filter and chandelier exit. Low weight.
7. **Candlestick confluence** (engulfing/hammer/morning star/inside bar with trend, volume, support context). Low weight; requested by the user; patterns also feed a score component into other agents.
8. **News sentiment filter** (Claude scoring) applied as veto/tilt on all agents, plus an **earnings gap-and-go** momentum trigger.

Excluded from v1: standalone candlestick trading at full weight, PEAD, ARIMA/Prophet price-forecast trading, short-side breakdowns.
