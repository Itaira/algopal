"""Opening Range Breakout on "stocks in play" (Zarattini, Barbon & Aziz 2024). See docs/research.md section 5.

Rules (long-only, 5-minute bars, one session = one calendar day of the UTC index):
- Opening range (OR) = the first `or_bars` bars of the session (default: the 9:30-9:35 ET candle).
- Skip if the opening candle is a doji (|close-open| < doji_frac * range) or not green.
- RVOL = OR volume today / mean OR volume over the prior `rvol_len` sessions; require >= min_rvol.
- Filters: price >= min_price, daily ATR(atr_len) >= min_atr_pct * price (daily ATR is approximated by
  resampling the 5-minute bars to session OHLC).
- Rank candidates by RVOL, keep the top `top_n` (and at most ctx.max_new).
- Entry: buy-stop at OR high + 0.01; stop = entry - stop_atr_mult * daily ATR (at least 0.2% below entry);
  no target; flat at the close (exit_at_close=True).

Signal timing. Signals are computed on the LAST bar of the DataFrame and executed by the engine on the next
bar. A signal is emitted only when the last bar sits at session position or_bars..entry_window_bars
(0-based; position 0 is the opening bar), i.e. the buy-stop may fill from bar 2 through bar 12 of the
session (9:35-10:30 ET with the defaults). Because the engine keeps a pending buy-stop for one bar only,
the signal is re-emitted on every eligible bar while the breakout level has NOT yet been exceeded since the
opening range; once a bar has traded through the level without us (e.g. no room for new positions) the
setup is considered spent for the day. Held symbols never receive a new signal.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..data.indicators import atr, vwap
from ..risk.stops import initial_stop
from .base import Context, ExitInstruction, PositionView, Signal, Strategy, last_ts
from .registry import register


@register
class ORBStocksInPlay(Strategy):
    key = "orb_stocks_in_play"
    name = "Opening Range Breakout (Stocks in Play)"
    timeframe = "5m"
    default_weight = 0.05  # lowered after the 2026-09 real-data backtest; see docs/strategies.md
    evidence = "moderate"
    doc_ref = "docs/research.md#5-intraday-opening-range-breakout-and-vwap"
    warmup_bars = 78 * 15  # 14 prior sessions for RVOL/ATR plus one spare
    description = ("Buy-stop above the first 5-minute candle of the session for the top-RVOL names, "
                   "0.1 x daily ATR stop, flat at the close.")

    @classmethod
    def default_params(cls) -> dict:
        return dict(or_bars=1, rvol_len=14, top_n=20, min_rvol=1.0, min_price=5.0, min_atr_pct=0.01,
                    stop_atr_mult=0.10, atr_len=14, doji_frac=0.05, entry_window_bars=11, risk_fraction=0.01,
                    min_stop_pct=0.002, vwap_exit_bars=3)

    # ---- helpers ----
    @staticmethod
    def _session_position(df: pd.DataFrame) -> int:
        """0-based position of the last bar within its session (calendar day of the index)."""
        day = df.index.normalize()
        return int((day == day[-1]).sum()) - 1

    def _daily_atr(self, df: pd.DataFrame) -> float:
        """ATR(atr_len) on session OHLC built from the 5-minute bars, using completed sessions only."""
        daily = df.resample("1D").agg({"open": "first", "high": "max", "low": "min", "close": "last",
                                       "volume": "sum"}).dropna(subset=["close"])
        daily = daily.iloc[:-1]  # today is partial
        n = int(self.params["atr_len"])
        if len(daily) < n:
            return float("nan")
        return float(atr(daily, n).iloc[-1])

    def _candidate(self, sym: str, df: pd.DataFrame, ctx: Context) -> Signal | None:
        p = self.params
        or_bars = int(p["or_bars"])
        if not isinstance(df.index, pd.DatetimeIndex) or len(df) < or_bars + 1:
            return None
        pos = self._session_position(df)
        if pos < or_bars or pos > int(p["entry_window_bars"]):
            return None

        day = df.index.normalize()
        today = df[day == day[-1]]
        opening = today.iloc[:or_bars]
        or_high = float(opening["high"].max())
        or_low = float(opening["low"].min())
        o, c = float(opening["open"].iloc[0]), float(opening["close"].iloc[-1])
        rng = or_high - or_low
        if rng <= 0 or abs(c - o) < float(p["doji_frac"]) * rng:
            return None  # doji: no directional information
        if c <= o:
            return None  # v1 is long-only: need a green opening candle

        entry = round(or_high + 0.01, 4)
        # Breakout already traded through without us -> setup spent for today.
        after = today.iloc[or_bars:]
        if len(after) and float(after["high"].max()) >= entry:
            return None

        price = float(df["close"].iloc[-1])
        if price < float(p["min_price"]):
            return None

        # RVOL of the opening range vs the prior rvol_len sessions.
        or_vol = df["volume"].groupby(day).apply(lambda s: s.iloc[:or_bars].sum())
        rvol_len = int(p["rvol_len"])
        if len(or_vol) < rvol_len + 1:
            return None
        base = float(or_vol.iloc[-rvol_len - 1:-1].mean())
        if not base > 0:
            return None
        rvol = float(or_vol.iloc[-1]) / base
        if rvol < float(p["min_rvol"]):
            return None

        d_atr = self._daily_atr(df)
        if not np.isfinite(d_atr) or d_atr < float(p["min_atr_pct"]) * price:
            return None

        stop = initial_stop(entry, d_atr, structure_low=None, k=float(p["stop_atr_mult"]),
                            min_pct=float(p["min_stop_pct"]), max_pct=0.15)
        if stop >= entry:
            return None
        return Signal(self.key, sym, last_ts(df), entry_price=entry, stop=stop, entry_type="stop", target=None,
                      strength=min(1.0, rvol / 3.0), exit_at_close=True,
                      meta={"rvol": rvol, "or_high": or_high, "or_low": or_low, "daily_atr": d_atr,
                            "session_pos": pos})

    # ---- Strategy API ----
    def signals(self, bars: dict[str, pd.DataFrame], ctx: Context) -> list[Signal]:
        cands = []
        for sym, df in bars.items():
            if sym in ctx.held or df is None or len(df) == 0:
                continue
            sig = self._candidate(sym, df, ctx)
            if sig is not None:
                cands.append(sig)
        cands.sort(key=lambda s: -s.meta["rvol"])
        return cands[: max(0, min(int(self.params["top_n"]), int(ctx.max_new)))]

    def manage(self, pos: PositionView, df: pd.DataFrame, ctx: Context) -> ExitInstruction | None:
        """Stop and MOC are handled by the engine. Extra: exit if the close has been below session VWAP for
        `vwap_exit_bars` consecutive bars after having been above it since entry."""
        n = int(self.params.get("vwap_exit_bars", 0))
        if n <= 0 or not isinstance(df.index, pd.DatetimeIndex) or len(df) < n + 1:
            return None
        day = df.index.normalize()
        sess = df[day == day[-1]]
        v = vwap(sess)
        since = sess.index >= pos.opened
        closes, v = sess["close"][since], v[since]
        if len(closes) < n + 1:
            return None
        below = (closes < v).to_numpy()
        if below[-n:].all() and (~below[:-n]).any():
            return ExitInstruction("vwap_loss", exit=True)
        return None
