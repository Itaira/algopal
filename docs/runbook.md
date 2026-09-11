# Runbook

## Install

```bash
uv sync                     # Python 3.12+; creates .venv
cp .env.example .env
```

## Configure (.env)

- `BROKER=sim` (default) or `ibkr` (see broker.md). `SIM_STARTING_CASH=100000`.
- `DATA_PROVIDER=yf` (real data) or `fake` (offline synthetic, for demos/tests).
- `DAILY_EXECUTION=next_open` (realistic) or `immediate` (demo).
- `RISK_PROFILE=conservative|moderate|aggressive` (initial; dashboard changes persist in the DB).
- `ANTHROPIC_API_KEY` + `SENTIMENT_MODEL=claude-opus-5` for Claude news scoring (optional; billed
  separately from Claude Code — roughly $5–35/month depending on model; falls back to the rule scorer).
- `PORT=8000`, `LOG_LEVEL=INFO`, `UNIVERSE_SIZE=60`.

## Run

```bash
uv run python run.py         # http://localhost:8000
```

First start downloads ~5 years of daily bars for the universe (a few minutes with yfinance); the
scanner, research and forecast agents then populate the dashboard. Outside market hours the strategy
agents idle (daily agents queue signals after the close).

Keep it running 24/7 with launchd/systemd/pm2 or `nohup uv run python run.py &`. State survives restarts.

## Backtests

```bash
uv run python -m auto_invest.backtest run --strategy all --years 5          # every strategy
uv run python -m auto_invest.backtest run --strategy rsi2_reversion --symbols SPY,QQQ,AAPL
```

Outputs `reports/backtests/<strategy>.json` and shows in the dashboard. Costs 0.05% slippage +
$0.005/share; next-open execution; walk-forward OOS returns; 5,000-path Monte Carlo drawdown. The
universe is today's constituents (survivorship bias) — treat results as descriptive.

## Tests

```bash
uv run pytest -q             # ~20 s, no network
uv run ruff check .
```

## Troubleshooting

- **yfinance rate limits / empty bars**: the provider retries with backoff and serves cached bars;
  set `DATA_PROVIDER=fake` to work offline.
- **Regime shows risk-off**: SPY is below its 200-day SMA or 12-month momentum is negative; long
  strategies are gated by design. Check the regime badge tooltip.
- **Agent in error state**: hover the card message; see `agent_logs` in the live log; the agent retries
  with backoff automatically.
- **Halted after restart**: the kill switch persisted; press Resume.
- **IBKR connect refused**: TWS/Gateway not running, API not enabled, wrong port, or a live port without
  both gates.
