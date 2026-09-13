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
U = load_universe(s.data_dir)
SECTOR = {u["symbol"]: u.get("sector", "") for u in U}
uni = [u["symbol"] for u in U]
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
D["sector"] = D.sym.map(SECTOR)
# sector-relative momentum and reversal (raw, before ranking)
for c in ("ret5", "ret21", "ret63"):
    D[c + "_sec"] = D[c] - D.groupby(["date", "sector"])[c].transform("median")
# market context (same for every stock on a date; kept raw, not ranked)
sp = spy["close"].astype(float)
mkt = pd.DataFrame({"m_ret21": sp / sp.shift(21) - 1, "m_vol20": np.log(sp).diff().rolling(20).std(),
                    "m_above200": (sp > sp.rolling(200).mean()).astype(float)})
D = D.join(mkt, how="left")
MKT = list(mkt.columns)
FEATS = [c for c in D.columns if c not in ("y5", "y20", "px", "sym", "sample", "date", "sector") + tuple(MKT)]
# cross-sectional rank-normalisation per date (removes market-wide level shifts, as factor models do)
R = D.groupby("date")[FEATS].rank(pct=True)
R.columns = FEATS
D[FEATS] = R.values
D.attrs["FEATS"] = FEATS + MKT
D.to_pickle(sys.argv[1])
print("rows", len(D), "stocks", D.sym.nunique(), "features", len(FEATS) + len(MKT), flush=True)

