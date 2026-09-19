# Data sources: current, Massive, and "smart money" filings

## Current: yfinance (free)

Daily bars for any history length (dividend- and split-adjusted), 5-minute bars for the last 60 days, 1-minute for 7
days. Cached in SQLite with incremental refresh. Since 2026-09-13 the cache also **backfills**: a symbol cached with
less history than a backtest asks for is re-downloaded once (before, some stocks silently had 1 year in 5-year tests).

## Massive (formerly Polygon.io), checked 2026-09-13

The key in `.env` (`MASSIVE_API_KEY`, git-ignored) is on the **free Stocks Basic plan**: 5 requests per minute, 2 years
of history, end-of-day, no real-time last trade or snapshots (403 "not entitled"). Paid plans: Starter $29/mo
(unlimited calls, 5 years, 15-minute delayed), Developer $79/mo (10 years, delayed), Advanced $199/mo (20+ years,
real-time, fundamentals).

| Check | Result |
|---|---|
| Accuracy vs yfinance, daily (ZBRA, 499 days) | identical (median difference 0.000%) |
| Accuracy vs yfinance, daily (AAPL) | 0.37–0.84% offset: yfinance also adjusts for dividends, Massive only for splits |
| Accuracy, 5-minute bars (AAPL, one day) | identical closes and volumes, 78 of 78 bars |
| Speed | 0.4–1.8 s per request; one "grouped daily" call returns all 12,481 US stocks for a day |
| Minute history | 2 years on the free plan (yfinance: 60 days of 5-minute) |

Verdict: **not more accurate** (same prices) and, at 5 requests a minute, **slower for bulk history** than yfinance.
Its real value here is **two years of intraday bars**, which would turn the intraday bots' backtests from 7–26 sessions
into ~500, the biggest weakness in their evidence (roadmap Phase 2). A one-time download for 80 stocks is about 160
requests (~35 minutes on the free plan), then cached. For live trading, Massive only helps on the $199 real-time
plan; delayed data is no better than today's polling. Alpaca's free IEX feed and the IBKR paper account are the other
real-time options already on the roadmap.

### Backfill done, 2026-09-13/14: 2 years of 5-minute bars

`MassiveProvider` (`auto_invest/data/massive_provider.py`) pulls `GET /v2/aggs/ticker/{sym}/range/5/minute/{from}/{to}`
(bearer auth, `adjusted=true`, `limit=50000`, `next_url` pagination), keeps 09:30–16:00 America/New_York bars only,
and caches them in the existing `bars` table at `interval="5m"` — the same key yfinance's 5-minute cache uses, so
`Repo.get_bars` transparently serves the merged history and the live engine's own cache (which had already grown
past 60 days for some symbols through incremental refresh) was reused rather than re-downloaded. `backfill()` is
resumable: it only fetches the date range not already covered (± `coverage_days`) per symbol, so an interrupted run
picks up where it left off. A single large upsert (30k+ rows for a 2-year range) hit SQLite's bound-parameter limit
(`too many SQL variables`); fixed by chunking writes 500 rows at a time.

Backfill run (`uv run python -m auto_invest.data.massive_backfill --years 2`), free plan (5 req/min):

