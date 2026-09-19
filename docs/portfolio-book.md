# The whole account in one backtest, and the core-and-satellite test

Built and run 2026-09-19. Index: [main.md](main.md). Bots: [strategies.md](strategies.md). Roadmap:
[profitability-roadmap.md](profitability-roadmap.md).

> **Superseded live: the core is now `trend_core` ([drawdown-study.md](drawdown-study.md)); regime_etf is at 0%.**
>
> **Correction, 2026-09-19 (later the same day): read [leverage-study.md](leverage-study.md) first.** On SPY's full
> history (1994–2026) the timed core as deployed earns 5.7% a year at Sharpe 0.37, against 10.9% and 0.51 for holding
> SPY. The 8-year window below flattered it, the 2× ATR stop and the 4× ATR trail cost about 2–3 points a year, and the
> leverage idea in the decisions section no longer has a case. The drawdown protection is real; the Sharpe edge is not.

**Short version.** Until now every bot was backtested alone on the full $100,000. The combined backtest runs them on
one account the way the live agents do. Findings:

1. The Phase 1 stock-bot book is **not a stable edge**: its Sharpe swings between 0.43 and 1.11 depending only on the
   global position limit (10, 20 or 30 slots), and the best limit differs between the two stock samples. What it
   reliably has is a small drawdown (−6% to −12%, SPY −34%).
2. A buy-and-hold **SPY core never beats SPY's return** (the arithmetic does not allow it without leverage), adds a
   little Sharpe (0.71–0.88 vs 0.72), and pushes the drawdown to −17% … −26%, which the live circuit breaker (halt at
   −15%, flatten at −20%) would not survive.
3. A **regime-timed core** (the existing `regime_etf` rule, sized by weight instead of 7.5% per name) is the best thing
   in the study and it needs no stock bots: over 8 years **+117%, Sharpe 0.82–0.90, max drawdown −11%** against SPY's
   +185%, 0.72, −34%. Adding the four stock bots on top leaves the average Sharpe unchanged (0.82 → 0.82–0.85) and adds
   the slot lottery.
4. The live risk-off entry block is now modelled in the backtester. It removes 20–25% of the trades and usually lowers
   drawdown; older single-bot results without it are stale.

Nothing here beats SPY's **return** unlevered. What exists is roughly 60% of SPY's return for a third of its
drawdown. Whether that is "profitable enough", and whether to lever it, is the user's decision (last section).

## What was built

| Piece | What it does | Where |
|---|---|---|
| `Book` | Presents several strategies to `BacktestEngine` as one: shared cash, shared position slots, one owner per symbol, each bot sees only its own holdings and manages only its own positions, at most 5 new entries per bot per bar | `auto_invest/backtest/portfolio.py` |
| Capital slices | In a Book a bot's open notional never exceeds `allocation × equity` (the live agent's `slice_equity − open_notional` rule); `target_weight` positions are a fraction of the slice | `engine._open`, `Strategy.slice_of` |
| Risk-off entry block | Live, the circuit breaker refuses every new entry while SPY is below its 200-day SMA or its 12-month return is under T-bills. The backtester now drops those signals too (bots with `respects_regime = False` are exempt), and the parity replay applies the same rule, so parity still shows 0 differences | `engine.run`, `replay.ReplayOrchestrator.entry_decision` |
| Trade attribution | Every trade row has a `strategy` column | `engine._close` |
| `core_holding` bot | Buys fixed weights of index ETFs (`symbols`, `first_weight`; SPY, or 60/40 with `[SPY, AGG]` and 0.6) with its slice and holds. 0% by default, regime-exempt | `auto_invest/strategies/core_holding.py` |
| `regime_etf.position_weight` | Off (default): stop-risk sizing under the 7.5% cap, as before. Set (e.g. 0.5): each ETF gets that share of the bot's slice, which turns the bot into a market-timed core | `auto_invest/strategies/regime_etf.py` |

