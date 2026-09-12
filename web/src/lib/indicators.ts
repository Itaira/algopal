// Indicator math for chart overlays, matching auto_invest/data/indicators.py closely enough to show what the bots see.
import type { Bar } from "./types";

export type Pt = { time: number; value: number };

export function sma(bars: Bar[], n: number): Pt[] {
  const out: Pt[] = [];
  let sum = 0;
  for (let i = 0; i < bars.length; i++) {
    sum += bars[i].close;
    if (i >= n) sum -= bars[i - n].close;
    if (i >= n - 1) out.push({ time: bars[i].time, value: sum / n });
  }
  return out;
}

export function ema(bars: Bar[], n: number): Pt[] {
  const out: Pt[] = [];
  const k = 2 / (n + 1);
  let e: number | null = null;
  for (let i = 0; i < bars.length; i++) {
    const c = bars[i].close;
    e = e === null ? c : c * k + e * (1 - k);
    if (i >= n - 1) out.push({ time: bars[i].time, value: e });
  }
  return out;
}

function trueRanges(bars: Bar[]): number[] {
  return bars.map((b, i) => (i === 0 ? b.high - b.low : Math.max(b.high - b.low, Math.abs(b.high - bars[i - 1].close), Math.abs(b.low - bars[i - 1].close))));
}

export function atr(bars: Bar[], n: number): (number | null)[] {
  const tr = trueRanges(bars);
  const out: (number | null)[] = [];
  let a: number | null = null;
  for (let i = 0; i < tr.length; i++) {
    if (i < n - 1) out.push(null);
    else if (a === null) {
      a = tr.slice(0, n).reduce((s, x) => s + x, 0) / n;
      out.push(a);
    } else {
      a = (a * (n - 1) + tr[i]) / n;
      out.push(a);
    }
  }
  return out;
}

export function bollinger(bars: Bar[], n: number, k: number): { upper: Pt[]; lower: Pt[] } {
  const upper: Pt[] = [];
  const lower: Pt[] = [];
  for (let i = n - 1; i < bars.length; i++) {
    const w = bars.slice(i - n + 1, i + 1).map((b) => b.close);
    const m = w.reduce((s, x) => s + x, 0) / n;
    const sd = Math.sqrt(w.reduce((s, x) => s + (x - m) ** 2, 0) / n);
    upper.push({ time: bars[i].time, value: m + k * sd });
    lower.push({ time: bars[i].time, value: m - k * sd });
  }
  return { upper, lower };
}

export function keltner(bars: Bar[], n: number, k: number): { upper: Pt[]; lower: Pt[] } {
  const mid = ema(bars, n);
  const a = atr(bars, n);
  const upper: Pt[] = [];
  const lower: Pt[] = [];
  const offset = bars.length - mid.length;
  mid.forEach((p, j) => {
    const v = a[j + offset];
    if (v === null) return;
    upper.push({ time: p.time, value: p.value + k * v });
    lower.push({ time: p.time, value: p.value - k * v });
  });
  return { upper, lower };
}

/** Highest high (or lowest low) of the previous n bars, excluding the current one: the breakout level. */
export function donchian(bars: Bar[], n: number, side: "high" | "low"): Pt[] {
  const out: Pt[] = [];
  for (let i = n; i < bars.length; i++) {
    const w = bars.slice(i - n, i);
    const v = side === "high" ? Math.max(...w.map((b) => b.high)) : Math.min(...w.map((b) => b.low));
    out.push({ time: bars[i].time, value: v });
  }
  return out;
}

const etDate = new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" });

/** Session-anchored VWAP (resets each New York trading day). */
export function vwap(bars: Bar[]): Pt[] {
  const out: Pt[] = [];
  let day = "";
  let pv = 0;
  let vol = 0;
  for (const b of bars) {
    const d = etDate.format(new Date(b.time * 1000));
    if (d !== day) {
      day = d;
      pv = 0;
      vol = 0;
    }
    const typical = (b.high + b.low + b.close) / 3;
    pv += typical * b.volume;
    vol += b.volume;
    if (vol > 0) out.push({ time: b.time, value: pv / vol });
  }
  return out;
}

/** Wilder RSI. */
export function rsi(bars: Bar[], n: number): Pt[] {
  const out: Pt[] = [];
  let gain = 0;
  let loss = 0;
  for (let i = 1; i < bars.length; i++) {
    const ch = bars[i].close - bars[i - 1].close;
    const g = Math.max(ch, 0);
    const l = Math.max(-ch, 0);
    if (i <= n) {
      gain += g / n;
      loss += l / n;
      if (i < n) continue;
    } else {
      gain = (gain * (n - 1) + g) / n;
      loss = (loss * (n - 1) + l) / n;
    }
    const rs = loss === 0 ? 100 : 100 - 100 / (1 + gain / loss);
    out.push({ time: bars[i].time, value: rs });
  }
  return out;
}
