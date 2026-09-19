# Research scripts (2026-09-13)

Standalone studies behind [docs/anomaly-scanner.md](../docs/anomaly-scanner.md),
[docs/github-research.md](../docs/github-research.md), [docs/insider-buying.md](../docs/insider-buying.md) and
[docs/analyst-ratings.md](../docs/analyst-ratings.md). They read bars through the normal cached provider and write
their outputs to the path given on the command line. ML scripts need the research dependency group
(`uv run --group research ...`: scikit-learn, LightGBM).

| Script | Question | Run |
|---|---|---|
| event_study.py → analyze.py, analyze2.py | Does the anomaly detection anomaly score predict forward returns or volatility? | `uv run python research/event_study.py 8 out.pkl`, then `uv run python research/analyze.py out.pkl` |
| prerally.py | Do windows that resemble past pre-rally windows rally? | `uv run python research/prerally.py out.pkl` (needs event_study output) |
| ml_study.py | Gradient boosting (FreqAI style) ranking vs momentum and reversal baselines | `uv run --group research python research/ml_study.py prefix` |
| ml_prep.py → ml_study2.py | Tuned LightGBM, rank and "big rise" targets, sector and market features | `... research/ml_prep.py D.pkl`, then `... research/ml_study2.py D.pkl` |
| ml_bigrise.py → ml_diag.py | Is the "big rise" model just picking volatile stocks? | `... research/ml_bigrise.py D.pkl P.pkl`, then `... research/ml_diag.py P.pkl` |
| grid_study.py | Long-only ETF grid bot vs buy-and-hold, tuned in-sample, scored out of sample | `uv run python research/grid_study.py` |
| insider_study.py | Does insider cluster buying (SEC Form 4, >= 2 insiders, >= $100k, 30 days) beat SPY from the filing date? Result: [docs/insider-buying.md](../docs/insider-buying.md) | `uv run python research/insider_study.py OUT_DIR [--refresh]` (needs `SEC_USER_AGENT` with a contact email in `.env` for the first download; `--refresh` backfills 21 years of prices once) |
| analyst_fetch.py → analyst_study.py | Do analyst upgrades/downgrades/initiations/target changes (Yahoo `upgrades_downgrades`) or "star" firms predict excess returns? No edge ([docs/analyst-ratings.md](../docs/analyst-ratings.md)) | `uv run python research/analyst_fetch.py all` (once, ~25 min, cached), then `uv run python research/analyst_study.py outdir` |
| optimizer_rerun.py → optimizer_rerun_analyze.py | Phase 4 optimizer re-run for the 7 daily bots after Phase 0: full grids with robustness maps, samples A/B, halves, 8 years, SPY/60-40. Result: [docs/strategies.md](../docs/strategies.md#optimizer-re-run-after-phase-0-2026-09-15) | `uv run python research/optimizer_rerun.py run <bot> A` (and `B`), then `uv run python research/optimizer_rerun_analyze.py` |
| backfill_8y.py | 8 years of daily bars for the "L" check; run on a database copy (`DATA_DIR=...`) | `DATA_DIR=copy uv run python research/backfill_8y.py`, then `DATA_DIR=copy ... optimizer_rerun.py run <bot> L` |
| smallcap_momentum_study.py | Stage 2 first look, **free and survivorship-biased data**: monthly top-N 12-1 momentum in today's S&P 600+400, S&P 500 and S&P 1500 members, 0.3% costs, market filter, vs the equal-weight universe and real index funds ([docs/smallcap-momentum.md](../docs/smallcap-momentum.md)) | On a database copy with 26 years backfilled and `smallcap_universe.json`: `DATA_DIR=copy uv run python -m research.smallcap_momentum_study` |
| drawdown_study.py | Which ways of cutting drawdown hold up in both halves of 1994–2026: trend rules, bands, ensembles, volatility targeting, drawdown control, bonds in risk-off, multi-asset trend, Nasdaq ([docs/drawdown-study.md](../docs/drawdown-study.md)) | On a database copy with 34 years backfilled: `DATA_DIR=copy uv run python -m research.drawdown_study` |
| leverage_study.py | Timed core on SPY since 1993, what its stop and trail cost, and 2× / 3× leverage (real SSO, QLD, UPRO, TQQQ and synthetic funds back to 1993 / 1999), timed on the index and held ([docs/leverage-study.md](../docs/leverage-study.md)) | On a database copy with 34 years backfilled: `DATA_DIR=copy uv run python -m research.leverage_study` |
| book_study.py | The whole account in one backtest: Phase 1 book at 10/20/30 slots, risk-off block on/off, SPY / 60-40 / regime-timed cores, samples A and B, 5 and 8 years ([docs/portfolio-book.md](../docs/portfolio-book.md)) | On a database copy with 8 years backfilled: `DATA_DIR=copy uv run python -m research.book_study` (`BOOK_ONLY="timed core"` runs a subset) |
| dual_momentum_study.py | Does the dual-momentum rotator beat SPY on Sharpe and drawdown? 288-combination robustness map, 5 and 8 years, walk-forward, SPY / 60-40 on the same dates. No ([docs/dual-momentum.md](../docs/dual-momentum.md)) | On a database copy with EFA, AGG, IEF, ^IRX backfilled: `DATA_DIR=copy uv run python -m research.dual_momentum_study` |
| allocation_study.py | Phase 1 capital allocation of the kept daily bots (exposure, correlations, weighting schemes) | `uv run python research/allocation_study.py '{"xs_momentum": {}, ...}' out.json ['{"xs_momentum": 0.25, ...}']` |

Samples: A = `representative_sample(universe, 80)` (seed 13, the backtest sample), B = 80 other stocks (seed 29).
Universe = today's S&P 500 members (survivorship bias flatters long-horizon results).
