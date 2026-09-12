import { useLive } from "../lib/live";
import { useAgentExplain, useStats, useStrategies, SUPPORT_AGENTS } from "../lib/hooks";
import type { AgentStatus } from "../lib/types";
import { ago, cadence, moneySigned, pct, tone, AGENT_LABEL } from "../lib/format";
import { navigate } from "../lib/router";
import { DataTable, type Column } from "../components/DataTable";
import { EvidenceTag, Panel, Skeleton, StateBadge } from "../components/ui";

type Row = AgentStatus & { title: string; summary: string; evidence?: string; kind: "swing" | "fast" | "support" };

export function Bots() {
  const live = useLive();
  const { data: strategies } = useStrategies();
  const { data: stats } = useStats();
  const { data: agentsExplain } = useAgentExplain();
  if (!live) return <div className="page"><Skeleton rows={10} /></div>;

  const rows: Row[] = live.status.agents.map((a) => {
    const st = strategies?.find((s) => s.key === a.name);
    return {
      ...a,
      title: st?.name ?? AGENT_LABEL[a.name] ?? a.name,
      summary: st?.summary ?? agentsExplain?.[a.name]?.summary ?? "",
      evidence: st?.evidence,
      kind: !a.timeframe ? "support" : a.timeframe === "daily" ? "swing" : "fast",
    };
  });

  const botCols: Column<Row>[] = [
    { key: "bot", header: "Bot", render: (r) => <><div className="cell-title">{r.title}</div><div className="cell-sub" title={r.summary}>{r.summary}</div></> },
    { key: "ev", header: "Evidence", info: "evidence", render: (r) => r.evidence && <EvidenceTag level={r.evidence} /> },
    { key: "state", header: "State", render: (r) => <StateBadge state={r.state} enabled={r.enabled} /> },
    { key: "cap", header: "Capital", info: "capital", align: "right", render: (r) => <span className={(r.weight ?? 0) === 0 ? "faint" : ""}>{pct(r.weight ?? 0, 0)}</span> },
    { key: "trades", header: "Trades", align: "right", render: (r) => stats?.[r.name]?.trades ?? 0 },
    { key: "win", header: "Win rate", info: "winRate", align: "right", render: (r) => pct(stats?.[r.name]?.win_rate, 0) },
    { key: "pnl", header: "P&L", align: "right", render: (r) => { const s = stats?.[r.name]; const v = s ? s.realized + s.unrealized : 0; return <span className={tone(v)}>{moneySigned(v)}</span>; } },
    { key: "last", header: "Last run", align: "right", render: (r) => <span className="muted nowrap">{ago(r.last_run)}</span> },
  ];
  const supportCols: Column<Row>[] = [
    { key: "bot", header: "Agent", render: (r) => <><div className="cell-title">{r.title}</div><div className="cell-sub" title={r.summary}>{r.summary}</div></> },
    { key: "state", header: "State", render: (r) => <StateBadge state={r.state} /> },
    { key: "cad", header: "Runs", render: (r) => <span className="muted nowrap">{cadence(r.interval)}</span> },
    { key: "msg", header: "Last result", render: (r) => <span className="muted" title={r.last_message}>{(r.last_message || "–").slice(0, 70)}</span> },
    { key: "last", header: "Last run", align: "right", render: (r) => <span className="muted nowrap">{ago(r.last_run)}</span> },
  ];
  const open = (r: Row) => navigate(`/bots/${r.name}`);
  const order = (k: string) => SUPPORT_AGENTS.indexOf(k);

  return (
    <div className="page">
      <p className="prose">
        Strategy bots each follow one written rulebook and trade their own slice of capital. Support agents find stocks,
        read news and guard risk for all of them. Open any row to see exactly what it does, its chart, its log and every setting.
      </p>
      <Panel title="Swing bots" sub="Decide once a day on daily bars and hold for days to weeks" flush>
        <DataTable label="Swing bots" columns={botCols} rows={rows.filter((r) => r.kind === "swing")} rowKey={(r) => r.name} onRowClick={open} />
      </Panel>
      <Panel title="Intraday bots" sub="Watch 1-minute bars during market hours and close everything by 16:00 ET" flush>
        <DataTable label="Intraday bots" columns={botCols} rows={rows.filter((r) => r.kind === "fast")} rowKey={(r) => r.name} onRowClick={open} />
      </Panel>
      <Panel title="Support agents" sub="Shared services the bots rely on" flush>
        <DataTable label="Support agents" columns={supportCols} rows={rows.filter((r) => r.kind === "support").sort((a, b) => order(a.name) - order(b.name))} rowKey={(r) => r.name} onRowClick={open} />
      </Panel>
    </div>
  );
}
