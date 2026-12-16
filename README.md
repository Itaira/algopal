# Algopal

A paper-trading platform for US stocks, run by a team of software agents, with a research log that tests every strategy honestly before money would go near it.

A manager agent coordinates a scanner, a news-research agent, a forecaster, and fourteen strategy bots: eight swing strategies and six fast intraday strategies on 1-minute bars. Every trade has a stop-loss. A portfolio circuit breaker cuts position sizes, then halts trading, then closes everything as losses deepen. A web dashboard shows what each bot is doing and lets you change the risk settings live.

<p align="center">
  <img src=".github/readme/overview.jpg" alt="Dashboard overview: paper account, capital at work, guard rails and bot status" width="100%">
</p>

## The research is the interesting part

Most hobby trading bots stop at "the backtest looks good". This project spends most of its effort trying to prove its own strategies wrong:

- **Backtests reproduce the live agent trade for trade**, include slippage and commissions, earn T-bill interest on idle cash, and are always shown next to SPY and a 60/40 portfolio over the same dates.
- **Bias checks** for look-ahead and warm-up errors, out-of-sample optimisation (Sharpe or Calmar) and walk-forward tests.
- **Ideas tested and rejected, with the evidence written up:** a LightGBM ranker, a grid bot, SEC insider cluster buying (2006–2026), analyst upgrades and downgrades (2012–2026), dual momentum, six intraday candle/VWAP strategies on two years of 5-minute bars, and leveraged ETFs. On S&P 500 large caps, none of them beat the index after costs.
- **What survived:** a trend filter that holds SPY while it's more than 3% above its 200-day average and T-bills otherwise. From 1994 to 2026 it returned 10.2% a year with a −22.8% worst drawdown, against SPY's 10.8% and −55%. That's now the core of the paper account.

Each study has its own document in [docs/](docs/main.md). The negative results are documented as carefully as the positive ones.

<p align="center">
  <img src=".github/readme/bots.jpg" alt="Bots page: each strategy's rulebook, evidence grade and live state" width="100%">
</p>

<p align="center">
  <img src=".github/readme/charts.jpg" alt="Charts page: candles with indicators, positions and news sentiment" width="100%">
</p>

<p align="center">
  <img src=".github/readme/risk.jpg" alt="Risk page: risk profiles, limits and the circuit breaker" width="100%">
</p>

<sub>Screenshots run on the built-in synthetic data provider.</sub>

## How it works

- **Agents on a loop.** Each agent runs on its own interval: the scanner refreshes the watchlist, research scores headlines (with Claude, or a rule-based fallback), the forecaster runs GARCH and Monte Carlo price ranges.
- **Risk first.** Sizing per trade, a maximum number of open positions, daily-loss and drawdown limits, and a kill switch that persists across restarts. Three risk profiles can be switched from the dashboard.
- **Brokers.** A simulated broker with realistic costs and fills runs by default. An Interactive Brokers adapter exists, but stays locked behind two explicit settings, so it can't trade real money by accident.
- **Data.** Daily and intraday bars from yfinance and Massive (formerly Polygon), SEC Form 4 and 13F filings, and an offline synthetic provider for tests and demos.

## Tech

Python 3.12 · FastAPI · SQLAlchemy + SQLite · pandas / NumPy · arch (GARCH) · LightGBM (research) · WebSockets · ib_async · React + TypeScript + Vite (dashboard) · Claude API · uv · pytest

## Run it

```bash
uv sync
cp .env.example .env          # paper money by default
uv run python run.py          # dashboard at http://localhost:8000
uv run pytest -q              # ~20 s, no network
uv run python -m auto_invest.backtest run --strategy all --years 5
```

The anomaly-detection work (a bot watchdog and an anomaly scanner) is kept in the private working repository and is not part of this public copy.

Not financial advice. Backtests describe the past and don't predict the future.
