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
- Fast layer: `FAST_TICK_SECONDS=5`, `INTRADAY_WATCHLIST_SIZE=30`, `STREAM=auto` (ibkr when BROKER=ibkr,
  else yfinance polling), `COMMISSION_PER_SHARE=0.005` (0 for IBKR Lite), `MIN_COMMISSION=1`,
  `SLIPPAGE_PCT=0.0005`.

## Run

```bash
uv run python run.py         # http://localhost:8000
```

First start downloads ~5 years of daily bars for the universe (a few minutes with yfinance); the
scanner, research and forecast agents then populate the dashboard. Outside market hours the strategy
agents idle (daily agents queue signals after the close).

Keep it running 24/7 with launchd/systemd/pm2 or `nohup uv run python run.py > data/bot.log 2>&1 &`.
State survives restarts. The port opens only after the startup hook finishes (universe load plus the
first scanner and forecast pass), about 60–90 s with a warm bar cache; `curl localhost:8000/api/health`
returns `{"ok": true, ...}` once ready. Stop with `pkill -f "python run.py"`.

Hosting plan (decided 2026-09-12): run locally on paper while tuning; migrate to Railway (persistent
process + volume for `data/`) once the strategies earn capital. Vercel/Cloudflare Pages cannot host it:
the agents, WebSocket and SQLite need one long-running process. Before any public deploy the API and
WebSocket need authentication, which does not exist yet.

## Dashboard development

The built dashboard is committed, so running the bot needs no Node. To change the UI:

```bash
cd web
npm install                  # once; if vite fails with "Cannot find native binding", reinstall
                             # @rolldown/binding-darwin-arm64 at the rolldown version (npm optional-deps bug)
npm run dev                  # http://localhost:5173, proxies /api and /ws to the running bot on :8000
npm run build                # typecheck + build into auto_invest/dashboard (reload open tabs)
```

An open tab that was loaded before a rebuild reloads itself when it asks for a removed code chunk.

## Backtests

```bash
uv run python -m auto_invest.backtest run --strategy all --years 5          # every strategy
uv run python -m auto_invest.backtest run --strategy rsi2_reversion --symbols SPY,QQQ,AAPL
uv run python -m auto_invest.backtest run --strategy orb_v2 --interval 1m      # 7 days of 1-min bars
uv run python -m auto_invest.backtest run --strategy noise_band_momentum --interval 5m   # 59 days of 5-min bars
uv run python -m auto_invest.backtest run --strategy anomaly_scanner --years 6 --tag dip --params "mode=dip"
uv run python -m auto_invest.backtest run --strategy rsi2_reversion --protections lowprofit --tag lp   # freqtrade-style protections
uv run python -m auto_invest.backtest run --strategy donchian_breakout --anomaly-veto 0.6 --tag veto   # skip abnormal stocks
uv run python -m auto_invest.backtest bias                                   # look-ahead and warm-up bias checks
```

Default symbols are a seeded random 80-stock sample of each bot's universe (`representative_sample`); `--tag` saves a
variant next to the main result instead of replacing it. Research studies (event studies, LightGBM, grid) live in
`research/` and need `uv run --group research ...`.

Intraday history from yfinance is short (7 days of 1-minute, 60 days of 5-minute bars), so fast-strategy
backtests are indicative only; with `BROKER=ibkr` connected, IBKR supplies years of 1-minute history.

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
- **Regime shows risk-off**: SPY is below its 200-day SMA or its 12-month return is below the 4.5% T-bill hurdle; long
  strategies are gated by design. Check the regime badge tooltip.
- **Agent in error state**: hover the card message; see `agent_logs` in the live log; the agent retries
  with backoff automatically.
- **Halted after restart**: the kill switch persisted; press Resume.
- **Nothing updates and "Bots paused" shows**: the engine is in standby (persists across restarts); press Wake bots.
- **IBKR connect refused**: TWS/Gateway not running, API not enabled, wrong port, or a live port without
  both gates.
