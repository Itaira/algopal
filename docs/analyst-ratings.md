# Analyst rating changes, TipRanks-style (research result, 2026-09-13)

Question: do Wall Street analysts' upgrades, downgrades, initiations and price-target changes predict a stock's
return over the next 1, 5 or 20 trading days, well enough to beat SPY after costs? And can we rebuild TipRanks' "star
analyst" idea (follow the firms whose past calls worked) without look-ahead?

**Short answer: no edge.** Once you enter at the first open after the rating (the earliest a bot could act), what is
left is a few hundredths of a percent, smaller than the 0.12% round-trip cost, and none of it holds across both samples
and the recent years. The price reaction happens on the rating day itself (about +1.5% for upgrades, -1.6% for
downgrades, mostly at that day's open). Ranking firms by their past calls does not work either: a firm's past score
has no correlation with its next year's score. Nothing to build.

## Data

- `yfinance` `Ticker.upgrades_downgrades` (free). Fields: `GradeDate` (timestamp), `Firm`, `ToGrade`, `FromGrade`,
  `Action` (`up`, `down`, `init`, `main` = target change with the rating kept, `reit` = reiterated),
  `priceTargetAction`, `currentPriceTarget`, `priorPriceTarget` (0 = missing).
- Pulled for all 503 of today's S&P 500 members (ERIE returned nothing): **166,770 ratings, 500 stocks, 300 firms,
  2012-01 to 2026-09**. Cached in `data/analyst_raw/` so reruns never refetch (about 25 minutes, 1.5 s between tickers).
- Coverage changes over time: 3,000-4,000 target changes a year until 2019, 8,000-17,000 a year since 2020;
  reiterations only appear from 2019 (mostly 2023+). Upgrades (~900 a year) and downgrades (~900 a year) are steady.
- **Timestamp semantics, checked before use.** Stamps carry a time of day and none are midnight. Their hours peak
  at 10:00-14:00, which is 6:00-10:00 New York time if the stamps are UTC (the usual pre-market window for analyst notes)
  and implausible if they were New York time. The study therefore uses the date as recorded, with no timezone
  shift: a note stamped in the US evening falls on the next date, which can only delay the entry, never bring it
  forward.
- Price targets are in actual dollars (not split-adjusted: a 2012 AAPL target is $900). Target size is measured
  against the actual share price, rebuilt from the split-adjusted, not dividend-adjusted close and Yahoo's split
  history (checked: AAPL 2012-09-12 → $669.79).
- Daily bars: the platform's yfinance cache, backfilled to 2011-09 for all 500 stocks and SPY.

## Method (same as `research/event_study.py`)

- **Entry = the open of the first trading day after the rating date.** A pre-market note on day D is entered at the
  D+1 open (a day late, on purpose). Excess return `x_h` = close h trading days later ÷ entry open − 1, minus SPY over
  the same span; h = 1, 5, 20.
- **Lift `l_h`** = `x_h` minus the average `x_h` of all 500 universe stocks on the same date. This is the number that
  matters. Today's S&P 500 members beat SPY on *any* random day (survivorship, see the control table), so beating SPY
  proves nothing by itself. A stricter control, `m20`, compares against universe stocks with a similar past month
  (same date, same quintile of 20-day return), so short-term momentum or reversal can't pass for an analyst effect.
- Unit = stock-day per category (15 target raises on one stock after earnings count once). Means are
  date-weighted (average of per-date means) and t-statistics are clustered by date, as in the house method; the
  20-day t uses Newey-West on the date means (overlapping windows).
- Costs: 0.05% slippage per side plus max($1, $0.005/share) per side on a $10,000 position at the actual share price;
  median round trip **0.12%**.
- Samples: A = `representative_sample(universe, 80)` (seed 13), B = seed 29 on the rest, R = the other 340 stocks.
  Periods 2012-16, 2017-20, 2021+.
- Pass bar, fixed before looking: positive lift after costs, with t ≥ 2, in the pooled data **and** in A, B and 2021+
  separately.

## Results

### Timing check: the reaction is on the rating date, before we can trade

Stock-day means of the excess return over SPY. `d0` = rating date close-to-close, `oc0` = rating date open-to-close,
`gap` = overnight into our entry open, `x1` = our first day.

| Category | n | day before | d0 | oc0 | gap | x1 |
|---|---|---|---|---|---|---|
| Upgrade | 13,654 | +0.30% | **+1.47%** | +0.11% | +0.00% | +0.04% |
| Downgrade | 12,875 | −0.38% | **−1.60%** | −0.09% | −0.02% | −0.02% |
| Initiation, buy | 6,593 | +0.06% | +0.54% | +0.09% | +0.06% | +0.02% |
| Target change only | 80,258 | +0.08% | +0.11% | +0.03% | +0.01% | −0.00% |

So the timestamps line up: the jump lands on the rating date and almost nothing is left for the entry day. There's no
sign of the misalignment the plan warned about, where a large day-1 effect would mean the recorded date comes after
the move. Even a bot that read pre-market notes (stamped before 13:30 UTC) and bought at that day's open would have
earned +0.08% on the day for upgrades, less than the cost. The day-before moves (±0.3-0.4%) are
news that the analyst is reacting to (earnings, guidance), not something tradeable.

### Control: no signal at all (every stock-day, excess vs SPY from the next open)

| Sample | 2012-16, 20 days | 2017-20 | 2021+ |
|---|---|---|---|
| A | +0.48% (t 3.7) | +0.47% (t 2.6) | +0.08% (t 0.5) |
| B | +0.27% (t 2.7) | +0.11% (t 0.7) | +0.18% (t 1.0) |
| R | +0.42% (t 4.7) | +0.29% (t 2.0) | +0.08% (t 0.5) |

Buying a random stock from today's S&P 500 "beats SPY" by up to 0.5% per 20 days before 2021. That's survivorship
bias: companies that did well joined the index later. Every raw "beats SPY" number below has this in it, which is
why the tables report lift against the universe.

### By action (20-day lift vs the universe; t in brackets)

| Action | Pooled | Sample A | Sample B | Rest (R) | 1-day lift | 5-day lift | Net of cost vs SPY | Net vs universe |
|---|---|---|---|---|---|---|---|---|
| Upgrade | +0.09% (1.1) | +0.14% (0.7) | +0.05% (0.3) | +0.05% (0.5) | +0.04% (2.1) | +0.05% (1.3) | +0.21% | −0.03% |
| Downgrade | −0.02% (−0.2) | +0.39% (1.6) | −0.35% (−1.9) | +0.10% (0.9) | −0.03% (−1.4) | −0.01% (−0.2) | +0.09% | −0.15% |
| Initiation, buy | +0.27% (1.9) | +0.56% (1.9) | −0.21% (−0.8) | +0.34% (2.1) | +0.00% | −0.01% | +0.37% | +0.15% |
| Initiation, hold | −0.05% (−0.3) | +0.34% | −0.39% | −0.04% | +0.02% | +0.15% (1.9) | +0.02% | −0.18% |
| Initiation, sell | +0.11% (0.3) | +0.92% | +0.43% | −0.16% | −0.03% | −0.17% | (n = 652) | |
| Reiteration | +0.39% (2.0) | −0.18% (−0.5) | −0.72% (−2.3) | +0.57% (2.6) | +0.09% (2.4) | +0.09% | +0.26% | +0.27% |
| Target change, rating kept | +0.01% (0.2) | +0.10% | −0.20% (−2.4) | −0.00% | +0.00% | +0.01% | +0.12% | −0.12% |

Nothing passes. The pooled t-values near 2 (buy initiations, reiterations) come from the 340-stock rest sample. They
are absent or reversed in A or B, and downgrades do not even point the right way (no negative drift after the next
open). Against the momentum-matched control, upgrades are +0.06% (t 0.7) and downgrades −0.08% (t −0.8).

### Recent years (2021+), 20-day lift

| Action | A | B | R |
|---|---|---|---|
| Upgrade | −0.09% (−0.3) | +0.55% (1.8) | +0.33% (1.9) |
| Downgrade | +0.25% (0.7) | −0.29% (−0.9) | +0.17% (0.9) |
| Initiation, buy | +0.45% (0.8) | −0.21% (−0.5) | +0.75% (2.2) |

Upgrades by period flip sign as well: sample B has −0.18%, −0.36% and +0.55% for 2012-16, 2017-20 and 2021+. The
"strongest textbook case" (an upgrade *and* a target raised by more than 10% of the price) is no better: 20-day lift
between −0.34% and +0.52% across the nine sample × period cells, and none has t ≥ 2.

### Price-target changes (any action; 20-day lift)

| Target change, relative to the share price | n | Pooled | A | B | R |
|---|---|---|---|---|---|
| Cut > 10% | 15,507 | +0.07% (0.5) | **+1.12% (4.0)** | −0.19% (−0.8) | −0.02% (−0.1) |
| Cut 3-10% | 14,713 | −0.15% (−1.7) | +0.34% | −0.37% | −0.25% |
| Cut < 3% | 7,204 | −0.33% (−3.1) | −0.35% | −0.04% | −0.31% |
| Raise < 3% | 11,719 | −0.29% (−3.3) | −0.45% | −0.52% | −0.26% |
| Raise 3-10% | 29,085 | −0.23% (−3.5) | −0.30% | −0.26% | −0.19% |
| Raise > 10% | 22,923 | +0.12% (1.4) | +0.13% | −0.21% | +0.20% |

- Big target raises (the obvious buy signal): +0.12%, t 1.4, negative in sample B, and −0.005% after costs vs the
  universe. No.
- Big target cuts in sample A show +1.12% with t = 4.0, the most "significant" number in the study, but B and R show
  nothing. One sample alone would have produced a false discovery, which is why every result needs A *and* B.
- **The one consistent pattern** is that *small target raises* (under 10% of the price) come before a slight
  underperformance: −0.19% to −0.52% over 20 days vs the universe in every sample (pooled t −3.3 and −3.5), −0.28%
  and −0.22% in 2021+ (t −2.4). It survives the momentum-matched control (m20 −0.19% and −0.16%) and holds for lone
  calls, not just earnings-day crowds. It is weakest in 2012-16 for raises under 3%. Small cuts look similar pooled
  but not in every sample. It is a *don't buy* hint worth about 3% a year relative, on events so frequent (a target
  change on a given stock every couple of weeks since 2020) that a veto would block many entries. It came out of
  many correlated cuts of the data. Not a buy signal and not built; a candidate to backtest as an entry veto only if
  the swing bots are ever revisited.

