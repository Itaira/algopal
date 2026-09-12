import "../styles/activity.css";
import { useMemo, useState } from "react";
import { MagnifyingGlass } from "@phosphor-icons/react";
import { useApi } from "../lib/api";
import { useLive } from "../lib/live";
import { agentLabel, useStrategies } from "../lib/hooks";
import { setQuery, useRoute } from "../lib/router";
import type { AgentStatus, LogLine, Signal, Trade } from "../lib/types";
import { duration, localDateTime, moneySigned, num, parseTs, pct, pctSigned, price, tone } from "../lib/format";
import { DataTable, type Column } from "../components/DataTable";
import { LogList } from "../components/LogList";
import { Empty, ErrorBox, Panel, Segmented, Skeleton, Stat, Switch, Tabs } from "../components/ui";

type Tab = "log" | "trades" | "orders" | "signals";
type Level = "" | "WARNING" | "ERROR";
type Strategy = { key: string; name: string };

interface OrderRow {
  id: string | number;
  strategy?: string;
  symbol: string;
  side: string;
  qty: number;
  order_type?: string;
  status: string;
  created: string;
  filled_qty?: number | null;
  filled_price?: number | null;
}

function cap(s: string): string {
  return s ? s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, " ") : s;
}

export default function Activity() {
  const route = useRoute();
  const tab = (route.query.get("tab") as Tab) || "log";
  const live = useLive();
  const { data: strategies } = useStrategies();

  return (
    <div className="page">
      <Panel flush>
        <Tabs<Tab>
          label="Activity view"
          value={tab}
          onChange={(v) => setQuery("tab", v)}
          tabs={[
            { id: "log", label: "Log" },
            { id: "trades", label: "Trades" },
            { id: "orders", label: "Orders" },
            { id: "signals", label: "Signals" },
          ]}
        />
        {tab === "log" && <LogTab agents={live?.status.agents ?? []} strategies={strategies} />}
        {tab === "trades" && <TradesTab strategies={strategies} />}
        {tab === "orders" && <OrdersTab strategies={strategies} />}
        {tab === "signals" && <SignalsTab strategies={strategies} />}
      </Panel>
    </div>
  );
}

function LogTab({ agents, strategies }: { agents: AgentStatus[]; strategies?: Strategy[] }) {
  const [agent, setAgent] = useState("");
  const [level, setLevel] = useState<Level>("");
  const [q, setQ] = useState("");
  const [follow, setFollow] = useState(true);
  const path = `/logs?n=1000${agent ? `&agent=${agent}` : ""}${level ? `&level=${level}` : ""}`;
  const { data: logs, isLoading, error } = useApi<LogLine[]>(path, { refetchInterval: follow ? 5000 : false });
  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (logs ?? []).filter((l) => !needle || l.message.toLowerCase().includes(needle));
  }, [logs, q]);

  return (
    <>
      <div className="activity-filters">
        <select className="input" aria-label="Filter by agent" value={agent} onChange={(e) => setAgent(e.target.value)}>
          <option value="">All agents</option>
          {agents.map((a) => (
            <option key={a.name} value={a.name}>
              {agentLabel(a.name, strategies)}
            </option>
          ))}
        </select>
        <Segmented<Level>
          label="Filter by level"
          value={level}
          onChange={setLevel}
          options={[{ id: "", label: "All" }, { id: "WARNING", label: "Warnings" }, { id: "ERROR", label: "Errors" }]}
        />
        <div className="search">
          <MagnifyingGlass size={14} />
          <input className="input" aria-label="Search log messages" placeholder="Search messages" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div className="follow-live">
          <Switch checked={follow} onChange={setFollow} label="Follow live logs" />
          <span>Follow live</span>
        </div>
      </div>
      <div className="activity-count">{isLoading ? "Loading…" : `Showing ${filtered.length} line${filtered.length === 1 ? "" : "s"}`}</div>
      {error ? (
        <div style={{ padding: "0 16px 16px" }}>
          <ErrorBox error={error} what="the log" />
        </div>
      ) : isLoading ? (
        <Skeleton rows={8} />
      ) : (
        <LogList lines={filtered} strategies={strategies} />
      )}
    </>
  );
}

