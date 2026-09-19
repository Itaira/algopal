"""Plain-English explanations of every bot, shown on the dashboard. Written for a reader who trades but
has not read the code: what the bot buys, when it sells, how it limits risk, why it can work, and when it
struggles. `overlays` tells the chart which indicators to draw so the user sees what the bot sees."""
from __future__ import annotations

EVIDENCE = {
    "strong": "Documented in peer-reviewed research across decades and markets, and survived out-of-sample "
              "tests. Still no guarantee, but the effect is widely replicated.",
    "moderate": "Supported by published studies or long practitioner track records, with weaker or more "
                "recent evidence. Expect periods where it does not work.",
    "weak": "Popular with traders but thin or mixed evidence. Runs on small capital until live results "
            "justify more.",
}

STRATEGIES: dict[str, dict] = {
    "regime_etf": dict(
        summary="Holds the S&P 500 and Nasdaq-100 ETFs only while the market is in a long-term uptrend, "
                "and sits in cash otherwise.",
        buys_when=["SPY or QQQ closes above its {sma_len}-day moving average",
                   "and its {mom_lookback}-day return beats the T-bill rate of {tbill_annual}"],
        sells_when=["Either condition fails", "or the trailing stop ({trail_atr} under the high) is hit"],
        risk="Stop {stop_atr} under the entry, then a chandelier trail. Trades rarely, a few times a year.",
        edge="Long-term trend filters avoid the worst of bear markets, when volatility and losses cluster.",
        fails_when="Choppy markets that cross the average back and forth cause small repeated losses.",
        holding="Weeks to months"),
    "xs_momentum": dict(
        summary="Once a month, buys the stocks that rose the most over the past year (skipping the last "
                "month) and holds them until the next rebalance.",
        buys_when=["At the monthly rebalance, a stock ranks in the top {top_n} by its {lookback}-day return, skipping the last {skip} days",
                   "its score is positive and price is above the 200-day average"],
        sells_when=["At the next rebalance it drops out: score negative or below the 200-day average",
                    "or the trailing stop is hit in between"],
        risk="Each position sized so calm and volatile stocks carry similar risk ({target_vol} target volatility). "
             "Stop {stop_atr} under the entry.",
        edge="Momentum is one of the most replicated effects in finance: winners tend to keep winning for months.",
        fails_when="Sharp market reversals, when last year's losers rebound hardest (momentum crashes).",
        holding="About a month per rebalance"),
    "trend_core": dict(
        summary="The account's main holding. Owns the S&P 500 while the market is in a long-term uptrend and sits in "
                "T-bills while it is not.",
        buys_when=["{signal_symbol} closes more than {band} above its {sma_len}-day average",
                   "then it buys {symbols} with its whole slice, on any day, not only at a month start"],
        sells_when=["{signal_symbol} closes more than {band} below its {sma_len}-day average",
                    "or the crash stop ({stop_pct} below the purchase price) is hit"],
        risk="One large position. Since 1994 the worst fall was about -23% (2020 and 2022), against -55% for holding "
             "the index. A stop cannot help with an overnight gap; the position size is the risk control.",
        edge="Bear markets are long and volatile, and most of their damage comes after the index has already broken "
             "its long-term average. Stepping aside then kept about all of the index's return (10.2% vs 10.8% a "
             "year since 1994) with less than half of its worst loss. The band removes most false alarms.",
        fails_when="Sudden crashes that recover quickly (2020): it sells after the fall and buys back higher. "
                   "Long sideways markets that cross the band repeatedly.",
        holding="Months to years; about one round trip every two years"),
    "core_holding": dict(
        summary="Buys {symbols} with its slice of the account and holds. It is the plain market return that sits "
                "under the trading bots, so capital they leave idle is invested instead of waiting in cash.",
        buys_when=["Once, as soon as it has capital: the first ETF gets {first_weight} of the slice, the rest is split "
                   "between the others"],
        sells_when=["Never by itself", "only the collapse stop ({stop_pct} below the purchase price) or the kill switch"],
        risk="Full market risk on its slice: when the index falls 30%, the slice falls 30%. Its size decides how much "
             "of the account behaves like the index. Exempt from the risk-off block because it does not time the market.",
        edge="The equity risk premium: the most reliable return source there is, and the benchmark every bot is "
             "measured against.",
        fails_when="Bear markets. It has no defence; pair it with the account-level drawdown limits in mind.",
        holding="Indefinitely"),
    "dual_momentum": dict(
        summary="Once a month, holds whichever of US and international shares rose the most over the past year, "
                "moves to bonds when neither beats cash, and to cash when bonds do not either.",
        buys_when=["At the monthly rebalance, the asset has the best {lookback}-day return among {risky}, skipping the last {skip} days",
                   "and that return beats the T-bill rate of {tbill_annual}",
                   "otherwise the best of {defensive}, if it beats the same rate"],
        sells_when=["At the next rebalance another asset is the pick, or nothing beats cash",
                    "or the crash stop ({stop_atr} under the entry) is hit in between"],
        risk="One position sized to {target_vol} target volatility, at most 100% of the bot's capital (no borrowing). "
             "Exempt from the market risk-off block because it moves to bonds by itself.",
        edge="Combines the two best-documented momentum effects: relative (winners keep winning) and absolute "
             "(assets that lag cash tend to keep falling). The aim is to miss most of each bear market.",
        fails_when="Fast V-shaped reversals: it exits after the fall and re-enters after the rebound. Bonds and "
                   "shares falling together, as in 2022.",
        holding="Months; at most one switch a month"),
    "rsi2_reversion": dict(
        summary="Buys short, sharp dips in stocks that are in a long-term uptrend, and sells on the bounce "
                "a few days later.",
        buys_when=["Price is above the {sma_trend}-day average (uptrend)", "RSI({rsi_len}) drops below {entry_rsi} (a sharp dip)",
                   "ADX below {adx_max} (not a runaway trend)", "no earnings report within {earnings_days} days"],
        sells_when=["Close back above the {sma_exit}-day average", "or RSI({rsi_len}) rises above {exit_rsi}",
                    "or after {max_hold_bars}", "or the {disaster_atr} disaster stop"],
        risk="Wide disaster stop because the normal exit is the bounce. Many small wins, fewer bigger losses.",
        edge="Short-term overreactions in healthy stocks tend to revert within days.",
        fails_when="In crashes, dips keep falling; the uptrend filter reduces but does not remove this.",
        holding="1 to 7 days"),
    "donchian_breakout": dict(
        summary="Classic trend following: buys a stock breaking to a new multi-week high and rides the trend "
                "until it breaks a shorter-term low.",
        buys_when=["Close above the highest high of the previous {entry_len} days", "price above the {sma_trend}-day average",
                   "volatility (ATR) higher than {atr_rising_lookback} days ago"],
        sells_when=["Close below the lowest low of the last {exit_len} days", "or the {trail_atr} trailing stop"],
        risk="Initial stop {stop_atr} under the entry. Wins are rare but large; most trades are small losses.",
        edge="Trends persist more often than chance; cutting losses fast and letting winners run captures that.",
        fails_when="Range-bound markets produce many false breakouts.",
        holding="Weeks"),
    "ttm_squeeze": dict(
        summary="Waits for a stock to go unusually quiet, then buys when it breaks out of that quiet period "
                "upward.",
        buys_when=["Bollinger Bands were inside the Keltner Channel for at least {min_squeeze_bars} (a squeeze)",
                   "the squeeze releases with positive momentum", "price above the {sma_trend}-day average"],
        sells_when=["Momentum histogram negative for {flip_bars}", "or the {trail_atr} trailing stop",
                    "or the {stop_atr} initial stop"],
        risk="Tight initial stop. Runs on a small slice because evidence is weak.",
        edge="Volatility clusters: quiet periods are often followed by larger moves.",
        fails_when="The release goes the wrong way or fizzles.",
        holding="Days to weeks"),
    "candle_confluence": dict(
        summary="Trades bullish candlestick patterns only when several other signs agree: an uptrend, a "
                "pullback, support and heavy volume.",
        buys_when=["A bullish reversal pattern (hammer, engulfing, morning star...) scoring at least {min_pattern_score}, in a {sma_trend}-day uptrend",
                   "price pulled back below the {sma_short}-day average", "pattern bar volume at least {vol_mult}",
                   "low within {support_atr} of the {support_len}-day low", "then price trades above the pattern high"],
        sells_when=["Target at {target_r}", "or RSI(2) above {exit_rsi}", "or after {max_hold_bars}",
                    "or the stop under the pattern low"],
        risk="Stop just under the pattern low, so risk per share is small and clear.",
        edge="Patterns alone are coin flips; combined with trend, support and volume they become more selective.",
        fails_when="Strong downtrends where every bounce fails.",
        holding="Days"),
    "orb_stocks_in_play": dict(
        summary="The original 5-minute opening range breakout, superseded by the 1-minute version and kept "
                "for comparison. Disabled by default (0% capital).",
        buys_when=["A stock with unusual volume breaks above its first 5-minute candle"],
        sells_when=["Stop at {stop_atr_mult}", "or {vwap_exit_bars} closing below VWAP", "or the close"],
        risk="Very tight stop, flat by the close.",
        edge="Stocks in play move directionally after the open.",
        fails_when="Costs eat the small edge on 5-minute bars.",
        holding="Minutes to hours"),
    "earnings_gap": dict(
        summary="Buys stocks that gap up strongly on earnings with heavy volume and hold their gains all "
                "day, betting on post-earnings drift.",
        buys_when=["Opens at least {min_gap} above the prior close", "volume at least {vol_mult}",
                   "closes in the top part of the day's range (above {close_range_frac} of it)", "news tone above {sentiment_veto}"],
        sells_when=["Chandelier trail {trail_atr} under the high", "or after {max_hold_bars}", "or the stop at the gap-day low"],
        risk="Stop at the gap-day low: if the gap fails, the trade is wrong.",
        edge="Prices under-react to earnings surprises and keep drifting for weeks.",
        fails_when="Broad market sell-offs overwhelm stock-specific news.",
        holding="Days to 4 weeks"),
    "anomaly_scanner": dict(
        summary="Learns each stock's normal day-to-day patterns with anomaly detection and buys when an "
                "unusual stretch points up (breakout mode) or overshoots down in an uptrend (dip mode).",
        buys_when=["The last {window_days} days look unusual for this stock: anomaly score at least {min_risk}",
                   "Breakout mode: the latest day closes up, in the top quarter of its range, on at least {min_rvol} volume, above the {sma_trend}-day average",
                   "Dip mode: the latest day closes down near its low while price is above the {sma_dip_trend}-day average",
                   "the market regime is risk-on (breakout mode)"],
        sells_when=["Breakout: chandelier trail {trail_atr} below the high", "or after {max_hold_bars}", "or the {stop_atr} stop",
                    "Dip: close back above the {sma_exit}-day average", "or after {dip_hold_bars}", "or the {dip_stop_atr} stop"],
        risk="Stops sized by ATR; no capital until its backtest beats its own control group (the same rules without the anomaly test).",
        edge="Unusual volume and price action mark stocks where something is happening; stocks with abnormally high volume "
             "have tended to drift up afterwards (high-volume return premium), and overreactions in uptrends tend to revert.",
        fails_when="Unusual days go both ways; if the direction rule is wrong, the anomaly only adds noise. The backtest's "
                   "control group shows whether it helps.",
        holding="Days to 4 weeks"),
    "orb_v2": dict(
        summary="Each morning, buys the day's most active stocks when they break above their opening range, "
                "and closes everything by the end of the day.",
        buys_when=["Stock is 'in play': relative volume at least {min_rvol}, price above {min_price}, daily range above {min_atr}",
                   "the first {or_minutes} candle closed up and is not a doji",
                   "price breaks above that candle's high before {entry_until}"],
        sells_when=["Stop placement: {stop_mode}", "or the close (no overnight holds)"],
        risk="Small stop, small slice (10% of capital), intraday only, day loss cap.",
        edge="Stocks with news-driven volume often trend in the direction of the opening move.",
        fails_when="Quiet days and false breakouts; costs matter a lot at this speed.",
        holding="Minutes to hours"),
    "noise_band_momentum": dict(
        summary="Trades SPY and QQQ intraday when price breaks out of its normal range for that time of day, "
                "riding the move until it fades.",
        buys_when=["Checked every {check_every_bars} between {entry_from} and {entry_until}",
                   "price leaves the 'noise band' ({band_mult} the usual distance from the open for that minute) on the upside"],
        sells_when=["Price falls back into the band", "or below VWAP (trailing stop)", "or the close"],
        risk="Stop at the higher of VWAP and the lower band; sized to a daily volatility target.",
        edge="Index moves that exceed normal intraday noise tend to continue into the close (published research "
             "on SPY).",
        fails_when="Range days that poke out of the band and reverse.",
        holding="Minutes to hours"),
    "last30_momentum": dict(
        summary="At 15:30 buys SPY/QQQ if the first half hour of the day was clearly positive, and sells at "
                "the close.",
        buys_when=["The return from the open to {first_half_hour_end} was positive", "and at least {min_r1_sigma_frac} a typical half-hour move",
                   "it is {entry_time} ET"],
        sells_when=["At the close (market-on-close)", "or the {stop_pct} stop"],
        risk="Holds only 30 minutes with a tight stop.",
        edge="The first half hour's direction predicts the last half hour's in index ETFs (intraday momentum "
             "studies).",
        fails_when="Days where late news reverses the tape.",
        holding="30 minutes"),
    "gap_fill": dict(
        summary="Buys small gap-downs that start recovering in the first 15 minutes, targeting a return to "
                "the previous close.",
        buys_when=["Stock opens slightly lower (gap up to {max_gap_atr})", "no earnings within {skip_earnings_days} and news above {sentiment_veto}",
                   "the first {confirm_minutes} candle closes back toward the prior close"],
        sells_when=["Target: the previous close (gap filled)", "or the {stop_atr_mult} stop", "or {time_stop_et} ET",
                    "or the close"],
        risk="Small, defined risk, exits by 11:00 if nothing happens.",
        edge="Small overnight gaps without a catalyst often fill early in the session.",
        fails_when="The gap reflects real news the filters missed.",
        holding="Up to 90 minutes"),
    "vwap_pullback": dict(
        summary="On strong trend days, buys the first pullback to VWAP when a bullish candle confirms the "
                "bounce.",
        buys_when=["Relative volume at least {min_rvol} and ADX above {min_adx} (a trend day)", "VWAP rising, price above the {ema_len}-bar EMA",
                   "price pulls back to VWAP and holds", "a bullish reversal candle forms, then its high breaks"],
        sells_when=["Sell {partial_fraction} at +{partial_at_r}, stop to breakeven at +{breakeven_at_r}", "trail to VWAP",
                    "exit if under +{min_progress_r} after {progress_bars}", "or the close"],
        risk="Stop {stop_atr} under the entry; partial profit early.",
        edge="Institutions buy near VWAP on trend days, so first pullbacks often hold.",
        fails_when="The trend day ends; VWAP breaks and the pullback becomes a reversal.",
        holding="Minutes to hours"),
    "intraday_reversal": dict(
        summary="On quiet, sideways days, buys sharp drops to 2 standard deviations below VWAP when a "
                "reversal candle appears, targeting a return to VWAP.",
        buys_when=["The day is classified as a range day with normal volume",
                   "price reaches the VWAP band {band_sd} below VWAP", "a bullish reversal candle forms on a volume spike of {vol_mult}"],
        sells_when=["Target: {target}", "or the stop {stop_sd_beyond} under the low", "or after {hold_max_bars}", "or the close"],
        risk="Tight stop, at most {max_trades_per_session} trades per stock per day, small slice.",
        edge="On range days price oscillates around VWAP; extremes tend to revert.",
        fails_when="The day turns into a trend day and the drop keeps going.",
        holding="Up to 30 minutes"),
}

