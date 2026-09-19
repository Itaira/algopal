# Drawdown study and the trend core

Run 2026-09-19 after the user set the account's limit: **the largest drawdown they will sit through is −30%**, and
asked for every way of cutting drawdown and raising return to be considered and the best one chosen.
Index: [main.md](main.md). Goal and stages: [goal-40-plan.md](goal-40-plan.md). Predecessors:
[leverage-study.md](leverage-study.md), [portfolio-book.md](portfolio-book.md).

**Decision.** The account's core is now `trend_core`: hold SPY while it is more than 3% above its 200-day average,
keep holding until it is more than 3% below, T-bills otherwise. Unlevered, no trailing stop, a wide crash stop.
Since 1994 (real engine, real costs): **10.2% a year, Sharpe 0.64, worst drawdown −22.8%**, against 10.8%, 0.51, −55.1%
for holding SPY, and 5.7%, 0.37, −27% for the core it replaces. Same result in both halves of the history, flat
across neighbouring settings, and the live agent reproduces the backtest trade for trade (15 of 15 over 30 years).

## What was considered (`research/drawdown_study.py`)

SPY 1994 → 2026-09, vectorized, one day of execution lag, 0.05% slippage on turnover, idle cash in T-bills, exposure
above 100% pays T-bills + 1.5% + a 0.9% fund fee. **A technique only counts if it helps in both halves** (1994–2009
and 2010–2026); nothing was picked on the full sample. CAGR / Sharpe / max drawdown:

| Technique | 1994–2026 | 1994–2009 | 2010–2026 | Verdict |
|---|---|---|---|---|
| Buy and hold | 10.8% / 0.51 / −55% | 7.3% / 0.28 / −55% | 14.2% / 0.78 / −34% | benchmark |
| Old core rule (200-day SMA **and** 12-month momentum) | 7.8% / 0.49 / −23% | 7.0% / 0.34 | 8.6% / 0.64 | the momentum hurdle costs return |
| 200-day SMA, checked daily | 9.0% / 0.57 / −23% | 9.0% / 0.48 | 9.0% / 0.66 | 215 switches: whipsaws |
| 200-day SMA, checked monthly (Faber) | 9.9% / 0.58 / −35% | 11.5% / 0.64 / −19% | 8.3% / 0.52 / −35% | too slow for 2020: breaks the limit |
| **200-day SMA with a 2% band** | 10.2% / 0.64 / −19% | 10.0% / 0.54 | 10.4% / 0.74 | **works in both halves** |
| **200-day SMA with a 4% band** | 10.9% / 0.68 / −19% | 11.7% / 0.65 | 10.1% / 0.72 | **works in both halves** |
| 12-month momentum vs T-bills, monthly | 10.4% / 0.59 / −34% | | | breaks the limit |
| 50/200 cross | 10.2% / 0.59 / −34% | | | breaks the limit |
| Ensemble of 9 trend signals, daily | 8.9% / 0.58 / −19% | 8.8% / 0.48 | 9.1% / 0.67 | no better than one banded rule |
| Volatility targeting alone (10–15%, cap 1–2×) | 8.3–10.2% / 0.51–0.59 / −29% … −45% | Sharpe 0.30–0.36 | 0.72–0.84 | only helps after 2010 |
| Trend × volatility targeting | 8.1–10.5% / 0.52–0.66 / −16% … −30% | | | trims drawdown a little, costs return; leverage caps above 1× add nothing |
| Account drawdown control (exposure → 0 as the account nears −25%) | 6.4–7.0% / 0.41–0.46 | | | locks the account out after a loss; hurts |
| Treasuries instead of T-bills while out | 9.3% / 0.60 / −24% (2003 →) | 9.9% / 0.68 | 8.7% / 0.53 | helped until 2022, hurt since |
| 8-asset trend following, inverse-vol (2007 →) | 6.4–7.5% / 0.46–0.50 / −21% … −29% | 0.65–0.71 | 0.26–0.30 | faded after 2016 |
| Nasdaq core (QQQ band rule, 2000 →) | 9.2% / 0.50 / −36% | 2.3% / 0.10 | 16.1% / 0.89 | breaks the limit; a bet on one decade |

**Why the band works.** Without it the rule flips every time the index touches its average: 215 switches in 32 years,
most of them small losses. A 3% band needs a clear break in either direction, which cuts the switches to 33 and keeps
the rule in the market through ordinary pullbacks. It is the standard fix for moving-average whipsaw, not something
found by search.

