import { useCallback, useId, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { CircleNotch, Info } from "@phosphor-icons/react";
import { GLOSSARY } from "../lib/glossary";

/* ---------- Button ---------- */
type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "default" | "primary" | "ghost" | "danger";
  size?: "sm" | "md";
  loading?: boolean;
  icon?: ReactNode;
};
export function Button({ variant = "default", size = "md", loading, icon, className = "", children, disabled, ...rest }: BtnProps) {
  const cls = ["btn", variant !== "default" ? variant : "", size === "sm" ? "sm" : "", className].filter(Boolean).join(" ");
  return (
    <button type="button" className={cls} disabled={disabled || loading} aria-busy={loading || undefined} {...rest}>
      {loading ? <CircleNotch size={14} className="spin" /> : icon}
      {children}
    </button>
  );
}

/* ---------- Tooltip / InfoTip ---------- */
export function Tooltip({ text, children }: { text: ReactNode; children: (bind: TipBind) => ReactNode }) {
  const [pos, setPos] = useState<{ x: number; y: number; above: boolean } | null>(null);
  const id = useId();
  const show = useCallback((el: HTMLElement) => {
    const r = el.getBoundingClientRect();
    const above = r.bottom + 120 > window.innerHeight;
    setPos({ x: Math.min(Math.max(8, r.left + r.width / 2 - 150), window.innerWidth - 308), y: above ? r.top - 8 : r.bottom + 8, above });
  }, []);
  const bind: TipBind = {
    "aria-describedby": pos ? id : undefined,
    onMouseEnter: (e) => show(e.currentTarget),
    onMouseLeave: () => setPos(null),
    onFocus: (e) => show(e.currentTarget),
    onBlur: () => setPos(null),
  };
  return (
    <>
      {children(bind)}
      {pos &&
        createPortal(
          <div role="tooltip" id={id} className="tooltip" style={{ left: pos.x, top: pos.y, transform: pos.above ? "translateY(-100%)" : undefined }}>
            {text}
          </div>,
          document.body,
        )}
    </>
  );
}
type TipBind = {
  "aria-describedby"?: string;
  onMouseEnter: (e: React.MouseEvent<HTMLElement>) => void;
  onMouseLeave: () => void;
  onFocus: (e: React.FocusEvent<HTMLElement>) => void;
  onBlur: () => void;
};

/** Small (i) that explains a term. `term` looks up the glossary; `text` overrides it. */
export function InfoTip({ term, text, label }: { term?: string; text?: ReactNode; label?: string }) {
  const body = text ?? (term ? GLOSSARY[term] : null);
  if (!body) return null;
  return (
    <Tooltip text={body}>
      {(bind) => (
        <button type="button" className="info-btn" aria-label={`What is ${label ?? term}?`} {...bind}>
          <Info size={13} weight="bold" />
        </button>
      )}
    </Tooltip>
  );
}

/* ---------- Panel ---------- */
export function Panel({ title, info, sub, actions, children, flush, foot, className = "", id }: {
  title?: ReactNode; info?: string; sub?: ReactNode; actions?: ReactNode; children: ReactNode; flush?: boolean; foot?: ReactNode; className?: string; id?: string;
}) {
  return (
    <section className={`panel ${className}`} id={id} aria-label={typeof title === "string" ? title : undefined}>
      {(title || actions) && (
        <header className="panel-head">
          {title && <h2>{title}{info && <InfoTip term={info} label={typeof title === "string" ? title : info} />}</h2>}
          {sub && <span className="sub">{sub}</span>}
          <span className="spacer" />
          {actions}
        </header>
      )}
      <div className={`panel-body${flush ? " flush" : ""}`}>{children}</div>
      {foot && <footer className="panel-foot">{foot}</footer>}
    </section>
  );
}

/* ---------- Stat ---------- */
export function Stat({ label, value, sub, tone, info }: { label: string; value: ReactNode; sub?: ReactNode; tone?: "up" | "down" | ""; info?: string }) {
  return (
    <div className="stat">
      <span className="k">{label}{info && <InfoTip term={info} label={label} />}</span>
      <span className={`v ${tone ?? ""}`}>{value}</span>
      {sub !== undefined && <span className="s">{sub}</span>}
    </div>
  );
}

/* ---------- State ---------- */
const STATE_WORDS: Record<string, string> = { running: "Running", paused: "Paused", standby: "Standby", error: "Error", stopped: "Stopped", idle: "Idle" };
export function StateBadge({ state, enabled = true }: { state: string; enabled?: boolean }) {
  const s = !enabled ? "paused" : state;
  return (
    <span className="state">
      <span className={`dot ${s}`} />
      {!enabled ? "Disabled" : STATE_WORDS[state] ?? state}
    </span>
  );
}

export function EvidenceTag({ level }: { level: string }) {
  return <span className={`tag ${level}`}>{level[0].toUpperCase() + level.slice(1)} evidence</span>;
}

/* ---------- Tabs / Segmented ---------- */
export function Tabs<T extends string>({ tabs, value, onChange, label }: {
  tabs: { id: T; label: ReactNode; count?: number; icon?: ReactNode }[]; value: T; onChange: (v: T) => void; label: string;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  return (
    <div className="tabs" role="tablist" aria-label={label}>
      {tabs.map((t, i) => (
        <button
          key={t.id}
          ref={(el) => { refs.current[i] = el; }}
          role="tab"
          aria-selected={t.id === value}
          tabIndex={t.id === value ? 0 : -1}
          onClick={() => onChange(t.id)}
          onKeyDown={(e) => {
            if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
            const j = (i + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
            refs.current[j]?.focus();
            onChange(tabs[j].id);
          }}
        >
          {t.icon}
          {t.label}
          {t.count !== undefined && <span className="count">{t.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function Segmented<T extends string>({ options, value, onChange, label }: {
  options: { id: T; label: ReactNode; title?: string }[]; value: T; onChange: (v: T) => void; label: string;
}) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.id} type="button" aria-pressed={o.id === value} title={o.title} onClick={() => onChange(o.id)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

/* ---------- Switch ---------- */
export function Switch({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <label className="switch">
      <input type="checkbox" role="switch" checked={checked} disabled={disabled} aria-label={label} onChange={(e) => onChange(e.target.checked)} />
      <span />
    </label>
  );
}

/* ---------- Empty / Skeleton / Error ---------- */
export function Empty({ icon, title, children, action, center }: { icon?: ReactNode; title: string; children?: ReactNode; action?: ReactNode; center?: boolean }) {
  return (
    <div className={`empty${center ? " center" : ""}`}>
      {icon}
      <h3>{title}</h3>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}

export function Skeleton({ rows = 3, height = 14 }: { rows?: number; height?: number }) {
  return (
    <div style={{ display: "grid", gap: 10, padding: 16 }} aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="skel" style={{ height, width: `${92 - ((i * 17) % 40)}%` }} />
      ))}
    </div>
  );
}

export function ErrorBox({ error, what }: { error: unknown; what: string }) {
  const msg = error instanceof Error ? error.message : String(error);
  return <div className="err-box" role="alert">Could not load {what}: {msg}. The page retries automatically.</div>;
}
