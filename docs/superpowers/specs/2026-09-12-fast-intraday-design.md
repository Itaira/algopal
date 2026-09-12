# v2 — Fast intraday trading

Date: 2026-09-12. Requested by the user: "turn it into fast-paced algo trading strategies, recognising
candle bars and opportunities, and when to sell". Builds on the v1 spec.

## Goal

Add a fast intraday layer: 1-minute bars, a tick loop every few seconds during market hours, a
"stocks in play" scanner at the open, five intraday strategies driven by candle patterns with VWAP /
volume / time-of-day context, fast exits (partial at 1R, breakeven, ATR trail, time stop, MOC), and
backtests on intraday history. The swing agents from v1 keep running.

## Components

1. **Bar stream** (`data/stream.py`): rolling 1-min bars per symbol with `update()` and
   `new_bars_since(ts)`. `PollingStream` (yfinance 1-min, every N s) and `IBKRStream` (ib_async
   5-second real-time bars aggregated to 1-min, warmup via historical 1-min bars). Selected by broker.
2. **Intraday scanner** (`agents/intraday_scanner.py`): 9:30–9:40 ET, ranks the daily watchlist by
   gap %, opening relative volume, ATR %, price ≥ $5, news catalyst → `intraday_watchlist` (top 30).
   Refreshes every 5 min until 10:30, then hourly.
3. **Fast strategy agents**: `StrategyAgent` gains timeframe `1m` support: bars come from the stream,
   `signals()` runs only when a new bar has closed, `manage()` runs every tick. Tick interval
   `FAST_TICK_SECONDS` (default 5).
4. **Fast exits**: `Signal.partial_at_r` / `partial_fraction` (default 50% at +1R, stop to breakeven),
   `time_stop_bars` with `min_progress_r` (exit if not +0.5R after N bars), chandelier on 1-min ATR,
   MOC at 15:55. Brokers get `submit_exit(symbol, qty)` partial support.
5. **Patterns v2** (`data/patterns.py`): pin bar, two-bar reversal, three-bar reversal, outside bar,
   NR7/inside-bar compression, bullish/bearish patterns at VWAP bands and session extremes.
6. **Strategies (1-min, all long-only, flat by close)** — final rules from `docs/research-intraday.md`:
   `vwap_pullback`, `momentum_burst`, `intraday_reversal`, `orb_v2` (15-min ORB, 1×ATR stop, partial at 1R),
   `last_hour_momentum`.
7. **Risk**: fast agents risk 0.5% of equity per trade (conservative 0.25%, aggressive 1%), max 3 open
   fast positions per agent, max 25 day trades per agent per day, per-agent daily loss cap 1.5% of
   equity. Commission is a setting (`COMMISSION_PER_SHARE`, default 0.005; 0 for IBKR Lite). Slippage
   0.05% per side in sim/backtests. PDT rule note in docs.
8. **Backtests**: intraday engine on 5-min (60 days) and 1-min (7 days) yfinance history; IBKR 1-min
   history (up to years) when connected. Same metrics; per-day stats added.
9. **Dashboard**: Intraday panel (stocks in play, today's trades per agent, day P&L, fast loop
   status), 1-min chart option.

## Out of scope

Sub-second/HFT, shorting, options, Level-2 order-book strategies.
