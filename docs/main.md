# auto-invest — project index

An agentic paper-trading platform for US stocks. A manager agent orchestrates scanner, research,
forecast and fourteen strategy agents (eight swing, six fast intraday) 24/7; every entry carries a stop-loss, a portfolio circuit breaker
enforces daily-loss and drawdown limits, and a web dashboard shows state and controls risk.

**Status (2026-09-12):** v1 complete and backtested; **v2 fast intraday layer** added: 1-minute bar
streams (yfinance polling or IBKR real-time), a stocks-in-play scanner at the open, six 1-minute strategies
with candle-pattern triggers inside VWAP/volume/time context, fast exits (partials, breakeven, trailing,
time stops, MOC) and per-agent day caps. Intraday backtests on six weeks of 5-minute data are not yet
positive (see strategies.md); the fast layer runs on paper at small slices until it earns capital. Runs on
demo money (SimBroker) by default. Interactive Brokers
adapter built and gated behind two explicit flags; never enabled unless the user asks.

## Documents

| Doc | What it covers |
|---|---|
| [architecture.md](architecture.md) | Components, data flow, agent loop, storage, error handling |
| [strategies.md](strategies.md) | All strategies (8 swing + 6 intraday): rules, parameters, evidence, backtest results |
| [risk.md](risk.md) | Risk profiles, sizing, stops, circuit breaker ladder, kill switch |
| [broker.md](broker.md) | SimBroker costs/fills; IBKR adapter, paper vs live gating |
| [dashboard.md](dashboard.md) | Dashboard sections, controls, API endpoints, WebSocket |
| [runbook.md](runbook.md) | Install, configure, run, backtest, test, troubleshoot |
| [research.md](research.md) | Evidence review behind the swing strategies and risk rules (with sources) |
| [research-intraday.md](research-intraday.md) | Evidence review for the fast intraday layer: candles, VWAP, ORB, time-of-day, exits, costs |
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
- **One process.** FastAPI + asyncio agents + static dashboard. No cloud dependency.

## Layout

```
auto_invest/   config, store (SQLite), data (yfinance/fake, indicators, patterns, universe), risk, broker,
               strategies, backtest, forecast, sentiment, agents, api, dashboard, app.py
tests/         pytest suite (unit + integration with FakeProvider/SimBroker)
docs/          this documentation
reports/       backtest outputs (gitignored)
data/          SQLite DB, universe cache (gitignored)
.claude/       project skills (vendored trading skills) and plugin settings
```