Tests: `tests/test_portfolio.py` (9), `tests/test_parity.py` (regime parity), all written first. Engine check inside
the study: a 100% SPY core reproduces SPY buy-and-hold (+184.5% vs +185.2%, same Sharpe and drawdown; the gap is costs).

## Phase 1 applied (2026-09-19, approved by the user)

regime_etf 15%, xs_momentum 25%, donchian_breakout 15%, rsi2_reversion 12%, candle_confluence 8% (75%, 25% reserve);
earnings_gap, ttm_squeeze, the 6 intraday bots and the research bots at 0%. regime_etf `stop_atr` 3 → 2.
xs_momentum's saved live overrides (lookback 126, stop 2) reset to the defaults. Set through the API (persisted) and
made the code defaults. The engine was restarted on the new code and **paper trading resumed** (kill switch released,
standby off) on Saturday 2026-09-19; the first orders can come on Monday 2026-09-21.

## Study (`research/book_study.py`)

Same engine, costs (0.05% slippage, $0.005/share), T-bill cash interest and pinned window as the other studies; stock
sample A (seed 13) and B (seed 29), 80 stocks each plus SPY, QQQ, AGG; 8 years (active 2019-09-30 → 2026-09-11) and
5 years (active 2022-09-27 → 2026-09-11). Nothing was selected on A. Run on a database copy with 8 years backfilled.

Benchmarks on the same dates: **SPY** +185.2%, Sharpe 0.72, drawdown −33.7%, return/DD 0.48 (8y); +120.4%, 1.06,
−18.8%, 1.18 (5y). **60/40** +95.0%, 0.61, −21.5% (8y); +71.4%, 0.95, −11.2% (5y). SPY/QQQ 50/50 held: +240.5%, 0.79,
−30.6% (8y).

### 1. The stock-bot book depends on the slot limit

Phase 1 allocations, shared account, active period:

| Global position limit | 8y sample A | 8y sample B | 5y sample A |
|---|---|---|---|
| 10 slots (the live moderate profile) | +42%, Sharpe 0.45, DD −6.8% | +61%, **0.81**, −6.5% | +29%, 0.43, −7.2% |
| 20 slots | +91%, **0.91**, −8.8% | +61%, 0.62, −10.0% | +65%, **1.11**, −6.3% |
| 30 slots | +77%, 0.68, −12.3% | +74%, 0.70, −9.5% | +41%, 0.57, −7.7% |

The ordering is not monotonic and flips between samples. With several hundred candidate signals competing for a few
slots, which trades get in is close to a lottery, and the account's result inherits it. The honest reading is a
Sharpe somewhere around 0.45–0.9 (SPY 0.72) with a drawdown of about a third of SPY's and 30–45% of capital
invested. **Do not pick 20 slots because it won on sample A.** P&L by bot (8y A, 20 slots): xs_momentum +$25k,
regime_etf +$15k, rsi2 +$12k, donchian +$12k, candle +$11k; on sample B candle loses $1.6k.

### 2. Buy-and-hold core (idle capital into SPY or 60/40), 20 slots

| Core + bots | 8y A | 8y B | 5y A |
|---|---|---|---|
| SPY 25% + bots 75% | +112%, 0.81, DD −16.8% | +103%, 0.77, −16.2% | +89%, 1.24, −10.5% |
| SPY 40% + bots 60% | +144%, 0.88, −20.5% | +111%, 0.71, −19.5% | +88%, 1.10, −13.7% |
| SPY 60% + bots 40% | +156%, 0.82, −24.4% | +148%, 0.78, −25.7% | +97%, 1.09, −15.3% |
| 60/40 40% + bots 60% | +128%, 0.98, −15.6% | +89%, 0.70, −16.7% | +82%, 1.24, −10.2% |
| SPY 50% + bots 75% (125% nominal, cash-limited) | +132%, 0.73, −23.6% | +142%, 0.79, −24.1% | +82%, 0.96, −14.6% |

