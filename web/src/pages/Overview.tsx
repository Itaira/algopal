import { useMemo } from "react";
import { useLive } from "../lib/live";
import { useApi } from "../lib/api";
import { useStats, useStrategies, isFast } from "../lib/hooks";
import type { AgentStatus, EquityPoint, WatchItem } from "../lib/types";
import { ago, money, moneySigned, parseTs, pct, pctSigned, tone } from "../lib/format";
import { href, navigate } from "../lib/router";
import { Panel, Stat, StateBadge, Empty, Skeleton } from "../components/ui";
import { DataTable, type Column } from "../components/DataTable";
import { EquityChart } from "../components/EquityChart";
import { LogList } from "../components/LogList";
import { PositionsTable } from "../components/PositionsTable";
import { Meter } from "../components/Meter";

function Pipeline({ agents, watch, positions }: { agents: AgentStatus[]; watch: number; positions: number }) {
  const s = useLive()?.status;
  const by = (n: string) => agents.find((a) => a.name === n);
  const bots = agents.filter((a) => a.timeframe);
  const trading = bots.filter((a) => a.state === "running" && a.enabled && (a.weight ?? 0) > 0).length;
  const steps = [
    { n: "Find", title: "Scanner", to: "/bots/scanner", text: "Ranks the S&P 500 by liquidity, volatility and momentum.", fig: `${watch} stocks on the watchlist`, a: by("scanner") },
    { n: "Read", title: "News research", to: "/bots/research", text: "Scores headlines so bots can skip stocks with bad news.", fig: by("research")?.last_message || "Waiting for news", a: by("research") },
    { n: "Decide", title: "Strategy bots", to: "/bots", text: "Each bot applies its own rules and proposes trades with a stop.", fig: `${trading} of ${bots.length} bots can trade`, a: undefined },
    { n: "Check", title: "Risk manager", to: "/risk", text: "Sizes each trade and blocks it if a limit would be broken.", fig: s?.halted ? "Trading halted" : s?.breaker.allowed ? "All limits clear" : "New entries blocked", a: by("manager") },
    { n: "Execute", title: s?.mode === "SIM" ? "Paper broker" : "Interactive Brokers", to: "/activity?tab=orders", text: s?.mode === "SIM" ? "Simulated fills with slippage and commission." : "Orders go to your IBKR account.", fig: `${positions} open positions`, a: undefined },
  ];
  return (
    <Panel title="How a trade happens" sub="Every trade passes these five steps, left to right" flush>
      <div className="pipeline">
        {steps.map((st) => (
          <a key={st.title} className="pipe-step" href={href(st.to.split("?")[0], st.to.includes("?") ? Object.fromEntries(new URLSearchParams(st.to.split("?")[1])) : undefined)}>
            <span className="n">{st.a && <span className={`dot ${st.a.state}`} />}{st.n}</span>
            <h3>{st.title}</h3>
            <p>{st.text}</p>
            <span className="fig">{st.fig}</span>
          </a>
        ))}
      </div>
    </Panel>
  );
}

