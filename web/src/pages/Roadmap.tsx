import { useEffect, useMemo, useState, type ReactNode } from "react";
import { hueAt, hueStyle } from "../lib/hue";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Check, CheckCircle, Target, WarningCircle } from "@phosphor-icons/react";
import "../styles/roadmap.css";
import { api, useApi } from "../lib/api";
import { href } from "../lib/router";
import type { Roadmap as RoadmapT, RoadmapPhase } from "../lib/types";
import { Card, ArcGauge } from "../components/visual";
import { Empty, ErrorBox, Segmented, Skeleton } from "../components/ui";
import { toast, toastError } from "../components/toast";

type Filter = "all" | "open" | "done";

/** Tiny inline renderer: `code` spans only (the roadmap is written in plain sentences). */
function Inline({ text }: { text: string }) {
  const parts = text.split(/(`[^`]+`)/g);
  return <>{parts.map((p, i) => (p.startsWith("`") && p.endsWith("`") ? <code key={i}>{p.slice(1, -1)}</code> : <span key={i}>{p}</span>))}</>;
}

/** Progress bar with one segment per phase (a stepped sequence, so segments are labelled by phase). */
export function PhaseBar({ phases, labels = true }: { phases: RoadmapPhase[]; labels?: boolean }) {
  return (
    <div style={{ display: "grid", gap: 6, minWidth: 0 }}>
      <div className="rm-bar" role="img" aria-label={phases.map((p) => `${p.label || p.title}: ${p.done} of ${p.total} done`).join(", ")}>
        {phases.map((p, i) => <div key={p.id} className="rm-seg" style={hueStyle(hueAt(i))} title={`${p.label} ${p.title}: ${p.done} of ${p.total}`}><span style={{ width: `${p.total ? (p.done / p.total) * 100 : 0}%` }} /></div>)}
      </div>
      {labels && <div className="rm-seg-labels" aria-hidden="true">{phases.map((p, i) => <span key={p.id} style={{ color: hueAt(i) }}>{p.label ? p.label.replace("Phase ", "P") : ""} {p.title}</span>)}</div>}
    </div>
  );
}

/** Splits "a, b, and c." into bullet points for the success criteria. */
function criteriaList(s: string): string[] {
  return s.replace(/\.$/, "").split(/,\s*(?:and\s+)?/).map((x) => x.trim()).filter(Boolean).map((x) => x[0].toUpperCase() + x.slice(1));
}

export function useRoadmap() {
  return useApi<RoadmapT>("/roadmap", { refetchInterval: 30_000 });
}

export default function Roadmap() {
  const qc = useQueryClient();
  const { data, isLoading, error } = useRoadmap();
  const [filter, setFilter] = useState<Filter>("all");
  const [busy, setBusy] = useState<string | null>(null);
  const [flash, setFlash] = useState<string | null>(null);

  const toggle = async (id: string, done: boolean, title: string) => {
    setBusy(id);
    try {
      const next = await api.put<RoadmapT>(`/roadmap/${encodeURIComponent(id)}`, { done });
      qc.setQueryData(["/roadmap"], next);
      toast(done ? `Marked done: ${title}` : `Reopened: ${title}`);
    } catch (e) {
      toastError(e);
    } finally {
      setBusy(null);
    }
  };
  const jump = (id: string) => {
    setFilter("all");
    setTimeout(() => {
      document.getElementById(`rm-${id}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
      setFlash(id);
      setTimeout(() => setFlash(null), 1900);
    }, 30);
  };
  useEffect(() => {
    const id = new URLSearchParams(location.hash.split("?")[1] ?? "").get("item");
    if (id && data) jump(id);
    // only on first load with data
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [!!data]);

  const pct = data && data.total ? data.done / data.total : 0;
  const phases = useMemo(() => data?.phases ?? [], [data]);

  if (isLoading) return <div className="page"><Skeleton rows={10} /></div>;
  if (error || !data) return <div className="page"><ErrorBox error={error ?? "no data"} what="the roadmap" /></div>;

  const visible = (done: boolean) => filter === "all" || (filter === "done" ? done : !done);

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Roadmap</h1>
          <p>{data.intro}</p>
        </div>
      </div>

      <div className="bento stretch">
        <Card hero className="span-8 rm-hero rise" title="Progress to profitability">
          <div className="rm-top">
            <div>
              <span className="figure xl">{Math.round(pct * 100)}<span className="dec">%</span></span>
              <p className="sub">{data.done} of {data.total} items done across {phases.length} phases</p>
            </div>
            <ArcGauge size={170} thickness={14} label={`${data.done} of ${data.total} done`}
              segments={[{ value: pct, color: "var(--up)", label: `${data.done} done` }]}>
              <span className="faint" style={{ fontSize: "var(--fs-12)" }}>{data.total - data.done} to go</span>
            </ArcGauge>
          </div>
          <PhaseBar phases={phases} />
          {data.next ? (
            <div className="rm-next">
              <span className="k">Next up</span>
              <span className="t">{data.next.title}</span>
              <button type="button" className="btn sm" onClick={() => jump(data.next!.id)}>Show it <ArrowRight size={13} /></button>
            </div>
          ) : (
            <div className="rm-next" style={{ background: "var(--up-soft)", borderColor: "rgb(90 227 174 / 0.35)" }}>
              <CheckCircle size={18} weight="fill" className="up" /><span className="t">Every item is done. Review the success criteria against three months of paper results.</span>
            </div>
          )}
        </Card>
        <Card title="Success criteria" sub="What profitable means here" className="span-4 rise">
          <ul className="rm-criteria">
            {criteriaList(data.criteria).map((c) => <li key={c}><span className="ico"><Target size={15} weight="light" /></span><span style={{ paddingTop: 4 }}>{c}</span></li>)}
          </ul>
          {data.footer && <div className="rm-rule"><WarningCircle size={16} weight="fill" /><span>{data.footer}</span></div>}
        </Card>
      </div>

      <div className="rm-toolbar">
        <Segmented<Filter> label="Show items" value={filter} onChange={setFilter}
          options={[{ id: "all", label: `All ${data.total}` }, { id: "open", label: `Open ${data.total - data.done}` }, { id: "done", label: `Done ${data.done}` }]} />
        <span className="src">Source of truth: docs/{data.path}. Ticking an item here edits that file.</span>
      </div>

      {phases.map((p, pi) => {
        const items = p.items.filter((i) => visible(i.done));
        const complete = p.total > 0 && p.done === p.total;
        return (
          <Card key={p.id} className={`rm-phase rise${complete ? " complete" : ""}`} style={hueStyle(hueAt(pi))} flush
            title={<span className="rm-phase-title"><span className="lbl">{p.label}{complete && <span className="tag strong">Complete</span>}</span><span>{p.title}</span></span>}
            actions={
              <span className="rm-ring">
                <ArcGauge size={74} thickness={8} label={`${p.done} of ${p.total} done`} segments={[{ value: p.total ? p.done / p.total : 0, color: "var(--up)", label: "done" }]} />
                <span className="num">{p.done} of {p.total}</span>
              </span>
            }>
            {p.note && <p className="rm-phase-note" style={{ padding: "0 22px 8px" }}>{p.note}</p>}
            {items.length === 0 ? (
              <Empty title={filter === "done" ? "Nothing done in this phase yet" : "Everything in this phase is done"} />
            ) : (
              <ul className="rm-items">
                {items.map((i) => {
                  const isNext = data.next?.id === i.id;
                  return (
                    <li key={i.id} id={`rm-${i.id}`} className={`rm-item${i.done ? " done" : ""}${isNext ? " is-next" : ""}${flash === i.id ? " flash" : ""}`}>
                      <button type="button" className="rm-check" role="checkbox" aria-checked={i.done} disabled={busy === i.id}
                        aria-label={`${i.done ? "Reopen" : "Mark done"}: ${i.title}`} onClick={() => toggle(i.id, !i.done, i.title)}>
                        <Check size={14} weight="bold" />
                      </button>
                      <div>
                        <div className="t">{i.title}{isNext && <span className="tag moderate">Next up</span>}</div>
                        {i.text && <p className="d"><Inline text={i.text} /></p>}
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>
        );
      })}
    </div>
  );
}

/** Compact roadmap card for the Overview. */
export function RoadmapMini({ action }: { action?: ReactNode }) {
  const { data } = useRoadmap();
  if (!data) return null;
  return (
    <Card title="Profitability roadmap" sub={`${data.done} of ${data.total} done`} className="rise" actions={action}>
      <div className="rm-mini">
        <div className="rm-mini-row">
          <span className="figure md">{data.total ? Math.round((data.done / data.total) * 100) : 0}<span className="dec">%</span></span>
          <PhaseBar phases={data.phases} />
        </div>
        {data.next && (
          <a className="rm-next" href={href("/roadmap", { item: data.next.id })} style={{ color: "inherit", textDecoration: "none" }}>
            <span className="k">Next up</span><span className="t">{data.next.title}</span><ArrowRight size={14} />
          </a>
        )}
      </div>
    </Card>
  );
}
