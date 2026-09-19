"""Human-readable metadata for every strategy parameter: label, plain-English help, type, allowed range,
group, and (for a few key parameters) the values the optimizer searches. The dashboard renders controls
from this, and `validate` is the single gate for user edits. tests/test_explain_meta.py enforces that
every default parameter of every strategy is described here."""
from __future__ import annotations

import math
import re
from typing import Any

# kinds: int | float | pct (fraction shown as %) | money ($) | bool | choice | time ("HH:MM") |
#        time_range (["HH:MM","HH:MM"]) | symbols (list of tickers) | optional_float (number or off)

_SHARED: dict[str, dict] = {
    "atr_len": dict(label="ATR length", kind="int", min=5, max=50, step=1, unit="bars", group="Risk",
                    help="Bars used to measure the Average True Range, the typical bar-to-bar move. Stops and trails "
                         "are sized in multiples of it."),
    "atr_len_daily": dict(label="Daily ATR length", kind="int", min=5, max=50, step=1, unit="days", group="Risk",
                          help="Days used to measure the daily Average True Range that sizes the stop."),
    "trail_atr_len": dict(label="Trailing ATR length", kind="int", min=5, max=50, step=1, unit="bars", group="Exit",
                          help="Bars used for the ATR behind the trailing stop."),
    "atr_lookback": dict(label="Daily ATR length", kind="int", min=5, max=50, step=1, unit="days", group="Risk",
                         help="Days used to compute the daily ATR from intraday bars."),
    "min_adv": dict(label="Minimum dollar volume", kind="money", min=0, max=500_000_000, step=1_000_000, unit="$/day",
                    group="Filters",
                    help="Skip stocks that trade less than this many dollars per day on average (20 days). Keeps the "
                         "bot in liquid names where fills are close to the quoted price."),
    "min_price": dict(label="Minimum price", kind="money", min=1, max=500, step=1, unit="$", group="Filters",
                      help="Ignore stocks priced below this. Cheap stocks have wide spreads and erratic moves."),
    "sma_trend": dict(label="Trend filter (SMA)", kind="int", min=50, max=300, step=10, unit="days", group="Filters",
                      help="Only buy when price is above its simple moving average of this length, so the bot trades "
                           "with the long-term trend."),
    "stop_atr": dict(label="Initial stop", kind="float", min=0.5, max=6, step=0.1, unit="× ATR", group="Risk",
                     help="How far below the entry the protective stop sits, in multiples of ATR. Wider stops get "
                          "hit less often but each loss is bigger (position size shrinks to keep risk constant)."),
    "trail_atr": dict(label="Trailing stop", kind="float", min=1, max=8, step=0.1, unit="× ATR", group="Exit",
                      help="Chandelier trail: once in profit the stop follows the highest price minus this many ATRs. "
                           "Smaller locks in gains sooner but exits more trends early."),
    "max_hold_bars": dict(label="Time stop", kind="int", min=1, max=120, step=1, unit="bars", group="Exit",
                          help="Close the trade after this many bars if nothing else has closed it."),
    "exit_at_close": dict(label="Flat at the close", kind="bool", group="Exit",
                          help="Close every position before the 16:00 ET close so nothing is held overnight."),
    "entry_from": dict(label="Entries from", kind="time", group="Timing", unit="ET",
                       help="No new entries before this time (Eastern)."),
    "entry_until": dict(label="Entries until", kind="time", group="Timing", unit="ET",
                        help="No new entries after this time (Eastern). Late entries have little room to work."),
    "lunch_skip": dict(label="Lunch pause", kind="time_range", group="Timing", unit="ET",
                       help="No entries in this window. Midday volume is thin and moves are less reliable."),
    "min_stop_pct": dict(label="Minimum stop distance", kind="pct", min=0.0005, max=0.02, step=0.0005, group="Risk",
                         help="The stop is never closer than this fraction of price, so noise alone cannot stop out "
                              "the trade and position size stays sane."),
    "min_pattern_score": dict(label="Candle pattern strength", kind="float", min=0.3, max=1.0, step=0.05, group="Entry",
                              help="Minimum quality score (0-1) of the bullish reversal candle. Higher means fewer but "
                                   "cleaner patterns."),
    "partial_at_r": dict(label="Take partial profit at", kind="optional_float", min=0.5, max=5, step=0.25, unit="R",
                         group="Exit",
                         help="Sell part of the position once profit reaches this multiple of the initial risk (R). "
                              "Off means no partial exit."),
    "partial_fraction": dict(label="Partial size", kind="pct", min=0.1, max=0.9, step=0.05, group="Exit",
                             help="Fraction of the position sold at the partial-profit level."),
    "breakeven_at_r": dict(label="Move stop to entry at", kind="optional_float", min=0.5, max=5, step=0.25, unit="R",
                           group="Exit",
                           help="Once profit reaches this multiple of the initial risk, the stop moves to the entry "
                                "price so the trade can no longer lose. Off keeps the original stop."),
    "trail_atr_k": dict(label="Trailing stop", kind="optional_float", min=0.5, max=8, step=0.25, unit="× ATR",
                        group="Exit", help="Trail the stop this many ATRs below the highest price. Off disables it."),
    "symbols": dict(label="Symbols traded", kind="symbols", group="Filters",
                    help="The fixed list of tickers this bot trades."),
    "sentiment_veto": dict(label="News veto level", kind="float", min=-1, max=0, step=0.05, group="Filters",
                           help="Skip a stock when its news sentiment score (-1 very negative to +1 very positive) is "
                                "below this level."),
    "vol_lookback": dict(label="Volatility lookback", kind="int", min=5, max=60, step=1, unit="sessions", group="Risk",
                         help="Sessions used to measure typical volatility for sizing or thresholds."),
    "min_rvol": dict(label="Minimum relative volume", kind="float", min=0.5, max=10, step=0.1, unit="×", group="Filters",
                     help="Trade only when today's volume is at least this multiple of normal for the time of day. "
                          "High relative volume marks the stocks that are actually moving."),
    "top_n": dict(label="Stocks considered", kind="int", min=1, max=100, step=1, group="Filters",
                  help="How many of the top-ranked stocks the bot evaluates each cycle."),
    "doji_frac": dict(label="Doji threshold", kind="pct", min=0, max=0.3, step=0.01, group="Entry",
                      help="Skip the setup if the opening candle's body is smaller than this fraction of its range "
                           "(an indecisive doji)."),
    "stop_atr_mult": dict(label="Stop distance", kind="float", min=0.02, max=2, step=0.01, unit="× daily ATR",
                          group="Risk", help="Stop distance below the entry as a fraction of the daily ATR."),
    "min_progress_r": dict(label="Minimum progress", kind="optional_float", min=0, max=3, step=0.1, unit="R",
                           group="Exit",
                           help="If the trade has not reached this profit (in R) after the progress window, close it. "
                                "Dead trades tie up capital."),
    "progress_bars": dict(label="Progress window", kind="int", min=5, max=240, step=5, unit="bars", group="Exit",
                          help="Bars allowed before the minimum-progress check applies."),
    "entry_valid_bars": dict(label="Order valid for", kind="optional_int", min=1, max=120, step=1, unit="bars",
                             group="Timing",
                             help="Cancel the pending buy order if it has not filled within this many bars. Off keeps "
                                  "it working until the entry cut-off."),
    "vol_len": dict(label="Volume average length", kind="int", min=5, max=60, step=1, unit="bars", group="Filters",
                    help="Bars used for the average volume that the volume spike is compared with."),
    "vol_mult": dict(label="Volume spike", kind="float", min=1, max=10, step=0.1, unit="× average", group="Entry",
                     help="The signal bar's volume must be at least this multiple of average volume."),
    "exit_rsi": dict(label="Exit when RSI above", kind="float", min=50, max=95, step=1, group="Exit",
                     help="Sell when the short RSI rises above this level: the bounce has happened."),
}

