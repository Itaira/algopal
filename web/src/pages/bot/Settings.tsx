import { useEffect, useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowCounterClockwise } from "@phosphor-icons/react";
import "../../styles/bot.css";
import { api } from "../../lib/api";
import type { ParamMeta, StrategyDetail } from "../../lib/types";
import { formatParam, GROUP_HELP, GROUP_ORDER, sameValue } from "../../lib/params";
import { Button, Segmented, Switch } from "../../components/ui";
import { Card } from "../../components/visual";
import { toast, toastError } from "../../components/toast";
import { Optimize } from "./Optimize";

type Draft = Record<string, unknown>;

function NumberControl({ m, value, onChange, name }: { m: ParamMeta; value: number; onChange: (v: number) => void; name: string }) {
  const scale = m.kind === "pct" ? 100 : 1;
  const [text, setText] = useState(String(+(value * scale).toFixed(4)));
  useEffect(() => setText(String(+(value * scale).toFixed(4))), [value, scale]);
  const lo = m.min ?? 0;
  const hi = m.max ?? Math.max(lo + 1, value * 2);
  const step = m.step ?? (m.kind === "int" || m.kind === "optional_int" ? 1 : 0.01);
  const fill = ((value - lo) / (hi - lo)) * 100;
  const commit = (raw: string) => {
    const n = Number(raw) / scale;
    if (raw.trim() !== "" && Number.isFinite(n)) onChange(m.kind === "int" || m.kind === "optional_int" ? Math.round(n) : n);
    else setText(String(+(value * scale).toFixed(4)));
  };
  const out = value < lo || value > hi;
  return (
    <>
      {m.min !== undefined && m.max !== undefined && (
        <input type="range" className="range" min={lo} max={hi} step={step} value={Math.min(hi, Math.max(lo, value))}
          style={{ ["--fill" as string]: `${Math.min(100, Math.max(0, fill))}%` }}
          onChange={(e) => onChange(Number(e.target.value))} aria-label={`${m.label} slider`} />
      )}
      <input className={`input num${out ? " invalid" : ""}`} id={`in-${name}`} inputMode="decimal" value={text}
        onChange={(e) => setText(e.target.value)} onBlur={(e) => commit(e.target.value)}
        onKeyDown={(e) => e.key === "Enter" && commit((e.target as HTMLInputElement).value)} aria-label={m.label} aria-invalid={out || undefined} />
      <span className="unit">{m.kind === "pct" ? "%" : m.kind === "money" ? "$" : m.unit ?? ""}</span>
    </>
  );
}

function ParamControl({ name, m, value, onChange }: { name: string; m: ParamMeta; value: unknown; onChange: (v: unknown) => void }) {
  switch (m.kind) {
    case "bool":
      return <Switch checked={!!value} onChange={onChange} label={m.label} />;
    case "choice":
      return <Segmented label={m.label} value={String(value)} onChange={onChange} options={(m.choices ?? []).map((c) => ({ id: c, label: c.replace(/_/g, " ") }))} />;
    case "time":
      return <input type="time" className="input" id={`in-${name}`} value={String(value)} onChange={(e) => onChange(e.target.value)} aria-label={m.label} style={{ width: 120 }} />;
    case "time_range": {
      const [a, b] = (Array.isArray(value) ? value : ["11:30", "13:30"]) as string[];
      return (
        <>
          <input type="time" className="input" id={`in-${name}`} value={a} onChange={(e) => onChange([e.target.value, b])} aria-label={`${m.label} start`} style={{ width: 110 }} />
          <span className="unit" style={{ minWidth: 0 }}>to</span>
          <input type="time" className="input" value={b} onChange={(e) => onChange([a, e.target.value])} aria-label={`${m.label} end`} style={{ width: 110 }} />
        </>
      );
    }
    case "symbols":
      return <input className="input" id={`in-${name}`} style={{ width: 220 }} value={Array.isArray(value) ? value.join(", ") : String(value)} aria-label={m.label} placeholder="SPY, QQQ"
        onChange={(e) => onChange(e.target.value.split(/[\s,]+/).filter(Boolean).map((s) => s.toUpperCase()))} />;
    case "optional_float":
    case "optional_int": {
      const on = value !== null && value !== undefined;
      const fallback = typeof m.default === "number" ? m.default : (m.opt?.find((x) => typeof x === "number") as number | undefined) ?? m.min ?? 1;
      return (
        <>
          <Switch checked={on} onChange={(v) => onChange(v ? fallback : null)} label={`${m.label} on or off`} />
          {on ? <NumberControl name={name} m={m} value={Number(value)} onChange={onChange} /> : <span className="unit" style={{ flex: 1 }}>Off</span>}
        </>
      );
    }
    default:
      return <NumberControl name={name} m={m} value={Number(value)} onChange={onChange} />;
  }
}

