// Identity colors: every bot, phase and pipeline step gets its own hue from the palette (tokens.css --hue-1..8).
// Stable: a bot keeps its color everywhere in the app.
export const HUES = ["var(--hue-1)", "var(--hue-2)", "var(--hue-3)", "var(--hue-4)", "var(--hue-5)", "var(--hue-6)", "var(--hue-7)", "var(--hue-8)"];

const ORDER = ["regime_etf", "xs_momentum", "rsi2_reversion", "donchian_breakout", "ttm_squeeze", "candle_confluence", "orb_stocks_in_play",
  "earnings_gap", "orb_v2", "noise_band_momentum", "last30_momentum", "gap_fill", "vwap_pullback", "intraday_reversal",
  "manager", "scanner", "research", "forecast", "stream", "intraday_scanner"];

export function hueFor(key: string): string {
  let i = ORDER.indexOf(key);
  if (i < 0) {
    i = 0;
    for (const c of key) i = (i * 31 + c.charCodeAt(0)) >>> 0;
  }
  return HUES[i % HUES.length];
}

export const hueAt = (i: number) => HUES[((i % HUES.length) + HUES.length) % HUES.length];

/** Inline style that exposes a hue to CSS as --hue. */
export const hueStyle = (hue: string) => ({ ["--hue" as string]: hue }) as React.CSSProperties;
