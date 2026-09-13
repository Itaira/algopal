# Insider cluster buying (SEC Form 4): research result

Question: when several insiders of a company buy its stock on the open market, and the public learns about it from
their Form 4 filings, does the stock then beat SPY?

Short answer after testing (2026-09-13): **not reliably, not for our S&P 500 universe, and not recently.** Over 2006–2026
the stocks drifted about 1–1.5% ahead of the average S&P 500 member over the following 60 trading days. That drift
comes mostly from before 2016 and the 2008–09 crash, is carried by a few big winners, is not significant after 2016,
and is negative since 2021. Over 5 and 20 days there is nothing worth trading. **No bot or filter was built.**

Script: [`research/insider_study.py`](../research/insider_study.py) (the run command is in
[research/README.md](../research/README.md)). Related: [data-sources.md](data-sources.md) (why SEC data and not the
aggregator sites), [anomaly-scanner.md](anomaly-scanner.md) (the same event-study method).

## Data

- **SEC Insider Transactions Data Sets**: one ZIP per quarter with every Form 3/4/5 as tab-separated tables
  (`SUBMISSION`, `REPORTINGOWNER`, `NONDERIV_TRANS`, `FOOTNOTES`, among others). Column names were checked against
  the files. There are 81 quarters, 2006q1–2026q1 (about 0.9 GB). 2026q2 was not published yet on 2026-09-13 (SEC
  answered 404). Across all US issuers that is 856,821 code-P (purchase) rows.
- SEC blocks downloads whose User-Agent has no contact email (HTTP 403). The script reads `SEC_USER_AGENT` from `.env`,
  sends it only to sec.gov, and makes at most 1 request per second. ZIPs are cached in `data/sec_insider/`
  (git-ignored), so reruns take about 30 seconds and send one request (the missing 2026q2 file).
