# Brokers

`auto_invest/broker/base.py` defines the `Broker` protocol and `OrderRequest`/`BrokerOrder` types.
`BROKER=sim|ibkr` in `.env` selects the adapter. Both persist positions and orders through the Repo.

## SimBroker (default, demo money)

- Starting cash `SIM_STARTING_CASH` (default $100,000); cash and positions persist across restarts.
- Market fills at the last quote ± `SLIPPAGE_PCT` (0.05%); commission `COMMISSION_PER_SHARE` (default
  $0.005, minimum `MIN_COMMISSION` $1, matching IBKR Pro; set 0 for IBKR Lite, which is US-residents only).
- Idle cash earns interest: `CASH_YIELD` (default 0.04, about the 13-week T-bill in Sept 2026) a year,
  compounded daily per calendar day (actual/365, ET dates) by `accrue_interest()`, which the manager calls every
  minute (it credits only when the date changes; after downtime the missed days are credited at the current cash).
  With `CASH_YIELD_HISTORY=true` (default) the rate follows the latest 13-week T-bill yield (`^IRX`), refreshed
  hourly. The running total is persisted (`sim_interest_earned`) and shown in `/api/account` and `/api/status`
  (`cash_interest`). Backtests credit the same interest (see [strategies.md](strategies.md#backtest-results-real-data-yfinance)).
- Costs come from the same settings as the backtester (`SLIPPAGE_PCT`, `COMMISSION_PER_SHARE`, `MIN_COMMISSION`).
- Partial exits (`submit_exit(symbol, qty)` with qty < held) reduce the position and record the slice in the
  position's `meta.partials`; realized P&L on close includes the partials.
- Bracket children are simulated with the backtester's rules (`broker/fills.py`): stops/targets are checked on
  every quote and every completed bar (`on_bar`); a level fills at its price, or at the open (quote) when the price
  gapped through it; if a bar hits both, the stop is assumed to fill (conservative); on the bar the position was
  entered only the stop counts.
- Realized P&L on a closed position is after the entry and exit commissions (`meta.entry_commission`).
- Buy-stop entries stay "working" until the price crosses the trigger. Intraday buy-stops are cancelled after
  `entry_valid_bars` minutes or 30 minutes before the close; a daily bot's buy-stop is a day order, cancelled once
  the session it was placed in has closed.
- Entries without `stop_loss` raise `MissingStopError`.

## IBKRBroker (Interactive Brokers, paper or live)

Implemented with `ib_async` against TWS or IB Gateway running on the same machine.

| Setting | Meaning |
|---|---|
| `IBKR_HOST` / `IBKR_PORT` | 7497 = TWS paper, 4002 = Gateway paper, 7496/4001 = live (gated) |
| `IBKR_CLIENT_ID` | any small integer unique per client |
| `IBKR_LIVE` | gate #1 for real money |
| `CONFIRM_REAL_MONEY` | gate #2; must equal `I_UNDERSTAND` |

Gating: connecting to a live port or a non-`DU` (non-paper) account raises unless both gates are set.
Brackets are placed as parent + OCA stop + OCA take-profit (children GTC, `transmit` chained). `sync()`
reconciles fills into the store; `update_stop` modifies the stop child; partial exits resize both children
and market-sell the slice; `flatten_all` cancels and market-sells everything. With `BROKER=ibkr` the fast
layer streams real-time 5-second bars from the same connection (needs a US stock market-data subscription,
roughly $4.50–15/month for consolidated NYSE/NASDAQ data; IEX/Cboe One feeds are free but partial).

Note on day trading: FINRA's pattern-day-trader rule ($25k minimum) was eliminated effective 4 June 2026;
some brokers still enforce it during the transition (until October 2027). Check your account's intraday
margin settings.

### Enabling IBKR paper

1. Open a live IBKR account (paper accounts are issued to live account holders; funding not required).
2. Install TWS or IB Gateway, log in with the paper credentials, enable API access
   (Configure → API → Settings: enable ActiveX/socket clients, trusted IP 127.0.0.1, port 7497/4002).
3. Set `BROKER=ibkr`, `IBKR_PORT=7497` in `.env`, restart. The mode badge shows **IBKR PAPER**.

### Going live (only when the user decides)

Set `IBKR_LIVE=true`, `CONFIRM_REAL_MONEY=I_UNDERSTAND`, `IBKR_PORT=7496` (or 4001). The badge turns
red **IBKR LIVE**. Start with the conservative profile and small allocations.

## Market data

Both brokers get prices from the `DataProvider` (yfinance) so IBKR data subscriptions are not needed.
Quotes are refreshed every minute; yfinance intraday quotes can lag by up to a minute.
