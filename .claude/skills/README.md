# Project skills (vendored)

Vendored from two MIT-licensed community repos on 2026-09-11, after a security vet
(no network calls, no credential access, no subprocess/eval in the copied skills):

- tradermonty/claude-trading-skills (MIT): backtest-expert, position-sizer,
  drawdown-circuit-breaker, edge-strategy-reviewer, breakout-trade-planner
- agiprolabs/claude-trading-skills (MIT): pandas-ta (scripts removed — they were
  crypto-only fetchers), vectorbt, walk-forward-validation, position-sizing,
  risk-management, kelly-criterion, exit-strategies, regime-detection,
  portfolio-analytics, volatility-modeling, strategy-framework, mean-reversion,
  ohlcv-processing

Project-scoped plugins (see .claude/settings.json): context7, pyright-lsp,
frontend-design, security-guidance.
