# Dual-momentum rotator (`dual_momentum`)

Built and tested 2026-09-19. **Result: Approach A fails the roadmap gate. Registered at 0% weight; no allocation
proposed.** Design and rationale: [superpowers/specs/2026-09-19-dual-momentum-rotator-design.md](superpowers/specs/2026-09-19-dual-momentum-rotator-design.md).
Index of all bots: [strategies.md](strategies.md). Evidence review: [research.md](research.md) section 3.

## Rules (Approach A, Antonacci's GEM shape)

Once a month (first bar of the calendar month, executed at the next open):

1. Score SPY and EFA by 12-1 return: `close[t-21] / close[t-252] − 1`.
2. Hold the higher scorer if its score beats the T-bill hurdle (`tbill_annual`, 4.5%).
3. Otherwise hold AGG if AGG beats the same hurdle (`defensive_gate`); otherwise cash, which earns T-bill interest.
4. Size: `clip(15% / 60-day realized volatility, 0.2, 1.0)` of the bot's capital. Never more than 100%.
5. Exit: the monthly rebalance (`rotate`). A 3× ATR stop under the entry is only a crash breaker; after a stop-out
   the bot waits for the next month.

Code: `auto_invest/strategies/dual_momentum.py`. Tests: `tests/test_dual_momentum.py`, plus two live-agent tests
in `tests/test_agents.py`.

## What the engine needed (three small hooks)

The design assumed the existing interface was enough. It was not:

| Hook | Why | Where |
|---|---|---|
| `Signal.target_weight` | Every bot was sized by stop risk under the **7.5% per-name cap**. A one-asset rotator would have held 7.5% in SPY and 92.5% in cash, so its backtest would have measured cash interest. With `target_weight` the position is a fraction (0..1) of the bot's capital: all equity in a backtest, the bot's slice live. Orders are trimmed to 99.5% of cash on hand to leave room for slippage and commission, identically in both. | `strategies/base.py`, `backtest/engine.py` `_open`, `agents/strategy_agent.py` `try_enter` |
| `Context.history(symbol)` | `manage()` only sees the held symbol's bars, so it could not know that another asset had become the pick. `history` returns any symbol's bars up to now (no look-ahead: the engine serves the same sliding window). | `strategies/base.py`, engine `_ctx`, agent `context()` |
| `Strategy.respects_regime = False` | Live, the circuit breaker blocks every new entry while the market regime is risk-off. The rotator moves to bonds by itself, so that block would hold it in cash exactly when it should buy AGG. All other guards (drawdown, daily loss, kill switch, max positions) still apply. | `strategies/base.py`, `Orchestrator.entry_decision(respect_regime=...)` |

Other bots are unchanged: `target_weight` defaults to `None` (risk sizing as before) and `respects_regime` to `True`.

**Backtest ↔ live parity:** `python -m auto_invest.backtest parity --strategy dual_momentum --years 8` →
15 backtest trades, 15 live trades, **0 differences**. The first replay found a real live bug (a 100% order was
rejected for "insufficient cash" by a few dollars of slippage, and the bot then sat out until the next month);
fixed with the 99.5% trim above, test-first.

## Backtest (2026-09-19)

`research/dual_momentum_study.py`, run on a database copy with EFA, AGG, IEF and ^IRX backfilled (8 years, 2,007
bars each, no gaps). Same engine, costs (0.05% slippage, $0.005/share) and T-bill cash interest as the official
table. SPY and 60/40 on exactly the same dates. "Active" = after the 260-bar warm-up. Prices are dividend-adjusted.

| Window (active period) | | Return | Sharpe | Max drawdown | Return / DD |
|---|---|---|---|---|---|
| 5 years (2022-09-27 → 2026-09-11) | **dual_momentum** | +61.9% | **0.62** | −18.6% | 0.70 |
| | SPY | +119.9% | 1.06 | −18.8% | 1.18 |
| | 60/40 | +71.1% | 0.94 | −11.2% | 1.30 |
| 8 years (2019-09-30 → 2026-09-11) | **dual_momentum** | +59.8% | **0.39** | −22.2% | 0.31 |
| | SPY | +184.5% | 0.72 | −33.7% | 0.48 |
| | 60/40 | +94.7% | 0.61 | −21.5% | 0.47 |

