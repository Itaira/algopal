"""Long-only geometric grid ("grid bot") on ETFs vs buy-and-hold, daily OHLC, conservative fills.
Capital split into L lots; levels spaced g% apart below the anchor. A lot is bought when the day's low reaches its
level (fill at the level or the open if it gapped below), and sold one level higher (+g%) on a later day. With
trail_up, when every lot is sold and price is above the top level, the grid re-anchors at the close.
Costs: 0.05% slippage per side + $0.005/share (min $1)."""
import itertools, warnings, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
from auto_invest.config import get_settings
from auto_invest.store.repo import Repo
from auto_invest.data.yfinance_provider import YFinanceProvider

ETFS = ["SPY", "QQQ", "IWM", "DIA", "XLK", "XLF", "XLE", "XLV", "GLD", "TLT"]
bars = YFinanceProvider(Repo.from_path(get_settings().db_path)).get_daily(ETFS, years=8)
SLIP, CPS, MINC = 0.0005, 0.005, 1.0

def grid(df, g, L, trail_up, cash0=100_000.0):
    o, h, l, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    lot = cash0 / L
    anchor = c[0]
    levels = anchor * (1 - g) ** np.arange(1, L + 1)          # buy levels below the anchor
    held = {}                                                 # level index -> (qty, cost, day)
    cash, eq, trades, rt = cash0, [], 0, []
    for t in range(1, len(c)):
        # sells first (lots bought on earlier days)
        for i, (q, cost, d) in list(held.items()):
            tgt = levels[i] * (1 + g)
            if d < t and h[t] >= tgt:
                px = max(o[t], tgt) * (1 - SLIP)
                cash += px * q - max(MINC, q * CPS)
                rt.append(px * q - cost - max(MINC, q * CPS)); trades += 1
                del held[i]
        for i, lv in enumerate(levels):
            if i not in held and l[t] <= lv and cash >= lot * 0.5:
                px = min(o[t], lv) * (1 + SLIP)
                q = int(min(lot, cash) // px)
                if q > 0:
                    cost = px * q + max(MINC, q * CPS)
                    cash -= cost; held[i] = (q, cost, t)
        if trail_up and not held and c[t] > anchor * (1 + g):
            anchor = c[t]; levels = anchor * (1 - g) ** np.arange(1, L + 1)
        eq.append(cash + sum(q * c[t] for q, _, _ in held.values()))
    eq = pd.Series(eq, index=df.index[1:])
    return eq, trades, (np.array(rt) > 0).mean() if rt else np.nan

def stats(eq):
    r = eq.pct_change().dropna()
    yrs = len(eq) / 252
    return dict(ret=eq.iloc[-1] / eq.iloc[0] - 1, cagr=(eq.iloc[-1] / eq.iloc[0]) ** (1 / yrs) - 1,
                sharpe=r.mean() / r.std() * np.sqrt(252) if r.std() > 0 else 0, mdd=(eq / eq.cummax() - 1).min())

grid_params = list(itertools.product([0.01, 0.02, 0.03, 0.05], [5, 10, 20], [False, True]))
rows = []
for sym in ETFS:
    df = bars[sym].dropna()
    split = df.index[int(len(df) * 0.62)]                     # ~5 years in-sample, ~3 years out-of-sample
    ins, oos = df[df.index < split], df[df.index >= split]
    best = max(grid_params, key=lambda p: stats(grid(ins, *p)[0])["sharpe"])
    eq_o, n_o, win_o = grid(oos, *best)
    so, bo = stats(eq_o), stats(oos["close"] / oos["close"].iloc[0])
    si = stats(grid(ins, *best)[0]); bi = stats(ins["close"] / ins["close"].iloc[0])
    rows.append(dict(etf=sym, best=f"g={best[0]:.0%} L={best[1]} trail={'y' if best[2] else 'n'}",
                     is_grid_sharpe=round(si["sharpe"], 2), is_bh_sharpe=round(bi["sharpe"], 2),
                     oos_grid_ret=f"{so['ret']:+.1%}", oos_bh_ret=f"{bo['ret']:+.1%}",
                     oos_grid_sharpe=round(so["sharpe"], 2), oos_bh_sharpe=round(bo["sharpe"], 2),
                     oos_grid_mdd=f"{so['mdd']:.1%}", oos_bh_mdd=f"{bo['mdd']:.1%}", oos_trades=n_o))
T = pd.DataFrame(rows)
print("out-of-sample from", split.date(), "\n", T.to_string(index=False))
print("\nmean OOS Sharpe grid vs buy&hold:", T.oos_grid_sharpe.mean().round(2), T.oos_bh_sharpe.mean().round(2))
# fixed, untuned setting on all ETFs over the full period for a no-tuning reference
fx = [(s, stats(grid(bars[s].dropna(), 0.03, 10, True)[0]), stats(bars[s].dropna()["close"] / bars[s].dropna()["close"].iloc[0])) for s in ETFS]
print("\nuntuned g=3% L=10 trail, full 8y: grid Sharpe/ret vs buy&hold")
for s, a, b in fx:
    print(f"{s:4s} grid {a['sharpe']:.2f} {a['ret']:+.0%} mdd {a['mdd']:.0%} | b&h {b['sharpe']:.2f} {b['ret']:+.0%} mdd {b['mdd']:.0%}")
