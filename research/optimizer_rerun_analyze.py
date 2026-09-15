"""Verdicts from research/optimizer_rerun.py runs (see that file for the method).

    uv run python research/optimizer_rerun_analyze.py [bot ...]

For each bot and each objective (Sharpe above T-bills, Calmar), on sample A only:
1. dashboard thorough mode: `optimize.recommend` on the 24 candidates the dashboard would test (seed 7, baseline =
   defaults; for xs_momentum also the saved live settings as baseline);
2. the same rule on the full grid;
3. robust pick: among candidates that pass the dashboard gate (20+ in-sample trades, positive Sharpe in-sample and
   out of sample, out-of-sample objective >= the default's) AND have a positive Sharpe in both calendar halves of the
   active period AND at least half of whose grid neighbours pass the same gate, the best in-sample objective
   averaged over the candidate and its neighbours (a smoothed surface, not the single peak).
Checks: sample B (full period and both halves), SPY and 60/40 on the same dates, rank agreement between A and B over
the grid (Spearman), and how many neighbours hold up.
Writes reports/optimizer_rerun/summary.json and prints markdown tables.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from auto_invest.backtest import optimize

OUT = Path("reports/optimizer_rerun")
BOTS = ["regime_etf", "xs_momentum", "rsi2_reversion", "donchian_breakout", "earnings_gap", "ttm_squeeze",
        "candle_confluence"]


def pkey(p: dict) -> str:
    return json.dumps(p, sort_keys=True)


def load(key: str, sample: str) -> dict | None:
    f = OUT / f"{key}__{sample}.json"
    return json.loads(f.read_text()) if f.exists() else None


def neighbours(p: dict, grid: dict) -> list[dict]:
    out = []
    for n, vals in grid.items():
        if p[n] not in vals:
            continue
        i = vals.index(p[n])
        for j in (i - 1, i + 1):
            if 0 <= j < len(vals):
                out.append(dict(p, **{n: vals[j]}))
    return out


def gate(r: dict, base_oos: float, obj: str) -> bool:
    """The dashboard optimizer's rule (optimize.recommend) for one row."""
    return (not r.get("error") and r["is"]["trades"] >= optimize.MIN_IS_TRADES and (r["is"]["sharpe"] or 0) > 0
            and (r["oos"]["sharpe"] or 0) > 0 and optimize._obj(r["oos"], obj) >= base_oos)


def halves_ok(r: dict) -> bool:
    return (r["h1"]["sharpe"] or 0) > 0 and (r["h2"]["sharpe"] or 0) > 0


def spearman(a: list[float], b: list[float]) -> float | None:
    if len(a) < 4:
        return None
    return float(pd.Series(a).rank().corr(pd.Series(b).rank()))


