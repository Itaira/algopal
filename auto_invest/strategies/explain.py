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
        buys_when=["SPY or QQQ closes above its 200-day moving average",
                   "and its 12-month return beats the T-bill rate"],
        sells_when=["Either condition fails", "or the trailing stop (4 ATR under the high) is hit"],
        risk="Stop 3 ATR under the entry, then a chandelier trail. Trades rarely, a few times a year.",
        edge="Long-term trend filters avoid the worst of bear markets, when volatility and losses cluster.",
        fails_when="Choppy markets that cross the average back and forth cause small repeated losses.",
        holding="Weeks to months"),
    "xs_momentum": dict(
        summary="Once a month, buys the stocks that rose the most over the past year (skipping the last "
                "month) and holds them until the next rebalance.",
        buys_when=["At the monthly rebalance, a stock ranks in the top 20 by 12-month return excluding the last month",
                   "its score is positive and price is above the 200-day average"],
        sells_when=["At the next rebalance it drops out: score negative or below the 200-day average",
                    "or the trailing stop is hit in between"],
        risk="Each position sized so calm and volatile stocks carry similar risk (15% target volatility). "
             "3 ATR stop.",
        edge="Momentum is one of the most replicated effects in finance: winners tend to keep winning for months.",
        fails_when="Sharp market reversals, when last year's losers rebound hardest (momentum crashes).",
        holding="About a month per rebalance"),
    "rsi2_reversion": dict(
        summary="Buys short, sharp dips in stocks that are in a long-term uptrend, and sells on the bounce "
                "a few days later.",
        buys_when=["Price is above the 200-day average (uptrend)", "RSI(2) drops below 10 (a sharp 1-2 day dip)",
                   "ADX below 30 (not a runaway trend)", "no earnings report this week"],
        sells_when=["Close back above the 5-day average", "or RSI(2) rises above 70",
                    "or after 7 days", "or the 3 ATR disaster stop"],
        risk="Wide disaster stop because the normal exit is the bounce. Many small wins, fewer bigger losses.",
        edge="Short-term overreactions in healthy stocks tend to revert within days.",
        fails_when="In crashes, dips keep falling; the uptrend filter reduces but does not remove this.",
        holding="1 to 7 days"),
    "donchian_breakout": dict(
        summary="Classic trend following: buys a stock breaking to a new 20-day high and rides the trend "
                "until it breaks a 10-day low.",
        buys_when=["Close above the highest high of the previous 20 days", "price above the 200-day average",
                   "volatility (ATR) rising"],
        sells_when=["Close below the lowest low of the last 10 days", "or the 3 ATR trailing stop"],
        risk="Initial stop 2 ATR under the entry. Wins are rare but large; most trades are small losses.",
        edge="Trends persist more often than chance; cutting losses fast and letting winners run captures that.",
        fails_when="Range-bound markets produce many false breakouts.",
        holding="Weeks"),
    "ttm_squeeze": dict(
        summary="Waits for a stock to go unusually quiet, then buys when it breaks out of that quiet period "
                "upward.",
        buys_when=["Bollinger Bands were inside the Keltner Channel for 6+ days (a squeeze)",
                   "the squeeze releases with positive momentum", "price above the 200-day average"],
        sells_when=["Momentum histogram negative for 2 days", "or the 3 ATR trailing stop",
                    "or the 1.5 ATR initial stop"],
        risk="Tight initial stop. Runs on a small slice because evidence is weak.",
        edge="Volatility clusters: quiet periods are often followed by larger moves.",
        fails_when="The release goes the wrong way or fizzles.",
        holding="Days to weeks"),
    "candle_confluence": dict(
        summary="Trades bullish candlestick patterns only when several other signs agree: an uptrend, a "
                "pullback, support and heavy volume.",
        buys_when=["A bullish reversal pattern (hammer, engulfing, morning star...) in a 200-day uptrend",
                   "price pulled back below the 20-day average", "pattern bar volume at least 1.5x average",
                   "low within 1 ATR of the 20-day low", "then price trades above the pattern high"],
        sells_when=["Target at 2x the risk", "or RSI(2) above 70", "or after 10 days",
                    "or the stop under the pattern low"],
        risk="Stop just under the pattern low, so risk per share is small and clear.",
        edge="Patterns alone are coin flips; combined with trend, support and volume they become more selective.",
        fails_when="Strong downtrends where every bounce fails.",
        holding="Days"),
    "orb_stocks_in_play": dict(
        summary="The original 5-minute opening range breakout, superseded by the 1-minute version and kept "
                "for comparison. Disabled by default (0% capital).",
        buys_when=["A stock with unusual volume breaks above its first 5-minute candle"],
        sells_when=["Stop at 0.1 daily ATR", "or VWAP loss", "or the close"],
        risk="Very tight stop, flat by the close.",
        edge="Stocks in play move directionally after the open.",
        fails_when="Costs eat the small edge on 5-minute bars.",
        holding="Minutes to hours"),
    "earnings_gap": dict(
        summary="Buys stocks that gap up strongly on earnings with heavy volume and hold their gains all "
                "day, betting on post-earnings drift.",
        buys_when=["Opens at least 5% above the prior close", "volume at least 3x average",
                   "closes in the top quarter of the day's range", "news tone not strongly negative"],
        sells_when=["Chandelier trail 3 ATR under the high", "or after 20 days", "or the stop at the gap-day low"],
        risk="Stop at the gap-day low: if the gap fails, the trade is wrong.",
        edge="Prices under-react to earnings surprises and keep drifting for weeks.",
        fails_when="Broad market sell-offs overwhelm stock-specific news.",
        holding="Days to 4 weeks"),
    "orb_v2": dict(
        summary="Each morning, buys the day's most active stocks when they break above their first "
                "5 minutes of trading, and closes everything by the end of the day.",
        buys_when=["Stock is 'in play': high relative volume at the open, price and range above minimums",
                   "the first 5-minute candle closed up and is not a doji",
                   "price breaks above that candle's high before 15:30"],
        sells_when=["Stop just under the opening range low", "or the close (no overnight holds)"],
        risk="Small stop, small slice (10% of capital), intraday only, day loss cap.",
        edge="Stocks with news-driven volume often trend in the direction of the opening move.",
        fails_when="Quiet days and false breakouts; costs matter a lot at this speed.",
        holding="Minutes to hours"),
    "noise_band_momentum": dict(
        summary="Trades SPY and QQQ intraday when price breaks out of its normal range for that time of day, "
                "riding the move until it fades.",
        buys_when=["Checked every 5 minutes between 09:35 and 15:30",
                   "price leaves the 'noise band', the usual distance from the open for that minute, on the upside"],
        sells_when=["Price falls back into the band", "or below VWAP (trailing stop)", "or the close"],
        risk="Stop at the higher of VWAP and the lower band; sized to a daily volatility target.",
        edge="Index moves that exceed normal intraday noise tend to continue into the close (published research "
             "on SPY).",
        fails_when="Range days that poke out of the band and reverse.",
        holding="Minutes to hours"),
    "last30_momentum": dict(
        summary="At 15:30 buys SPY/QQQ if the first half hour of the day was clearly positive, and sells at "
                "the close.",
        buys_when=["The 09:30-10:00 return was positive", "and bigger than half a typical half-hour move",
                   "it is 15:30 ET"],
        sells_when=["At the close (market-on-close)", "or the 0.3% stop"],
        risk="Holds only 30 minutes with a tight stop.",
        edge="The first half hour's direction predicts the last half hour's in index ETFs (intraday momentum "
             "studies).",
        fails_when="Days where late news reverses the tape.",
        holding="30 minutes"),
    "gap_fill": dict(
        summary="Buys small gap-downs that start recovering in the first 15 minutes, targeting a return to "
                "the previous close.",
        buys_when=["Stock opens slightly lower (gap up to 0.3 daily ATR)", "no earnings and no bad news",
                   "the first 15-minute candle closes back toward the prior close"],
        sells_when=["Target: the previous close (gap filled)", "or the 0.6 ATR stop", "or 11:00 ET",
                    "or the close"],
        risk="Small, defined risk, exits by 11:00 if nothing happens.",
        edge="Small overnight gaps without a catalyst often fill early in the session.",
        fails_when="The gap reflects real news the filters missed.",
        holding="Up to 90 minutes"),
    "vwap_pullback": dict(
        summary="On strong trend days, buys the first pullback to VWAP when a bullish candle confirms the "
                "bounce.",
        buys_when=["High relative volume and ADX above 25 (a trend day)", "VWAP rising, price above the 20 EMA",
                   "price pulls back to VWAP and holds", "a bullish reversal candle forms, then its high breaks"],
        sells_when=["Half off at +1R and stop to breakeven", "trail to VWAP",
                    "exit if no progress after 30 bars", "or the close"],
        risk="Stop 0.3 daily ATR under the entry; partial profit early.",
        edge="Institutions buy near VWAP on trend days, so first pullbacks often hold.",
        fails_when="The trend day ends; VWAP breaks and the pullback becomes a reversal.",
        holding="Minutes to hours"),
    "intraday_reversal": dict(
        summary="On quiet, sideways days, buys sharp drops to 2 standard deviations below VWAP when a "
                "reversal candle appears, targeting a return to VWAP.",
        buys_when=["The day is classified as a range day with normal volume",
                   "price reaches the -2σ VWAP band", "a bullish reversal candle forms on a volume spike"],
        sells_when=["Target at VWAP", "or the stop 0.5σ under the low", "or after 30 minutes", "or the close"],
        risk="Tight stop, max 2 trades per stock per day, small slice.",
        edge="On range days price oscillates around VWAP; extremes tend to revert.",
        fails_when="The day turns into a trend day and the drop keeps going.",
        holding="Up to 30 minutes"),
}

