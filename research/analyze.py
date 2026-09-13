import sys, numpy as np, pandas as pd
d = pd.read_pickle(sys.argv[1])
d = d[d.risk.notna() & (d.px >= 10) & (d.adv >= 10e6) & d.x20.notna()].copy()
d["date"] = d.index
d["rb"] = pd.cut(d.risk, [-0.01, 0.3, 0.6, 0.75, 0.9, 1.01], labels=["<.3", ".3-.6", ".6-.75", ".75-.9", ">=.9"])
def stat(g, col):
    by = g.groupby("date")[col].mean()          # one number per date (clustered)
    t = by.mean() / (by.std(ddof=1) / np.sqrt(len(by))) if len(by) > 2 else np.nan
    return pd.Series({"n": len(g), "days": len(by), "mean%": 100 * g[col].mean(), "med%": 100 * g[col].median(),
                      "hit": (g[col] > 0).mean(), "t": t})
def table(g, title, col="x10"):
    print(f"\n== {title} ({col} = excess return over SPY, next open -> close +{col[1:]}d)")
    print(g.groupby("rb", observed=True).apply(lambda x: stat(x, col)).round(3).to_string())
print("rows", len(d), "share risk>=.6:", round((d.risk >= .6).mean(), 3), ">=.75:", round((d.risk >= .75).mean(), 3))
table(d, "ALL stock-days", "x5"); table(d, "ALL stock-days", "x20")
bo = d[d.up & (d["loc"] >= .75) & (d.rvol >= 1.5) & d.above50]
dip = d[d.down & (d["loc"] <= .25) & d.above200]
for col in ("x5", "x10", "x20"):
    table(bo, "BREAKOUT candidates", col)
for col in ("x1", "x5", "x10"):
    table(dip, "DIP candidates", col)
# does risk add anything beyond relative volume?
d["vb"] = pd.cut(d.rvol, [0, 1, 1.5, 3, 5, 1e9], labels=["<1", "1-1.5", "1.5-3", "3-5", ">5"])
print("\n== x10 mean% by rvol bucket x (risk>=.6)")
print(d.groupby(["vb", d.risk >= .6], observed=True).x10.agg(["count", lambda s: round(100 * s.mean(), 3)]).to_string())
print("\n== sample split A/B, breakout candidates x10 by risk>=.6")
print(bo.groupby(["sample", bo.risk >= .6]).x10.agg(["count", lambda s: round(100 * s.mean(), 3)]).to_string())
print("\n== by year, breakout candidates x10 mean% (risk>=.6 vs <.6)")
print(bo.groupby([bo.index.year, bo.risk >= .6]).x10.agg(["count", lambda s: round(100 * s.mean(), 2)]).unstack().to_string())