def analyze(key: str) -> dict:
    A, B = load(key, "A"), load(key, "B")
    grid = A["grid"]
    rows = {pkey(r["params"]): r for r in A["rows"] if not r.get("error")}
    rowsB = {pkey(r["params"]): r for r in B["rows"] if not r.get("error")} if B else {}
    default = A["default"]
    base = rows[pkey(default)]
    res: dict = dict(key=key, combos=len(rows), combos_B=len(rowsB), start=A["start"], split=A["split"], mid=A["mid"],
                     end=A["end"], default=default, live=A.get("live"), benchmarks=A["benchmarks"],
                     benchmarks_B=B["benchmarks"] if B else None, objectives={})
    # A vs B agreement over the whole grid
    common = [k for k in rows if k in rowsB]
    res["spearman_AB_full_sharpe"] = spearman([rows[k]["full"]["sharpe"] for k in common],
                                              [rowsB[k]["full"]["sharpe"] for k in common])
    res["spearman_is_oos_A"] = spearman([rows[k]["is"]["sharpe"] or 0 for k in rows],
                                        [rows[k]["oos"]["sharpe"] or 0 for k in rows])
    res["share_positive_A"] = float(np.mean([(r["full"]["sharpe"] or 0) > 0 for r in rows.values()]))
    res["share_positive_B"] = float(np.mean([(r["full"]["sharpe"] or 0) > 0 for r in rowsB.values()])) if rowsB else None
    res["grid_full_sharpe_A"] = dict(min=min(r["full"]["sharpe"] for r in rows.values()),
                                     median=float(np.median([r["full"]["sharpe"] for r in rows.values()])),
                                     max=max(r["full"]["sharpe"] for r in rows.values()))
    if rowsB:
        res["grid_full_sharpe_B"] = dict(min=min(r["full"]["sharpe"] for r in rowsB.values()),
                                         median=float(np.median([r["full"]["sharpe"] for r in rowsB.values()])),
                                         max=max(r["full"]["sharpe"] for r in rowsB.values()))

    # demotion check (not a selection rule): settings with a positive Sharpe above T-bills on A and B, full and halves
    res["n_positive_everywhere"] = sum(
        1 for k, r in rows.items() if k in rowsB and all((x["full"]["sharpe"] or 0) > 0 and halves_ok(x)
                                                         for x in (r, rowsB[k])))
    # robustness map in one line per parameter: median full-period Sharpe over all other combinations, per value
    res["marginals"] = {}
    for n, vals in grid.items():
        res["marginals"][n] = {}
        for v in vals:
            a_ = [r["full"]["sharpe"] for r in rows.values() if r["params"][n] == v]
            b_ = [r["full"]["sharpe"] for r in rowsB.values() if r["params"][n] == v]
            res["marginals"][n][str(v)] = dict(A=float(np.median(a_)) if a_ else None,
                                               B=float(np.median(b_)) if b_ else None)
    for smp, doc in (("A", A), ("B", B), ("L", load(key, "L"))):
        if doc:
            doc_bench = active_bench(key, smp, doc)
            (res.setdefault("benchmarks_active", {}))[smp] = doc_bench
    L = load(key, "L")
    if L:
        res["rows_L"] = {pkey(r["params"]): _brief(r) for r in L["rows"] if not r.get("error")}
        res["benchmarks_L"] = L["benchmarks"]
        res["L_window"] = [L["start"], L["mid"], L["end"]]
        rl = res["rows_L"]
        res["marginals_L"] = {n: {str(v): float(np.median([x["sharpe"] for k, x in rl.items()
                                                            if json.loads(k)[n] == v])) for v in vals}
                              for n, vals in grid.items()}

    baselines = [("default", default)]
    if A.get("live"):
        baselines.append(("live", dict(default, **A["live"])))
    for obj in ("sharpe", "calmar"):
        o: dict = {}
        for bname, bp in baselines:
            b_row = rows[pkey(bp)]
            # 1. dashboard thorough mode (24 candidates, seed 7), baseline first
            th = [dict(bp, **c) for c in optimize.candidates(key, bp, optimize.MODES["thorough"]["cap"])]
            missing = [c for c in th if pkey(c) not in rows]
            assert not missing, f"thorough candidates outside the grid: {missing[:3]}"
            th_rows = [rows[pkey(c)] for c in th]
            i, why = optimize.recommend(th_rows, obj)
            o[f"thorough_{bname}"] = dict(n=len(th_rows), pick=th_rows[i]["params"] if i is not None else None,
                                          reason=why)
            # 2. same rule on the full grid
            allk = [pkey(bp)] + [k for k in rows if k != pkey(bp)]
            all_rows = [rows[k] for k in allk]
            i, why = optimize.recommend(all_rows, obj)
            o[f"fullgrid_{bname}"] = dict(n=len(all_rows), pick=all_rows[i]["params"] if i is not None else None,
                                          reason=why)
        # 3. robust pick (baseline = defaults)
        base_oos = optimize._obj(base["oos"], obj)
        scored = []
        for k, r in rows.items():
            p = json.loads(k)
            nb = [rows[pkey(q)] for q in neighbours(p, grid) if pkey(q) in rows]
            nb_pass = [gate(q, base_oos, obj) and halves_ok(q) for q in nb]
            smooth = float(np.mean([optimize._obj(x["is"], obj) for x in [r, *nb]]))
            smooth_full = float(np.mean([x["full"]["sharpe"] for x in [r, *nb]]))
            ok = gate(r, base_oos, obj) and halves_ok(r) and (np.mean(nb_pass) >= 0.5 if nb else False)
            scored.append(dict(params=p, ok=bool(ok), smooth_is=smooth, smooth_full_sharpe=smooth_full,
                               nb=len(nb), nb_pass=int(sum(nb_pass)),
                               nb_full_sharpe_min=min((x["full"]["sharpe"] for x in nb), default=None)))
        ok = [s for s in scored if s["ok"]]
        pick = max(ok, key=lambda s: s["smooth_is"]) if ok else None
        o["robust_pick"] = pick
        o["robust_candidates"] = len(ok)
        res["objectives"][obj] = o
    res["rows"] = {}
    wanted = {pkey(default)}
    if A.get("live"):
        wanted.add(pkey(dict(default, **A["live"])))
    for obj in ("sharpe", "calmar"):
        o = res["objectives"][obj]
        for k in ("robust_pick",):
            if o[k]:
                wanted.add(pkey(o[k]["params"]))
        for k, v in o.items():
            if isinstance(v, dict) and v.get("pick"):
                wanted.add(pkey(v["pick"]))
    for k in wanted:
        r = rows[k]
        rb = rowsB.get(k)
        p = json.loads(k)
        nb = [rows[pkey(q)] for q in neighbours(p, grid) if pkey(q) in rows]
        res["rows"][k] = dict(params=p, A=_brief(r), B=_brief(rb) if rb else None,
                              nb_full_sharpe=[round(x["full"]["sharpe"], 2) for x in nb],
                              nbB_full_sharpe=[round(rowsB[pkey(q)]["full"]["sharpe"], 2)
                                               for q in neighbours(p, grid) if pkey(q) in rowsB] if rowsB else None)
    return res


