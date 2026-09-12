# auto-invest

Agentic paper-trading platform for US stocks: eight swing strategy agents plus a fast intraday layer
(1-minute bar stream, stocks-in-play scanner, six candle/VWAP strategies with fast exits) under a manager
agent, with a stop-loss on every trade, a portfolio circuit breaker, Claude-scored news, GARCH/Monte Carlo
forecasts, and a control dashboard. Demo money by default; Interactive Brokers adapter gated for later.

```bash
uv sync && cp .env.example .env && uv run python run.py   # http://localhost:8000
```

Docs: [docs/main.md](docs/main.md). Research behind the strategies: [docs/research.md](docs/research.md).

Not financial advice. Backtests are descriptive, not predictive.
