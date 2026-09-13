# GitHub projects: what was tried and what survived (2026-09-13)

Sources the user suggested: the GitHub topics *automated-trading-tool*, *grid-bot*, *trading-bot-bsc-solana*, and
freqtrade. Every idea was reimplemented (no code copied; freqtrade is GPLv3, most small repos have no license) and
tested on the same data as the bots, on two separate 80-stock samples. Scripts: [research/](../research/README.md).

## What the sources contain

| Source | Content | Verdict |
|---|---|---|
| freqtrade (40k+ stars, crypto) | Mature bot framework: protections, look-ahead and warm-up bias analysis, hyperopt loss functions, FreqAI machine learning, trailing and time-decay exits | The engineering ideas are the valuable part; its community strategies are tuned on 5-minute crypto and are close cousins of our RSI(2) and candlestick bots |
| *grid-bot* topic | Mostly crypto grid and DCA bots (opentrader, exchange grid tools), a few volatility-based grid calculators | Tested as a long-only ETF grid (below) |
| *automated-trading-tool* topic | Thin: MT5 bridges, webhook routers, marketing READMEs without code | Nothing portable beyond ideas already covered |
| *trading-bot-bsc-solana* topic | Memecoin sniping, Pump.fun, Jito/MEV, "volume bots", wallet automation | Skipped: crypto DEX mechanics, many scam or malware patterns (wallet-signing automation). Nothing was downloaded or run |

## Results

**1. Protections (freqtrade), now in the engine**: cooldown after an exit, stoploss guard (per symbol and
bot-wide), low-profit symbol lock. `--protections cooldown|slguard|lowprofit|all`.

| Bot | Sample | Base Sharpe | Cooldown | Stoploss guard | Low-profit lock | All |
|---|---|---|---|---|---|---|
| regime_etf | A | 1.05 | 0.97 (-0.08) | 0.94 (-0.12) | 1.05 (+0.00) | 0.80 (-0.26) |
| xs_momentum | A | 1.03 | 0.73 (-0.31) | 0.98 (-0.05) | 0.70 (-0.33) | 0.79 (-0.24) |
| xs_momentum | B | 0.62 | 0.70 (+0.07) | 0.60 (-0.02) | 0.48 (-0.14) | 0.52 (-0.11) |
| rsi2_reversion | A | 0.28 | 0.15 (-0.13) | 0.21 (-0.07) | 0.49 (+0.21) | 0.36 (+0.08) |
| rsi2_reversion | B | 0.58 | 0.69 (+0.11) | 0.46 (-0.11) | 0.66 (+0.08) | 0.85 (+0.27) |
| donchian_breakout | A | 0.43 | 0.46 (+0.03) | 0.34 (-0.09) | 0.41 (-0.01) | 0.41 (-0.01) |
| donchian_breakout | B | 0.88 | 0.81 (-0.08) | 0.79 (-0.09) | 0.97 (+0.08) | 0.85 (-0.03) |
| ttm_squeeze | A | 0.77 | 0.77 (+0.00) | 0.74 (-0.02) | 0.78 (+0.01) | 0.75 (-0.02) |
| ttm_squeeze | B | 0.22 | 0.24 (+0.01) | 0.24 (+0.02) | 0.22 (+0.00) | 0.26 (+0.03) |
| candle_confluence | A | 0.49 | 0.12 (-0.38) | 0.49 (+0.00) | 0.34 (-0.15) | -0.07 (-0.56) |
| candle_confluence | B | 0.72 | 0.64 (-0.07) | 0.37 (-0.34) | 0.60 (-0.11) | 0.68 (-0.04) |
| earnings_gap | A | -0.46 | -0.46 (+0.00) | -0.46 (+0.00) | -0.46 (+0.00) | -0.46 (+0.00) |
| earnings_gap | B | 0.02 | 0.02 (+0.00) | 0.02 (+0.00) | 0.02 (+0.00) | 0.02 (+0.00) |

Sharpe, 2021-09 → 2026-09, sample A and unseen sample B (regime ETF trades only SPY and QQQ, so it has no sample B).
Improved Sharpe by more than 0.02: cooldown 3 of 13, stoploss guard 0 of 13, low-profit lock 3 of 13, all 3 of 13.

The protections mostly hurt. A cooldown blocks exactly the re-entries momentum and candlestick bots live on; the
stoploss guard stops trading a symbol right when a mean-reversion setup is best. The one pairing that improved on
both samples is **RSI(2) with the low-profit lock** (0.28→0.49 and 0.58→0.66), but not in the most recent
walk-forward year (2024) on either sample, so the evidence is weak. **Protections stay off** for all bots; they
remain available for research and the RSI(2) pairing is on the roadmap to re-test.

**2. Look-ahead and warm-up bias checks (freqtrade's analysis tools)**: `python -m auto_invest.backtest bias`.
No indicator uses future bars. Indicator warm-up differences between a 320-bar window and full history are below one
part in a billion, except long exponential averages. Signals matched on 60 of 60 sampled dates for every daily bot
except candlestick confluence (2 of 60 differ: its 200-day EMA still carries ~4% of its starting value after 320
bars). Fix: the backtest's daily window now matches the live agent's 2 years of history (504 bars).

**3. Machine learning (FreqAI style)**: gradient boosting (scikit-learn, then LightGBM tuned on a validation year),
28 price, volume, sector-relative and market features, walk-forward yearly retraining 2021–2026, trained on sample A,
tested on unseen years of A and on unseen stocks (B).

| Model | Rank correlation with next 20-day excess return (A / B) | Verdict |
|---|---|---|
| Gradient boosting, rank target | −0.001 / −0.007 | No signal |
| LightGBM tuned, rank target | 0.013 / 0.006 (not significant) | No signal |
| LightGBM tuned, "big rise" (top 10% mover) | 0.029 / 0.019 (t 1.6 / 0.7) | Top picks were big risers 21% of the time (base 10%) but big fallers just as often: it learned "volatile", same as ranking by volatility |
| 12-1 momentum rank (baseline) | 0.005 / 0.029 | The simple factor did as well or better; top-10 momentum beat the model on unseen stocks |

**4. Grid bot (long-only, ETFs)**: geometric grid, 1–5% spacing, 5–20 lots, optional trailing re-anchor, tuned on
2018–2023 and scored on 2023-08 → 2026-09 for 10 ETFs. Average out-of-sample Sharpe 0.85 vs 0.99 for buy-and-hold,
and a fraction of the return (SPY +8% vs +79%). It helped only on choppy assets (small caps, energy, health care),
the known pattern for grids; in uptrends it sells the rally. Not added.

**5. Optimizer objective**: freqtrade's Calmar loss (annual return / max drawdown) is now a "Rank by" choice next to
Sharpe on the Optimize panel; the positive-Sharpe-in-both-halves gate still applies.

## Not done, and why

- freqtrade's hyperopt search (Optuna): our search spaces are 12–24 combinations; a smarter sampler adds overfitting
  risk without a need. Revisit if spaces grow.
- Trailing-activation and time-decay (ROI table) exits: small variations of exits the bots already have; left for the
  Phase 4 optimization pass.
- Kelly sizing: needs per-bot expectancy that holds out of sample first (Phase 4 evidence gates).
