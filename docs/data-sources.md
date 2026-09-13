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