AGENTS: dict[str, dict] = {
    "manager": dict(
        summary="The supervisor. Every minute it checks the whole account against the risk limits and can "
                "halt all trading.",
        does=["Marks positions to market and records equity", "Runs the circuit breaker: daily loss, drawdown "
              "ladder, losing streaks", "Publishes the market regime (risk-on or risk-off)",
              "Watches every agent and restarts stuck ones"],
        produces="Equity curve, breaker state, regime flag"),
    "scanner": dict(
        summary="Builds the daily watchlist the swing bots trade from.",
        does=["Every 15 minutes ranks the S&P 500 plus key ETFs by liquidity, volatility, "
              "momentum and relative volume", "Keeps the top names as the watchlist"],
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
    "intraday_scanner": dict(
        summary="Picks today's 'stocks in play' for the intraday bots.",
        does=["Between 09:35 and 10:30 ET ranks stocks by opening relative volume, gap and news catalyst",
              "Subscribes the stream to the winners"],
        produces="Stocks-in-play list for the day"),
}


def overlays(key: str, p: dict) -> list[dict]:
    """Indicators to draw on the chart for this strategy, following its current parameters."""
    sma = lambda n, label=None: dict(type="sma", length=int(n), label=label or f"SMA {int(n)}")  # noqa: E731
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