### "Star" firms without look-ahead

Every January, each firm with at least 30 past directional calls (upgrade, buy initiation and target raise = +1;
downgrade, sell initiation and target cut = −1), counting only calls whose 20-day window had closed before that
January, gets a score. Firms are then split into quintiles and the next year's calls are tested out of sample
(2014-2026, 38-113 firms ranked per year). Two scores:
v1 = mean of sign × 20-day excess vs SPY (the TipRanks idea as stated); v2 = lift after the firm's positive calls
minus lift after its negative calls (directional skill only).

| Test | v1 | v2 |
|---|---|---|
| Rank correlation, past score vs next year's score (mean of 13 years) | **+0.04** | **−0.01** |
| Signed 20-day lift of next year's calls, top-quintile firms | −0.17% (t −1.0) | −0.14% (t −0.9) |
| Same, bottom-quintile firms | −0.06% (t −0.4) | +0.01% (t 0.0) |
| Upgrades from top firms, 20-day lift, 2012-16 / 2017-20 / 2021+ | −0.60% / +0.14% / +1.75% | −0.43% / −0.02% / +1.30% |
| Downgrades from top firms, 20-day lift (should be negative) | +0.62% | +0.13% |

Firm skill does not persist from one year to the next, so there is no "star" to follow. The one bright cell (top-firm
upgrades in 2021+, +1.3% to +1.75%, t 2.7-3.0) fails the test:

