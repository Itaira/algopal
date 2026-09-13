# Risk engine

Location: `auto_invest/risk/`. Evidence: `research.md` section 8.

## Risk profiles (the dashboard dial)

| Setting | Conservative | Moderate | Aggressive |
|---|---|---|---|
| Risk per trade (equity between entry and stop) | 0.5% | 1% | 2% |
| Max open positions | 5 | 10 | 20 |
| Daily loss: stop new entries | −2% | −3% | −5% |
| Daily loss: flatten intraday positions | −3% | −4.5% | −7% |
| Drawdown from peak: halve sizes | 5% | 10% | 12% |
| Drawdown: halt new entries | 8% | 15% | 20% |
| Drawdown: hard off (flatten all, needs manual resume) | 12% | 20% | 25% |
| Max notional per name | 5% | 7.5% | 10% |
| Max sector exposure | 20% | 25% | 35% |
| Losing-streak cooldown (24h) after N losses | 3 | 5 | 7 |
| News veto on strongly negative sentiment | on | on | off |

| Fast layer: risk per trade | 0.25% | 0.5% | 1% |
| Fast layer: open positions per agent | 2 | 3 | 5 |
| Fast layer: entries per agent per day | 12 | 25 | 40 |
| Fast layer: per-agent daily loss (entries paused for the day) | 1% | 1.5% | 2.5% |

Any slider change makes a `custom` profile. Profiles persist in the settings table.

## Position sizing (`sizing.py`)

`shares = floor(equity × risk_per_trade × multiplier / (entry − stop))`, then capped by
`max_position_pct × equity`, by half-Kelly computed from the strategy's last 100 closed trades (only
once ≥ 30 trades exist, and it can only reduce size), by the agent's remaining capital slice, and by the
breaker's size multiplier (0.5 in the halve zone or after 3 consecutive losses). Signal strength (0–1)
and a small sentiment tilt (±25%) also scale the risk fraction.

## Stops (`stops.py`)

- Every entry carries a stop; `validate_entry` in the broker layer rejects entries without one.
- `initial_stop`: the wider of structure stop and k×ATR, clamped to 0.5%–15% below entry.
- `chandelier_stop`: highest high − k×ATR; trailing stops only move up.
- `breakeven_stop`: raise to entry after +1R.
- Time stops via `hold_max_bars` on the signal; intraday `exit_at_close` flattens at 15:55 ET.

## Circuit breaker (`circuit_breaker.py`)

Pure function `PortfolioState → Decision(allowed, size_multiplier, halt, flatten_all, flatten_intraday,
reasons)`. Evaluated every minute by the manager and again for every candidate entry (with the
candidate's sector and 60-day correlations to the book). Rules: manual halt, drawdown ladder, daily
loss, losing-streak cooldown, max positions, sector cap, correlation cap (≥ 3 held names correlating
> 0.7), regime off.

## Per-agent protection

Each strategy agent owns a capital slice (allocation × equity). If the slice's own P&L drawdown reaches
10%, the agent pauses itself; the user can resume it from the dashboard.

## Fast exits (v2)

Declared per signal, executed identically in backtests and live (`risk/fast_exits.py`): partial take-profit at
+R with the stop raised to breakeven, chandelier trail on 1-minute ATR, "no progress" time stop (exit if the
trade is not +0.5R after N bars), maximum hold, and market-on-close. Research note: partials reduce variance
but have no published expectancy benefit, so most fast strategies ship with them off by default.

## Kill switch

`POST /api/kill` (dashboard button): flatten every position, cancel working orders, pause all strategy
agents, persist `manual_halt`. `POST /api/resume` clears it. The drawdown hard-off level triggers the
same path automatically.

## Standby (pause all bots)

`POST /api/standby {"on": true}` (dashboard "Pause bots"): every agent loop is held: manager, scanners, research
(the only Claude caller, so no tokens), forecast, price stream, watchdog and all strategy agents. Persisted as the
`standby` setting, so a restart comes back paused. It is separate from the kill switch and from per-bot pauses:
waking (`{"on": false}`) triggers every agent once and never resumes a bot paused by the user or the watchdog, nor
lifts the kill switch. Manual "Run now" returns 409 while paused. **Open positions are not monitored in standby**
(stops are checked on price updates), so close them with the kill switch first if that matters.
