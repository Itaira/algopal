"""Opening Range Breakout v2 on "stocks in play", 1-minute bars (Zarattini, Barbon & Aziz 2024).
See docs/research-intraday.md sections 3, 7 and 10.

Rules (long-only, one session = one ET calendar day of the UTC index):
- Opening range (OR) = the first `or_minutes` minutes of the session (09:30-09:35 ET by default). The OR is
  treated as one candle: open of the first bar, close of the last OR bar, high/low over the range.
- Skip if that candle is not up (close <= open) or is a doji (|close-open| < doji_frac * range).
- RVOL = OR volume today / mean OR volume over the prior `rvol_lookback` sessions; require >= min_rvol.
- Liquidity filters: last close >= min_price; daily ATR(14) (from session OHLC of completed sessions, in
  dollars) >= min_atr.
- Rank candidates by RVOL, keep the top `top_n` (and at most ctx.max_new).
- Entry: buy-stop at OR high + 0.01. Default stop_mode is "or_low" (the 2026-09 5-minute backtest showed the
  paper's 0.10xATR stop is hit by noise on coarse bars: 11% win rate vs 41% with the OR-low stop).
  Stop: `stop_mode="atr_frac"` -> entry - stop_atr_mult * daily ATR
  (paper: 10% of ATR14); `stop_mode="or_low"` -> OR low - 0.01. Either way the stop is forced to be at
  least min_stop_pct below the entry. No target; flat at the close (exit_at_close=True). The fast-exit
  fields (partial_at_r, breakeven_at_r, trail_atr_k) are OFF by default per research section 7 (no credible
  evidence that scaled exits improve expectancy) and can be switched on via params.

Signal timing and re-emission. Signals are computed on the LAST bar of the DataFrame and executed by the
engine on the next bar, so the first possible fill is the 09:35 bar (signal computed when the 09:34 bar
completes the range). The engine keeps a pending buy-stop for one bar only, therefore the signal is
re-emitted on every later bar of the session as long as (a) the last bar is before `entry_until`
(15:30 ET, research section 7: "cancel unfilled entry stops ... 15:30 (ORB)"), (b) no bar since the OR
has traded through the breakout level (once it has, the setup is spent for the day: either we are in, or
we missed it and will not chase), and (c) `entry_valid_bars` (None = unlimited) bars after the OR have not
elapsed. Held symbols never receive a new signal.
"""
from __future__ import annotations

from datetime import time

import pandas as pd

from .base import Context, ExitInstruction, PositionView, Signal, Strategy, last_ts
from .intraday_utils import (current_session, daily_atr_from_intraday, is_time_between, opening_range,
                             rvol_opening)
from .registry import register

SESSION_OPEN = time(9, 30)


def _hhmm(s: str) -> time:
    h, m = str(s).split(":")
    return time(int(h), int(m))


@register
class ORBv2(Strategy):
    key = "orb_v2"
    name = "Opening Range Breakout v2 (stocks in play)"
    timeframe = "1m"
    default_weight = 0.00  # Phase 1 (2026-09-19): no edge after costs, off until a test says otherwise
    evidence = "moderate"
    doc_ref = "docs/research-intraday.md#3-opening-range-breakout-orb"
    warmup_bars = 390 * 3
    description = ("Buy-stop above the 5-minute opening range of the top-RVOL names, 0.1 x daily ATR "
                   "(or OR-low) stop, no target, entry valid until 15:30, flat at the close.")

    @classmethod
    def default_params(cls) -> dict:
        return dict(or_minutes=5, rvol_lookback=14, min_rvol=1.0, top_n=20, min_price=5.0, min_atr=0.50,
                    stop_mode="or_low", stop_atr_mult=0.10, min_stop_pct=0.002, entry_until="15:30",
                    doji_frac=0.05, partial_at_r=None, partial_fraction=0.5, breakeven_at_r=None,
                    trail_atr_k=None, trail_atr_len=14, exit_at_close=True, entry_valid_bars=None,
                    atr_lookback=14)

    # ---- helpers ----
    def _candidate(self, sym: str, df: pd.DataFrame) -> Signal | None:
        p = self.params
        if df is None or len(df) < 2 or not isinstance(df.index, pd.DatetimeIndex) or df.index.tz is None:
            return None
        ts = last_ts(df)
        # last bar must sit inside the regular session and before the entry cut-off
        if not is_time_between(ts, SESSION_OPEN, _hhmm(p["entry_until"])):
            return None
        sess = current_session(df)
        or_minutes = int(p["or_minutes"])
        orb = opening_range(sess, or_minutes)
        if orb is None or not orb["complete"]:
            return None
        rng = float(orb["range"])
        if rng <= 0 or abs(orb["close"] - orb["open"]) < float(p["doji_frac"]) * rng:
            return None  # doji: no directional information
        if orb["direction"] != 1:
            return None  # long-only: opening candle must be up

        entry = round(float(orb["high"]) + 0.01, 4)
        after = sess.iloc[int(orb["bars"]):]
        if len(after) and float(after["high"].max()) >= entry:
            return None  # breakout already traded through: setup spent for today
        valid = p.get("entry_valid_bars")
        pos = len(sess) - 1
        if valid is not None and pos - (int(orb["bars"]) - 1) >= int(valid):
            return None

        price = float(df["close"].iloc[-1])
        if price < float(p["min_price"]):
            return None
        rvol = rvol_opening(df, or_minutes, int(p["rvol_lookback"]))
        if rvol is None or rvol < float(p["min_rvol"]):
            return None
        atr = daily_atr_from_intraday(df, int(p["atr_lookback"]))
        if atr is None or not atr == atr or atr < float(p["min_atr"]):
            return None

        mode = str(p["stop_mode"])
        if mode == "or_low":
            stop = float(orb["low"]) - 0.01
        elif mode == "atr_frac":
            stop = entry - float(p["stop_atr_mult"]) * atr
        else:
            raise ValueError(f"orb_v2: unknown stop_mode {mode!r} (use 'atr_frac' or 'or_low')")
        stop = round(min(stop, entry * (1 - float(p["min_stop_pct"]))), 4)
        if stop >= entry or stop <= 0:
            return None
        return Signal(self.key, sym, ts, entry_price=entry, stop=stop, entry_type="stop", target=None,
                      strength=min(1.0, rvol / 3.0), exit_at_close=bool(p["exit_at_close"]),
                      partial_at_r=p.get("partial_at_r"), partial_fraction=float(p.get("partial_fraction", 0.5)),
                      breakeven_at_r=p.get("breakeven_at_r"), trail_atr_k=p.get("trail_atr_k"),
                      trail_atr_len=int(p.get("trail_atr_len", 14)),
                      meta={"rvol": float(rvol), "or_high": float(orb["high"]), "or_low": float(orb["low"]),
                            "atr": float(atr), "stop_mode": mode, "session_pos": pos})

    # ---- Strategy API ----
    def signals(self, bars: dict[str, pd.DataFrame], ctx: Context) -> list[Signal]:
        cands = []
        for sym, df in bars.items():
            if sym in ctx.held or df is None or len(df) == 0:
                continue
            sig = self._candidate(sym, df)
            if sig is not None:
                cands.append(sig)
        cands.sort(key=lambda s: -s.meta["rvol"])
        return cands[: max(0, min(int(self.params["top_n"]), int(ctx.max_new)))]

    def manage(self, pos: PositionView, df: pd.DataFrame, ctx: Context) -> ExitInstruction | None:
        """Stop, optional fast exits and MOC are all handled by the engine from the Signal's exit plan."""
        return None
