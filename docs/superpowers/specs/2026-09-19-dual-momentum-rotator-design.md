# Design: Cross-asset dual-momentum rotator (`dual_momentum`)

Written 2026-09-19. Status: **designed, not built.** Approved in brainstorming; implementation is the
next session's first task. Paper money only; registered at 0% weight until it passes the backtest gate.

## Why this, and why now

Every strategy we have trails SPY on total return over 2021-09 → 2026-09; the only configs that "beat"
SPY do so on return-per-drawdown by sitting in cash (less risk, not more profit). External-data edges
(insider, analyst, anomaly, ML) all tested with no edge — see [../../strategies.md](../../strategies.md)
and [../../next-steps.md](../../next-steps.md).

The honest path to beating SPY is not a cleverer single stock signal; it is **a higher-Sharpe stream you
can later lever**. Higher Sharpe comes from **diversification across uncorrelated return sources** and from
**dodging SPY's real weakness — its −20% to −25% drawdowns.** A cross-asset dual-momentum rotator
(Antonacci's GEM shape) attacks exactly that, and it is the highest-value idea we have not yet tested.

**Decision (user, 2026-09-19): unlevered first, lever later.** Prove the rotator has a genuinely higher
Sharpe and smaller drawdown than SPY at ≤100% exposure, then treat leverage as a separate, later knob so
we do not paper over a weak core with leverage.

## Scope

- **Approach A (build now):** classic dual momentum, GEM-style. Narrow universe, hold one asset (or the
  defensive bond sleeve).
- **Approach B (extension, later):** broad risk-parity rotator. **Same engine**, wider universe, and a
  `select_mode` flip from "top-1" to "hold all above hurdle, inverse-vol weighted." Not a rewrite.

Non-goals for this pass: leverage (>100% exposure), options overlays, intraday. All deferred.

## The engine (shared by A and B)

Daily strategy, rebalanced monthly (`is_month_start`, same trigger as `regime_etf` / `xs_momentum`).

1. **Score** each asset by 12-1 total return: `close[t-21] / close[t-252] − 1`. Reuse
   `xs_momentum._score` (params `skip=21`, `lookback=252`). 12-0 (skip=0, pure GEM) is a walk-forward
   robustness variant, not the default.
2. **Absolute-momentum gate:** an asset is eligible only if its score beats the T-bill hurdle. Reuse the
   `regime_etf` convention (`tbill_annual=0.045`, param-exposed). This is Antonacci's absolute-momentum
   filter.
3. **Select:**
   - `select_mode="top1"` (**A**): among *risky* assets that pass the gate, hold the single highest
     scorer. If none passes, rotate into the **defensive bond sleeve** (GEM never sits in raw cash).
   - `select_mode="all_above_hurdle"` (**B**): hold every asset above its gate, inverse-vol weighted to a
     portfolio vol target (the `xs_momentum` machinery).

## Universe

- **A:** risky = `[SPY, EFA]` (US + international equity); defensive = `AGG` (aggregate bonds), with `IEF`
  as an alternative. Cash/T-bills is the implicit floor only if even bonds fail their gate.
- **B (later):** widen risky to add `GLD` (gold) and `TLT`/`IEF` (duration); optionally a broad-commodity
  and REIT sleeve if we add those tickers.

`SPY`, `GLD`, `TLT` already exist in `data/universe.py` `ETFS`. **Add `EFA`, `AGG`, `IEF`** and backfill
their daily bars (all have >8 years of history on yfinance — verify in an early implementation step
before anything else, since no data = no backtest).

## Sizing and stops (unlevered)

- **Vol-target** the held position: `strength = clip(target_vol / realized_vol, 0.2, 1.0)`, identical to
  `xs_momentum`. Because `strength` caps at 1.0, the position can never exceed 100% — unlevered by
  construction. The future leverage knob is literally "raise this cap above 1.0."
- The `Signal` interface requires `stop < entry`. A monthly rotator is not stop-driven, so use a **wide
  disaster stop** (default `stop_atr=3.0`) purely as a crash circuit-breaker. **The real exit is the
  monthly rebalance,** not a tight trail. No chandelier trail by default (a tight trail fights the monthly
  logic).

## Exits and rebalance (`manage()`)

- On month-start, recompute the selection. If the held asset is no longer the pick (relative momentum
  rotated, or its absolute gate failed), return `ExitInstruction(exit=True)`; the next `signals()` cycle
  enters the new pick.
- Between rebalances, hold. Enforce only the disaster stop (optionally a loose `new_stop`; off by
  default).

## Integration detail to verify

Dual momentum manages its **own** defensive rotation into bonds, so it must be **exempt from the global
`regime_on` veto** — otherwise the orchestrator double-gates it into cash during downturns and defeats the
purpose. Confirm how the orchestrator / `StrategyAgent` applies `Context.regime_on` to a strategy's
signals and exempt `dual_momentum` (e.g., a strategy-level `respects_regime = False` flag, or by having it
ignore `ctx.regime_on`). Decide the cleanest hook during implementation.

## Validation plan — the actual deliverable is a *proven* baseline, not just code

Register at **`default_weight = 0.0`** (research/probation). It touches no live capital until it passes.

1. **Backtest** on the daily engine over the full window (2021-09-15 → 2026-09-11), the active window
   (post warm-up), and the 8-year window. Benchmarks (SPY, 60/40) are already computed on the same dates
   by `backtest/benchmark.py`.
2. **Walk-forward** the two params that matter (`lookback`, `hurdle`) with the existing
   `walk-forward-validation` tooling — to check robustness, **not** to optimize. A GEM-style system with
   two knobs should be stable; if it is fragile to lookback, that is a red flag.
3. **Success gate (roadmap, out of sample):** Sharpe ≥ 0.8, max drawdown ≤ 15%, return/drawdown beats SPY
   (0.53). Honest expectation for unlevered A: it beats SPY on drawdown and likely Sharpe; total return
   may still trail SPY. That result is the signal that tells us whether the leverage pass (2) is worth
   doing — a higher-Sharpe, lower-return stream is exactly the thing leverage converts into a return edge.
4. Costs use the existing slippage + commission model. Monthly rotation = very low turnover, so cost drag
   is minor (a point in its favor vs the intraday bots).

## Testing (unit, deterministic on synthetic bars)

- Absolute gate: asset below the hurdle is not selected even if it is the relative leader.
- Relative selection: among gate-passers, the highest scorer is chosen (`top1`).
- Defensive rotation: when no risky asset passes, the position is the bond sleeve.
- Monthly-only: no new signal / no rotation mid-month (no churn between month starts).
- Vol-target: `strength ∈ [0.2, 1.0]`; never > 1.0 (unlevered invariant).
- Stop invariant: every emitted `Signal` has `stop < entry_price`.
- B smoke test: with `select_mode="all_above_hurdle"` and a wider universe, multiple positions are held
  with inverse-vol weights summing sensibly.
- Backtest↔live parity: the daily replay should cover this bot once built (it is a daily strategy).

## Files touched

- `auto_invest/strategies/dual_momentum.py` — new; class `DualMomentum`, key `dual_momentum`.
- `auto_invest/strategies/registry.py` — add `"dual_momentum"` to the import list.
- `auto_invest/data/universe.py` — add `EFA`, `AGG`, `IEF` to `ETFS`.
- `tests/test_dual_momentum.py` — new.
- Docs: `docs/strategies.md` (rules + backtest row once run), `docs/research.md` (new section citing
  Antonacci GEM / Faber), `docs/profitability-roadmap.md` (Phase "add edges" item), `docs/next-steps.md`.

## Open questions for the user (defaults chosen; change if you disagree)

- **International ETF:** `EFA` (default) vs `VEA` (cheaper, similar exposure). Default `EFA` for longer
  history.
- **Defensive sleeve:** `AGG` (default, aggregate bonds) vs `IEF` (7–10y Treasuries, more rate-sensitive).
- **Lookback:** 12-1 (`skip=21`, default, house convention) vs 12-0 (`skip=0`, classic GEM). 12-0 tested
  as a robustness variant.

## Implementation order (for the plan next session)

1. Add `EFA`, `AGG`, `IEF` to the universe and **verify daily bars backfill** (blocker if data is thin).
2. Write `DualMomentum` (`top1` mode) reusing `_score`, the T-bill hurdle, and the vol-target `strength`.
3. Unit tests (all cases above) — TDD: write the failing tests first.
4. Wire the `regime_on` exemption; register at 0% weight.
5. Backtest (full / active / 8-year) + walk-forward; record results in `strategies.md`.
6. Only if it passes the gate: propose a live allocation to the user (Phase 1 decision).
7. Extend to Approach B (`select_mode="all_above_hurdle"`, wider universe); backtest and compare.
