import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { CheckCircle, MagicWand, MinusCircle, WarningCircle } from "@phosphor-icons/react";
import { api, useApi } from "../../lib/api";
import type { OptimizeJob, OptimizeRow, StrategyDetail } from "../../lib/types";
import { ago, duration, num, pctSigned, pct, tone } from "../../lib/format";
import { formatParam, sameValue } from "../../lib/params";
import { Button, InfoTip, Panel, Segmented } from "../../components/ui";
import { DataTable, type Column } from "../../components/DataTable";
import { toastError } from "../../components/toast";

const MODES = {
  quick: { label: "Quick", hint: "30 stocks, up to 12 combinations. About 1 to 3 minutes." },
  thorough: { label: "Thorough", hint: "80 stocks, up to 24 combinations. About 5 to 10 minutes." },
};

function ParamChips({ row, job, bot }: { row: OptimizeRow; job: OptimizeJob; bot: StrategyDetail }) {
  return (
    <div className="pchips">
      {job.varied.map((k) => {
        const diff = !sameValue(row.params[k], job.baseline[k]);
        return <span key={k} className={`pchip${diff ? " diff" : ""}`} title={bot.meta[k]?.label}>{bot.meta[k]?.label ?? k}: {formatParam(row.params[k], bot.meta[k])}</span>;
      })}
    </div>
  );
}

