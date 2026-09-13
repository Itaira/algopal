import sys, numpy as np, pandas as pd
P = pd.read_pickle(sys.argv[1]); y = "y20"
P["dec_ml"] = P.groupby("date")["p"].transform(lambda s: pd.qcut(s.rank(method="first"), 10, labels=False))
P["dec_vol"] = P.groupby("date")["vol20"].transform(lambda s: pd.qcut(s.rank(method="first"), 10, labels=False))
P["dec_mom"] = P.groupby("date")["mom12_1"].transform(lambda s: pd.qcut(s.rank(method="first"), 10, labels=False))
P["big"] = P.groupby("date")[y].transform(lambda s: s >= s.quantile(0.9))
P["crash"] = P.groupby("date")[y].transform(lambda s: s <= s.quantile(0.1))
rows = []
for smp in ("A", "B"):
    g = P[P["sample"] == smp]
    for name, col in (("LightGBM big-rise", "dec_ml"), ("highest volatility", "dec_vol"), ("12-1 momentum", "dec_mom")):
        t = g[g[col] == 9]
        rows.append(dict(sample=smp, picks=name, big_rise=round(t.big.mean(), 3), big_fall=round(t.crash.mean(), 3),
                         mean_excess_20d=round(100 * t[y].mean(), 2), median=round(100 * t[y].median(), 2)))
    # within the most volatile 30%, does the model still separate winners from losers?
    hv = g[g.dec_vol >= 7].copy()
    hv["q"] = hv.groupby("date")["p"].transform(lambda s: pd.qcut(s.rank(method="first"), 3, labels=False))
    print(smp, "within high-volatility stocks, 20d excess by model tercile:",
          hv.groupby("q")[y].mean().mul(100).round(2).tolist())
print(pd.DataFrame(rows).to_string(index=False))
# monthly long-only portfolio: top 10 by model, held 20 days, 0.1% cost per side, vs top 10 by volatility and SPY-relative
for smp in ("A", "B"):
    g = P[P["sample"] == smp]
    dates = sorted(g.date.unique())[::20]
    out = {}
    for name, col in (("model", "p"), ("volatility", "vol20"), ("momentum", "mom12_1")):
        r = [g[g.date == d].nlargest(10, col)[y].mean() - 0.002 for d in dates]
        r = np.array(r)
        out[name] = f"excess/period {100*r.mean():+.2f}% (t {r.mean()/(r.std()/np.sqrt(len(r))):.2f}, {len(r)} periods, hit {np.mean(r>0):.0%})"
    print(smp, out)