Gate (roadmap): out-of-sample Sharpe ≥ 0.8, max drawdown ≤ 15%, return/DD above SPY. **All three fail** in both
windows. The only thing it delivers is a smaller drawdown than SPY over 8 years (−22% vs −34%), at a third of the return.

**Robustness map** (288 combinations: lookback 126/189/252, skip 0/21, hurdle 0/2/4.5%, bonds gated or not, stop
3/6/10/20× ATR, target vol 15/40%): active Sharpe ranges 0.07–0.69 over 8 years (median 0.42) and 0.17–0.82 over
5 years (median 0.65). **Not one combination beats SPY's Sharpe in either window.** The result is not a tuning
problem. Variants: IEF instead of AGG is the same or worse; SPY alone (no EFA) 0.55 (8y); adding QQQ 0.34 (8y).

**Walk-forward** (3 years train, 1 year test, best train Sharpe picked from the grid): the picked settings trail
SPY in all four test years (Sharpe −0.26 / 1.01 / 0.34 / 0.66 vs SPY 0.86 / 2.10 / 0.71 / 0.97). The default matches
SPY only in 2023-10 → 2024-09, when it simply held SPY.

### Why it fails on this period

- **2020:** a five-week crash and a V-shaped recovery. The crash stop took it out on the way down; it re-entered in
  April at about a quarter of full size (volatility targeting at peak volatility), spent two months in AGG, and rode most
  of the rebound at 26% size. This is the documented weakness of dual momentum ("fails when" on the bot's card).
- **2022:** shares and bonds fell together, so the defensive sleeve did not defend; with the bond gate on, the bot sat
  in cash earning T-bills, which was the best available outcome but not a gain.
- **2023:** after the 2022 exit the 12-month score stayed under the hurdle while SPY rose ~20%: −3.9% vs +19.7%.
- **2025:** it held SPY through the April drop (after a long gain the fixed stop sits far below the price, and a
  monthly 12-month signal does not react to a six-week fall), so it took the same −18.6% drawdown as SPY.

### What this means for the plan

The thesis was "a higher-Sharpe stream that leverage can later turn into a return edge". The measured Sharpe is
**lower** than SPY's, so leverage would amplify a worse stream. **Do not lever Approach A.**

**Approach B pre-check** (rough, frictionless, not the engine: hold every asset above the hurdle, inverse-volatility
weights, volatility target, ≤ 100%): best case over 8 years is Sharpe 0.62, drawdown −13% to −14% with SPY, EFA, GLD,
IEF (SPY 0.72, −34%); with TLT instead of GLD it drops to 0.14–0.34. It would pass the drawdown limit but not the
Sharpe limit, it does not beat SPY's Sharpe, and its better numbers come from gold's 2024–26 run. B is a drawdown
reducer, not a way to beat SPY. Building it in the engine (multi-position `all_above_hurdle` mode) is a user decision;
the recommendation is not to, unless a low-drawdown sleeve is wanted for its own sake.

Caveat that cuts the other way: 8 years is one regime (one V-shaped crash, one stock-and-bond bear market). GEM's
published record (Sharpe ~0.8) rests on 1974–2013, with long bear markets (2000–02, 2008) that this window does not
contain. yfinance has EFA and AGG from 2003; a 20-year run would be the fair test of the rule, though not of whether
it helps *now*.

## Reproduce

```
# 1. copy the database safely (the engine may be running), e.g. to /tmp/x/data
sqlite3 "file:data/auto_invest.db?mode=ro" ".backup /tmp/x/data/auto_invest.db"
# 2. in the copy, backfill 8 years of EFA, AGG, IEF (YFinanceProvider.get_daily) and 9 of ^IRX (cash.tbill_rates)
DATA_DIR=/tmp/x/data uv run python -m research.dual_momentum_study                  # reports/dual_momentum_study.json
DATA_DIR=/tmp/x/data uv run python -m auto_invest.backtest parity --strategy dual_momentum --years 8
```

The main database does **not** have EFA, AGG, IEF or ^IRX daily bars yet (the engine was running; the study used a
copy). They backfill on first use by the normal provider.
