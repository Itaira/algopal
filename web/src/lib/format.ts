// Number, money and time formatting. Everything user-facing goes through these so the app reads the same everywhere.

const usd0 = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
const usd2 = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2 });
const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });

export const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

export function money(v: number | null | undefined, digits: 0 | 2 = 0): string {
  if (!isNum(v)) return "–";
  return (digits === 2 ? usd2 : usd0).format(v);
}

/** Signed money, e.g. +$1,240 / −$85 (true minus sign). */
export function moneySigned(v: number | null | undefined, digits: 0 | 2 = 0): string {
  if (!isNum(v)) return "–";
  const s = money(Math.abs(v), digits);
  return v > 0 ? `+${s}` : v < 0 ? `−${s}` : s;
}

export function price(v: number | null | undefined): string {
  if (!isNum(v)) return "–";
  return v >= 1000 ? v.toFixed(1) : v.toFixed(2);
}

/** Fraction to percent: 0.0123 -> "1.23%". */
export function pct(v: number | null | undefined, digits = 1): string {
  if (!isNum(v)) return "–";
  return `${(v * 100).toFixed(digits)}%`;
}

export function pctSigned(v: number | null | undefined, digits = 1): string {
  if (!isNum(v)) return "–";
  const s = `${Math.abs(v * 100).toFixed(digits)}%`;
  return v > 0 ? `+${s}` : v < 0 ? `−${s}` : s;
}

export function num(v: number | null | undefined, digits = 2): string {
  if (!isNum(v)) return "–";
  return v.toFixed(digits);
}

export function compactNum(v: number | null | undefined): string {
  return isNum(v) ? compact.format(v) : "–";
}

export function tone(v: number | null | undefined): "up" | "down" | "" {
  if (!isNum(v) || v === 0) return "";
  return v > 0 ? "up" : "down";
}

/** Backend timestamps are naive UTC ISO strings unless they carry an offset. */
export function parseTs(ts: string | null | undefined): Date | null {
  if (!ts) return null;
  const hasTz = /[zZ]|[+-]\d\d:?\d\d$/.test(ts);
  const d = new Date(hasTz ? ts : `${ts}Z`);
  return Number.isNaN(d.getTime()) ? null : d;
}

export function ago(ts: string | null | undefined, now = Date.now()): string {
  const d = parseTs(ts);
  if (!d) return "never";
  const s = Math.round((now - d.getTime()) / 1000);
  if (s < 0) return inTime(-s);
  if (s < 45) return `${s}s ago`;
  if (s < 3600) return `${Math.round(s / 60)}m ago`;
  if (s < 86400) return `${Math.round(s / 3600)}h ago`;
  return `${Math.round(s / 86400)}d ago`;
}

export function inTime(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `in ${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `in ${m}m`;
  const h = Math.floor(m / 60);
  if (h < 24) return `in ${h}h ${m % 60}m`;
  return `in ${Math.floor(h / 24)}d ${h % 24}h`;
}

export function until(ts: string | null | undefined, now = Date.now()): string {
  const d = parseTs(ts);
  return d ? inTime((d.getTime() - now) / 1000) : "–";
}

const etFmt = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", weekday: "short", hour: "2-digit", minute: "2-digit", hour12: false });
const localFmt = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
const timeFmt = new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" });
const dayFmt = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", year: "numeric" });

export const etTime = (ts: string | null | undefined) => {
  const d = parseTs(ts);
  return d ? `${etFmt.format(d)} ET` : "–";
};
export const localDateTime = (ts: string | null | undefined) => {
  const d = parseTs(ts);
  return d ? localFmt.format(d) : "–";
};
export const clockTime = (ts: string | null | undefined) => {
  const d = parseTs(ts);
  return d ? timeFmt.format(d) : "–";
};
export const day = (ts: string | null | undefined) => {
  const d = parseTs(ts);
  return d ? dayFmt.format(d) : "–";
};

export function duration(seconds: number | null | undefined): string {
  if (!isNum(seconds)) return "–";
  if (seconds < 60) return `${Math.round(seconds)}s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)} min`;
  if (seconds < 86400) return `${(seconds / 3600).toFixed(1)} h`;
  return `${(seconds / 86400).toFixed(1)} days`;
}

/** Cadence of an agent loop in words: 5 -> "every 5 s", 300 -> "every 5 min". */
export function cadence(interval: number): string {
  if (interval < 60) return `every ${Math.round(interval)} s`;
  if (interval < 3600) return `every ${Math.round(interval / 60)} min`;
  return `every ${Math.round(interval / 3600)} h`;
}

export const TIMEFRAME_LABEL: Record<string, string> = { daily: "Daily bars", "5m": "5-minute bars", "1m": "1-minute bars" };

/** Human names for agent keys when a strategy name is not available. */
export const AGENT_LABEL: Record<string, string> = {
  manager: "Risk manager",
  scanner: "Scanner",
  research: "News research",
  forecast: "Volatility forecast",
  stream: "Live data stream",
  intraday_scanner: "Stocks-in-play scanner",
  watchdog: "Behavior watchdog",
};
