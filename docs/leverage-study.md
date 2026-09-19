# Leverage study and the 32-year test of the timed core

Run 2026-09-19, after the user set **40% a year** as the project's goal (pursued with stop-losses and watchdogs).
Index: [main.md](main.md). Earlier study this corrects: [portfolio-book.md](portfolio-book.md).

**Short version.**

1. **Correction.** Over SPY's whole history (1994–2026) the timed core **as deployed** earns **5.7% a year, Sharpe
   0.37**, against buy-and-hold's 10.9%, 0.51. The 8-year study (Sharpe 0.90 vs 0.72) was a favourable window. The
   rule does what it is for (−5% in 2000–02 vs −47%; −10% in 2007–09 vs −55%) but gives up half the long-run return.
2. **Most of that shortfall is our own add-ons,** the 4× ATR chandelier trail above all. Without the trail and the
   stop, the same regime rule earns 7.7–8.6% a year at Sharpe 0.49–0.54 with the drawdown still near −24%: the
   textbook result for trend timing (about the index's Sharpe, ~75% of its return, under half its drawdown). The 2×
   ATR stop "confirmed" on 2021–26 data does not help over 32 years.
3. **Leverage on the timed rule does not approach 40%.** Timed 2× S&P: 7.9% a year, drawdown −52%. Timed 3×: 9.2%,
   −73%. Real funds over their own (favourable) lives: UPRO timed 16.4%, −61%; TQQQ timed 12.2%, −63%. Leverage
   triples the whipsaw losses and the daily-reset decay while the rule sits out part of every recovery.
4. **The only 40% in the data is luck of the era.** TQQQ bought and held from 2010 made 39.5% a year, with a −82%
   drawdown and a −79% year. The same 3× Nasdaq position from 2000 is wiped out (−100%) in the synthetic history. 3× S&P
   held from 1994: 12.1% a year, drawdown −98%.
5. **Stops do not bound the loss of a leveraged position:** worst single days are −15% (timed 3× S&P) to −35% (held),
   and they arrive as gaps.

Nothing tested gets near 40% a year at any drawdown a stop-loss can control. What the evidence supports is below.

## Method (`research/leverage_study.py`)

Same engine, slippage (0.05%), commission and T-bill cash interest as every other study; bars from the cache only;
`regime_etf` with `position_weight=1.0`, and the new `signal_symbol` so a leveraged fund is timed on its index.
Real leveraged ETFs start in 2006 (SSO, QLD), 2009 (UPRO) and 2010 (TQQQ), which misses 2000–02 (and 2008 for the 3×
funds). A **synthetic daily-reset fund** fills the gap: each day's open/high/low/close move is the index's × L, minus
financing of the borrowed part at T-bills + 1.5% and a 0.9% expense ratio. Check against the real funds over their
lives: daily-return correlation 0.996–0.999, and the synthetic is 1–2.6 points a year **more conservative** (SSO 15.7%
real vs 14.8% synthetic; UPRO 32.8 / 30.5; QLD 25.0 / 24.0; TQQQ 42.3 / 39.7).

## The SPY core over 32 years

| 1994 → 2026-09 | CAGR | Sharpe | Max drawdown | Sharpe 1994–2009 | Sharpe 2010–2026 | Trades |
|---|---|---|---|---|---|---|
| SPY buy and hold | 10.9% | 0.51 | −55.1% | 0.28 | 0.77 | 1 |
| **Live core** (stop 2× ATR, trail 4× ATR, hurdle 4.5%) | **5.7%** | **0.37** | −27.0% | 0.17 | 0.58 | 209 |
| No trail | 7.6% | 0.49 | −24.4% | 0.38 | 0.58 | 125 |
| No trail, no stop | 7.7% | 0.49 | −24.4% | 0.37 | 0.60 | 122 |
| No trail, no stop, hurdle 0% | 8.2% | 0.52 | −24.4% | 0.36 | 0.67 | 112 |
| 200-day SMA only | 8.6% | 0.54 | −24.4% | 0.42 | 0.65 | 108 |

- The trail is the expensive part: it sells into ordinary pullbacks, and the bot then waits for the next month start
  to buy back. Removing it lifts the Sharpe from 0.37 to 0.49 and is better or equal in both halves. These are not
  tuned values: "no trail, no stop" is simply the published rule without our additions.
- Even the clean rule does not beat holding SPY on return or Sharpe. Its case is the drawdown (−24% vs −55%) and
  being out for most of 2000–02 and 2008. Whether that trade is worth it is a preference, not an edge.

Inside the bear markets (total return in the episode):

| | SPY held | Live core | 2× timed | 3× held | 3× timed |
|---|---|---|---|---|---|
| 2000-03 → 2002-10 | −47% | −5% | −17% | −93% | −28% |
| 2007-10 → 2009-03 | −55% | −10% | −20% | −96% | −30% |
| 2020-02 → 2020-03 | −34% | −9% | −18% | −76% | −26% |
| 2022-01 → 2022-10 | −25% | −4% | −8% | −64% | −13% |

## Leverage

| | CAGR | Sharpe | Max drawdown | Worst day | Worst year | Years ≥ +40% |
|---|---|---|---|---|---|---|
| **S&P 500, 1994 →** (synthetic funds) | | | | | | |
| 2× held | 13.0% | 0.45 | −89% | −22% | −67% | 34% |
| 2× timed on SPY | 7.9% | 0.37 | −52% | −11% | −31% | 6% |
| 3× held | 12.1% | 0.44 | −98% | −33% | −86% | 41% |
| 3× timed on SPY | 9.2% | 0.37 | −73% | −15% | −43% | 19% |
| **Nasdaq-100, 2000 →** (synthetic funds) | | | | | | |
| QQQ held | 8.1% | 0.36 | −83% | −12% | −42% | 15% |
| 3× held | −5.0% | 0.31 | −100% | −36% | −89% | 46% |
| 3× timed on QQQ | 1.6% | 0.17 | −90% | −28% | −47% | 19% |
| **Real funds, own lives** | | | | | | |
| UPRO held, 2010 → (SPY 14.9%) | 32.0% | 0.78 | −77% | −35% | −57% | 44% |
| UPRO timed on SPY | 16.4% | 0.65 | −61% | −15% | −45% | 25% |
| TQQQ held, 2011 → (QQQ 18.7%) | 39.5% | 0.83 | −82% | −35% | −79% | 60% |
| TQQQ timed on QQQ | 12.2% | 0.46 | −63% | −16% | −33% | 33% |
| SSO timed on SPY, 2007 → | 7.8% | 0.43 | −55% | −11% | −33% | 0% |

Reading it against the goal:

- A 40% **year** is common with 3× exposure (4 to 6 years in 10). A 40% **average** appears once, in a fund launched
  at the bottom of 2009–10 and held through the strongest tech decade on record, and its holders sat through −82%.
- Timing removes the ruin (−98% → −73%) but also most of the return, because leverage multiplies every whipsaw and
  the rule is out of the market for the first leg of each recovery, which is where a leveraged fund makes its money.
- Sharpe never improves with leverage (it cannot; costs make it slightly worse). Leverage only scales a stream, so
  the ceiling is set by the unlevered Sharpe, about 0.5 here. At Sharpe 0.5, a 40% average return needs roughly 80%
  annual volatility: a −90% drawdown is then the expected case, not the tail.

## What this changes

1. **The live core's settings should lose the trail and the tight stop** (decision for the user; the core does not
   trade before 2026-10-01, so nothing is lost by deciding first). Proposal: `trail_atr` off, `stop_atr` wide (a crash
   breaker, as in dual_momentum), keep the 200-day SMA + momentum regime. Expected long-run: ~8% a year, Sharpe ~0.5,
   drawdown ~−25%, against the current settings' 5.7%, 0.37, −27%.
2. **Be clear about what the core is for.** It does not raise return. A plain SPY core earns more (10.9% vs ~8%) at
   the price of −55%; the timed core is the choice if the drawdown matters more. For a return goal, the honest
   default is *more* buy-and-hold, not more timing.
3. **No leverage on this rule.** The 1.5× idea in portfolio-book.md rested on the 8-year Sharpe of 0.90; at the
   32-year Sharpe of 0.4–0.5 it has no case.
4. **Toward 40%:** no combination of index exposure, this timing rule, leverage and stops gets there. Anything that
   does will be a concentrated, high-volatility bet whose typical drawdown is −60% or worse, and stops cannot cap it
   because the losses arrive as gaps. If the goal stays, the next honest experiments are (a) a small, explicitly
   speculative sleeve (say 10% of the account) where a −80% outcome is accepted up front, and (b) keeping the other
   90% in what the 32-year data supports. That caps the damage by *position size*, which is the one risk control that
   works against gaps.

## Reproduce

```
# database copy with 34 years of SPY, QQQ, SSO, QLD, UPRO, TQQQ and ^IRX (YFinanceProvider.get_daily(..., years=34))
DATA_DIR=/tmp/x/data uv run python -m research.leverage_study          # reports/leverage_study.json
```