function TradesTab({ strategies }: { strategies?: Strategy[] }) {
  const [bot, setBot] = useState("");
  const { data: trades, isLoading, error } = useApi<Trade[]>(`/trades?n=500${bot ? `&strategy=${bot}` : ""}`);
  const closed = useMemo(() => (trades ?? []).filter((t) => t.closed), [trades]);
  const summary = useMemo(() => {
    const pnls = closed.map((t) => t.realized_pnl).filter((v): v is number => v != null);
    const wins = pnls.filter((v) => v > 0);
    return {
      n: closed.length,
      winRate: pnls.length ? wins.length / pnls.length : null,
      total: pnls.reduce((s, v) => s + v, 0),
      best: pnls.length ? Math.max(...pnls) : null,
      worst: pnls.length ? Math.min(...pnls) : null,
    };
  }, [closed]);

  const cols: Column<Trade>[] = [
    { key: "closed", header: "Closed", render: (t) => <span className="muted nowrap">{localDateTime(t.closed)}</span> },
    { key: "sym", header: "Symbol", render: (t) => <span className="sym">{t.symbol}</span> },
    { key: "bot", header: "Bot", render: (t) => <span className="muted">{agentLabel(t.strategy, strategies)}</span> },
    { key: "qty", header: "Shares", align: "right", render: (t) => t.qty },
    { key: "entry", header: "Entry", align: "right", render: (t) => price(t.avg_price) },
    { key: "exit", header: "Exit", align: "right", render: (t) => price(t.exit_price) },
    {
      key: "pnl",
      header: "Profit or loss",
      align: "right",
      render: (t) => (
        <span className={tone(t.realized_pnl)}>
          {moneySigned(t.realized_pnl)} <span className="faint">{pctSigned(t.pnl_pct)}</span>
        </span>
      ),
    },
    { key: "reason", header: "Exit reason", render: (t) => t.exit_reason ?? "–" },
    {
      key: "held",
      header: "Held for",
      align: "right",
      render: (t) => {
        const o = parseTs(t.opened);
        const c = parseTs(t.closed);
        return o && c ? duration((c.getTime() - o.getTime()) / 1000) : "–";
      },
    },
  ];

  return (
    <>
      <div className="activity-filters">
        <select className="input" aria-label="Filter by bot" value={bot} onChange={(e) => setBot(e.target.value)}>
          <option value="">All bots</option>
          {strategies?.map((s) => (
            <option key={s.key} value={s.key}>
              {s.name}
            </option>
          ))}
        </select>
      </div>
      <div className="activity-stats">
        <div className="stat-strip">
          <Stat label="Closed trades" value={summary.n} />
          <Stat label="Win rate" info="winRate" value={pct(summary.winRate, 0)} />
          <Stat label="Total realized" info="realized" value={moneySigned(summary.total)} tone={tone(summary.total)} />
          <Stat label="Best trade" value={moneySigned(summary.best)} tone={tone(summary.best)} />
          <Stat label="Worst trade" value={moneySigned(summary.worst)} tone={tone(summary.worst)} />
        </div>
      </div>
      {error ? (
        <div style={{ padding: "0 16px 16px" }}>
          <ErrorBox error={error} what="trades" />
        </div>
      ) : isLoading ? (
        <Skeleton rows={8} />
      ) : (
        <DataTable
          label="Closed trades"
          columns={cols}
          rows={closed}
          rowKey={(t, i) => `${t.strategy}-${t.symbol}-${t.closed}-${i}`}
          empty={<Empty title="No closed trades yet">Trades appear here once a bot exits a position, with its entry, exit and profit or loss.</Empty>}
        />
      )}
    </>
  );
}