AGENTS: dict[str, dict] = {
    "manager": dict(
        summary="The supervisor. Every minute it checks the whole account against the risk limits and can "
                "halt all trading.",
        does=["Marks positions to market and records equity",
              "Runs the circuit breaker: daily loss, drawdown ladder, losing streaks", "Publishes the market regime (risk-on or risk-off)",
              "Watches every agent and restarts stuck ones"],
        produces="Equity curve, breaker state, regime flag"),
    "scanner": dict(
        summary="Builds the daily watchlist the swing bots trade from.",
        does=["Every 15 minutes ranks the S&P 500 plus key ETFs by liquidity, volatility, momentum and relative volume", "Keeps the top names as the watchlist"],
        produces="Watchlist of about 60-80 symbols"),
    "research": dict(
        summary="Reads the news for watched and held stocks and scores its tone.",
        does=["Fetches headlines every 10 minutes", "Scores them with Claude (or a rule-based fallback)",
              "Flags strongly negative news so bots can skip those stocks (news veto)"],
        produces="Sentiment score per stock, -1 to +1"),
    "forecast": dict(
        summary="Estimates how much each stock is likely to move, not which way.",
        does=["Every 6 hours fits a GARCH volatility model per symbol",
              "Simulates a range of future prices (fan chart)"],
        produces="Volatility forecast and price range; descriptive, not a prediction of direction"),
    "stream": dict(
        summary="Feeds 1-minute bars to the intraday bots.",
        does=["Every 5 seconds pulls the latest 1-minute bars for subscribed symbols",
              "Uses Interactive Brokers real-time bars when connected, otherwise yfinance polling"],
        produces="Live 1-minute bars"),
    "watchdog": dict(
        summary="Watches every bot for behaviour that does not look like itself, using anomaly detection ported from "
                "an anomaly detector.",
        does=["Learns each bot's normal days or weeks from its backtest: which actions it takes (entries, exit reasons, "
              "wins and losses, holding time), in what order and how many",
              "Every 15 minutes scores the current day (intraday bots) or week (swing bots) of paper trading against that "
              "baseline", "Weights operational problems heavily: errors, rejected orders, oversized positions, automatic pauses",
              "Logs an alert at risk 0.75 and pauses the bot at 0.9 (you resume it from the dashboard)"],
        produces="A risk score from 0 to 1 per bot, the unusual events behind it and a false-alarm rate measured on held-out history"),
    "intraday_scanner": dict(
        summary="Picks today's 'stocks in play' for the intraday bots.",
        does=["Between 09:35 and 10:30 ET ranks stocks by opening relative volume, gap and news catalyst",
              "Subscribes the stream to the winners"],
        produces="Stocks-in-play list for the day"),
}


