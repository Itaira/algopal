# The 40%-a-year goal: what it takes and the staged plan

Written 2026-09-19. The user's goal is 40% a year, pursued with stop-losses and watchdogs, paper money only.
Evidence behind every number: [leverage-study.md](leverage-study.md), [portfolio-book.md](portfolio-book.md),
[strategies.md](strategies.md). Checklist of record: [profitability-roadmap.md](profitability-roadmap.md).

## The arithmetic, simply

    account return  =  market return × how much of it you hold   +   skill (edge)

- The market pays about **10% a year** (SPY, 1994–2026) and nobody controls that.
- "How much you hold" is exposure: 1× fully invested, 2–3× with leverage or very volatile stocks. More exposure
  multiplies return **and** loss, and above about 2× the long-run return stops rising (3× S&P held since 1994: 12% a
  year with a −98% drawdown).
- So 40% needs **about 25–30 points a year of skill**. That is the whole problem. Every edge this project has tested
  so far measured roughly zero, all of them on S&P 500 large caps, the most efficient stocks in the world.

Where edge of that size has actually existed for a small account: **places big money cannot go** (small and micro
caps, short-lived events, thin markets), held in **few, large positions**. A $100,000 account can trade what a fund
cannot. That is the one structural advantage we have and we have not used it yet.

**What return costs.** Rule of thumb from our own backtests and the literature (Sharpe 0.5–1.0):

| Average return targeted | Drawdown you must be able to sit through |
|---|---|
| 10% | −25% (timed) to −55% (held index) |
| 15–20% | −35% to −50% |
| 25–30% | −50% to −65% |
| 40% | −65% to −85%, and several years in a row below target |

Stop-losses and watchdogs do not remove these drawdowns. They (a) stop one bad position or one bug from becoming the
whole loss and (b) enforce position size, which is the only control that works against overnight gaps.

## The progression

Each stage has a target, a test, and a gate. **No stage starts before the previous gate is passed**; a failed gate
means the stage is dropped and written up, not tuned until it passes. Every test: full available history, out of
sample, SPY on the same dates, return reported next to worst loss, then 60–90 days on paper.

**Status 2026-09-19: the user's limit is −30%. Stages 0 and 1 are done in one step** by `trend_core`
([drawdown-study.md](drawdown-study.md)): 10.2% a year since 1994 with a −22.8% worst drawdown, live at 80% of the paper
account, breaker set to −20% / −25% / −30%. What remains of Stage 0 is the gate (60 days of paper behaviour) and the
housekeeping. Stage 2 is next, as a sleeve of at most about a third of the account so the whole stays inside −30%.

### Stage 0 — A sound base (now → October). Target: ~8–10% a year, drawdown ≤ −25%
- Fix the live core: trail off, stop widened to a crash breaker (32-year Sharpe 0.37 → ~0.5). *Awaiting the user.*
- Re-run the official results table (risk-off block, new stop); model the live breaker in the backtester.
- Rule adopted from the leverage study: **index rules are tested on full history before they get capital.**
- **Gate:** the paper core buys on 2026-10-01 and behaves as the backtest says for 60 days.

### Stage 1 — Stop leaving the market's return on the table. Target: ~10–12%
- About 45% of the account idles in T-bills. Test on full history: plain SPY core vs timed core vs a 50/50 of both,
  sized so the account-level drawdown stays inside the breaker.
- **Gate:** the chosen core beats the Stage 0 book on return per drawdown over 1994–2026 and both halves.

> **Decision pending (rule by 2026-10-15):** paid survivorship-free data. Stage 2 runs on free data until then, and no
> free-data result may be funded. See [next-steps.md](next-steps.md) and [data-sources.md](data-sources.md).

**Stage 2 first look, 2026-09-20 ([smallcap-momentum.md](smallcap-momentum.md)), free data:** the small-cap advantage is
not there (no momentum spread in the S&P 600 + 400). Concentrated momentum across all sizes shows 18–23% a year, but
only after 2014 and on member lists full of hindsight, with −47% to −80% drawdowns. Stage 2 narrows to one question
that needs paid data: is top 10–20 momentum with the market filter real after 2014? If yes, a sleeve of about a
quarter of the account; if no, Stage 2 closes.

### Stage 2 — Use the small-account advantage. Target: 15–25%, drawdown −35% to −50%
- Move the stock bots' universe from the S&P 500 to **small and mid caps** (S&P 600 / Russell 2000 members with a
  liquidity floor), where momentum, post-earnings drift and insider buying are documented to be several times
  stronger. Our "no edge" results were all large-cap; this is a new test, not a repeat.
- **Concentrated momentum:** top 5–10 names at 10–15% each instead of 20 names at 7.5%, with the existing
  volatility sizing, stops and the risk-off block.
- Needs first: small-cap price history with delisted names (survivorship bias is far worse here) and realistic
  costs (0.2–0.5% a side, not 0.05%).
- **Gate:** out-of-sample Sharpe ≥ 0.8 after small-cap costs, on two disjoint samples and both halves of history.

### Stage 3 — A speculative sleeve, sized to be survivable. Target: adds 3–6 points to the account
- 10–15% of the account, accepted up front that it can lose 80%. Candidates: a 3× index fund timed on its index
  (tested: 16% a year, −61%), the best Stage 2 signal at double size.
- Its own watchdog: the sleeve is cut to zero at −50% from its peak and re-funded only by a decision, never
  automatically.
- **Gate:** Stage 2 passed. A sleeve on top of a book with no edge is just extra risk.

### Stage 4 — Hunt for a real edge, continuously
- One new hypothesis at a time from the small-account list (earnings drift in small caps, index additions and
  deletions, spin-offs, closed-end fund discounts, short-dated option selling around events). Same bar every time.
- This is where a number like 40% would have to come from. Most will fail; the test harness built so far makes each
  failure cheap (days, not months).

## Honest expectations

| After | Realistic account return | If things go well |
|---|---|---|
| Stage 0–1 | 9–12% | 12–14% |
| Stage 2 | 12–18% | 20–25% |
| Stage 3 | 14–20% | 25–30% |
| Stage 4 | unknown | 40% in good years; a 40% *average* would put this account among the best in the world |

40% is the direction the plan climbs toward. The plan does not promise it, and no stage is allowed to pretend.

## The one decision the plan needs from the user (answered 2026-09-19: −30%)

**The largest account drawdown you would sit through without switching the system off.** Everything above Stage 1
depends on it: with a −20% limit the ceiling is about 10–12% a year; −35% opens Stage 2; Stage 3 needs −50%.
The live breaker is currently set to halt at −15% and flatten at −20%.
