import sys, numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")
d = pd.read_pickle(sys.argv[1])
d = d[d.risk.notna() & (d.px >= 10) & (d.adv >= 10e6) & d.x20.notna()].copy()
d["date"] = d.index
def ct(g, col):
    by = g.groupby("date")[col].mean()
    return by.mean() / (by.std(ddof=1) / np.sqrt(len(by)))
print("== H2 volatility: mean |r5| % and |r20| % by risk bucket, per sample")
d["rb"] = pd.cut(d.risk, [-0.01, 0.3, 0.6, 0.75, 1.01], labels=["<.3", ".3-.6", ".6-.75", ">=.75"])
print(d.groupby(["sample", "rb"], observed=True).agg(n=("r5", "size"), abs5=("r5", lambda s: 100 * s.abs().mean()),
      abs20=("r20", lambda s: 100 * s.abs().mean())).round(2).to_string())
# control for rvol: does risk predict vol beyond today's rvol and range?
d["vb"] = pd.cut(d.rvol, [0, 1, 1.5, 3, 1e9], labels=["<1", "1-1.5", "1.5-3", ">3"])
print("\n|r20| % by rvol bucket x risk>=.6 (sample B)")
b = d[d["sample"] == "B"]
print(b.groupby(["vb", b.risk >= .6], observed=True).r20.agg(lambda s: round(100 * s.abs().mean(), 2)).unstack().to_string())

print("\n== H3 market-wide anomaly breadth -> SPY forward return")
day = d.groupby("date").agg(share75=("risk", lambda s: (s >= .75).mean()), share6=("risk", lambda s: (s >= .6).mean()),
                            n=("risk", "size"))
spy = (d.r5 - d.x5).groupby(d.date).first().rename("spy5").to_frame()
spy["spy20"] = (d.r20 - d.x20).groupby(d.date).first()
day = day.join(spy)
day["q"] = pd.qcut(day.share6, 5, labels=False, duplicates="drop")
print(day.groupby("q").agg(days=("n", "size"), share6=("share6", "mean"), spy5=("spy5", lambda s: 100 * s.mean()),
                           spy20=("spy20", lambda s: 100 * s.mean()), spy20_hit=("spy20", lambda s: (s > 0).mean())).round(3).to_string())
day["hi"] = day.share75 >= day.share75.quantile(.9)
print("top-decile share>=.75 days:", day.hi.sum(), " spy20 mean% hi/else:",
      round(100 * day[day.hi].spy20.mean(), 2), round(100 * day[~day.hi].spy20.mean(), 2))
print("by half:", day.groupby([day.index < day.index[len(day)//2], "hi"]).spy20.agg(lambda s: round(100*s.mean(),2)).to_string())

print("\n== H1 orderly breakout (risk<.3) vs anomalous, per sample, x10 and x20 mean% (clustered t)")
bo = d[d.up & (d["loc"] >= .75) & (d.rvol >= 1.5) & d.above50]
for smp in ("A", "B"):
    g = bo[bo["sample"] == smp]
    for lab, m in (("risk<.3", g.risk < .3), ("risk>=.3", g.risk >= .3), ("all", g.risk >= -1)):
        x = g[m]
        print(smp, lab, len(x), "x10", round(100 * x.x10.mean(), 3), "t", round(ct(x, "x10"), 2), "x20", round(100 * x.x20.mean(), 3), "t", round(ct(x, "x20"), 2))

print("\n== H4 dip with risk>=.75, per sample")
dip = d[d.down & (d["loc"] <= .25) & d.above200]
for smp in ("A", "B"):
    g = dip[dip["sample"] == smp]
    for lab, m in (("risk>=.75", g.risk >= .75), ("risk<.75", g.risk < .75)):
        x = g[m]
        print(smp, lab, len(x), *[f"{c} {100 * x[c].mean():.3f} (t {ct(x, c):.2f})" for c in ("x1", "x5", "x10")])