| | |
|---|---|
| Symbols | 82 (union of the 6 intraday bots' 80-symbol `representative_sample`, seed 13, plus SPY) |
| Duration | 6157s (~103 min) — slower than the ~35 min estimate because most symbols needed 2 requests (pagination: a 2-year extended-hours range exceeds the 50,000-row page limit) |
| Rows written | 3,075,025 |
| Sessions per symbol | 500 for 80 of 82 symbols; 276 (PSKY) and 72 (FDXF) |
| Gaps | None from the API — the two short histories are real new listings, not missing data: **PSKY** (Paramount Skydance) first bar 2025-08-07, **FDXF** (FedEx Freight Holding) first bar 2026-06-01, both matching yfinance's `firstTradeDate` for those tickers |

**Sanity check vs yfinance** (SPY, QQQ, ABBV, PG, SCHW; last 55 days, the yfinance 5-minute window, 4,290
overlapping bars per symbol): median close difference 0.0000% for all five, max difference 0.0000–0.0544% (PG,
SCHW — likely dividend-adjustment rounding, consistent with the daily-bar check above). Massive and yfinance agree
closely on the overlap, as expected.

`auto_invest.backtest` now takes `--provider massive` (falls back to yfinance per-symbol when nothing is cached)
and a `--days` override so intraday backtests can use the full cached history instead of the hardcoded 7/59-day
window, e.g. `--provider massive --interval 5m --days 800`. Results: [strategies.md](strategies.md#intraday-backtest-results-real-data-5-minute-bars-500-sessions-massive).

One operational note: `MassiveProvider.get_intraday()` always calls a live yfinance refresh for the requested
symbols to keep the last few days current (Massive is end-of-day, not real-time). That refresh hung for hours in
one throwaway analysis script after a day of heavy yfinance/Massive traffic; a script that only needs the already-
cached history should read `Repo.get_bars` directly instead of going through the provider.

## Survivorship-free data for small caps (decision pending)

**Status 2026-09-20: DECISION NEEDED SOON.** The user chose to start Stage 2 of [goal-40-plan.md](goal-40-plan.md) on
free data and rule on a paid source later. Deadline set in [next-steps.md](next-steps.md): the first Stage 2 result
that looks worth funding, or 2026-10-15.

What free data (yfinance, today's index members from Wikipedia) lacks, and why it matters more for small caps:
- **Delisted companies.** Bankruptcies, delistings and takeovers are missing, so a backtest never buys a stock that
  later died. Small companies disappear far more often than S&P 500 members, and momentum is drawn to the volatile
  names that blow up. Expect returns overstated by several points a year.
- **Historical index membership.** Which stocks were in the Russell 2000 or S&P 600 in a given year is unknown, so the
  universe is built from today's members: companies that survived *and* did well enough to be in the index now.
- **Corporate actions.** Ticker changes, spin-offs and final delisting prices are patchy.

Consequence adopted as a rule: **a Stage 2 result on free data cannot be given capital.** It can kill an idea (if it
fails even with the bias in its favour) or justify buying data. Measure every strategy against the *equal-weight
average of the same biased universe*, not only against SPY, because that comparison cancels most of the bias.

| Source | Price (checked 2026-09-20) | Delisted | Index membership through time | Notes |
|---|---|---|---|---|
| **Norgate Data, Platinum, US stocks** (preferred) | $346.50 / 6 months, $630 / year | yes, from 1990 | yes (Russell 2000, S&P 600 / 400 / 500 …) | Windows updater + Python package; free trial; check it runs on the Mac (or a Windows VM) |
| Norgate Diamond | $787.50 / year | yes, from 1950 | yes | more history than needed |
| **EODHD Fundamentals plan** (fallback) | $59.99 / month | yes, mostly from 2000 | no | plain web API; membership approximated by size and liquidity rules |
| EODHD $19.99 plan | $19.99 / month | no | no | no better than free |
| Sharadar SEP (Nasdaq Data Link) | not public | yes, from 1998 | S&P 500 only | not enough for small caps |

Research data only; the live engine stays on the free feed either way.

## Following insiders and big investors

The two suggested sites (HedgeFollow's insider tracker, TIKR's billionaire tracker) repackage public SEC filings:
**Form 4** (insider trades, filed within 2 business days) and **13F** (fund holdings, quarterly, up to 45 days after
quarter end). The SEC publishes both free, including bulk history: the *Insider Transactions Data Sets* (Forms 3/4/5,
quarterly ZIP files, 2006 to June 2026), which is what an honest backtest needs. Scraping the aggregator sites is
unnecessary.

What the evidence says:

| Signal | Evidence | Fit for the bots |
|---|---|---|
| **Insider purchases**, especially several insiders buying in the same few weeks, CEO/CFO buys, non-routine buyers | Positive abnormal returns in several studies (Lakonishok & Lee 2001; Jeng, Metrick & Zeckhauser 2003; Cohen, Malloy & Pomorski 2012 show routine trades carry no information and "opportunistic" ones do). Strongest in smaller companies. | Best candidate: an event-driven swing bot or a ranking input for existing bots. Must be backtested on the SEC data first. |
| Insider sales | Little information (taxes, diversification, planned 10b5-1 sales) | Ignore |
| **13F "best ideas"** of large funds | Funds' highest-conviction positions have outperformed (Cohen, Polk & Silli 2010), but the 45-day lag and crowding eat much of it | Weak, slow (quarterly); maybe a watchlist tilt, not a trading signal |
| Congress trades | Mixed to no alpha since the 2012 STOCK Act | Skip |

Plan (roadmap Phase 3): load the SEC insider data sets into SQLite, define cluster buying (≥ 2 insiders, open-market
purchases "P", ≥ $100k total, within 30 days), run the same event study as the anomaly research (excess return after
the filing date, never the trade date), then build a bot only if it beats SPY in both halves of the sample.

Done 2026-09-13: see [insider-buying.md](insider-buying.md). For S&P 500 stocks there is no reliable edge (a small
60-day drift before 2016, nothing since 2021), so nothing was built. SEC's servers refuse downloads whose User-Agent
has no contact email; the study reads `SEC_USER_AGENT` from `.env`.

## TipRanks (checked 2026-09-13)

TipRanks packages analyst ratings and price targets, analyst "star" rankings, insider trades, hedge fund holdings,
news and blogger sentiment into a 1–10 **Smart Score** (8 factors). Its headline claim, about +17.8% a year for
Smart Score 10 stocks since 2016, is TipRanks' own backtest and not independently verified.

Access: the dashboard needs a login and scraping breaks its terms. The official API / MCP connector is paid (tiers
via Stripe, prices not public) and its terms forbid building archives or training models on the data, which rules
out backtesting on it. Third-party scrapers exist; don't use them.

The testable parts are available free:

| TipRanks ingredient | Free source | Plan |
|---|---|---|
| Analyst upgrades, downgrades, price targets | yfinance `Ticker.upgrades_downgrades`: every change since 2012 with firm, grades, action and price target | Event study (next-steps.md item 1) |
| Top-ranked analysts | Rebuild: rank firms by the excess return after their past calls, recomputed yearly from earlier data only | Part of the same study |
| Insider trades | SEC Insider Transactions Data Sets | next-steps.md item 2 |
| Hedge fund holdings | SEC 13F data sets | Low priority (45-day lag) |

Evidence in brief: prices tend to drift in the direction of a rating change for a few weeks (stronger for
downgrades and for influential analysts); trading consensus ratings has mostly not beaten costs. Only a study on our
own samples decides whether it goes into a bot.

Result on our samples (2026-09-13): **no edge**. The reaction happens on the rating day, before a next-open entry,
and ranking firms by their past calls does not persist. See [analyst-ratings.md](analyst-ratings.md).
