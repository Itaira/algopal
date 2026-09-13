"""FreqAI-style walk-forward ML test: can gradient boosting on price/volume features rank stocks by their next
5 or 20 days' excess return? Train on sample A up to year Y-1 (purged by the horizon), test on year Y for sample A
(unseen time) and sample B (unseen time AND unseen stocks). Baselines: 12-1 momentum and 5-day reversal ranks."""
import sys, warnings, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
from sklearn.ensemble import HistGradientBoostingRegressor
from auto_invest.config import get_settings
from auto_invest.store.repo import Repo
from auto_invest.data.yfinance_provider import YFinanceProvider
from auto_invest.data.universe import load_universe, representative_sample

s = get_settings()
uni = [u["symbol"] for u in load_universe(s.data_dir)]
A = representative_sample(uni, 80); B = representative_sample([x for x in uni if x not in A], 80, seed=29)
bars = YFinanceProvider(Repo.from_path(s.db_path)).get_daily(sorted(set(A) | set(B) | {"SPY"}), years=8)
spy = bars["SPY"]

def feats(df):
    o, h, l, c, v = (df[k].astype(float) for k in ("open", "high", "low", "close", "volume"))
    r = np.log(c).diff()
    pc = c.shift(1)
    tr = pd.concat([h - l, (h - pc).abs(), (l - pc).abs()], axis=1).max(axis=1)
    atr = tr.rolling(14).mean()
    def rsi(n):
        d = c.diff(); up = d.clip(lower=0).ewm(alpha=1 / n).mean(); dn = (-d.clip(upper=0)).ewm(alpha=1 / n).mean()
        return 100 - 100 / (1 + up / dn)
    f = pd.DataFrame(index=df.index)
    for n in (1, 5, 21, 63, 126):
        f[f"ret{n}"] = c / c.shift(n) - 1
    f["mom12_1"] = c.shift(21) / c.shift(252) - 1
    f["vol20"] = r.rolling(20).std(); f["vol60"] = r.rolling(60).std()
    f["volratio"] = f.vol20 / f.vol60
    f["atrp"] = atr / c
    f["rsi2"] = rsi(2); f["rsi14"] = rsi(14)
    for n in (20, 50, 200):
        f[f"dsma{n}"] = (c - c.rolling(n).mean()) / atr
    f["hi52"] = c / c.rolling(252).max() - 1
    f["lo52"] = c / c.rolling(252).min() - 1
    f["rvol5"] = v.rolling(5).mean() / v.rolling(60).mean()
    f["rvol1"] = v / v.shift(1).rolling(20).mean()
    f["gap"] = (o - pc) / atr
    f["cloc"] = ((c - l) / (h - l)).where(h > l, 0.5)
    f["adv"] = np.log((c * v).rolling(20).mean())
    # labels: next open -> close t+h, minus SPY over the same days
    so, sc = spy["open"].reindex(df.index), spy["close"].reindex(df.index)
    for hh in (5, 20):
        f[f"y{hh}"] = (c.shift(-hh) / o.shift(-1) - 1) - (sc.shift(-hh) / so.shift(-1) - 1)
    f["px"] = c
    return f

frames = []
for sym in A + B:
    df = bars.get(sym)
    if df is None or len(df) < 400:
        continue
    f = feats(df.dropna()); f["sym"] = sym; f["sample"] = "A" if sym in A else "B"
    frames.append(f)
D = pd.concat(frames).dropna(subset=["mom12_1", "dsma200", "hi52"])
D = D[(D.px >= 10) & (D.adv >= np.log(10e6))]
D["date"] = D.index
FEATS = [c for c in D.columns if c not in ("y5", "y20", "px", "sym", "sample", "date")]
# cross-sectional rank-normalisation per date (removes market-wide level shifts, as factor models do)
R = D.groupby("date")[FEATS].rank(pct=True)
R.columns = FEATS
D[FEATS] = R.values
print("rows", len(D), "stocks", D.sym.nunique(), "features", len(FEATS), flush=True)

def ic_stats(df, col, y):
    daily = df.groupby("date").apply(lambda g: g[col].corr(g[y], method="spearman") if len(g) > 10 else np.nan).dropna()
    # overlapping labels: use non-overlapping dates (every h-th day) for the t-stat
    h = int(y[1:])
    nov = daily.iloc[::h]
    return daily.mean(), nov.mean() / (nov.std(ddof=1) / np.sqrt(len(nov))), len(nov)

def spread(df, col, y):
    q = df.groupby("date")[col].transform(lambda s: pd.qcut(s.rank(method="first"), 10, labels=False))
    top, bot = df[q == 9][y].mean(), df[q == 0][y].mean()
    return 100 * top, 100 * bot

out = []
for H in (5, 20):
    y = f"y{H}"
    preds = []
    for Y in range(2021, 2027):
        y0 = pd.Timestamp(f"{Y}-01-01", tz=D.index.tz)
        tr = D[(D.date < y0 - pd.Timedelta(days=int(H * 1.6) + 3)) & (D["sample"] == "A")].dropna(subset=[y])
        te = D[(D.date >= y0) & (D.date < y0 + pd.Timedelta(days=366))].dropna(subset=[y]).copy()
        if len(tr) < 20000 or te.empty:
            continue
        # label ranked cross-sectionally too (predict relative, not absolute, return)
        ytr = tr.groupby("date")[y].rank(pct=True)
        m = HistGradientBoostingRegressor(max_iter=200, learning_rate=0.05, max_leaf_nodes=31, min_samples_leaf=500,
                                          l2_regularization=1.0, random_state=0)
        m.fit(tr[FEATS], ytr)
        te["pred"] = m.predict(te[FEATS])
        te["base_mom"] = te["mom12_1"]
        te["base_rev"] = 1 - te["ret5"]
        te["year"] = Y
        preds.append(te)
    P = pd.concat(preds)
    for smp in ("A", "B"):
        g = P[P["sample"] == smp]
        for col, name in (("pred", "ML (gradient boosting)"), ("base_mom", "12-1 momentum"), ("base_rev", "5-day reversal")):
            ic, t, n = ic_stats(g, col, y)
            top, bot = spread(g, col, y)
            out.append(dict(horizon=H, sample=smp, model=name, rank_ic=round(ic, 4), t=round(t, 2), n_periods=n,
                            top_decile=round(top, 2), bottom_decile=round(bot, 2)))
        yr = g.groupby("year").apply(lambda z: z["pred"].corr(z[y], method="spearman")).round(3).to_dict()
        print(f"H={H} sample {smp} ML IC by test year: {yr}", flush=True)
    P.to_pickle(sys.argv[1] + f"_h{H}.pkl")
print(pd.DataFrame(out).to_string(index=False))