export function Settings({ bot, focus, onFocused }: { bot: StrategyDetail; focus: string | null; onFocused: () => void }) {
  const qc = useQueryClient();
  const [draft, setDraft] = useState<Draft>(() => ({ ...bot.params }));
  const [saving, setSaving] = useState(false);
  const [flash, setFlash] = useState<string | null>(null);
  useEffect(() => setDraft({ ...bot.params }), [bot.params]);

  // a parameter chip in the rulebook was clicked: bring its row into view and flash it
  useEffect(() => {
    if (!focus) return;
    const el = document.getElementById(`p-${focus}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
      setFlash(focus);
      (document.getElementById(`in-${focus}`) as HTMLInputElement | null)?.focus({ preventScroll: true });
      setTimeout(() => setFlash(null), 1700);
    }
    onFocused();
  }, [focus, onFocused]);

  const dirty = useMemo(() => Object.keys(draft).filter((k) => !sameValue(draft[k], bot.params[k])), [draft, bot.params]);
  const groups = useMemo(() => GROUP_ORDER.map((g) => ({ g, names: Object.keys(bot.meta).filter((k) => bot.meta[k].group === g) })).filter((x) => x.names.length), [bot.meta]);
  const customCount = Object.keys(bot.overrides).length;
  const total = Object.keys(bot.meta).length;

  const save = async () => {
    setSaving(true);
    try {
      const params = Object.fromEntries(dirty.map((k) => [k, draft[k]]));
      await api.put(`/strategies/${bot.key}/params`, { params });
      toast(`Saved ${dirty.length} setting${dirty.length === 1 ? "" : "s"}. The bot uses them from its next run.`);
      qc.invalidateQueries({ queryKey: [`/strategies/${bot.key}`] });
    } catch (e) {
      toastError(e);
    } finally {
      setSaving(false);
    }
  };
  const resetAll = async () => {
    try {
      await api.post(`/strategies/${bot.key}/params/reset`);
      toast("All settings are back to their defaults");
      qc.invalidateQueries({ queryKey: [`/strategies/${bot.key}`] });
    } catch (e) {
      toastError(e);
    }
  };
  const applyCandidate = (p: Record<string, unknown>) => {
    setDraft((d) => ({ ...d, ...p }));
    toast("Candidate settings loaded below. Review them, then save.");
    setTimeout(() => document.querySelector(".bot-savebar")?.scrollIntoView({ behavior: "smooth", block: "end" }), 50);
  };

  return (
    <>
      <Optimize bot={bot} onApply={applyCandidate} />
      <Card
        title="Settings"
        sub={customCount === 0 ? `All ${total} settings are at their defaults` : `${customCount} of ${total} changed from the defaults`}
        actions={customCount > 0 && <Button size="sm" variant="ghost" icon={<ArrowCounterClockwise size={14} />} onClick={resetAll}>Reset all to defaults</Button>}
        flush
        className="rise"
      >
        {groups.map(({ g, names }) => (
          <section className="pg" key={g} aria-label={`${g} settings`}>
            <div className="pg-head"><h3>{g}</h3><span>{GROUP_HELP[g]}</span></div>
            {names.map((name) => {
              const m = bot.meta[name];
              const isDirty = dirty.includes(name);
              const custom = !sameValue(draft[name], bot.defaults[name]);
              return (
                <div className={`prow${flash === name ? " flash" : ""}`} id={`p-${name}`} key={name}>
                  <div>
                    <div className="lbl">
                      {isDirty && <span className="dirty-dot" title="Unsaved change" aria-label="Unsaved change" />}
                      {m.label}
                      <code>{name}</code>
                      {custom && (
                        <button type="button" className="reset-one" title={`Back to default (${formatParam(bot.defaults[name], m)})`} aria-label={`Reset ${m.label} to default`}
                          onClick={() => setDraft((d) => ({ ...d, [name]: bot.defaults[name] }))}>
                          <ArrowCounterClockwise size={13} />
                        </button>
                      )}
                    </div>
                    <p className="help">{m.help} <span className="faint">Default {formatParam(bot.defaults[name], m)}{m.min !== undefined && m.max !== undefined ? `, range ${formatParam(m.min, m, true)} to ${formatParam(m.max, m)}` : ""}.</span></p>
                  </div>
                  <div className="ctl"><ParamControl name={name} m={m} value={draft[name]} onChange={(v) => setDraft((d) => ({ ...d, [name]: v }))} /></div>
                </div>
              );
            })}
          </section>
        ))}
        {dirty.length > 0 && (
          <div className="bot-savebar" role="region" aria-label="Unsaved changes">
            <span className="msg"><b>{dirty.length} unsaved change{dirty.length === 1 ? "" : "s"}</b>: {dirty.map((k) => bot.meta[k]?.label ?? k).join(", ")}</span>
            <Button variant="ghost" onClick={() => setDraft({ ...bot.params })}>Discard</Button>
            <Button variant="primary" loading={saving} onClick={save}>Save changes</Button>
          </div>
        )}
      </Card>
    </>
  );
}
