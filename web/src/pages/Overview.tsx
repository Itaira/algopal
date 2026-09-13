import { useMemo, useState } from "react";
import { hueAt, hueFor, hueStyle } from "../lib/hue";
import { ArrowUpRight, Binoculars, Brain, Newspaper, ShieldCheck, Sparkle, Lightning } from "@phosphor-icons/react";
import "../styles/overview.css";
import { useLive } from "../lib/live";
import { useApi } from "../lib/api";
import { useBacktestSummary, useStats, useStrategies } from "../lib/hooks";
import type { EquityPoint, WatchItem } from "../lib/types";
import { etTime, money, moneySigned, parseTs, pct, pctSigned, tone } from "../lib/format";
import { href } from "../lib/router";
import { Empty, InfoTip, Segmented, Skeleton, StateBadge } from "../components/ui";
import { Card, DeltaPill, Figure, ArcGauge, LegendDot, Sparkline } from "../components/visual";
import { EquityChart } from "../components/EquityChart";
import { LogList } from "../components/LogList";
import { PositionsTable } from "../components/PositionsTable";
import { Meter } from "../components/Meter";
import { RoadmapMini } from "./Roadmap";
import { WatchdogOverview } from "../components/Watchdog";

type Range = "1d" | "1w" | "1m" | "all";
const RANGE_S: Record<Range, number> = { "1d": 86400, "1w": 7 * 86400, "1m": 30 * 86400, all: Infinity };

/** The one sentence that matters right now (ux: satisficing, lead with the single insight). */
function headline(s: NonNullable<ReturnType<typeof useLive>>, trading: number) {
  const st = s.status;
  if (st.halted) return <>Trading is <b>halted</b> by the kill switch. Open positions keep their stops until you resume.</>;
  if (!st.breaker.allowed) return <>New entries are <b>blocked</b>: {st.breaker.reasons.join("; ")}.</>;
  const unreal = s.positions.reduce((t, p) => t + p.unrealized, 0);
  if (s.positions.length) return <><b>{s.positions.length} open position{s.positions.length === 1 ? "" : "s"}</b>, {moneySigned(unreal)} unrealized. {trading} bots are watching for more.</>;
  if (!st.market.open) return <>Market closed. <b>{trading} bots</b> are armed for the open on {etTime(st.market.next_open)}; swing bots place orders at the open, intraday bots start after 09:35.</>;
  return <>Market open. <b>{trading} bots</b> are watching; no positions yet.</>;
}