**What it costs.** In a long bull market it lags: over 2010–2026 it earned 9.9% a year at Sharpe 0.71 against 14.2% and
0.78 for simply holding SPY (drawdown −20% vs −34%). Its case is the whole cycle: over 1994–2009, which contains two
bear markets, it earned 10.9% at 0.60 against 7.3% at 0.28. It earns the market's return across a full cycle with a
drawdown the user can sit through; it does not beat a bull market.

**It is a plateau, not a peak.** All 12 combinations of average length 150 / 200 / 250 and band 3% / 4% / 5% / 6%:
CAGR 10.0–10.9%, Sharpe 0.61–0.69, drawdown −19% to −23%, and every one works in both halves. Chosen: **200 days,
3%** (the textbook length, the low end of the working band range, so it still reacts to a fast crash).

## Leverage, measured against the −30% limit

| `trend_core` in the real engine, 1994 → | CAGR | Sharpe | Max drawdown | Worst day | Worst year |
|---|---|---|---|---|---|
| **1.0× (SPY)** | **10.2%** | 0.64 | **−22.8%** | −7.8% | −18.9% |
| 1.25× (75% SPY + 25% 2× fund) | 11.4% | 0.60 | −29.1% | −9.8% | −24.3% |
| 1.5× | 12.5% | 0.58 | −34.4% | −11.7% | −28.9% |
| 1.25× with the real SSO, 2007 → | 10.7% | 0.64 | −29.2% | −9.7% | −24.4% |

1.25× already touches the limit on history, and future drawdowns are usually worse than historical ones. **The core
runs unlevered**, which leaves about 7 points between its worst historical drawdown and the limit. The strategy keeps
the option (`symbols=[SPY, SSO]`, `first_weight=0.75`) but it is off. Note that a second ETF would today be refused by
the live 25% sector cap; lift that for weight-sized bots before ever enabling it.

## What changed in the code

| Piece | What | Where |
|---|---|---|
| `trend_core` | The rule above. Buys on any day the trend is on (no waiting for a month start), `target_weight` sizing, regime-exempt, crash stop 25% below the entry (never hit in 32 years: the rule exits first) | `strategies/trend_core.py`, `tests/test_trend_core.py` |
| Per-bot drawdown guard | **Bug fixed:** a bot past its own −10% drawdown used to be *paused*, which also stopped it managing its open positions (no rule exits, no trail). It now only blocks new entries and keeps managing. The limit is `Strategy.max_agent_drawdown` (10% default; `None` for `trend_core`, whose exit is the rule itself). A manual resume restarts the measurement | `agents/strategy_agent.py`, `tests/test_agents.py` |
| `regime_etf` | `trail_atr` can be off, `stop_atr` up to 20, `signal_symbol` to time a fund on its index | `strategies/regime_etf.py` |

## Live since 2026-09-19 (paper)

- **trend_core 80%** (SPY, 200-day, 3% band), **stock bots 20%** as the user asked to keep them small: xs_momentum 9%,
  donchian_breakout 5%, rsi2_reversion 4%, candle_confluence 2%. regime_etf 0% (overrides reset). 10 position slots.
- **Account breaker aligned with the user's limit** (custom profile): sizes halve at −20%, no new entries at −25%,
  flatten everything at −30% (was −10% / −15% / −20%, which the core's own history would have tripped).
- The trend has been on since 2026-04-13 (SPY +6.9% above its average on 2026-09-18), so **the core should buy SPY
  with about 80% of equity at the next session**, Monday 2026-09-21.
- Expected for the account, from the history above: roughly 9–10% a year, worst drawdown around −20%. These live in
  the database settings; the code defaults are still the Phase 1 book.

## What this does and does not do for the 40% goal

It makes the base sound: the market's return with less than half of its worst loss, inside the user's limit, with
the biggest known bug in the risk machinery fixed. It does not add skill, so it does not move the account past about
10% a year. With the limit at −30%, Stage 2 of [goal-40-plan.md](goal-40-plan.md) (small and mid caps, concentrated
momentum) is open only in a form whose account-level drawdown stays inside −30%, which means a sleeve of about a
third of the account at most. Stage 3 (a sleeve allowed to lose 80%) fits only at about 10% of the account.

## Reproduce

```
# database copy with 34 years of SPY, QQQ, SSO, EFA, IWM, IEF, TLT, GLD, VNQ, DBC and ^IRX
DATA_DIR=/tmp/x/data uv run python -m research.drawdown_study
DATA_DIR=/tmp/x/data uv run python -m auto_invest.backtest parity --strategy trend_core --years 30   # 0 differences
```