_BY_STRATEGY: dict[str, dict[str, dict]] = {
    "regime_etf": {
        "sma_len": dict(label="Trend average", kind="int", min=50, max=300, step=10, unit="days", group="Entry",
                        opt=[150, 200, 250],
                        help="Hold only while price is above its simple moving average of this length."),
        "mom_lookback": dict(label="Momentum lookback", kind="int", min=63, max=378, step=21, unit="days", group="Entry",
                             opt=[126, 252],
                             help="The return over this many days must beat the T-bill rate to stay invested."),
        "stop_atr": dict(_SHARED["stop_atr"], max=20, opt=[2.0, 3.0, 4.0]),
        "trail_atr": dict(_SHARED["trail_atr"], kind="optional_float",
                          help="Chandelier trail: the stop follows the highest price minus this many ATRs. Off: hold "
                               "until the regime turns off (over 32 years the trail cost about 2 points a year)."),
        "tbill_annual": dict(label="Cash hurdle rate", kind="pct", min=0, max=0.1, step=0.0025, group="Entry",
                             help="Annual T-bill yield the momentum return must beat; otherwise cash is the better bet."),
        "signal_symbol": dict(label="Time it on", kind="choice", choices=["self", "SPY", "QQQ"], group="Entry",
                              help="self: each ETF is timed on its own trend. SPY or QQQ: the trend is read from that "
                                   "index instead, which is how a leveraged ETF should be timed."),
        "position_weight": dict(label="Position size (share of slice)", kind="optional_float", min=0.05, max=1,
                                step=0.05, group="Risk",
                                help="Off: size by stop risk under the per-name cap (a few percent of the account). "
                                     "Set: each ETF is bought with this fraction of the bot's slice, which turns the "
                                     "bot into a market-timed core holding."),
    },
    "trend_core": {
        "signal_symbol": dict(label="Index watched", kind="choice", choices=["SPY", "QQQ"], group="Entry",
                              help="The index whose trend decides whether the core is invested."),
        "sma_len": dict(label="Average length", kind="int", min=100, max=300, step=10, unit="days", group="Entry",
                        opt=[150, 200, 250],
                        help="The long-term average the index is compared with. 150 to 250 days all gave about the same "
                             "result since 1994."),
        "band": dict(label="Band around the average", kind="pct", min=0.0, max=0.08, step=0.005, group="Entry",
                     opt=[0.02, 0.03, 0.04],
                     help="Buy only after a close this far above the average and sell only after a close this far below "
                          "it. Without a band the rule flips about 215 times in 32 years and loses 1 to 2 points a "
                          "year to whipsaws; 3% to 6% all work."),
        "symbols": dict(label="ETFs held", kind="symbols", group="Filters",
                        help="What the core buys. SPY alone is unlevered. Adding SSO (2x) as a second symbol adds "
                             "leverage: tested, and already at 1.25x the drawdown since 1994 reaches -29%."),
        "first_weight": dict(label="Share of the first ETF", kind="pct", min=0.25, max=1.0, step=0.05, group="Risk",
                             help="With SPY and a 2x fund, 75% means 1.25x exposure. 100% with one ETF."),
        "stop_pct": dict(label="Crash stop", kind="pct", min=0.1, max=0.5, step=0.05, group="Risk", opt=[0.2, 0.25],
                         help="Every position needs a stop. This one sits this far below the purchase price and was "
                              "never hit in the 32-year test: the trend rule exits first. It cannot protect against "
                              "an overnight gap."),
    },
    "core_holding": {
        "symbols": dict(label="ETFs held", kind="symbols", group="Filters",
                        help="Index ETFs to buy and hold. One symbol (SPY) or a mix such as SPY and AGG."),
        "first_weight": dict(label="Share of the first ETF", kind="pct", min=0.1, max=1.0, step=0.05, group="Risk",
                             opt=[0.6, 1.0],
                             help="With more than one ETF, the first gets this share of the slice and the others "
                                  "split the rest. 60% with SPY and AGG is the classic 60/40."),
        "stop_pct": dict(label="Collapse stop", kind="pct", min=0.3, max=0.9, step=0.05, group="Risk", opt=[0.5, 0.6],
                         help="Every position needs a stop. This one sits this far below the purchase price, so it "
                              "only matters if the index itself collapses."),
    },
    "xs_momentum": {
        "top_n": dict(_SHARED["top_n"], label="Stocks held", max=50, opt=[10, 20, 30],
                      help="Buy this many of the highest-momentum stocks at each monthly rebalance."),
        "skip": dict(label="Skip recent month", kind="int", min=0, max=42, step=1, unit="days", group="Entry",
                     help="Ignore the most recent days when scoring momentum. The last month tends to reverse, so the "
                          "classic 12-1 score skips it."),
        "lookback": dict(label="Momentum lookback", kind="int", min=63, max=378, step=21, unit="days", group="Entry",
                         opt=[126, 252],
                         help="Momentum is the return from this many days ago up to the skip window."),
        "vol_len": dict(label="Volatility window", kind="int", min=20, max=120, step=5, unit="days", group="Risk",
                        help="Days of returns used to measure each stock's volatility for sizing."),
        "target_vol": dict(label="Target volatility", kind="pct", min=0.05, max=0.4, step=0.01, group="Risk",
                           help="Each position is sized so its expected annual volatility is about this much. Calmer "
                                "stocks get bigger positions, wild ones smaller."),
        "stop_atr": dict(_SHARED["stop_atr"], opt=[2.0, 3.0, 4.0]),
        "rebalance": dict(label="Rebalance", kind="choice", choices=["monthly"], group="Timing",
                          help="How often the portfolio is re-ranked. Monthly keeps costs low."),
    },
    "dual_momentum": {
        "risky": dict(label="Growth assets", kind="symbols", group="Filters",
                      help="Equity ETFs the bot chooses between each month. It holds the one with the best momentum."),
        "defensive": dict(label="Defensive assets", kind="symbols", group="Filters",
                          help="Bond ETFs held when no growth asset beats the cash hurdle."),
        "skip": dict(label="Skip recent month", kind="int", min=0, max=42, step=1, unit="days", group="Entry",
                     opt=[0, 21],
                     help="Ignore the most recent days when scoring momentum. 21 is the 12-1 score used by the stock "
                          "momentum bot; 0 is Antonacci's original 12-month return."),
        "lookback": dict(label="Momentum lookback", kind="int", min=63, max=378, step=21, unit="days", group="Entry",
                         opt=[126, 189, 252],
                         help="Momentum is the return from this many days ago up to the skip window."),
        "tbill_annual": dict(label="Cash hurdle rate", kind="pct", min=0, max=0.1, step=0.0025, group="Entry",
                             opt=[0.0, 0.02, 0.045],
                             help="An asset is held only if its momentum return beats this T-bill yield; otherwise bonds "
                                  "or cash are the better bet."),
        "defensive_gate": dict(label="Bonds must beat cash too", kind="bool", group="Entry", opt=[True, False],
                               help="On: hold bonds only when they beat the cash hurdle, else sit in cash. Off: always "
                                    "hold bonds when equities fail (the original rule)."),
        "vol_len": dict(label="Volatility window", kind="int", min=20, max=120, step=5, unit="days", group="Risk",
                        help="Days of returns used to measure the held asset's volatility for sizing."),
        "target_vol": dict(label="Target volatility", kind="pct", min=0.05, max=0.4, step=0.01, group="Risk",
                           help="The position is sized so its expected annual volatility is about this much, up to "
                                "100% of the bot's capital. It never borrows."),
        "stop_atr": dict(_SHARED["stop_atr"], max=20, opt=[3.0, 6.0, 10.0],
                         help="Crash breaker only: the real exit is the monthly rebalance. After a stop-out the bot "
                              "waits for the next month."),
        "atr_len": dict(_SHARED["atr_len"], unit="days"),
        "select_mode": dict(label="Selection", kind="choice", choices=["top1"], group="Entry",
                            help="top1 holds the single best asset."),
    },
    "rsi2_reversion": {
        "rsi_len": dict(label="RSI length", kind="int", min=2, max=14, step=1, unit="bars", group="Entry",
                        help="Length of the RSI oscillator. 2 makes it react to the last couple of days only."),
        "entry_rsi": dict(label="Buy when RSI below", kind="float", min=2, max=30, step=1, group="Entry",
                          opt=[5.0, 10.0, 15.0],
                          help="Buy the dip when RSI drops below this level. Lower means deeper dips, fewer trades."),
        "exit_rsi": dict(_SHARED["exit_rsi"], opt=[60.0, 70.0, 80.0]),
        "sma_exit": dict(label="Exit average", kind="int", min=3, max=20, step=1, unit="days", group="Exit",
                         help="Sell when the close gets back above this short moving average."),
        "adx_len": dict(label="ADX length", kind="int", min=7, max=30, step=1, unit="bars", group="Filters",
                        help="Length of the ADX trend-strength indicator."),
        "adx_max": dict(label="Maximum trend strength", kind="float", min=15, max=50, step=1, group="Filters",
                        help="Skip when ADX is above this. Dips in strongly trending stocks keep falling more often."),
        "disaster_atr": dict(label="Disaster stop", kind="float", min=1, max=6, step=0.25, unit="× ATR", group="Risk",
                             opt=[2.5, 3.0, 4.0],
                             help="A wide emergency stop below the entry. The normal exit is the bounce, not this."),
        "max_hold_bars": dict(_SHARED["max_hold_bars"], unit="days"),
        "earnings_days": dict(label="Avoid earnings within", kind="int", min=0, max=15, step=1, unit="days",
                              group="Filters", help="Skip stocks reporting earnings within this many days."),
    },
    "donchian_breakout": {
        "entry_len": dict(label="Breakout window", kind="int", min=10, max=100, step=5, unit="days", group="Entry",
                          opt=[20, 40, 55],
                          help="Buy when the close exceeds the highest high of this many prior days."),
        "exit_len": dict(label="Exit window", kind="int", min=5, max=50, step=5, unit="days", group="Exit",
                         opt=[10, 20],
                         help="Sell when the close falls below the lowest low of this many days."),
        "atr_len": dict(_SHARED["atr_len"], unit="days"),
        "stop_atr": dict(_SHARED["stop_atr"], opt=[1.5, 2.0, 3.0]),
        "atr_rising_lookback": dict(label="Rising volatility check", kind="int", min=1, max=20, step=1, unit="days",
                                    group="Filters",
                                    help="ATR must be higher than it was this many days ago: breakouts on expanding "
                                         "volatility follow through more often."),
    },
    "ttm_squeeze": {
        "bb_len": dict(label="Bollinger length", kind="int", min=10, max=50, step=1, unit="days", group="Entry",
                       help="Length of the Bollinger Bands used to detect a squeeze."),
        "bb_k": dict(label="Bollinger width", kind="float", min=1, max=3, step=0.1, unit="σ", group="Entry",
                     help="Bollinger Band distance from the average in standard deviations."),
        "kc_len": dict(label="Keltner length", kind="int", min=10, max=50, step=1, unit="days", group="Entry",
                       help="Length of the Keltner Channel. A squeeze is when the Bollinger Bands sit inside it."),
        "kc_k": dict(label="Keltner width", kind="float", min=0.5, max=3, step=0.1, unit="× ATR", group="Entry",
                     opt=[1.25, 1.5, 2.0], help="Keltner Channel distance from the average in ATRs."),
        "min_squeeze_bars": dict(label="Minimum squeeze length", kind="int", min=2, max=30, step=1, unit="days",
                                 group="Entry", opt=[4, 6, 10],
                                 help="The squeeze must have lasted at least this long before its release counts."),
        "mom_len": dict(label="Momentum length", kind="int", min=5, max=50, step=1, unit="days", group="Entry",
                        help="Length of the momentum histogram that must be positive on the release."),
        "atr_len": dict(_SHARED["atr_len"], unit="days"),
        "stop_atr": dict(_SHARED["stop_atr"], opt=[1.0, 1.5, 2.5]),
        "flip_bars": dict(label="Momentum flip exit", kind="int", min=1, max=10, step=1, unit="days", group="Exit",
                          help="Sell after the momentum histogram has been negative for this many days."),
    },
    "candle_confluence": {
        "sma_short": dict(label="Pullback average", kind="int", min=5, max=50, step=1, unit="days", group="Entry",
                          help="The pattern only counts when price has pulled back below this short average."),
        "vol_len": dict(_SHARED["vol_len"], unit="days"),
        "vol_mult": dict(_SHARED["vol_mult"], opt=[1.2, 1.5, 2.0]),
        "support_len": dict(label="Support window", kind="int", min=5, max=60, step=1, unit="days", group="Entry",
                            help="The pattern's low must sit near the lowest low of this many days (support)."),
        "support_atr": dict(label="Support tolerance", kind="float", min=0.2, max=3, step=0.1, unit="× ATR",
                            group="Entry", help="How close to support the pattern's low must be, in ATRs."),
        "target_r": dict(label="Profit target", kind="float", min=0.5, max=6, step=0.25, unit="R", group="Exit",
                         opt=[1.5, 2.0, 3.0],
                         help="Take profit at this multiple of the initial risk."),
        "max_hold_bars": dict(_SHARED["max_hold_bars"], unit="days"),
        "min_pattern_score": dict(_SHARED["min_pattern_score"], opt=[0.5, 0.6, 0.75]),
        "inside_bar_enabled": dict(label="Trade inside-bar breakouts", kind="bool", group="Entry",
                                   help="Also buy breakouts from inside bars (a bar fully within the previous one) "
                                        "above the 200-day EMA, managed with a trailing stop."),
    },
    "orb_stocks_in_play": {
        "or_bars": dict(label="Opening range bars", kind="int", min=1, max=6, step=1, unit="× 5 min", group="Entry",
                        help="Number of 5-minute bars that make up the opening range."),
        "rvol_len": dict(label="Relative volume lookback", kind="int", min=5, max=30, step=1, unit="sessions",
                         group="Filters", help="Sessions used to define normal opening volume."),
        "min_rvol": dict(_SHARED["min_rvol"], opt=[1.0, 2.0]),
        "min_atr_pct": dict(label="Minimum volatility", kind="pct", min=0, max=0.1, step=0.0025, group="Filters",
                            help="Daily ATR must be at least this fraction of price; quiet stocks rarely break out."),
        "stop_atr_mult": dict(_SHARED["stop_atr_mult"], opt=[0.05, 0.1, 0.2]),
        "entry_window_bars": dict(label="Entry window", kind="int", min=1, max=78, step=1, unit="× 5 min",
                                  group="Timing", help="The breakout must happen within this many 5-minute bars."),
        "risk_fraction": dict(label="Risk per trade", kind="pct", min=0.001, max=0.03, step=0.001, group="Risk",
                              help="Fraction of this bot's capital risked on each trade."),
        "vwap_exit_bars": dict(label="VWAP exit", kind="int", min=1, max=12, step=1, unit="bars", group="Exit",
                               help="Exit after this many bars closing below VWAP."),
    },
    "earnings_gap": {
        "min_gap": dict(label="Minimum gap", kind="pct", min=0.01, max=0.3, step=0.005, group="Entry",
                        opt=[0.03, 0.05, 0.08],
                        help="The stock must open at least this much above the previous close."),
        "vol_mult": dict(_SHARED["vol_mult"], opt=[2.0, 3.0, 4.0]),
        "adv_len": dict(label="Volume average length", kind="int", min=5, max=60, step=1, unit="days",
                        group="Filters", help="Days used for the average volume behind the volume check."),
        "close_range_frac": dict(label="Strong close", kind="pct", min=0.5, max=1.0, step=0.05, group="Entry",
                                 help="The gap day must close in the top part of its range: 0.75 means the top "
                                      "quarter. Buyers held the gains all day."),
        "max_hold_bars": dict(_SHARED["max_hold_bars"], unit="days"),
        "trail_atr": dict(_SHARED["trail_atr"], opt=[2.0, 3.0, 4.0]),
        "use_sentiment": dict(label="Check news tone", kind="bool", group="Filters",
                              help="Use the news sentiment score to skip gaps driven by bad news."),
    },
    "orb_v2": {
        "or_minutes": dict(label="Opening range", kind="int", min=1, max=60, step=1, unit="min", group="Entry",
                           opt=[5, 15],
                           help="Length of the opening range. The bot buys a break above its high."),
        "rvol_lookback": dict(label="Relative volume lookback", kind="int", min=5, max=30, step=1, unit="sessions",
                              group="Filters", help="Sessions used to define normal opening volume."),
        "min_rvol": dict(_SHARED["min_rvol"], opt=[1.0, 2.0]),
        "min_atr": dict(label="Minimum daily range", kind="money", min=0, max=20, step=0.1, unit="$", group="Filters",
                        help="Daily ATR must be at least this many dollars; tiny ranges cannot pay for costs."),
        "stop_mode": dict(label="Stop placement", kind="choice", choices=["or_low", "atr_frac"], group="Risk",
                          opt=["or_low", "atr_frac"],
                          help="or_low puts the stop just under the opening range low. atr_frac puts it a fraction "
                               "of the daily ATR below the entry."),
    },
    "noise_band_momentum": {
        "lookback_sessions": dict(label="Noise band lookback", kind="int", min=5, max=30, step=1, unit="sessions",
                                  group="Entry",
                                  help="Sessions used to learn how far price normally wanders by each minute of the day."),
        "min_sessions": dict(label="Minimum history", kind="int", min=2, max=20, step=1, unit="sessions",
                             group="Filters", help="Need at least this many past sessions before trading."),
        "band_mult": dict(label="Band width", kind="float", min=0.5, max=2.5, step=0.1, unit="×", group="Entry",
                          opt=[0.8, 1.0, 1.3],
                          help="Multiplier on the normal-noise band. Wider means only bigger breakouts count."),
        "check_every_bars": dict(label="Check every", kind="int", min=1, max=30, step=1, unit="min", group="Timing",
                                 help="How often the band is checked. Every 5 minutes avoids reacting to every tick."),
        "stop_pct_floor": dict(label="Minimum stop distance", kind="pct", min=0.0005, max=0.02, step=0.0005,
                               group="Risk", opt=[0.001, 0.002, 0.004],
                               help="The stop is never closer than this fraction of price."),
        "target_daily_vol": dict(label="Target daily volatility", kind="pct", min=0.005, max=0.05, step=0.0025,
                                 group="Risk",
                                 help="Size so the position's daily volatility is about this share of the bot's capital."),
    },
    "last30_momentum": {
        "entry_time": dict(label="Entry time", kind="time", group="Timing", unit="ET",
                           help="When the bot buys, if the morning signal agrees."),
        "first_half_hour_end": dict(label="Morning signal ends", kind="time", group="Timing", unit="ET",
                                    help="The first half-hour return is measured up to this time."),
        "require_r12": dict(label="Require afternoon confirmation", kind="bool", group="Entry", opt=[False, True],
                            help="Also require the 15:00 to 15:30 move to be positive."),
        "r12_start": dict(label="Confirmation starts", kind="time", group="Timing", unit="ET",
                          help="Start of the afternoon confirmation window."),
        "min_r1_sigma_frac": dict(label="Minimum morning move", kind="float", min=0, max=2, step=0.1, unit="× typical",
                                  group="Entry", opt=[0.25, 0.5, 1.0],
                                  help="The morning move must be at least this fraction of a typical half-hour move."),
        "stop_pct": dict(label="Stop distance", kind="pct", min=0.001, max=0.02, step=0.0005, group="Risk",
                         help="Protective stop this fraction below the entry."),
    },
    "gap_fill": {
        "max_gap_atr": dict(label="Maximum gap", kind="float", min=0.05, max=1.5, step=0.05, unit="× ATR",
                            group="Entry", opt=[0.2, 0.3, 0.5],
                            help="Only small gaps (up to this fraction of the daily ATR) tend to fill the same day."),
        "min_gap_pct": dict(label="Minimum gap", kind="pct", min=0, max=0.02, step=0.0005, group="Entry",
                            help="Ignore gaps smaller than this; there is nothing to fill."),
        "confirm_minutes": dict(label="Confirmation candle", kind="int", min=1, max=60, step=1, unit="min",
                                group="Entry", help="Wait for the first candle of this length to close toward the fill."),
        "stop_atr_mult": dict(_SHARED["stop_atr_mult"], min=0.1, opt=[0.4, 0.6, 0.9]),
        "time_stop_et": dict(label="Time stop", kind="time", group="Exit", unit="ET",
                             help="Close the trade at this time if the gap has not filled."),
        "allow_etfs": dict(label="Trade ETFs", kind="bool", group="Filters", help="Allow index and sector ETFs."),
        "min_adv_shares": dict(label="Minimum volume", kind="int", min=0, max=50_000_000, step=100_000, unit="shares/day",
                               group="Filters", help="Skip stocks trading fewer shares than this per day."),
        "skip_earnings_days": dict(label="Avoid earnings within", kind="int", min=0, max=10, step=1, unit="days",
                                   group="Filters", help="Gaps caused by earnings rarely fill; skip them."),
        "adv_sessions": dict(label="Volume average length", kind="int", min=5, max=60, step=1, unit="sessions",
                             group="Filters", help="Sessions used for the average volume check."),
    },
    "vwap_pullback": {
        "min_rvol": dict(_SHARED["min_rvol"], opt=[1.5, 2.0, 3.0]),
        "ema_len": dict(label="Trend EMA", kind="int", min=5, max=50, step=1, unit="bars", group="Filters",
                        help="Price must be above this exponential moving average of 1-minute bars."),
        "adx_len": dict(label="ADX length", kind="int", min=7, max=30, step=1, unit="bars", group="Filters",
                        help="Length of the ADX trend-strength indicator."),
        "min_adx": dict(label="Minimum trend strength", kind="float", min=10, max=50, step=1, group="Filters",
                        opt=[20.0, 25.0, 30.0], help="Trade only on trending days: ADX must be above this."),
        "pullback_atr": dict(label="Pullback depth", kind="float", min=0.02, max=0.5, step=0.01, unit="× ATR",
                             group="Entry",
                             help="How close to VWAP the pullback must come, and how far below it may dip, in daily ATRs."),
        "stop_atr": dict(_SHARED["stop_atr"], min=0.1, max=1.5, step=0.05, unit="× daily ATR", opt=[0.2, 0.3, 0.5]),
        "trail_to_vwap": dict(label="Trail stop to VWAP", kind="bool", group="Exit",
                              help="Raise the stop to VWAP as it rises."),
        "require_candle": dict(label="Require reversal candle", kind="bool", group="Entry",
                               help="Only buy after a bullish reversal candle at the pullback."),
        "pullback_bars": dict(label="Pullback window", kind="int", min=2, max=20, step=1, unit="bars", group="Entry",
                              help="The touch of VWAP must be within this many recent bars."),
        "vwap_slope_bars": dict(label="VWAP slope window", kind="int", min=3, max=60, step=1, unit="bars",
                                group="Filters", help="VWAP must be higher than it was this many bars ago."),
        "refire_bars": dict(label="Re-entry cool-down", kind="int", min=1, max=60, step=1, unit="bars", group="Timing",
                            help="Minimum bars between two signals on the same stock."),
    },
    "anomaly_scanner": {
        "mode": dict(label="Mode", kind="choice", choices=["breakout", "dip"], group="Entry",
                     help="breakout buys an unusual stretch that ends in a strong up day on heavy volume; dip buys an "
                          "unusual sharp down day inside a long-term uptrend."),
        "require_anomaly": dict(label="Require an anomaly", kind="bool", group="Entry",
                                help="Off turns the bot into its own control group: the same entry rule without the "
                                     "anomaly test, to measure what the anomaly score adds."),
        "min_risk": dict(label="Minimum anomaly score", kind="float", min=0.1, max=1.0, step=0.05, group="Entry",
                         opt=[0.5, 0.6, 0.75],
                         help="How unusual the last few days must look compared with the stock's own history "
                              "(anomaly detection risk, 0 to 1). Up to 0.6 without extreme days; extreme volume, gaps or "
                              "ranges push it toward 1."),
        "window_days": dict(label="Pattern window", kind="int", min=2, max=15, step=1, unit="days", group="Entry",
                            opt=[3, 5],
                            help="How many recent days form one pattern (an anomaly-detection session)."),
        "train_days": dict(label="Learning period", kind="int", min=100, max=500, step=10, unit="days", group="Filters",
                           help="Days of history each stock's normal patterns are learned from."),
        "train_stride": dict(label="Learning sample step", kind="int", min=1, max=5, step=1, unit="days", group="Filters",
                             help="Use every Nth window when learning (faster, nearly the same result)."),
        "refit_every": dict(label="Relearn every", kind="int", min=5, max=126, step=1, unit="days", group="Timing",
                            help="How often each stock's normal patterns are relearned."),
        "min_rvol": dict(_SHARED["min_rvol"], min=1.0, opt=[1.5, 2.5],
                         help="Breakout mode: the up day's volume must be at least this multiple of normal."),
        "sma_trend": dict(_SHARED["sma_trend"], min=20, label="Breakout trend filter (SMA)",
                          help="Breakout mode: only buy above this moving average."),
        "sma_dip_trend": dict(_SHARED["sma_trend"], label="Dip trend filter (SMA)",
                              help="Dip mode: only buy dips while price is above this long moving average."),
        "stop_atr": dict(_SHARED["stop_atr"], help="Breakout mode: initial stop this many ATRs below the entry."),
        "trail_atr": dict(_SHARED["trail_atr"], help="Breakout mode: chandelier trail this many ATRs below the high."),
        "max_hold_bars": dict(_SHARED["max_hold_bars"], unit="days", help="Breakout mode: sell after this many days."),
        "dip_stop_atr": dict(_SHARED["stop_atr"], label="Dip stop", help="Dip mode: disaster stop this many ATRs below the entry."),
        "dip_hold_bars": dict(_SHARED["max_hold_bars"], label="Dip time stop", unit="days", help="Dip mode: sell after this many days."),
        "sma_exit": dict(label="Dip exit average", kind="int", min=3, max=20, step=1, unit="days", group="Exit",
                         help="Dip mode: sell when the close gets back above this short moving average."),
    },
    "intraday_reversal": {
        "band_sd": dict(label="Band depth", kind="float", min=1, max=3.5, step=0.1, unit="σ", group="Entry",
                        opt=[1.5, 2.0, 2.5],
                        help="Buy near the VWAP band this many standard deviations below VWAP."),
        "require_range_day": dict(label="Only on range days", kind="bool", group="Filters",
                                  help="Reversals work on sideways days and fail on trend days; skip trend days."),
        "max_rvol": dict(label="Maximum relative volume", kind="float", min=0.5, max=5, step=0.1, unit="×",
                         group="Filters", help="Skip when volume is unusually high: that usually means a trend day."),
        "stop_sd_beyond": dict(label="Stop beyond the low", kind="float", min=0.1, max=2, step=0.1, unit="σ",
                               group="Risk", opt=[0.25, 0.5, 1.0],
                               help="Stop sits this many standard deviations below the signal bar's low."),
        "target": dict(label="Profit target", kind="choice", choices=["vwap", "band_1sd"], group="Exit",
                       help="vwap exits at VWAP; band_1sd exits one standard deviation below VWAP (sooner)."),
        "hold_max_bars": dict(_SHARED["max_hold_bars"], unit="min"),
        "max_trades_per_session": dict(label="Trades per day", kind="int", min=1, max=10, step=1, group="Risk",
                                       help="Maximum entries per stock per session."),
        "vol_lookback": dict(label="Volume average length", kind="int", min=5, max=60, step=1, unit="bars",
                             group="Filters", help="Bars used for the average volume the spike is compared with."),
    },
}

