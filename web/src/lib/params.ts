import type { ParamMeta } from "./types";

const trim = (n: number, max = 4) => Number(n.toFixed(max)).toString();

/** Display a parameter value the way a person would say it. `bare` drops the unit (the sentence already has it). */
export function formatParam(v: unknown, m: ParamMeta | undefined, bare = false): string {
  if (v === null || v === undefined) return "off";
  if (!m) return Array.isArray(v) ? v.join(", ") : String(v);
  switch (m.kind) {
    case "bool":
      return v ? "on" : "off";
    case "pct":
      return `${trim(Number(v) * 100, 2)}%`;
    case "money":
      return Number(v) >= 100000 ? `$${(Number(v) / 1e6).toFixed(Number(v) % 1e6 ? 1 : 0)}M` : `$${trim(Number(v), 2)}`;
    case "time":
      return String(v);
    case "time_range":
      return Array.isArray(v) ? `${v[0]}–${v[1]}` : String(v);
    case "symbols":
      return Array.isArray(v) ? v.join(", ") : String(v);
    case "choice":
      return String(v).replace(/_/g, " ");
    default: {
      const n = Number(v);
      const unit = m.unit ?? "";
      if (bare || !unit) return trim(n);
      if (unit === "R") return `${trim(n)}R`;
      if (unit === "σ" || unit === "×") return `${trim(n)}${unit}`;
      if (unit.startsWith("×")) return `${trim(n)}${unit}`;
      if (unit === "$") return `$${trim(n, 2)}`;
      const u = n === 1 && /s$/.test(unit) ? unit.slice(0, -1) : unit;
      return `${trim(n)} ${u}`;
    }
  }
}

export type Piece = { text: string } | { param: string };

/** Split a rule template like "RSI({rsi_len}) drops below {entry_rsi}" into text and parameter pieces. */
export function parseTemplate(t: string): Piece[] {
  const out: Piece[] = [];
  const re = /\{(\w+)\}/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(t))) {
    if (m.index > last) out.push({ text: t.slice(last, m.index) });
    out.push({ param: m[1] });
    last = m.index + m[0].length;
  }
  if (last < t.length) out.push({ text: t.slice(last) });
  return out;
}

/** True when the sentence right after a placeholder already names the unit ("{n}-day", "{n} days", "RSI({n})"). */
export function unitInText(after: string, m: ParamMeta | undefined): boolean {
  if (/^[-)]/.test(after)) return true;
  const u = m?.unit?.split(" ")[0];
  return !!u && after.trimStart().toLowerCase().startsWith(u.toLowerCase().replace(/s$/, ""));
}

export const GROUP_ORDER: ParamMeta["group"][] = ["Entry", "Exit", "Risk", "Filters", "Timing"];
export const GROUP_HELP: Record<string, string> = {
  Entry: "What must be true before the bot buys.",
  Exit: "When and how the bot sells.",
  Risk: "How far away the stop is and how big each position is.",
  Filters: "Which stocks the bot is allowed to consider.",
  Timing: "When during the day the bot may act.",
};

export function sameValue(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}