export function Overview() {
  const live = useLive();
  const { data: strategies } = useStrategies();
  const { data: stats } = useStats();
  const { data: equity } = useApi<EquityPoint[]>("/equity?limit=3000", { refetchInterval: 60_000 });
  const { data: watch } = useApi<WatchItem[]>("/watchlist", { refetchInterval: 120_000 });

  const points = useMemo(() => (equity ?? []).map((e) => ({ time: Math.floor((parseTs(e.ts)?.getTime() ?? 0) / 1000), value: e.equity })), [equity]);

  if (!live) return <div className="page"><Skeleton rows={8} /></div>;
  const s = live.status;
  const p = s.profile;
  const bots = s.agents.filter((a) => a.timeframe);
  const unreal = live.positions.reduce((t, x) => t + x.unrealized, 0);
  const dayMoney = s.equity * s.day_pnl_pct;

  const botCols: Column<AgentStatus>[] = [
    { key: "name", header: "Bot", render: (a) => <><div className="cell-title">{strategies?.find((x) => x.key === a.name)?.name ?? a.name}</div><div className="cell-sub">{isFast(a) ? "Intraday" : "Swing"}</div></> },
    { key: "state", header: "State", render: (a) => <StateBadge state={a.state} enabled={a.enabled} /> },
    { key: "cap", header: "Capital", info: "capital", align: "right", render: (a) => pct(a.weight ?? 0, 0) },
    { key: "open", header: "Open", align: "right", render: (a) => stats?.[a.name]?.open ?? 0 },
    { key: "pnl", header: "P&L", align: "right", render: (a) => { const st = stats?.[a.name]; const v = st ? st.realized + st.unrealized : 0; return <span className={tone(v)}>{moneySigned(v)}</span>; } },
    { key: "last", header: "Last action", render: (a) => <span className="muted" title={a.last_message}>{(a.last_message || "–").slice(0, 60)}</span> },
  ];

  return (
    <div className="page">
      <div className="stat-strip">
        <Stat label="Equity" info="equity" value={money(s.equity)} sub={points.length ? `First recorded ${money(points[0].value)}` : undefined} />
        <Stat label="Today" info="dayPnl" value={moneySigned(dayMoney)} tone={tone(dayMoney)} sub={pctSigned(s.day_pnl_pct, 2)} />
        <Stat label="Drawdown" info="drawdown" value={pct(s.drawdown)} tone={s.drawdown > 0 ? "down" : ""} sub={`Sizes halve at ${pct(p.drawdown_halve, 0)}`} />
        <Stat label="Cash" info="cash" value={money(s.cash)} sub={`${pct(s.equity ? s.cash / s.equity : 1, 0)} of equity`} />
        <Stat label="Open positions" info="positions" value={live.positions.length} sub={live.positions.length ? `${moneySigned(unreal)} unrealized` : "None right now"} />
        <Stat label="Bots trading" value={`${bots.filter((a) => a.state === "running" && a.enabled && (a.weight ?? 0) > 0).length} of ${bots.length}`} sub={`${bots.filter((a) => (a.weight ?? 0) === 0).length} have no capital`} />
      </div>

      <div className="grid-main-side">
        <Panel title="Equity" info="equity" sub={points.length ? `since ${ago(equity?.[0]?.ts)}` : undefined}>
          {points.length > 1 ? (
            <EquityChart points={points} height={280} base={points[0].value} />
          ) : (
            <Empty title="The curve starts after the first minute">The risk manager records equity every minute while the engine runs.</Empty>
          )}
        </Panel>
        <Panel title="Guard rails" sub={`${p.name} profile`} actions={<a href={href("/risk")}>Adjust</a>}>
          <div style={{ display: "grid", gap: 20 }}>
            <Meter label="Drawdown from peak" value={s.drawdown} max={p.drawdown_hard_off}
              marks={[{ at: p.drawdown_halve, label: "Halve" }, { at: p.drawdown_halt, label: "Halt" }, { at: p.drawdown_hard_off, label: "Off" }]}
              note="New positions are half size past the first mark, blocked past the second, and every bot switches off at the last." />
            <Meter label="Loss today" value={Math.max(0, -s.day_pnl_pct)} max={p.daily_loss_limit}
              note={`At ${pct(p.daily_loss_limit, 0)} lost in one day, no new trades until tomorrow.`} />
            <div className="meter-note">
              {s.breaker.reasons.length ? s.breaker.reasons.join("; ") : s.halted ? "Halted by the kill switch." : "No limit is active. Bots trade at full size."}
            </div>
          </div>
        </Panel>
      </div>

      <Pipeline agents={s.agents} watch={watch?.length ?? 0} positions={live.positions.length} />

      <div className="grid-2" style={{ alignItems: "start" }}>
        <Panel title="Bots" sub="Click a bot to see its rules, chart and settings" flush actions={<a href={href("/bots")}>All bots</a>}>
          <DataTable label="Bots" columns={botCols} rows={bots} rowKey={(a) => a.name} onRowClick={(a) => navigate(`/bots/${a.name}`)} />
        </Panel>
        <div style={{ display: "grid", gap: 20, alignContent: "start" }}>
          <Panel title="Open positions" flush>
            <PositionsTable positions={live.positions} strategies={strategies} />
          </Panel>
          <Panel title="Latest activity" flush actions={<a href={href("/activity")}>Full log</a>}>
            <LogList lines={live.logs.slice(-14)} strategies={strategies} />
          </Panel>
        </div>
      </div>
    </div>
  );
}