_KINDS = {"int", "float", "pct", "money", "bool", "choice", "time", "time_range", "symbols", "optional_float",
          "optional_int"}
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def meta_for(key: str) -> dict[str, dict]:
    """Metadata for every default parameter of a strategy (KeyError if one is undescribed)."""
    from .registry import all_strategies

    cls = all_strategies()[key]
    specific = _BY_STRATEGY.get(key, {})
    out: dict[str, dict] = {}
    for name, default in cls.default_params().items():
        m = specific.get(name) or _SHARED.get(name)
        if m is None:
            raise KeyError(f"{key}.{name} has no parameter metadata")
        out[name] = dict(m, default=_jsonable(default))
    return out


def _jsonable(v: Any) -> Any:
    return list(v) if isinstance(v, tuple) else v


def validate(key: str, updates: dict) -> dict:
    """Coerce and range-check user edits. Raises ValueError naming the first bad parameter."""
    meta = meta_for(key)
    out: dict = {}
    for name, raw in updates.items():
        if name not in meta:
            raise ValueError(f"unknown parameter {name!r}")
        m = meta[name]
        out[name] = _coerce(name, m, raw)
    return out


def _coerce(name: str, m: dict, raw: Any) -> Any:
    kind = m["kind"]
    if kind in ("optional_float", "optional_int") and raw in (None, "", "off"):
        return None
    if kind == "bool":
        if isinstance(raw, bool):
            return raw
        if str(raw).lower() in ("true", "1", "yes", "on"):
            return True
        if str(raw).lower() in ("false", "0", "no", "off"):
            return False
        raise ValueError(f"{name}: expected true or false")
    if kind == "choice":
        if raw not in m["choices"]:
            raise ValueError(f"{name}: must be one of {', '.join(m['choices'])}")
        return raw
    if kind == "time":
        if not isinstance(raw, str) or not _TIME.match(raw):
            raise ValueError(f"{name}: expected a time like 09:30")
        return raw
    if kind == "time_range":
        if not isinstance(raw, (list, tuple)) or len(raw) != 2 or not all(isinstance(t, str) and _TIME.match(t) for t in raw):
            raise ValueError(f"{name}: expected two times like [\"11:30\", \"13:30\"]")
        if raw[0] >= raw[1]:
            raise ValueError(f"{name}: start must be before end")
        return tuple(raw)
    if kind == "symbols":
        if isinstance(raw, str):
            raw = [s for s in re.split(r"[\s,]+", raw) if s]
        if not isinstance(raw, list) or not raw or not all(isinstance(s, str) and re.match(r"^[A-Za-z.\-]{1,10}$", s) for s in raw):
            raise ValueError(f"{name}: expected a list of tickers")
        return [s.upper() for s in raw]
    try:
        num = float(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{name}: expected a number") from None
    if math.isnan(num):
        raise ValueError(f"{name}: expected a number")
    if kind in ("int", "optional_int"):
        if num != int(num):
            raise ValueError(f"{name}: expected a whole number")
        num = int(num)
    lo, hi = m.get("min"), m.get("max")
    if lo is not None and num < lo:
        raise ValueError(f"{name}: minimum is {lo}")
    if hi is not None and num > hi:
        raise ValueError(f"{name}: maximum is {hi}")
    return num