- it is absent or negative in the two earlier out-of-sample periods, which used the same method;
- five stocks make up 60-64% of its summed lift (v1: INTC, FSLR, FTNT, LITE, APP; v2: INTC, AMD, FSLR, APP, DLR);
  the median call is +0.4% and 52-53% of calls are positive;
- under v1, top firms' *downgrades* are followed by the same +0.62% as their upgrades. "Top" picks firms that
  happen to cover stocks that rose, not firms whose calls point the right way.

TipRanks ranks individual analysts; Yahoo gives only the firm, so this is the closest free rebuild.

## Verdict

**No edge; don't build.** Every category fails at least one of the pass conditions (lift after costs, sample A,
sample B, 2021+). The information in a rating is priced within the rating day, mostly at the open, before a bot using
free data can act. The raw "beats SPY" numbers (upgrades +0.21% per 20 days after costs) are survivorship drift that
random stocks from the same universe also show. No entry filter or bot is proposed. The small-target-change
underperformance is logged as a possible veto to test later, at low priority.

## Caveats

- **Survivorship bias**: the universe is today's S&P 500. It inflates raw returns vs SPY (see the control table); the
  lift vs the same universe removes most of it, but stocks that were dropped (often after downgrades) are missing,
  which would, if anything, make downgrades look better than they were.
- **Yahoo's history is a vendor archive.** Firm names change (a small alias map merges the obvious ones), coverage is
  thin before 2020, and we cannot prove old records weren't back-filled with earlier timestamps. The timing check
  (reaction on the stamped date, nothing on the next day) is the evidence that they weren't.
- The next-open entry is deliberately conservative. A real-time news feed that bought within seconds of a pre-market
  note could capture part of the open gap; that needs paid real-time data and competes with every professional desk.
- Many cuts were examined (8 actions × 3 samples × 3 periods × 3 horizons, 6 target bins, 2 star scores), so a few
  t-values above 2 are expected by chance. The pass bar (same sign and size in A, B and 2021+) guards against that.
- The cost model assumes $10,000 positions; smaller positions pay more per trade (the $1 minimum commission).

## Reproduce

```
uv run python research/analyst_fetch.py all          # ~25 min once; resumable; caches data/analyst_raw/
uv run python research/analyst_fetch.py closes       # only if the unadjusted-close step failed (rate limit)
uv run python research/analyst_study.py data/analyst_study   # offline, ~25 s; writes report.txt and events.pkl
```

`report.txt` has every table above plus the full splits (by sample × period, lone vs crowded days, target-only
changes, star tiers by sample and period).
