import itertools, sys, warnings, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
import lightgbm as lgb

D = pd.read_pickle(sys.argv[1]); FEATS = D.attrs["FEATS"]
GRID = [dict(num_leaves=nl, min_child_samples=mc, n_estimators=ne, learning_rate=0.03, subsample=0.7,
             subsample_freq=1, colsample_bytree=0.7, reg_lambda=1.0, verbose=-1, random_state=0, n_jobs=6)
        for nl, mc, ne in itertools.product([15, 63], [300, 2000], [200, 600])]

def daily_ic(df, col, y):
    return df.groupby("date").apply(lambda g: g[col].corr(g[y], method="spearman") if len(g) > 10 else np.nan).dropna()

def purge(df, before, H):
    return df[df.date < before - pd.Timedelta(days=int(H * 1.6) + 3)]

res, hits = [], []
for H, kind in ((20, "bigrise"),):
    y = f"y{H}"
    preds = []
    for Y in range(2021, 2027):
        tz = D.index.tz
        y0, yv = pd.Timestamp(f"{Y}-01-01", tz=tz), pd.Timestamp(f"{Y-1}-01-01", tz=tz)
        A = D[(D["sample"] == "A")].dropna(subset=[y])
        tr_in, val = purge(A, yv, H), A[(A.date >= yv) & (A.date < y0 - pd.Timedelta(days=int(H * 1.6) + 3))]
        if kind == "rank":
            lab = lambda d: d.groupby("date")[y].rank(pct=True)
            Model = lgb.LGBMRegressor
        else:
            lab = lambda d: (d.groupby("date")[y].rank(pct=True) >= 0.9).astype(int)
            Model = lgb.LGBMClassifier
        best, best_ic = None, -9
        for g in GRID:                                   # tune on the validation year only
            m = Model(**g).fit(tr_in[FEATS], lab(tr_in))
            v = val.copy()
            v["p"] = m.predict_proba(v[FEATS])[:, 1] if kind == "bigrise" else m.predict(v[FEATS])
            ic = daily_ic(v, "p", y).mean()
            if ic > best_ic:
                best, best_ic = g, ic
        tr = purge(A, y0, H)
        m = Model(**best).fit(tr[FEATS], lab(tr))
        te = D[(D.date >= y0) & (D.date < y0 + pd.Timedelta(days=366))].dropna(subset=[y]).copy()
        te["p"] = m.predict_proba(te[FEATS])[:, 1] if kind == "bigrise" else m.predict(te[FEATS])
        te["Y"] = Y
        preds.append(te)
        print(f"{kind} H={H} {Y}: val IC {best_ic:.3f} with leaves={best['num_leaves']} min_child={best['min_child_samples']} trees={best['n_estimators']}", flush=True)
    P = pd.concat(preds)
    P.to_pickle(sys.argv[2])
    for smp in ("A", "B"):
        g = P[P["sample"] == smp]
        ic = daily_ic(g, "p", y)
        nov = ic.iloc[::H]
        q = g.groupby("date")["p"].transform(lambda s: pd.qcut(s.rank(method="first"), 10, labels=False))
        big = g.groupby("date")[y].transform(lambda s: s >= s.quantile(0.9))
        res.append(dict(target=kind, H=H, sample=smp, ic=round(ic.mean(), 4), t=round(nov.mean() / (nov.std() / np.sqrt(len(nov))), 2),
                        top_decile=round(100 * g[q == 9][y].mean(), 2), bottom_decile=round(100 * g[q == 0][y].mean(), 2),
                        top_hit_bigrise=round(big[q == 9].mean(), 3),
                        ic_by_year=g.groupby("Y").apply(lambda z: round(z["p"].corr(z[y], method="spearman"), 3)).tolist()))
print(pd.DataFrame(res).to_string(index=False))
print("big-rise base rate is 0.10; top_hit_bigrise = share of the model's top decile that became a top-10% mover")