More core means more return and more drawdown, as arithmetic says. The return stays below SPY's in every row. The
drawdowns from 40% upward cross the live breaker's −15% halt or −20% flatten, so these backtests are not what live
trading would produce under the moderate profile.

### 3. Regime-timed core

`regime_etf` with `position_weight`: in the ETFs while SPY is above its 200-day SMA and its 12-month return beats
T-bills, in T-bills otherwise; 2× ATR stop, 4× ATR chandelier trail.

| | 8y | 5y |
|---|---|---|
| **Timed core 100%, SPY only** | **+118%, Sharpe 0.90, DD −10.6%, return/DD 1.12** | +71%, 1.05, −8.8%, 1.66 |
| Timed core 100%, SPY and QQQ 50/50 | +117%, 0.82, −11.0%, 1.07 | +67%, 0.89, −9.7%, 1.43 |
| Same with the old 3× ATR stop | +106%, 0.74, −13.5%, 0.81 | +62%, 0.81, −9.7%, 1.34 |
| Timed core 40% + stock bots 60%: 10 / 20 / 30 slots, sample A | Sharpe 0.64 / 0.96 / 0.75, DD −8% … −11% | 0.57 / 1.19 / 0.81 |
| … sample B | 0.94 / 0.82 / 0.80 | |
| Timed core 60% + stock bots 40%: 10 / 20 / 30 slots, sample A | 0.87 / 0.81 / 0.91, DD −7% … −11% | 1.02 / 0.90 / 0.97 |
| … sample B | 0.96 / 0.80 / 0.76 | |
| SPY buy and hold | +185%, 0.72, −33.7%, 0.48 | +120%, 1.06, −18.8%, 1.18 |

- The timed core alone has the best return per drawdown in the study (1.07–1.12 vs SPY's 0.48 over 8 years) and its
  drawdown stays inside the live breaker's limits (it touches the −10% "halve sizes" level, never the −15% halt).
- The stock bots on top average the same Sharpe as the core alone (8y A: mean of six variants 0.82 vs 0.82; B: 0.85;
  5y: 0.91 vs 0.89) and bring back the slot lottery (0.57 to 1.19 on identical rules).
- It is not a QQQ artefact: SPY alone is slightly better than the SPY/QQQ mix.

**Caveats, in order of weight.**
(a) Seven years is short: the standard error of a Sharpe ratio over 7 years is about 0.38, so 0.90 vs 0.72 is not
statistically distinguishable. The drawdown difference (−11% vs −34%) is the robust part, and it rests on two
episodes (2020, 2022).
(b) The 2× ATR stop was chosen on this same data (optimizer re-run, 2026-09-15); with the old 3× stop the 8-year
Sharpe is 0.74, level with SPY. Expect something between the two out of sample.
(c) In the 5-year bull window the timed core only matches SPY's Sharpe and earns 59% of its return: timing costs
return whenever no bear market arrives.
(d) The engine does not model the live breaker's size-halving at −10%, the 25% sector cap (a 60% SPY/QQQ core would
have its second ETF refused live; SPY alone also needs the cap lifted or the bot exempted) or the correlation cap.
(e) Survivorship bias inflates the stock bots in both samples; the ETF core is immune.

### 4. The risk-off block, bot by bot (solo, 8y; with → without the block)

| Bot | Sample A Sharpe / DD | Sample B Sharpe / DD | Trades (A) |
|---|---|---|---|
| regime_etf | 0.79 / −1.6% ← 0.94 / −2.3% | same (ETFs) | 74 ← 75 |
| xs_momentum | 0.61 / −6.2% ← 0.59 / −7.2% | 0.45 / −10.5% ← 0.48 / −14.3% | 285 ← 375 |
| donchian_breakout | 0.24 / −12.0% ← 0.13 / −19.5% | 0.36 / −11.9% ← 0.63 / −11.0% | 713 ← 856 |
| rsi2_reversion | 0.45 / −9.4% ← 0.37 / −12.7% | 0.60 / −7.5% ← 0.52 / −11.7% | 1840 ← 2252 |
| candle_confluence | 0.35 / −12.9% ← 0.16 / −23.8% | 0.08 / −11.1% ← 0.24 / −15.3% | 1102 ← 1423 |