export function Overview() {
  const live = useLive();
  const { data: strategies } = useStrategies();
  const { data: stats } = useStats();
  const { data: bt } = useBacktestSummary();
  const { data: equity } = useApi<EquityPoint[]>("/equity?limit=5000", { refetchInterval: 60_000 });
  const { data: watch } = useApi<WatchItem[]>("/watchlist", { refetchInterval: 120_000 });
  const [range, setRange] = useState<Range>("all");

  const allPoints = useMemo(() => (equity ?? []).map((e) => ({ time: Math.floor((parseTs(e.ts)?.getTime() ?? 0) / 1000), value: e.equity })), [equity]);
  const points = useMemo(() => {
    const last = allPoints[allPoints.length - 1]?.time ?? 0;
    return allPoints.filter((p) => p.time >= last - RANGE_S[range]);
  }, [allPoints, range]);

  if (!live) return <div className="page"><Skeleton rows={10} /></div>;
  const s = live.status;
  const p = s.profile;
  const bots = s.agents.filter((a) => a.timeframe);
  const trading = bots.filter((a) => a.state === "running" && a.enabled && (a.weight ?? 0) > 0).length;
  const invested = live.positions.reduce((t, x) => t + x.notional, 0);
  const investedFrac = s.equity ? invested / s.equity : 0;
  const dayMoney = s.equity * s.day_pnl_pct;
  const allocTotal = Object.values(s.allocations).reduce((a, b) => a + b, 0);
  const sparkOf = (key: string) => bt?.find((b) => b.strategy === key);
  const by = (n: string) => s.agents.find((a) => a.name === n);
  const unreal = live.positions.reduce((t, x) => t + x.unrealized, 0);

  const steps = [
    { icon: Binoculars, title: "Find", to: "/bots/scanner", text: "The scanner ranks the S&P 500 by liquidity, volatility and momentum.", fig: `${watch?.length ?? 0} stocks on the watchlist`, a: by("scanner") },
    { icon: Newspaper, title: "Read", to: "/bots/research", text: "News research scores headlines so bots skip stocks with bad news.", fig: by("research")?.last_message || "Waiting for news", a: by("research") },
    { icon: Brain, title: "Decide", to: "/bots", text: "Each bot applies its own rulebook and proposes trades with a stop.", fig: `${trading} of ${bots.length} bots can trade`, a: undefined },
    { icon: ShieldCheck, title: "Check", to: "/risk", text: "The risk manager sizes every trade and blocks it if a limit would break.", fig: s.halted ? "Trading halted" : s.breaker.allowed ? "All limits clear" : "New entries blocked", a: by("manager") },
    { icon: Lightning, title: "Execute", to: "/activity", text: s.mode === "SIM" ? "The paper broker fills orders with slippage and commission." : "Orders go to your Interactive Brokers account.", fig: `${live.positions.length} open positions`, a: undefined },
  ];

  return (
    <div className="page">
      <div className="bento stretch">
        <Card hero className="span-8 ov-hero rise" title={<>Paper account <span className="tag mode">{s.mode === "SIM" ? "Simulated" : s.mode}</span></>}
          actions={<Segmented<Range> label="Chart range" value={range} onChange={setRange} options={[{ id: "1d", label: "1D" }, { id: "1w", label: "1W" }, { id: "1m", label: "1M" }, { id: "all", label: "All" }]} />}>
          <div className="ov-fig-row">
            <Figure value={s.equity} size="xl" unit="USD" />
            <DeltaPill pct={s.day_pnl_pct} size="lg" title="Change today" />
            <span className={`num ${tone(dayMoney)}`} style={{ fontSize: "var(--fs-14)" }}>{moneySigned(dayMoney, 2)} today</span>
          </div>
          <p className="ov-insight"><Sparkle size={16} weight="fill" /><span>{headline(live, trading)}</span></p>
          <div className="ov-chart">
            {points.length > 1 ? <EquityChart points={points} height={250} base={points[0].value} /> : <Empty title="The curve starts after the first minute">The risk manager records equity every minute while the engine runs.</Empty>}
          </div>
          <div className="ov-mini">
            <div className="inset"><span className="k">Cash <InfoTip term="cash" /></span><span className="v">{money(s.cash)}</span></div>
            <div className="inset"><span className="k">Open positions <InfoTip term="positions" /></span><span className="v">{live.positions.length} <span className={`${tone(unreal)}`} style={{ fontSize: "var(--fs-13)" }}>{live.positions.length ? moneySigned(unreal) : ""}</span></span></div>
            <div className="inset"><span className="k">Drawdown <InfoTip term="drawdown" /></span><span className={`v ${s.drawdown > 0 ? "down" : ""}`}>{pct(s.drawdown)}</span></div>
          </div>
        </Card>

        <div className="span-4 stack">
          <Card title="Capital at work" info="capital" className="rise">
            <div className="gauge-wrap">
              <ArcGauge label={`Invested ${pct(investedFrac)} of equity`} size={230} segments={[{ value: investedFrac, color: "var(--series-1)", label: `Invested ${pct(investedFrac)}` }]}>
                <div className="gauge-center"><span className="k">Invested now</span></div>
                <span className="figure md">{(investedFrac * 100).toFixed(1)}<span className="dec">%</span></span>
              </ArcGauge>
              <div className="gauge-legend">
                <LegendDot color="var(--series-1)" label="In positions" value={money(invested)} />
                <LegendDot color="rgb(189 179 224 / 0.12)" label="Cash" value={money(s.cash)} />
                <LegendDot color="transparent" label={<>Bots may use up to <b className={allocTotal > 1 ? "down" : ""}>{pct(allocTotal, 0)}</b> of equity</>} />
              </div>
            </div>
          </Card>
          <Card title="Guard rails" sub={`${p.name} profile`} actions={<a href={href("/risk")} className="btn sm ghost">Adjust <ArrowUpRight size={13} /></a>} className="rise">
            <div style={{ display: "grid", gap: 18 }}>
              <Meter label="Drawdown from peak" value={s.drawdown} max={p.drawdown_hard_off}
                marks={[{ at: p.drawdown_halve, label: "Halve" }, { at: p.drawdown_halt, label: "Halt" }, { at: p.drawdown_hard_off, label: "Off" }]} />
              <Meter label="Loss today" value={Math.max(0, -s.day_pnl_pct)} max={p.daily_loss_limit} note={`At ${pct(p.daily_loss_limit, 0)} lost in a day, no new trades until tomorrow.`} />
            </div>
          </Card>
        </div>
      </div>

      <Card title="Your bots" sub="Backtest shape, capital and live result for each bot" flush actions={<a href={href("/bots")} className="btn sm ghost">All bots <ArrowUpRight size={13} /></a>} className="rise">
        <div className="bot-strip">
          {bots.map((a) => {
            const st = stats?.[a.name];
            const pnl = st ? st.realized + st.unrealized : 0;
            const b = sparkOf(a.name);
            const name = strategies?.find((x) => x.key === a.name)?.name ?? a.name;
            return (
              <a key={a.name} className="bot-card" href={href(`/bots/${a.name}`)} style={hueStyle(hueFor(a.name))}>
                <div className="top"><StateBadge state={a.state} enabled={a.enabled} /><span className="tag">{pct(a.weight ?? 0, 0)} capital</span></div>
                <div className="name">{name}</div>
                <Sparkline values={b?.spark ?? []} width={208} height={42} color="var(--hue)" label={b ? `Backtest equity, ${pctSigned(b.metrics.total_return)}` : undefined} />
                <div className="row">
                  <div><div className="k">Backtest</div><div className={`v ${tone(b?.metrics.total_return)}`}>{b ? pctSigned(b.metrics.total_return) : "Not run"}</div></div>
                  <div style={{ textAlign: "right" }}><div className="k">Live P&amp;L</div><div className={`v ${tone(pnl)}`}>{moneySigned(pnl)}</div></div>
                </div>
              </a>
            );
          })}
        </div>
      </Card>

      <Card title="How a trade happens" sub="Every trade passes these five steps, in order" flush className="rise">
        <div className="flow">
          {steps.map((st, i) => (
            <a key={st.title} className="flow-step" href={href(st.to)} style={hueStyle(hueAt(i))}>
              <span className="flow-node"><st.icon size={18} weight="light" />{st.a && <span className={`dot ${st.a.state}`} />}</span>
              <h3>{st.title}</h3>
              <p>{st.text}</p>
              <span className="fig">{st.fig}</span>
            </a>
          ))}
        </div>
      </Card>

      <div className="bento">
        <div className="span-6"><WatchdogOverview /></div>
        <div className="span-6"><RoadmapMini action={<a href={href("/roadmap")} className="btn sm ghost">Open roadmap <ArrowUpRight size={13} /></a>} /></div>
      </div>

      <div className="bento">
        <Card title="Open positions" flush className="span-7 rise"><PositionsTable positions={live.positions} strategies={strategies} /></Card>
        <Card title="Latest activity" flush className="span-5 rise" actions={<a href={href("/activity")} className="btn sm ghost">Full log <ArrowUpRight size={13} /></a>}>
          <LogList lines={live.logs.slice(-12)} strategies={strategies} />
        </Card>
      </div>
    </div>
  );
}
