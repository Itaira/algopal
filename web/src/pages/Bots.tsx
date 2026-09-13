import "../styles/bot.css";
import { hueFor, hueStyle } from "../lib/hue";
import type { ComponentType } from "react";
import { Binoculars, Broadcast, Lightning, Newspaper, ShieldCheck, Waveform, Robot, type IconProps } from "@phosphor-icons/react";
import { useLive } from "../lib/live";
import { useAgentExplain, useBacktestSummary, useStats, useStrategies, SUPPORT_AGENTS, type BacktestSummary } from "../lib/hooks";
import type { AgentStatus, StrategyStats } from "../lib/types";
import { ago, cadence, moneySigned, num, pct, pctSigned, tone, AGENT_LABEL } from "../lib/format";
import { href } from "../lib/router";
import { Card, Sparkline } from "../components/visual";
import { Empty, EvidenceTag, InfoTip, Skeleton, StateBadge } from "../components/ui";

type Row = AgentStatus & { title: string; summary: string; evidence?: string; kind: "swing" | "fast" | "support" };

const AGENT_ICON: Record<string, ComponentType<IconProps>> = {
  manager: ShieldCheck, scanner: Binoculars, research: Newspaper, forecast: Waveform, stream: Broadcast, intraday_scanner: Lightning,
};

/** One strategy bot as a data card. The name is the link; it stretches over the whole card. */
function BotTile({ r, st, bt }: { r: Row; st?: StrategyStats; bt?: BacktestSummary }) {
  const pnl = st ? st.realized + st.unrealized : 0;
  const weight = r.weight ?? 0;
  return (
    <article className="bot-tile rise" style={hueStyle(hueFor(r.name))}>
      <div className="bt-top">
        <StateBadge state={r.state} enabled={r.enabled} />
        <span className="spacer" />
        {r.evidence && <EvidenceTag level={r.evidence} />}
        <span className="lift"><InfoTip term="evidence" /></span>
      </div>
      <h3 className="bt-name"><a href={href(`/bots/${r.name}`)}>{r.title}</a></h3>
      <p className="bt-sum" title={r.summary}>{r.summary}</p>
      <div className="bt-chart">
        {bt ? (
          <Sparkline values={bt.spark} width={280} height={44} color="var(--hue)" label={`Backtest equity curve, ${pctSigned(bt.metrics.total_return)} over the test`} />
        ) : (
          <div style={{ height: 44, display: "grid", alignItems: "center" }}><span className="faint" style={{ fontSize: "var(--fs-12)" }}>No backtest yet. Run one from the bot's Performance section.</span></div>
        )}
        <div className="bt-bt">
          <span>Backtest<b className={tone(bt?.metrics.total_return)}>{bt ? pctSigned(bt.metrics.total_return) : "–"}</b></span>
          <span>Sharpe<b>{num(bt?.metrics.sharpe)}</b></span>
          <span>Max drop<b>{bt ? pct(bt.metrics.max_drawdown) : "–"}</b></span>
        </div>
      </div>
      <div className="bt-live">
        <div><span className="k">Live trades</span><span className="v">{st?.trades ?? 0}</span></div>
        <div><span className="k">Win rate <span className="lift"><InfoTip term="winRate" /></span></span><span className="v">{pct(st?.win_rate, 0)}</span></div>
        <div><span className="k">Live P&amp;L</span><span className={`v ${tone(pnl)}`}>{moneySigned(pnl)}</span></div>
      </div>
      <div className="bt-foot">
        <span className={`tag${weight === 0 ? "" : " mode"}`}>{pct(weight, 0)} of equity <span className="lift"><InfoTip term="capital" /></span></span>
        <span>Last run {ago(r.last_run)}</span>
      </div>
    </article>
  );
}

function AgentRow({ r }: { r: Row }) {
  const Icon = AGENT_ICON[r.name] ?? Robot;
  return (
    <a className="agent-row" href={href(`/bots/${r.name}`)}>
      <span className="agent-ico" aria-hidden="true"><Icon size={20} weight="light" /></span>
      <span style={{ minWidth: 0 }}>
        <div className="name">{r.title}</div>
        <div className="sum" title={r.summary}>{r.summary}</div>
      </span>
      <StateBadge state={r.state} />
      <span className="cad">Runs {cadence(r.interval)}</span>
      <span className="msg" title={r.last_message}>{r.last_message || "No result yet"}</span>
      <span className="last">{ago(r.last_run)}</span>
    </a>
  );
}

export function Bots() {
  const live = useLive();
  const { data: strategies } = useStrategies();
  const { data: stats } = useStats();
  const { data: bts } = useBacktestSummary();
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
  const order = (k: string) => SUPPORT_AGENTS.indexOf(k);
  const swing = rows.filter((r) => r.kind === "swing");
  const fast = rows.filter((r) => r.kind === "fast");
  const support = rows.filter((r) => r.kind === "support").sort((a, b) => order(a.name) - order(b.name));
  const btOf = (key: string) => bts?.find((b) => b.strategy === key);

  const grid = (list: Row[], emptyTitle: string, emptyText: string) =>
    list.length ? (
      <div className="bots-grid">{list.map((r) => <BotTile key={r.name} r={r} st={stats?.[r.name]} bt={btOf(r.name)} />)}</div>
    ) : (
      <Card><Empty title={emptyTitle}>{emptyText}</Empty></Card>
    );

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Bots</h1>
          <p>Each strategy bot follows one written rulebook and trades its own slice of capital. Support agents find stocks, read news and guard risk for all of them. Open any bot to see its rules, chart, settings, results and log.</p>
        </div>
      </div>

      <div className="sec-head">
        <h2>Swing bots</h2>
        <p>Decide once a day on daily bars and hold for days to weeks.</p>
      </div>
      {grid(swing, "No swing bots are running", "Swing bots appear here once the engine loads them. Check the engine log if you expected some.")}

      <div className="sec-head">
        <h2>Intraday bots</h2>
        <p>Watch 1-minute bars during market hours and close everything by 16:00 ET.</p>
      </div>
      {grid(fast, "No intraday bots are running", "Intraday bots appear here once the engine loads them.")}

      <div className="sec-head">
        <h2>Support agents</h2>
        <p>Shared services the bots rely on: watchlists, news scores, volatility forecasts, live data and the risk manager.</p>
      </div>
      <Card flush className="rise">
        {support.length ? (
          <div className="agent-list">{support.map((r) => <AgentRow key={r.name} r={r} />)}</div>
        ) : (
          <Empty title="No support agents are running">The risk manager, scanner and news research start with the engine.</Empty>
        )}
      </Card>
    </div>
  );
}