def overlays(key: str, p: dict) -> list[dict]:
    """Indicators to draw on the chart for this strategy, following its current parameters."""
    sma = lambda n, label=None: dict(type="sma", length=int(n), label=label or f"SMA {int(n)}")
    out: dict[str, list[dict]] = {
        "regime_etf": [sma(p.get("sma_len", 200))],
        "xs_momentum": [sma(p.get("sma_trend", 200))],
        "rsi2_reversion": [sma(p.get("sma_trend", 200)), sma(p.get("sma_exit", 5)),
                           dict(type="rsi", length=int(p.get("rsi_len", 2)), label=f"RSI {int(p.get('rsi_len', 2))}",
                                levels=[p.get("entry_rsi", 10), p.get("exit_rsi", 70)])],
        "donchian_breakout": [dict(type="donchian", length=int(p.get("entry_len", 20)),
                                   label=f"{int(p.get('entry_len', 20))}-day high"),
                              dict(type="donchian_low", length=int(p.get("exit_len", 10)),
                                   label=f"{int(p.get('exit_len', 10))}-day low"),
                              sma(p.get("sma_trend", 200))],
        "ttm_squeeze": [dict(type="bb", length=int(p.get("bb_len", 20)), k=float(p.get("bb_k", 2.0)), label="Bollinger"),
                        dict(type="kc", length=int(p.get("kc_len", 20)), k=float(p.get("kc_k", 1.5)), label="Keltner"),
                        sma(p.get("sma_trend", 200))],
        "candle_confluence": [sma(p.get("sma_short", 20)), sma(p.get("sma_trend", 200))],
        "earnings_gap": [sma(50)],
        "anomaly_scanner": [sma(p.get("sma_trend", 50)), sma(p.get("sma_dip_trend", 200))],
    }
    if key in out:
        return out[key]
    if key in ("orb_v2", "orb_stocks_in_play", "noise_band_momentum", "last30_momentum", "gap_fill",
               "intraday_reversal"):
        return [dict(type="vwap", label="VWAP")]
    if key == "vwap_pullback":
        return [dict(type="vwap", label="VWAP"), dict(type="ema", length=int(p.get("ema_len", 20)),
                                                      label=f"EMA {int(p.get('ema_len', 20))}")]
    return []