The block mostly lowers drawdown and its Sharpe effect is mixed, so keeping it live is reasonable; the point of
modelling it is that backtests and live now agree. **The official table in [strategies.md](strategies.md) predates
both the block and the 2× stop and must be re-run** (`python -m auto_invest.backtest run --strategy all`, with the
engine stopped or on a database copy).

## Timed core applied live (2026-09-19, approved by the user)

The paper account now runs: **regime_etf 60%** with `symbols=[SPY]`, `position_weight=1.0`, `stop_atr=2.0` (the
timed core), and the stock bots kept small at **40%**: xs_momentum 17%, donchian_breakout 10%, rsi2_reversion 8%,
candle_confluence 5%. Global position limit stays at 10. Set through the API, so it lives in the database's settings
(`allocations`, `strategy_params`); the **code defaults are still the Phase 1 book** with risk-sized regime_etf, so a
fresh database would need these settings applied again.

- No sector-cap exemption was needed: the cap only refuses an entry when the sector's *existing* exposure is already
  ≥ 25%, and the core buys one ETF from 0%.
- **The core will not buy on Monday.** The rule enters on the first trading day of a month (or the day the regime
  turns on), as in the backtest, so the first purchase is expected on **2026-10-01** if the regime is still on.
- Live-only guards not in the backtest: sizes halve at a −10% account drawdown, each agent pauses at a −10% drawdown
  of its own, and holding SPY counts as one correlated name against the 3-name correlation cap for stock entries.
- Judge it after 60–90 days against the backtest's behaviour, not its return: it should hold SPY while the regime is
  on, leave within days of a regime turn or a 2× ATR stop, and re-enter at the next month start.

## Decisions for the user

1. ~~Make the timed core the centre of the book?~~ **Approved and applied 2026-09-19 (section above).** Proposal was: `regime_etf` at 60% with `position_weight=1.0` on SPY
   (or 0.5 each on SPY and QQQ), stock bots scaled to 40% (xs 17 / donchian 10 / rsi2 8 / candle 5), and exempt the
   core from the 25% sector cap. Expected from the backtest: about 55–65% of SPY's return, a drawdown near −10%,
   Sharpe at or a little above SPY's. Not applied: it changes what the paper account does, and the evidence for the
   Sharpe edge is thin (caveats a and b).
2. **Leverage, later.** The only route in this project's results to a return above SPY is to lever a stream with a
   better return per drawdown. Back-of-envelope: 1.5× the timed core would have roughly **matched** SPY over 8 years
   (about +175% after margin interest at T-bills + 1.5%, +210% before) with about half its drawdown (near −16%); 2×
   would have beaten it with a drawdown in the low −20s. That is arithmetic on one backtest, not a test, and it needs
   the breaker and margin costs in the backtester first. Paper only.
3. **Global position limit.** Keep 10. The study gives no reason to prefer 20 or 30.
4. **Stock bots: decided 2026-09-19, keep them small (40% together).** They are not shown to add risk-adjusted value on top of the core. Keeping them at a reduced
   weight costs little and keeps the forward paper test running; dropping them to 0% is also defensible.

## Reproduce

```
# database copy with 8 years of daily bars for samples A and B, SPY, QQQ, AGG and ^IRX (see dual-momentum.md)
DATA_DIR=/tmp/x/data uv run python -m research.book_study                       # reports/book_study.json (~15 min)
BOOK_ONLY="timed core" DATA_DIR=/tmp/x/data uv run python -m research.book_study  # a subset by name
```
