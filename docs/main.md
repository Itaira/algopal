# KINETIC Bots — project index

Product name shown in the dashboard; the repository, Python package (`auto_invest`) and paths keep the
original `auto-invest` name.

An agentic paper-trading platform for US stocks. A manager agent orchestrates scanner, research,
forecast, watchdog and fifteen strategy agents (eight swing, six fast intraday, one research-only) 24/7; every entry carries a stop-loss, a portfolio circuit breaker
enforces daily-loss and drawdown limits, and a web dashboard shows state and controls risk.

**Status (2026-09-20).** Paper trading is live (SimBroker, $100,000). **Goal set by the user: 40% a year, largest
tolerable drawdown −30%** ([goal-40-plan.md](goal-40-plan.md)). The account runs **`trend_core` at 80%** (SPY while
more than 3% above its 200-day average, else T-bills: 10.2% a year, Sharpe 0.64, −22.8% since 1994 against SPY's 10.8%,
0.51, −55%; [drawdown-study.md](drawdown-study.md)) and four stock bots kept small at 20%; the breaker halves sizes at
−20%, halts at −25%, flattens at −30%. What the research has established so far: no stock-picking or rotation idea
tested on S&P 500 large caps has an edge (anomaly signal, ML ranker, grid bot, insider buying, analyst ratings, six
intraday bots, dual momentum); the stock-bot book's result depends on the position-slot lottery
([portfolio-book.md](portfolio-book.md)); leverage on index timing never approaches 40% and brings −52% to −100%
drawdowns ([leverage-study.md](leverage-study.md)). Backtests match the live agent trade for trade, all bots can be
run as one account, and the live risk-off block is modelled. **Now:** Stage 2's first look on free data is done ([smallcap-momentum.md](smallcap-momentum.md)): no small-cap
advantage, and concentrated momentum's large numbers cannot be separated from hindsight in the member lists. **Decision needed soon (by 2026-10-15): paid survivorship-free data**
([data-sources.md](data-sources.md#survivorship-free-data-for-small-caps-decision-pending)). Interactive Brokers stays
gated behind two explicit flags. **Where to pick up: [next-steps.md](next-steps.md).**

<details><summary>Earlier status (2026-09-13)</summary>

**Status (2026-09-13):** v1 swing layer and v2 fast intraday layer built and backtested; dashboard "Studio"
retouch (square edges, varied identity colours) with the KINETIC Bots brand, plain-English rulebooks, candle
charts, editable parameters and an out-of-sample optimizer (Sharpe or Calmar). anomaly detection runs as
the bot behavior watchdog. Research on 2026-09-13 (anomaly scanner, freqtrade ideas, LightGBM, grid bot, SEC insider
cluster buying, analyst rating changes) found no new edge; backtests now use a representative sample, full history and the live 2-year window, pay T-bill interest on cash,
show SPY and 60/40 on the same dates, match the live agent trade for trade, and run ~25× faster. Two years of 5-minute bars from Massive showed none of the
six intraday bots has an edge after costs. Runs locally on paper
money (SimBroker), currently halted by the user's kill switch. Interactive Brokers stays gated behind two explicit
flags. **Where to pick up: [next-steps.md](next-steps.md).**

</details>

## Documents

| Doc | What it covers |
|---|---|
| [next-steps.md](next-steps.md) | **Session handoff**: current state, what is done, prioritized next steps, open questions |
| [architecture.md](architecture.md) | Components, data flow, agent loop, storage, error handling |
| [strategies.md](strategies.md) | All strategies (8 swing + 6 intraday): rules, parameters, evidence, backtest results |
| [risk.md](risk.md) | Risk profiles, sizing, stops, circuit breaker ladder, kill switch |
| [broker.md](broker.md) | SimBroker costs/fills; IBKR adapter, paper vs live gating |
| [dashboard.md](dashboard.md) | React control room: pages, visual system, optimizer, parameter metadata, API |
| [runbook.md](runbook.md) | Install, configure, run, backtest, test, troubleshoot |
| [research.md](research.md) | Evidence review behind the swing strategies and risk rules (with sources) |
| [research-intraday.md](research-intraday.md) | Evidence review for the fast intraday layer: candles, VWAP, ORB, time-of-day, exits, costs |
| [profitability-roadmap.md](profitability-roadmap.md) | Checklist to make the bots profitable: trustworthy measurement, stop losses, realism, new edges, validation, paper proof |
| [anomaly-watchdog.md](anomaly-watchdog.md) | Behavior watchdog: anomaly detection ported to the bots, mapping, adaptations, calibration |
| [anomaly-scanner.md](anomaly-scanner.md) | anomaly detection on stock prices: scanner bot, entry veto, event study and backtests (result: predicts move size, not direction) |
| [github-research.md](github-research.md) | freqtrade, grid-bot and other GitHub ideas: protections, bias checks, ML (LightGBM), grid bot, Calmar; what survived testing |
| [../research/README.md](../research/README.md) | Reproducible research scripts (event studies, ML, grid) |
| [smallcap-momentum.md](smallcap-momentum.md) | Stage 2 first look on **free, biased data**: concentrated momentum in small, mid, large and all-size universes (result: no small-cap advantage; the big numbers are hindsight in today's member lists; fails the both-halves test; drawdowns −47% to −86%; needs survivorship-free data to settle) |
| [drawdown-study.md](drawdown-study.md) | **The live core and why:** every drawdown-cutting technique tested on 1994–2026 under the user's −30% limit; winner `trend_core` (200-day average, 3% band, unlevered: 10.2% a year, Sharpe 0.64, −22.8% vs SPY 10.8%, 0.51, −55%); leverage vs the limit; the per-bot drawdown guard fix; live settings |
| [goal-40-plan.md](goal-40-plan.md) | **The 40%-a-year goal:** the arithmetic (market × exposure + edge), what each return level costs in drawdown, and the staged plan with gates (sound base → full investment → small-cap concentrated momentum → speculative sleeve → edge hunting) |
| [leverage-study.md](leverage-study.md) | The 40%-a-year goal tested: timed core on 32 years of SPY (5.7% vs 10.9% buy-and-hold; the trail and stop are the main cost), 2× / 3× real and synthetic leveraged ETFs, timed and held (result: nothing near 40% without −60% to −100% drawdowns; stops do not cap gap losses) |
| [portfolio-book.md](portfolio-book.md) | Combined multi-bot backtest (`Book`), Phase 1 allocations applied, risk-off block modelled, core-and-satellite study (result: a regime-timed index core carries the value; nothing beats SPY's return unlevered) |
| [dual-momentum.md](dual-momentum.md) | Dual-momentum rotator (GEM): rules, the weight-sizing / history / regime-exemption hooks, 5- and 8-year backtests, robustness map, walk-forward (result: fails the gate, stays at 0%) |
| [analyst-ratings.md](analyst-ratings.md) | Analyst upgrades, downgrades, price targets and "star" firms, 2012–2026 (result: priced on the day, no edge) |
| [insider-buying.md](insider-buying.md) | SEC Form 4 insider cluster buying event study, 2006–2026 (result: no reliable edge for the S&P 500) |
| [data-sources.md](data-sources.md) | yfinance vs Massive (formerly Polygon) check; insiders / fund filings (SEC Form 4, 13F); TipRanks and analyst ratings |
| [superpowers/specs/2026-09-13-dashboard-v4-design.md](superpowers/specs/2026-09-13-dashboard-v4-design.md) | Dashboard v4 visual design (current) |
| [superpowers/specs/2026-09-12-dashboard-redesign-design.md](superpowers/specs/2026-09-12-dashboard-redesign-design.md) | Dashboard v3 design (structure, API, optimizer) |
| [superpowers/specs/2026-09-12-fast-intraday-design.md](superpowers/specs/2026-09-12-fast-intraday-design.md) | v2 design |
| [superpowers/specs/2026-09-11-auto-invest-design.md](superpowers/specs/2026-09-11-auto-invest-design.md) | Approved design spec |
| [superpowers/plans/2026-09-11-auto-invest-v1.md](superpowers/plans/2026-09-11-auto-invest-v1.md) | Implementation plan (v1) |

## Quick start

```bash
cp .env.example .env          # defaults: BROKER=sim, DATA_PROVIDER=yf, RISK_PROFILE=moderate
uv sync
uv run python run.py          # dashboard at http://localhost:8000
uv run python -m auto_invest.backtest run --strategy all --years 5
uv run pytest -q
```

## Key decisions

- **Paper first, gated live.** `BROKER=sim` is the default. IBKR live needs `IBKR_LIVE=true` and
  `CONFIRM_REAL_MONEY=I_UNDERSTAND`; the adapter refuses live ports otherwise.
- **Data decoupled from execution.** Market data comes from yfinance (free; cached in SQLite), so nothing
  depends on IBKR market-data subscriptions. Execution goes through the `Broker` protocol.
- **Strategies are pure functions** of bars → signals, tested on synthetic bars and backtested with
  next-bar execution, slippage and commissions. Evidence rating per strategy lives in `research.md`.
- **Risk fails closed.** No entry without a stop; breaker halts on daily loss / drawdown; per-agent
  drawdown cap pauses an agent; kill switch flattens everything and persists the halt across restarts.
- **Claude for news** (`claude-opus-5` default, configurable) with automatic rule-based fallback.
- **One process.** FastAPI + asyncio agents + the built React dashboard. No cloud dependency; Node is only
  needed to rebuild the dashboard.
- **Explained and editable bots.** Every strategy parameter has metadata (`param_meta.py`) and every
  strategy a plain-English rulebook (`explain.py`), both enforced by tests. Edits persist and apply live.
- **Optimizer never auto-applies.** It recommends only settings that hold up out of sample; the user saves.

## Layout

```
auto_invest/   config, store (SQLite), data (yfinance/fake, indicators, patterns, universe), risk, broker,
               strategies (+ param_meta, explain), backtest (+ optimize), anomaly (anomaly detection port + watchdog), forecast, sentiment, agents, api,
               dashboard (built output), app.py
web/           React + TypeScript source of the dashboard (Vite); npm run build -> auto_invest/dashboard
tests/         pytest suite (unit + integration with FakeProvider/SimBroker)
docs/          this documentation
research/      reproducible research scripts (event studies, ML, grid)
reports/       backtest outputs (gitignored)
data/          SQLite DB, universe cache (gitignored)
.claude/       project skills (vendored trading skills) and plugin settings
```
