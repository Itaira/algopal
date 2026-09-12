import type { ReactNode } from "react";
import { ArrowDownRight, ArrowUpRight } from "@phosphor-icons/react";
import { isNum } from "../lib/format";
import { InfoTip } from "./ui";

/* ---------- Card ---------- */
/** The standard surface. `hero` wraps it in a double bezel with an accent glow. */
export function Card({ title, sub, info, actions, children, flush, hero, glow, className = "", id, style }: {
  title?: ReactNode; sub?: ReactNode; info?: string; actions?: ReactNode; children: ReactNode; flush?: boolean; hero?: boolean; glow?: boolean;
  className?: string; id?: string; style?: React.CSSProperties;
}) {
  const inner = (
    <section className={`card${glow || hero ? " glow" : ""} ${hero ? "" : className}`} id={hero ? undefined : id} style={hero ? undefined : style}
      aria-label={typeof title === "string" ? title : undefined}>
      {(title || actions) && (
        <header className="card-head">
          {title && <h2>{title}{info && <InfoTip term={info} label={typeof title === "string" ? title : info} />}</h2>}
          {sub && <span className="sub">{sub}</span>}
          <span className="spacer" />
          {actions}
        </header>
      )}
      <div className={`card-body${flush ? " flush" : ""}`}>{children}</div>
    </section>
  );
  return hero ? <div className={`hero-shell ${className}`} id={id} style={style}>{inner}</div> : inner;
}

/* ---------- Figure ---------- */
/** A big number the way the references set it: light weight, dim currency, dim cents, optional unit. */
export function Figure({ value, size = "lg", currency = "$", decimals = 2, unit, signed }: {
  value: number | null | undefined; size?: "xl" | "lg" | "md"; currency?: string; decimals?: number; unit?: string; signed?: boolean;
}) {
  if (!isNum(value)) return <span className={`figure ${size}`}>–</span>;
  const abs = Math.abs(value);
  const [int, dec] = abs.toFixed(decimals).split(".");
  const sign = value < 0 ? "−" : signed && value > 0 ? "+" : "";
  return (
    <span className={`figure ${size}`} aria-label={`${sign}${currency}${abs.toFixed(decimals)}${unit ? " " + unit : ""}`}>
      {sign && <span>{sign}</span>}
      {currency && <span className="cur">{currency}</span>}
      <span>{Number(int).toLocaleString("en-US")}</span>
      {dec !== undefined && <span className="dec">.{dec}</span>}
      {unit && <span className="unit">{unit}</span>}
    </span>
  );
}

/* ---------- DeltaPill ---------- */
/** Signed change in a soft pill. `pct` is a fraction (0.012 = 1.2%). */
export function DeltaPill({ pct, money, size, title }: { pct?: number | null; money?: number | null; size?: "lg"; title?: string }) {
  const v = isNum(pct) ? pct : isNum(money) ? money : null;
  if (v === null) return <span className="delta">–</span>;
  const dir = v > 0 ? "up" : v < 0 ? "down" : "";
  const text = isNum(pct)
    ? `${(Math.abs(pct) * 100).toFixed(2)}%`
    : `$${Math.abs(money as number).toLocaleString("en-US", { maximumFractionDigits: 0 })}`;
  return (
    <span className={`delta ${dir} ${size ?? ""}`} title={title}>
      {dir === "up" ? <ArrowUpRight size={12} weight="bold" /> : dir === "down" ? <ArrowDownRight size={12} weight="bold" /> : null}
      {text}
    </span>
  );
}

/* ---------- SymbolTile ---------- */
const TILE_HUES = [228, 262, 196, 32, 160, 300, 14, 250];
/** Stands in for a company logo: ticker initials on a tinted tile (hue from a hash of the ticker, low chroma). */
export function SymbolTile({ symbol, size }: { symbol: string; size?: "sm" | "lg" }) {
  let h = 0;
  for (const c of symbol) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  const hue = TILE_HUES[h % TILE_HUES.length];
  const style = {
    "--tile-a": `oklch(0.34 0.07 ${hue})`,
    "--tile-b": `oklch(0.2 0.035 ${hue})`,
    "--tile-ink": `oklch(0.9 0.05 ${hue})`,
  } as React.CSSProperties;
  return <span className={`symtile${size ? ` ${size}` : ""}`} style={style} aria-hidden="true">{symbol.replace(/[^A-Z]/gi, "").slice(0, 4)}</span>;
}