- **Tickers**: each issuer (CIK, SEC's company number) is mapped to today's ticker through the trading symbol on its
  most recent filing. Filings made under an old symbol still count, which covers 8% of the purchase rows. A CIK is
  kept only if its name matches the company. This dropped wrong matches such as Michael Baker Corp, the old owner of
  the BKR ticker, whose filings would otherwise have been priced with Baker Hughes' history. **496 of 503** S&P 500
  stocks are mapped. Unmapped: new spin-offs (FDXF, HONA, VMRK), duplicate share classes (FOXA, NWSA, GOOG before
  2015) and ECHO.
- **Prices**: the yfinance cache, daily and adjusted, back to September 2005 (backfilled for this study), with SPY as
  the benchmark.

## Method

Same as `research/event_study.py`.

- **Qualifying purchase**:
  - an original Form 4 (4/A amendments dropped), code P (open-market purchase), non-derivative, acquired;
  - by an officer or director (funds that are only 10% owners are left out of the main test);
  - filed within 30 days of the trade;
  - not a 10b5-1 plan trade: dropped if the filing sets the 10b5-1 flag (flag exists since 2023) or a footnote mentions
    10b5-1;
  - at least $10k per filing, price at least $1;
  - the same trade reported twice counts once.
- **Cluster event**: on filing date *d*, count the purchases already filed whose trade dates fall in the 30 days up
  to *d*. If they come from **at least 2 different insiders** and add up to **at least $100k**, and did not already
  on the previous filing date, that is an event. The event date is the filing date of the filing that completes the
  cluster, never the trade date. At most one event per stock per 90 days.
- **Return**: from the next open after the filing date to the close 5, 20 or 60 trading days later, minus SPY over the
  same days. t-statistics are clustered by event date. A stricter version clusters by month.
- **Costs**: 0.05% slippage per side plus $0.005 per share per side. For clusters that averages 0.17% per round trip.
- **Survivorship control ("vs universe")**: the event's excess return minus the average excess return of all
  universe stocks on the same date. Today's S&P 500 members beat SPY in hindsight, which is survivorship. On the
  cluster dates the average member beat SPY by 0.09% over 5 days, 0.47% over 20 days and **1.43% over 60 days**, so
  raw "beats SPY" numbers are inflated by about that much.
- **Splits**: first half vs second half (cut at 2016-02-14), 2021 onward, and the two fixed samples. Sample A is
  `representative_sample(universe, 80)`, seed 13; sample B is seed 29 on the remaining names.
- **Secondary cuts**: clusters with a CEO or CFO among the buyers, director-only clusters, big clusters (at least 3
  insiders or at least $1M), clusters that also count 10% owners, single purchases of at least $1M, single CEO/CFO
  purchases of at least $100k, single director-only purchases of at least $100k, and any purchase of at least $10k
  (reference).

## Results

### Main test: clusters (at least 2 insiders, at least $100k within 30 days)

1,015 events on 332 stocks. That is about **50 a year** on the full S&P 500, **40 a year since 2021**, and about **7 a
year** on an 80-stock sample. The median cluster is $575k from 2 insiders; 19% involve 3 or more insiders.

Net excess return vs SPY after costs (t by date in brackets), and gross excess over the same-date universe average:

| Period | Events | Per year | 5 days, net | 20 days, net | 60 days, net | 60 days vs universe |
|---|---|---|---|---|---|---|
| All, 2006–2026 | 1,015 | 50 | +0.24% (1.9) | +0.25% (0.7) | **+2.66% (4.5)** | **+1.39% (2.6)** |
| First half (to Feb 2016) | 543 | 54 | +0.42% (1.9) | +0.40% (0.7) | +3.60% (4.3) | +1.75% (2.2) |
| Second half (from Feb 2016) | 472 | 47 | +0.03% (0.7) | +0.08% (0.3) | +1.58% (1.9; 1.1 by month) | +0.98% (1.5) |
| 2021 onward | 211 | 40 | +0.38% (0.9) | +0.07% (−0.2) | −0.49% (−0.4) | −0.27% (−0.2) |
| Sample A | 150 | 7.4 | −0.53% (−0.9) | −0.52% (−0.5) | +3.80% (2.0) | +2.61% (1.4) |
| Sample B | 133 | 6.6 | +0.30% (0.7) | +0.07% (0.1) | +2.06% (1.3) | +0.58% (0.4) |

Robustness of the 60-day drift over the universe average:

| Cut | Mean | t | Median |
|---|---|---|---|
| All | +1.39% | 2.6 | +0.36% |
| Without 2008–2009 | +1.03% | 2.2 | +0.27% |
| 2021–2025 (full years) | +0.85% | 0.9 | +0.11% |
| Top and bottom 1% trimmed | +1.14% | 2.7 | +0.36% |

By year, the 60-day net excess vs SPY was largest in 2009 (+12.0%), 2022 (+6.1%) and 2020 (+5.0%). It was negative in
2015, 2021, 2023 and in Q1 2026 (22 events, −14.4%, in a stretch where the average member also trailed SPY by about
5%).

### Secondary cuts: 60 days, gross excess over the same-date universe average (t)

| Cut | Events | All | First half | Second half | 2021+ | Sample A | Sample B |
|---|---|---|---|---|---|---|---|
| Cluster (main) | 1,015 | +1.39% (2.6) | +1.75% (2.2) | +0.98% (1.5) | −0.27% (−0.2) | +2.61% (1.4) | +0.58% (0.4) |
| Cluster with a CEO/CFO buyer | 388 | +2.14% (2.0) | +2.60% (1.5) | +1.67% (1.2) | −0.53% (−0.5) | +5.26% (1.1) | +1.24% (0.5) |
| Cluster, directors only | 427 | +1.10% (1.3) | +1.72% (1.4) | +0.32% (0.4) | +0.02% (0.2) | +1.98% (0.9) | −1.11% (−0.5) |
| Big cluster (≥ 3 insiders or ≥ $1M) | 479 | +1.77% (1.8) | +2.19% (1.5) | +1.40% (1.1) | −0.43% (−0.4) | +7.04% (2.1) | +0.80% (0.3) |
| Cluster counting 10% owners | 1,048 | +1.47% (2.8) | +1.76% (2.3) | +1.14% (1.6) | −0.66% (−0.6) | +2.58% (1.4) | +0.95% (0.6) |
| Single purchase ≥ $1M | 851 | +0.91% (1.5) | +2.20% (2.1) | +0.13% (0.2) | −1.23% (−0.7) | −0.04% (0.0) | +0.03% (0.2) |
| Single CEO/CFO purchase ≥ $100k | 758 | **+2.82% (3.7)** | +4.36% (3.4) | +1.61% (1.9) | −0.22% (0.1) | +4.12% (1.5) | +2.02% (1.3) |
| Single director purchase ≥ $100k | 2,446 | +0.83% (2.8) | +1.37% (2.7) | +0.37% (1.2) | +0.56% (1.3) | +1.77% (1.6) | +1.54% (1.5) |
| Any purchase ≥ $10k (reference) | 4,634 | +1.02% (3.6) | +1.53% (4.0) | +0.45% (1.2) | +0.86% (2.2) | +1.25% (1.7) | +0.84% (1.1) |

**CEO/CFO buys are stronger**, as the literature says. A single CEO/CFO purchase also beat the universe over 5 days:
+0.79% (t 4.7) overall. But that result shrinks the same way: +1.47% in the first half, +0.25% (t 1.5) in the second
half, +0.45% (t 1.5) since 2021, and +2.82% → +0.24% (t 0.4) at 60 days in 2021–2025. Clusters are not better than
single CEO/CFO buys, and director-only clusters show nothing.

## Verdict

**No reliable edge for our S&P 500 universe; not worth building.**

- On paper the rule was met: net of costs the 60-day return beats SPY in both halves and both samples. That is
  misleading: most of it is survivorship. After subtracting what the average member earned over the same days, the
  second half gives +1.0% (t 1.5), 2021 onward is negative, and the samples give t 1.4 (A) and 0.4 (B). None of these
  is significant.
- The 5- and 20-day horizons, where a swing bot would operate, show nothing for clusters (20 days: −0.05% vs the
  universe).
- The median event is barely above zero (+0.36% at 60 days). The mean is carried by a few big rebounds, many of them
  in 2008–09.
- Nine cuts × 3 horizons × 6 splits is about 160 table cells, so a few t-values near 2 are expected by chance.

What a bot would have earned: about 50 clusters a year across the S&P 500 (40 since 2021, 7 on an 80-stock sample),
held 60 days, is about 12 positions open at once. The drift over the universe average was +1.75% per 60 days before
2016 and +1.0% after. That is roughly 7% and 4% a year on that sleeve, minus about 0.7% a year in costs, and the
post-2016 figure is not significant. Since 2021 it is about zero or worse. That does not justify capital or engine
work.

**Smart score.** If the analyst-ratings study (run in parallel) finds a real signal, insider buying can still be tested
as a small add-on to it. For example, add one point when a CEO/CFO made an open-market purchase of at least $100k in
the last 30 days, dated by filing date. Keep it only if the combined score beats the ratings signal alone on both
samples and since 2021. Scrap it otherwise. The data pipeline is cheap to reuse:
- history: SEC quarterly files, already cached;
- live: EDGAR's daily Form 4 feed, or yfinance `insider_transactions`, which covers only about 2 years and gives trade
  dates, not filing dates.

## Caveats

- **Large caps only.** Studies find insider-buying gains mainly in small companies. Our universe is today's S&P 500,
  which the bots trade. A small-cap test would need a wider price universe and would have even worse survivorship
  bias.
- **Survivorship.** A 2006 event only appears if the company is in the S&P 500 today. The same-date universe control
  removes the average effect of this, not all of it.
- **No beta, size or value adjustment.** Insiders tend to buy after declines, so part of the 60-day drift may be
  ordinary rebound or value exposure rather than insider information.
- The 10b5-1 flag exists only since 2023. Before that, plan trades are caught only when a footnote mentions them.
  Plan purchases are rare anyway.
- The filing date has no time of day, so entry is the next open. That is conservative for filings made before the
  open.
- The last quarter of data is 2026q1. Q1 2026 events were hit hard (see above) and pull the recent numbers down, but
  2021–2025 alone is still not significant.