def active_bench(key: str, smp: str, doc: dict) -> dict:
    """SPY and 60/40 over the active period only (after the warm-up year, when the bot can trade)."""
    import pickle

    from auto_invest.backtest import benchmark
    from auto_invest.config import get_settings
    from auto_invest.store.repo import Repo
    from research.optimizer_rerun import PinnedProvider

    curves = pickle.loads((OUT / f"{key}__{smp}.pkl").read_bytes())
    eq, rf = curves[pkey(doc["default"])] if pkey(doc["default"]) in curves else next(iter(curves.values()))
    lo = pd.Timestamp(doc["start"], tz="UTC")
    prev = eq.index[eq.index < lo]
    idx = prev[-1:].append(eq.index[eq.index >= lo])
    bars = PinnedProvider(Repo.from_path(get_settings().db_path)).get_daily(["SPY", "AGG"], years=10)
    out = {"spy": benchmark.summary(benchmark.buy_and_hold(bars["SPY"]["close"], idx, 1e5), rf=rf),
           "sixty_forty": benchmark.summary(benchmark.sixty_forty(bars["SPY"]["close"], bars["AGG"]["close"], idx, 1e5),
                                            rf=rf)}
    return out


def _brief(r: dict) -> dict:
    f = r["full"]
    return dict(act_sharpe=r["active"]["sharpe"], act_ret=r["active"]["ret"], act_dd=r["active"]["max_dd"],
                act_calmar=r["active"]["calmar"],
                sharpe=f["sharpe"], ret=f["ret"], ex_interest=f["ex_interest"], max_dd=f["max_dd"], calmar=f["calmar"],
                trades=f["trades"], pf=f["pf"], is_sharpe=r["is"]["sharpe"], oos_sharpe=r["oos"]["sharpe"],
                is_calmar=r["is"]["calmar"], oos_calmar=r["oos"]["calmar"], is_trades=r["is"]["trades"],
                h1_sharpe=r["h1"]["sharpe"], h2_sharpe=r["h2"]["sharpe"], h1_ret=r["h1"]["ret"], h2_ret=r["h2"]["ret"],
                oos_ret=r["oos"]["ret"])