export function SymbolCell({ symbol, sub }: { symbol: string; sub?: ReactNode }) {
  return (
    <span className="sym-cell">
      <SymbolTile symbol={symbol} />
      <span style={{ minWidth: 0 }}>
        <span className="t">{symbol}</span>
        {sub && <div className="s">{sub}</div>}
      </span>
    </span>
  );
}

/* ---------- Sparkline ---------- */
/** 2px line, 10% area wash, end dot with a surface ring. Color follows direction unless given. */
export function Sparkline({ values, width = 120, height = 36, color, label }: { values: number[]; width?: number; height?: number; color?: string; label?: string }) {
  if (!values || values.length < 2) return <svg className="spark" width={width} height={height} aria-hidden="true" />;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const pad = 4;
  const x = (i: number) => (i / (values.length - 1)) * (width - pad * 2) + pad;
  const y = (v: number) => height - pad - ((v - min) / span) * (height - pad * 2);
  const pts = values.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`);
  const up = values[values.length - 1] >= values[0];
  const c = color ?? (up ? "var(--up)" : "var(--down)");
  const id = `sg${Math.round(values[0] * 1000) % 100000}${values.length}${width}`;
  return (
    <svg className="spark" width={width} height={height} viewBox={`0 0 ${width} ${height}`} role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true}>
      <defs>
        <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0%" stopColor={c} stopOpacity="0.22" />
          <stop offset="100%" stopColor={c} stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={`M${pts.join("L")}L${x(values.length - 1)},${height}L${x(0)},${height}Z`} fill={`url(#${id})`} />
      <polyline points={pts.join(" ")} fill="none" stroke={c} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
      <circle cx={x(values.length - 1)} cy={y(values[values.length - 1])} r="3.5" fill={c} stroke="var(--card-base)" strokeWidth="2" />
    </svg>
  );
}

/* ---------- ArcGauge ---------- */
/** Semicircle gauge. Segments are fractions of the whole (sum <= 1); a 2px surface gap separates them. */
export function ArcGauge({ segments, size = 240, thickness = 18, children, label }: {
  segments: { value: number; color: string; label: string }[]; size?: number; thickness?: number; children?: ReactNode; label: string;
}) {
  const r = (size - thickness) / 2;
  const cx = size / 2;
  const cy = size / 2;
  const circ = Math.PI * r;
  const gap = 3;
  let acc = 0;
  const arc = (from: number, to: number) => {
    const a0 = Math.PI * (1 - from);
    const a1 = Math.PI * (1 - to);
    const p0 = [cx + r * Math.cos(a0), cy - r * Math.sin(a0)];
    const p1 = [cx + r * Math.cos(a1), cy - r * Math.sin(a1)];
    return `M${p0[0]},${p0[1]} A${r},${r} 0 0 1 ${p1[0]},${p1[1]}`;
  };
  return (
    <div style={{ position: "relative", width: size, maxWidth: "100%", aspectRatio: `${size} / ${size / 2 + thickness / 2}` }}>
      <svg viewBox={`0 0 ${size} ${size / 2 + thickness / 2}`} width="100%" role="img" aria-label={label}>
        <path d={arc(0, 1)} stroke="rgb(255 255 255 / 0.07)" strokeWidth={thickness} fill="none" strokeLinecap="round" />
        {segments.filter((s) => s.value > 0.002).map((s) => {
          const from = acc;
          acc = Math.min(1, acc + s.value);
          const len = (acc - from) * circ;
          return (
            <path key={s.label} d={arc(from, acc)} stroke={s.color} strokeWidth={thickness} fill="none" strokeLinecap="round"
              strokeDasharray={`${Math.max(0, len - gap)} ${circ}`}>
              <title>{s.label}</title>
            </path>
          );
        })}
      </svg>
      <div style={{ position: "absolute", left: 0, right: 0, bottom: 0, display: "grid", justifyItems: "center", gap: 4, textAlign: "center" }}>{children}</div>
    </div>
  );
}

/* ---------- Legend row ---------- */
export function LegendDot({ color, label, value }: { color: string; label: ReactNode; value?: ReactNode }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 10, fontSize: "var(--fs-13)" }}>
      <span style={{ width: 10, height: 10, borderRadius: 3, background: color, flex: "none" }} />
      <span className="muted" style={{ flex: 1 }}>{label}</span>
      {value !== undefined && <span className="num">{value}</span>}
    </div>
  );
}
