# KINETIC Bots — project index

Product name shown in the dashboard; the repository, Python package (`auto_invest`) and paths keep the
original `auto-invest` name.

An agentic paper-trading platform for US stocks. A manager agent orchestrates scanner, research,
forecast and fourteen strategy agents (eight swing, six fast intraday) 24/7; every entry carries a stop-loss, a portfolio circuit breaker
enforces daily-loss and drawdown limits, and a web dashboard shows state and controls risk.

**Status (2026-09-12):** v1 complete and backtested; **v2 fast intraday layer** added (1-minute streams,
stocks-in-play scanner, six 1-minute strategies, fast exits, day caps; intraday backtests not yet positive).
**Dashboard v4** ("Nightglass" glass/bento redesign, 2026-09-13) of the React control room (see [dashboard.md](dashboard.md)) that explains every bot in plain
English with a live rulebook, shows each bot's watched symbols on candle charts with its own indicators,
exposes every parameter with explanations, and optimizes parameters with an honest in/out-of-sample split.
Runs locally on demo money (SimBroker); hosting plan is local first, then Railway (see runbook.md).
Interactive Brokers adapter built and gated behind two explicit flags; never enabled unless the user asks.

## Documents

| Doc | What it covers |
|---|---|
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
| [data-sources.md](data-sources.md) | yfinance vs Massive (formerly Polygon) check, and following insiders / fund filings (SEC Form 4, 13F) |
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
reports/       backtest outputs (gitignored)
data/          SQLite DB, universe cache (gitignored)
.claude/       project skills (vendored trading skills) and plugin settings
```