def fmt(x, pct=False, nd=2):
    if x is None:
        return "n/a"
    return f"{x:+.1%}" if pct else f"{x:.{nd}f}"


def report(res: dict) -> None:
    print(f"\n## {res['key']}  ({res['combos']} combos on A, {res['combos_B']} on B; active {res['start']}..{res['end']}, "
          f"split {res['split']}, mid {res['mid']})")
    spb = res["share_positive_B"]
    print(f"grid full Sharpe A: {res['grid_full_sharpe_A']}; B: {res.get('grid_full_sharpe_B')}; "
          f"share >0 A {res['share_positive_A']:.0%} B {'n/a' if spb is None else f'{spb:.0%}'}; "
          f"Spearman A~B {fmt(res['spearman_AB_full_sharpe'])}, IS~OOS {fmt(res['spearman_is_oos_A'])}; "
          f"positive on A and B, full and both halves: {res['n_positive_everywhere']}/{res['combos']}")
    ba = res.get("benchmarks_active", {}).get("A")
    if ba:
        print(f"active-period benchmarks (A dates): SPY Sharpe {ba['spy']['sharpe']:.2f} ret {ba['spy']['total_return']:+.1%}; "
              f"60/40 Sharpe {ba['sixty_forty']['sharpe']:.2f} ret {ba['sixty_forty']['total_return']:+.1%}")
    for obj, o in res["objectives"].items():
        print(f"  [{obj}]")
        for k, v in o.items():
            if k == "robust_pick":
                print(f"    robust pick ({o['robust_candidates']} pass): "
                      f"{v['params'] if v else None} {({kk: vv for kk, vv in v.items() if kk != 'params'}) if v else ''}")
            elif isinstance(v, dict):
                print(f"    {k} (n={v['n']}): {v['pick']}  -- {v['reason'][:110]}")
    for n, m in res["marginals"].items():
        print(f"  marginal {n}: " + ", ".join(f"{v}: A {fmt(x['A'])} B {fmt(x['B'])}" for v, x in m.items())
              + (f"  | L: " + ", ".join(f"{v}: {fmt(x)}" for v, x in res["marginals_L"][n].items())
                 if res.get("marginals_L") else ""))
    print("  | setting | A Sharpe | A ret | A ex-int | A DD | IS/OOS Sharpe | A H1/H2 Sharpe | B Sharpe | B ret | B H1/H2 | "
          "neighbours A | neighbours B |  (then A active Sharpe/ret, B active Sharpe/ret)")
    for k, r in res["rows"].items():
        a, b = r["A"], r["B"]
        print(f"  | {r['params']} | {fmt(a['sharpe'])} | {fmt(a['ret'], True)} | {fmt(a['ex_interest'], True)} | "
              f"{fmt(a['max_dd'], True)} | {fmt(a['is_sharpe'])}/{fmt(a['oos_sharpe'])} | "
              f"{fmt(a['h1_sharpe'])}/{fmt(a['h2_sharpe'])} | "
              f"{fmt(b['sharpe']) if b else 'n/a'} | {fmt(b['ret'], True) if b else 'n/a'} | "
              f"{(fmt(b['h1_sharpe']) + '/' + fmt(b['h2_sharpe'])) if b else 'n/a'} | {r['nb_full_sharpe']} | "
              f"{r['nbB_full_sharpe']} | act A {fmt(a['act_sharpe'])} {fmt(a['act_ret'], True)}"
              + (f" B {fmt(b['act_sharpe'])} {fmt(b['act_ret'], True)}" if b else ""))


def main(keys: list[str] | None = None) -> None:
    keys = keys or [k for k in BOTS if (OUT / f"{k}__A.json").exists()]
    out = {}
    for k in keys:
        out[k] = analyze(k)
        report(out[k])
    (OUT / "summary.json").write_text(json.dumps(out, default=str, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:] or None)