function OrdersTab({ strategies }: { strategies?: Strategy[] }) {
  const { data: orders, isLoading, error } = useApi<OrderRow[]>("/orders?n=300");
  const cols: Column<OrderRow>[] = [
    { key: "created", header: "Created", render: (o) => <span className="muted nowrap">{localDateTime(o.created)}</span> },
    { key: "sym", header: "Symbol", render: (o) => <span className="sym">{o.symbol}</span> },
    { key: "bot", header: "Bot", render: (o) => (o.strategy ? <span className="muted">{agentLabel(o.strategy, strategies)}</span> : "–") },
    { key: "side", header: "Side", render: (o) => <span className={o.side === "buy" ? "up" : "down"}>{cap(o.side)}</span> },
    { key: "qty", header: "Shares", align: "right", render: (o) => o.qty },
    { key: "type", header: "Order type", render: (o) => (o.order_type ? cap(o.order_type) : "–") },
    { key: "status", header: "Status", render: (o) => <span className="chip">{cap(o.status)}</span> },
    { key: "fill", header: "Fill price", align: "right", render: (o) => (o.filled_price != null ? price(o.filled_price) : "–") },
  ];
  return error ? (
    <div style={{ padding: 16 }}>
      <ErrorBox error={error} what="orders" />
    </div>
  ) : isLoading ? (
    <Skeleton rows={6} />
  ) : (
    <DataTable
      label="Orders"
      columns={cols}
      rows={orders ?? []}
      rowKey={(o) => String(o.id)}
      empty={<Empty title="No orders yet">Orders appear when a bot's signal passes the risk checks.</Empty>}
    />
  );
}

function SignalsTab({ strategies }: { strategies?: Strategy[] }) {
  const [bot, setBot] = useState("");
  const { data: signals, isLoading, error } = useApi<Signal[]>(`/signals?n=300${bot ? `&strategy=${bot}` : ""}`);
  const cols: Column<Signal>[] = [
    { key: "t", header: "Time", render: (s) => <span className="muted nowrap">{localDateTime(s.ts)}</span> },
    { key: "bot", header: "Bot", render: (s) => <span className="muted">{agentLabel(s.strategy, strategies)}</span> },
    { key: "sym", header: "Symbol", render: (s) => <span className="sym">{s.symbol}</span> },
    { key: "entry", header: "Entry", align: "right", render: (s) => price(s.entry) },
    { key: "stop", header: "Stop", align: "right", render: (s) => <span className="down">{price(s.stop)}</span> },
    { key: "target", header: "Target", align: "right", render: (s) => (s.target ? <span className="up">{price(s.target)}</span> : "–") },
    { key: "strength", header: "Strength", align: "right", render: (s) => num(s.strength, 2) },
    {
      key: "outcome",
      header: "Outcome",
      info: "signal",
      render: (s) => (s.acted ? <span className="chip good">Order placed</span> : <span className="chip">{String(s.meta?.reject_reason ?? s.meta?.reason ?? "Not taken")}</span>),
    },
  ];
  return (
    <>
      <div className="activity-filters">
        <select className="input" aria-label="Filter by bot" value={bot} onChange={(e) => setBot(e.target.value)}>
          <option value="">All bots</option>
          {strategies?.map((s) => (
            <option key={s.key} value={s.key}>
              {s.name}
            </option>
          ))}
        </select>
      </div>
      {error ? (
        <div style={{ padding: "0 16px 16px" }}>
          <ErrorBox error={error} what="signals" />
        </div>
      ) : isLoading ? (
        <Skeleton rows={6} />
      ) : (
        <DataTable
          label="Signals"
          columns={cols}
          rows={signals ?? []}
          rowKey={(s) => String(s.id)}
          empty={<Empty title="No signals yet">A signal appears when all of a bot's buy rules are true for a stock.</Empty>}
        />
      )}
    </>
  );
}