export function Optimize({ bot, onApply }: { bot: StrategyDetail; onApply: (p: Record<string, unknown>) => void }) {
  const qc = useQueryClient();
  const [mode, setMode] = useState<"quick" | "thorough">("quick");
  const [starting, setStarting] = useState(false);
  const latestKey = `/strategies/${bot.key}/optimize/latest`;
  const { data: latest } = useApi<OptimizeJob | null>(latestKey, {
    refetchInterval: (q) => {
      const d = q.state.data as OptimizeJob | null | undefined;
      return d && (d.status === "running" || d.status === "loading") ? 1500 : false;
    },
  });
  const job = latest ?? null;
  const running = job && (job.status === "running" || job.status === "loading");
  const weak = !!job?.reason.includes("evidence is weak");
  const varied = Object.entries(bot.meta).filter(([, m]) => m.opt?.length).map(([k, m]) => m.label ?? k);

  const start = async () => {
    setStarting(true);
    try {
      await api.post(`/strategies/${bot.key}/optimize`, { mode });
      qc.invalidateQueries({ queryKey: [latestKey] });
    } catch (e) {
      toastError(e);
    } finally {
      setStarting(false);
    }
  };
  const cancel = async () => {
    if (!job) return;
    await api.post(`/optimize/${job.id}/cancel`).catch(toastError);
    qc.invalidateQueries({ queryKey: [latestKey] });
  };

  const rows = job?.status === "done" ? [...job.rows].map((r, i) => ({ ...r, i })).sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99)) : [];
  const cols: Column<OptimizeRow & { i: number }>[] = [
    { key: "rank", header: "#", align: "right", width: 36, render: (r) => <span className="faint">{r.rank}</span> },
    { key: "params", header: "Settings tested", render: (r) => <>{r.i === 0 && <span className="tag" style={{ marginBottom: 4 }}>Current</span>}{job?.recommended === r.i && <span className="tag strong" style={{ marginBottom: 4 }}>Recommended</span>}{job && <ParamChips row={r} job={job} bot={bot} />}</> },
    { key: "iss", header: "Sharpe in-sample", info: "inSample", align: "right", render: (r) => num(r.is?.sharpe) },
    { key: "isr", header: "Return", align: "right", render: (r) => <span className={tone(r.is?.ret)}>{pctSigned(r.is?.ret)}</span> },
    { key: "ist", header: "Trades", align: "right", render: (r) => r.is?.trades ?? "–" },
    { key: "oos", header: "Sharpe out-of-sample", info: "outOfSample", align: "right", render: (r) => <b className={tone(r.oos?.sharpe)}>{num(r.oos?.sharpe)}</b> },
    { key: "oosr", header: "Return", align: "right", render: (r) => <span className={tone(r.oos?.ret)}>{pctSigned(r.oos?.ret)}</span> },
    { key: "oosd", header: "Max drop", info: "maxDrawdown", align: "right", render: (r) => pct(r.oos?.max_dd) },
    { key: "act", header: "", align: "right", render: (r) => r.error ? <span className="down" title={r.error}>Failed</span> : r.i === 0 ? null : <Button size="sm" variant={job?.recommended === r.i ? "primary" : "default"} onClick={() => onApply(r.params)}>Use these</Button> },
  ];

  return (
    <Panel title={<><MagicWand size={16} /> Optimize</>} sub={job?.finished ? `Last run ${ago(job.finished)}` : undefined}>
      <div style={{ display: "grid", gap: 16 }}>
        <p className="prose" style={{ fontSize: "var(--fs-13)" }}>
          Backtests different values of {varied.join(", ")} and ranks them on the first 70% of the history. Only settings that also hold up on
          the last 30%, which the ranking never saw, are recommended. Nothing changes until you choose a result and save it.
        </p>
        {!running && (
          <div className="btn-row">
            <Segmented label="Search size" value={mode} onChange={setMode} options={(Object.keys(MODES) as ("quick" | "thorough")[]).map((k) => ({ id: k, label: MODES[k].label, title: MODES[k].hint }))} />
            <span className="faint" style={{ fontSize: "var(--fs-12)" }}>{MODES[mode].hint}</span>
            <span style={{ flex: 1 }} />
            <Button variant="primary" icon={<MagicWand size={14} />} loading={starting} onClick={start}>Start optimizing</Button>
          </div>
        )}
        {running && job && (
          <div style={{ display: "grid", gap: 8 }}>
            <div className="meter-head">
              <span>{job.status === "loading" ? "Loading price history" : `Tested ${job.done} of ${job.total} combinations on ${job.symbols} stocks`}</span>
              <span className="faint">{job.eta_s ? `about ${duration(job.eta_s)} left` : ""}</span>
            </div>
            <div className="opt-progress" role="progressbar" aria-valuemin={0} aria-valuemax={job.total} aria-valuenow={job.done}><div style={{ width: `${(job.done / Math.max(1, job.total)) * 100}%` }} /></div>
            <div><Button size="sm" variant="ghost" onClick={cancel}>Cancel</Button></div>
          </div>
        )}
        {job?.status === "error" && <div className="err-box">The optimization failed: {job.error}</div>}
        {job?.status === "cancelled" && <p className="meter-note">The last optimization was cancelled.</p>}
        {job?.status === "done" && (
          <>
            <div className={`opt-verdict${job.recommended !== null && !weak ? " good" : ""}`}>
              <h3>{job.recommended !== null && !weak ? <CheckCircle size={18} weight="fill" className="up" /> : job.recommended !== null ? <WarningCircle size={18} weight="fill" style={{ color: "var(--warn)" }} /> : <MinusCircle size={18} weight="fill" className="faint" />}
                {job.recommended === null ? "Keep the current settings" : weak ? "Slightly better settings, weak evidence" : "Found better settings"}</h3>
              <p className="meter-note">{job.reason}</p>
              <p className="faint" style={{ fontSize: "var(--fs-12)" }}>
                Tested {job.total} combinations on {job.symbols} stocks from {job.period?.[0]} to {job.period?.[1]}. Out-of-sample period starts {job.split_date}.
                <InfoTip term="outOfSample" />
              </p>
              {job.recommended !== null && <div><Button variant="primary" size="sm" onClick={() => onApply(job.rows[job.recommended as number].params)}>Use recommended settings</Button></div>}
            </div>
            <DataTable label="Optimization results" columns={cols} rows={rows} rowKey={(r) => String(r.i)} />
            <ul className="opt-notes">{job.notes.map((n) => <li key={n}>{n}</li>)}</ul>
          </>
        )}
      </div>
    </Panel>
  );
}
