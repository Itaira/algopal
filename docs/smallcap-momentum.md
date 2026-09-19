# Stage 2, first look: concentrated momentum in small, mid and large caps (free data)

Run 2026-09-20. Stage 2 of [goal-40-plan.md](goal-40-plan.md). Index: [main.md](main.md).

> **Free data, biased by construction. Nothing here may be given capital.** The universes are *today's* S&P 600, 400
> and 500 members with yfinance prices: every company that died is missing, and every company that is in an index
> today is in the test for its whole past. The paid-data decision is open
> ([data-sources.md](data-sources.md#survivorship-free-data-for-small-caps-decision-pending), rule by 2026-10-15).

**Short version.**

1. **The small-account hypothesis is not supported.** In today's S&P 600 + 400 members, the 50 strongest stocks earn
   11.9% a year and the 50 weakest 11.1%: no momentum spread. Top-10 has the same Sharpe as the universe average
   (0.52 vs 0.53) with a −79% drawdown.
2. **The large numbers are hindsight.** On today's S&P 500 members, top-5 momentum "earns" 33% a year and top-10 29%.
   Today's list contains Nvidia, Tesla and every other eventual winner for the years before they were large, so a
   momentum screen on it is partly a screen for "companies we already know made it".
3. **On one combined universe (today's S&P 1500, 1,490 stocks), momentum fails the both-halves test.** Top-20:
   22.6% a year overall, but **9.9% in 2001–2013, below the universe average of 12.2%**, and 36.7% in 2014–2026. All of
   the edge sits in the half where the hindsight in the universe is strongest.
4. **Drawdowns are far outside the user's −30% limit:** −65% to −80% unfiltered, −47% to −52% with the core's market
   filter. Even a real edge here could only be a sleeve of about a quarter of the account.
5. **The bias, measured:** the equal-weight average of today's members earns 13.1% a year against 9.4% for SPY, and
   12.0% against 9.7% for the real small-cap fund IJR. Roughly 2.5 to 3.5 points a year of pure hindsight before any
   strategy is applied.

Free data cannot settle point 3. Whether the 2014–2026 strength is real or an artefact of the member list is exactly
what survivorship-free data with historical index membership answers, and it is the main argument for buying it.

## Method (`research/smallcap_momentum_study.py`)

Monthly. On the first trading day of a month, among stocks with ≥ 273 bars, price ≥ $5 and 20-day dollar volume
≥ $2M, rank by 12-1 momentum and hold the top N equally weighted until the next month. Bought at the **next** day's
close; **0.30% cost per side** on turnover; idle cash in T-bills; 2001-06 → 2026-09 and halves 2001–2013 / 2014–2026.
Market filter = the live core's rule (SPY above its 200-day average with a 3% band). The fair yardstick is the
equal-weight average of the **same** universe, which carries the same bias, not SPY. CAGR / Sharpe / max drawdown:

Real, investable funds on the same dates: SPY 9.4% / 0.48 / −55%; MDY (mid) 9.4% / 0.44 / −55%; IJR (small)
9.7% / 0.44 / −58%; IWM 8.6% / 0.40 / −59%. Small caps have not out-earned large caps over this period.

| | Small + mid (S&P 600 + 400) | Large (S&P 500) | All sizes (S&P 1500) | All sizes 2001–2013 | All sizes 2014–2026 |
|---|---|---|---|---|---|
| Equal-weight universe | 12.0% / 0.53 / −61% | 14.8% / 0.71 / −54% | 13.1% / 0.60 / −57% | 12.2% / 0.55 | 14.1% / 0.67 |
| Top 5 momentum | 15.6% / 0.51 / −86% | 33.3% / 0.90 / −67% | 25.6% / 0.69 / −80% | 6.5% / 0.32 | 47.9% / 0.99 |
| Top 10 | 15.1% / 0.52 / −79% | 29.2% / 0.90 / −62% | 23.1% / 0.69 / −75% | 9.9% / 0.40 | 37.6% / 0.93 |
| Top 20 | 13.0% / 0.49 / −72% | 21.4% / 0.76 / −64% | 22.6% / 0.72 / −69% | 9.9% / 0.41 | 36.7% / 0.99 |
| Top 50 | 11.9% / 0.48 / −65% | 16.8% / 0.71 / −57% | 14.8% / 0.56 / −65% | 7.4% / 0.34 | 22.8% / 0.76 |
| Bottom 50 (losers) | 11.1% / 0.43 / −70% | 11.5% / 0.47 / −69% | 11.8% / 0.45 / −70% | 8.3% / 0.36 | 15.5% / 0.54 |
| Top 10 + market filter | 12.5% / 0.48 / −49% | 23.2% / 0.84 / −45% | 17.8% / 0.62 / −49% | 13.8% / 0.58 | 21.9% / 0.66 |
| Top 20 + market filter | 10.6% / 0.44 / −50% | 17.8% / 0.74 / −44% | 17.9% / 0.67 / −47% | 12.5% / 0.56 | 23.5% / 0.76 |
| Universe + market filter | 8.8% / 0.49 / −44% | 11.7% / 0.77 / −38% | 10.0% / 0.60 / −42% | 11.9% / 0.78 | 8.2% / 0.45 |

Also tried, no better: only stocks above their own 200-day average; ranking by momentum ÷ volatility (worse in every
universe); small caps alone (top-20 8.9% / 0.38, below its universe's 10.5% / 0.47).

## Reading it

- **Why the split universes mislead.** A stock that grew from small to large is missing from today's small-cap list
  (it graduated) and present in today's large-cap list with its small-cap years included. So the small list has its
  winners removed and the large list has them added. The combined S&P 1500 universe removes that distortion, which
  is why it is the one to read; dead companies are still missing from it.
- **This agrees with what the project already found on large caps.** `xs_momentum` (top 20 of an 80-stock sample)
  tested at about the index's Sharpe. Here top-50 of the S&P 500 matches its universe (0.71 vs 0.71). The
  extra return appears only when the book is concentrated into 5–20 names, which is where a handful of hindsight
  mega-winners dominate.
- **Momentum crashes are the drawdown.** 2001–03 and 2009 gave −65% to −86%. The market filter halves that and costs
  a third of the return; it still ends near −50%.
- **Costs are not the problem.** At ~50% turnover a month and 0.3% a side the drag is about 3.5 points a year, already
  included.

## What this means for the plan

- The Stage 2 gate (out-of-sample Sharpe ≥ 0.8 on survivorship-free data, two samples, both halves) is **not met and
  cannot be tested on this data**. No allocation is proposed.
- "Move the stock bots to small caps" is dropped: no spread there even with the bias helping.
- The live question is narrower than before: *is concentrated (top 10–20) momentum across all sizes, with the market
  filter, real after 2014, or is it the member list?* One clean run on Norgate data (historical S&P 1500 or Russell
  3000 membership, delisted stocks included) answers it in a day. If it survives, it is a sleeve of about a quarter
  of the account (a −50% sleeve drawdown then costs the account about −12%), worth perhaps 2–4 points a year to the
  account. If it does not, Stage 2 closes and the effort moves to Stage 4 ideas.
- Either way it does not change the honest range for the account: about 10% a year from the core, low-to-mid teens if
  a momentum sleeve proves real.

## Reproduce

```
# database copy with 26 years of daily bars for today's S&P 600, 400 and 500 members, SPY, IJR, MDY, IWM and ^IRX,
# and data/smallcap_universe.json ({"sp600": [...], "sp400": [...]}, from Wikipedia)
DATA_DIR=/tmp/x/data uv run python -m research.smallcap_momentum_study            # all four universes (~10 min)
ONLY_ALL=1 DATA_DIR=/tmp/x/data uv run python -m research.smallcap_momentum_study   # the combined universe only
```
