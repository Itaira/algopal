import { useCallback, useEffect, useRef, useState, type ComponentType } from "react";
import { hueFor, hueStyle } from "../../lib/hue";
import { useQueryClient } from "@tanstack/react-query";
import {
  ArrowFatLinesDown, ArrowFatLinesUp, BookOpenText, ChartLineUp, Lightning, Pause, Play, Scroll, ShieldCheck, Sparkle, SlidersHorizontal, TrendUp, WarningCircle,
  type IconProps,
} from "@phosphor-icons/react";
import "../../styles/bot.css";
import { api, useApi } from "../../lib/api";
import { useLive } from "../../lib/live";
import { useAgentExplain, useBacktestSummary, useStats, SUPPORT_AGENTS } from "../../lib/hooks";
import type { AgentStatus, StrategyDetail } from "../../lib/types";
import { ago, cadence, money, moneySigned, num, pct, pctSigned, tone, until, AGENT_LABEL, TIMEFRAME_LABEL } from "../../lib/format";
import { formatParam, parseTemplate, unitInText } from "../../lib/params";
import { setQuery, useRoute } from "../../lib/router";
import { Button, Empty, ErrorBox, EvidenceTag, InfoTip, Skeleton, StateBadge, Switch } from "../../components/ui";
import { Card } from "../../components/visual";
import { PositionsTable } from "../../components/PositionsTable";
import { toast, toastError } from "../../components/toast";
import { BotChart } from "./BotChart";
import { Settings } from "./Settings";
import { MetricTile, Performance } from "./Performance";
import { BotLog } from "./BotLog";

/* ---------- sections and the sticky pill nav ---------- */
const SECTIONS: { id: SectionId; label: string; icon: ComponentType<IconProps> }[] = [
  { id: "rules", label: "Rules", icon: BookOpenText },
  { id: "chart", label: "Chart", icon: ChartLineUp },
  { id: "settings", label: "Settings", icon: SlidersHorizontal },
  { id: "performance", label: "Performance", icon: TrendUp },
  { id: "log", label: "Log", icon: Scroll },
];
type SectionId = "rules" | "chart" | "settings" | "performance" | "log";
const isSection = (s: string | null): s is SectionId => !!s && SECTIONS.some((x) => x.id === s);
/** Old links used ?tab=how for the rulebook. */
const fromQuery = (t: string | null): SectionId | null => (t === "how" ? "rules" : isSection(t) ? t : null);

const scrollTo = (id: SectionId, smooth = true) => document.getElementById(`sec-${id}`)?.scrollIntoView({ behavior: smooth ? "smooth" : "auto", block: "start" });

/** Highlights the section under the sticky nav. The observed band starts below the nav and ends mid-screen. */
function useScrollSpy(ids: SectionId[]) {
  const [active, setActive] = useState<SectionId>(ids[0]);
  const key = ids.join(",");
  useEffect(() => {
    const els = ids.map((id) => document.getElementById(`sec-${id}`)).filter((x): x is HTMLElement => !!x);
    if (!els.length) return;
    const inBand = new Set<string>();
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) {
        const id = e.target.id.replace(/^sec-/, "");
        if (e.isIntersecting) inBand.add(id);
        else inBand.delete(id);
      }
      const first = ids.find((id) => inBand.has(id));
      if (first) setActive(first);
    }, { rootMargin: "-150px 0px -55% 0px", threshold: 0 });
    els.forEach((el) => io.observe(el));
    // the last section may be too short to ever reach the band: at the very bottom it is the current one
    const onScroll = () => {
      if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4) setActive(ids[ids.length - 1]);
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      io.disconnect();
      window.removeEventListener("scroll", onScroll);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return [active, setActive] as const;
}

function SectionNav({ active, onPick, counts }: { active: SectionId; onPick: (id: SectionId) => void; counts?: Partial<Record<SectionId, number>> }) {
  return (
    <div className="secnav-wrap">
      <nav className="secnav" aria-label="Sections of this bot page">
        {SECTIONS.map((s) => (
          <button key={s.id} type="button" aria-current={active === s.id ? "true" : undefined} onClick={() => onPick(s.id)}>
            <s.icon size={15} weight="light" />
            {s.label}
            {counts?.[s.id] !== undefined && <span className="cnt">{counts[s.id]}</span>}
          </button>
        ))}
      </nav>
    </div>
  );
}

/* ---------- controls (shared by strategy bots and support agents) ---------- */
function AgentButtons({ agent }: { agent: AgentStatus }) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState<string | null>(null);
  const act = async (action: string, done: string) => {
    setBusy(action);
    try {
      await api.post(`/agents/${agent.name}/${action}`);
      toast(done);
      qc.invalidateQueries();
    } catch (e) {
      toastError(e);
    } finally {
      setBusy(null);
    }
  };
  return (
    <div className="btn-row">
      <Button size="sm" icon={<Lightning size={14} />} loading={busy === "run"} onClick={() => act("run", "Running now. Results appear in the log.")}>Run now</Button>
      {agent.state === "paused" ? (
        <Button size="sm" icon={<Play size={14} />} loading={busy === "resume"} onClick={() => act("resume", "Resumed")}>Resume</Button>
      ) : (
        <Button size="sm" icon={<Pause size={14} />} loading={busy === "pause"} onClick={() => act("pause", "Paused. Open positions keep their stops.")}>Pause</Button>
      )}
    </div>
  );
}

function CapitalControl({ bot }: { bot: StrategyDetail }) {
  const live = useLive();
  const qc = useQueryClient();
  const [val, setVal] = useState<string>(() => String(Math.round(bot.weight * 100)));
  const [saving, setSaving] = useState(false);
  const current = Math.round(bot.weight * 100);
  const n = Number(val);
  const invalid = !Number.isFinite(n) || n < 0 || n > 100;
  const save = async () => {
    setSaving(true);
    try {
      await api.put("/settings/allocations", { allocations: { ...(live?.status.allocations ?? {}), [bot.key]: n / 100 } });
      toast(n === 0 ? "Capital set to 0%. The bot keeps watching but will not trade." : `Capital set to ${n}% of equity`);
      qc.invalidateQueries();
    } catch (e) {
      toastError(e);
    } finally {
      setSaving(false);
    }
  };
  const eq = live?.status.equity ?? 0;
  return (
    <div className="bh-cap">
      <label htmlFor="bot-capital">Capital</label>
      <InfoTip term="capital" />
      <input id="bot-capital" className={`input num${invalid ? " invalid" : ""}`} inputMode="decimal" value={val} onChange={(e) => setVal(e.target.value)}
        aria-label="Capital share in percent" aria-invalid={invalid || undefined} onKeyDown={(e) => e.key === "Enter" && !invalid && save()} />
      <span>% <span className="faint">≈ {money((n / 100) * eq)}</span></span>
      {n !== current && !invalid && <Button size="sm" variant="primary" loading={saving} onClick={save}>Save</Button>}
    </div>
  );
}

function EnableSwitch({ bot }: { bot: StrategyDetail }) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  return (
    <div className="bh-switch">
      <Switch checked={bot.enabled} disabled={busy} label="Bot enabled" onChange={async (v) => {
        setBusy(true);
        try {
          await api.post(`/agents/${bot.key}/${v ? "enable" : "disable"}`);
          toast(v ? "Bot enabled" : "Bot disabled. It will not open new trades.");
          qc.invalidateQueries();
        } catch (e) {
          toastError(e);
        } finally {
          setBusy(false);
        }
      }} />
      <span aria-hidden="true">{bot.enabled ? "Enabled" : "Disabled"}</span>
    </div>
  );
}

/* ---------- rulebook ---------- */
/** A rule sentence with its live parameter values as clickable pills. */
function Rule({ text, bot, onParam }: { text: string; bot: StrategyDetail; onParam: (p: string) => void }) {
  const pieces = parseTemplate(text);
  return (
    <>
      {pieces.map((p, i) => {
        if ("text" in p) return <span key={i}>{p.text}</span>;
        const m = bot.meta[p.param];
        const next = pieces[i + 1];
        const after = next && "text" in next ? next.text : "";
        const changed = p.param in bot.overrides;
        return (
          <button key={i} type="button" className={`rb-pv${changed ? " changed" : ""}`} onClick={() => onParam(p.param)}
            title={`${m?.label ?? p.param}${changed ? " (changed from default " + formatParam(bot.defaults[p.param], m) + ")" : ""}. Click to change.`}>
            {formatParam(bot.params[p.param], m, unitInText(after, m))}
          </button>
        );
      })}
    </>
  );
}

/** Sell rules already say "or ..." in the text; the list marker shows it instead. */
const stripOr = (s: string) => s.replace(/^or\s+/i, "");

function RulesSection({ bot, agent, onParam }: { bot: StrategyDetail; agent?: AgentStatus; onParam: (p: string) => void }) {
  const live = useLive();
  const e = bot.explain;
  const positions = live?.positions.filter((p) => p.strategy === bot.key) ?? [];
  return (
    <>
      <Card title="Rulebook" sub="Highlighted values are the current settings. Click one to change it." className="rise">
        <div className="rb">
          <div className="rb-col buy">
            <h3><span className="rb-glyph"><ArrowFatLinesUp size={15} weight="fill" /></span>Buys when all of these are true</h3>
            <ol className="rb-list">{e.buys_when.map((r) => <li key={r}><span><Rule text={r} bot={bot} onParam={onParam} /></span></li>)}</ol>
          </div>
          <div className="rb-col sell">
            <h3><span className="rb-glyph"><ArrowFatLinesDown size={15} weight="fill" /></span>Sells at the first of these</h3>
            <ol className="rb-list any">{e.sells_when.map((r) => <li key={r}><span><Rule text={stripOr(r)} bot={bot} onParam={onParam} /></span></li>)}</ol>
          </div>
        </div>
        <div className="rb-notes">
          <div className="rb-note"><h4><ShieldCheck size={15} weight="light" />Risk control</h4><p><Rule text={e.risk} bot={bot} onParam={onParam} /></p></div>
          <div className="rb-note"><h4><Sparkle size={15} weight="light" />Why it can work</h4><p>{e.edge}</p></div>
          <div className="rb-note"><h4><WarningCircle size={15} weight="light" />When it struggles</h4><p>{e.fails_when}</p></div>
        </div>
      </Card>
      <div className="bento">
        <Card title="Open positions" sub="Held by this bot right now" flush className="span-7 rise">
          <PositionsTable positions={positions} showBot={false} />
        </Card>
        <Card title="Schedule and evidence" className="span-5 rise">
          <div className="facts">
            <div className="fact"><span className="k">Holds</span><span className="v">{e.holding}</span></div>
            <div className="fact"><span className="k">Looks at</span><span className="v">{TIMEFRAME_LABEL[bot.timeframe]}</span></div>
            {agent && <div className="fact"><span className="k">Checks</span><span className="v">{cadence(agent.interval)}</span></div>}
            {agent && <div className="fact"><span className="k">Last run</span><span className="v">{ago(agent.last_run)}</span></div>}
            {agent?.next_run && <div className="fact"><span className="k">Next run</span><span className="v">{until(agent.next_run)}</span></div>}
            <div className="fact"><span className="k">Evidence <InfoTip term="evidence" /></span><span className="v"><EvidenceTag level={bot.evidence} /></span></div>
          </div>
          <p className="fact-note">{bot.evidence_note}</p>
          {agent?.last_message && <p className="fact-note">Last result: <b>{agent.last_message}</b></p>}
        </Card>
      </div>
    </>
  );
}

/* ---------- strategy bot page ---------- */
function StrategyPage({ bot, agent }: { bot: StrategyDetail; agent?: AgentStatus }) {
  const route = useRoute();
  const { data: stats } = useStats();
  const { data: bts } = useBacktestSummary();
  const st = stats?.[bot.key];
  const b = bts?.find((x) => x.strategy === bot.key);
  const pnl = st ? st.realized + st.unrealized : 0;
  const customCount = Object.keys(bot.overrides).length;
  const [focusParam, setFocusParam] = useState<string | null>(null);
  const onFocused = useCallback(() => setFocusParam(null), []);
  const [active, setActive] = useScrollSpy(SECTIONS.map((s) => s.id));

  // deep link: #/bots/key?tab=settings scrolls to that section once the page is on screen
  const initialTab = useRef(fromQuery(route.query.get("tab")));
  useEffect(() => {
    const id = initialTab.current;
    if (!id || id === "rules") return;
    setActive(id);
    const go = () => scrollTo(id, false);
    const raf = requestAnimationFrame(go);
    const later = setTimeout(go, 400); // sections grow as their data arrives
    return () => {
      cancelAnimationFrame(raf);
      clearTimeout(later);
    };
  }, [bot.key, setActive]);

  const pick = (id: SectionId) => {
    setActive(id);
    setQuery("tab", id === "rules" ? undefined : id);
    scrollTo(id);
  };
  const goParam = (p: string) => {
    setActive("settings");
    setQuery("tab", "settings");
    setFocusParam(p);
  };

  return (
    <div className="page">
      <Card hero className="bot-hero rise" style={hueStyle(hueFor(bot.key))}>
        <div className="bh">
          <div>
            <h1 className="bh-name">{bot.name}</h1>
            <p className="bh-sum">{bot.explain.summary}</p>
            <div className="bh-pills">
              {agent && <StateBadge state={agent.state} enabled={bot.enabled} />}
              <EvidenceTag level={bot.evidence} />
              <span className="tag">{bot.timeframe === "daily" ? "Swing" : "Intraday"}</span>
              <span className="tag">Holds {bot.explain.holding.toLowerCase()}</span>
              {customCount > 0 && <span className="tag mode">{customCount} custom setting{customCount === 1 ? "" : "s"}</span>}
            </div>
          </div>
          <div className="bh-ctl">
            {agent ? <AgentButtons agent={agent} /> : <span className="faint" style={{ fontSize: "var(--fs-12)" }}>Not running in the engine</span>}
            <EnableSwitch bot={bot} />
            <CapitalControl key={bot.weight} bot={bot} />
          </div>
        </div>
        <div className="mt-grid">
          <MetricTile label="Backtest return" info="totalReturn" value={b ? pctSigned(b.metrics.total_return) : "Not run"} tone={tone(b?.metrics.total_return)} sub={b ? `${pct(b.metrics.cagr)} a year` : "See Performance"} />
          <MetricTile label="Sharpe" info="sharpe" value={num(b?.metrics.sharpe)} sub="backtest" />
          <MetricTile label="Max drop" info="maxDrawdown" value={pct(b?.metrics.max_drawdown)} tone={b ? "down" : ""} sub="backtest" />
          <MetricTile label="Live trades" info="trades" value={st?.trades ?? 0} sub={st?.open ? `${st.open} open now` : "closed so far"} />
          <MetricTile label="Win rate" info="winRate" value={pct(st?.win_rate, 0)} sub="of closed live trades" />
          <MetricTile label="Live P&L" text="Realized plus unrealized profit or loss on the paper account since the engine started." value={moneySigned(pnl)} tone={tone(pnl)} sub={`${moneySigned(st?.realized ?? 0)} realized`} />
        </div>
      </Card>

      <div className="bot-flow">
        <SectionNav active={active} onPick={pick} counts={{ settings: Object.keys(bot.meta).length }} />
        <section id="sec-rules" className="bot-section" aria-label="Rules"><RulesSection bot={bot} agent={agent} onParam={goParam} /></section>
        <section id="sec-chart" className="bot-section" aria-label="Chart"><BotChart bot={bot} /></section>
        <section id="sec-settings" className="bot-section" aria-label="Settings"><Settings bot={bot} focus={focusParam} onFocused={onFocused} /></section>
        <section id="sec-performance" className="bot-section" aria-label="Performance"><Performance bot={bot} /></section>
        <section id="sec-log" className="bot-section" aria-label="Log"><BotLog id={bot.key} withSignals /></section>
        {!agent && <Empty title="This bot is not running in the engine">Its settings and backtests still work. It starts trading once the engine loads it.</Empty>}
      </div>
    </div>
  );
}

/* ---------- support agent page ---------- */
function SupportAgentPage({ agent }: { agent: AgentStatus }) {
  const { data: ex, error, isLoading } = useAgentExplain();
  const e = ex?.[agent.name];
  return (
    <div className="page">
      <Card hero className="bot-hero rise" style={hueStyle(hueFor(agent.name))}>
        <div className="bh">
          <div>
            <h1 className="bh-name">{AGENT_LABEL[agent.name] ?? agent.name}</h1>
            {e && <p className="bh-sum">{e.summary}</p>}
            <div className="bh-pills">
              <StateBadge state={agent.state} />
              <span className="tag">Support agent</span>
              <span className="tag">Runs {cadence(agent.interval)}</span>
              {agent.errors > 0 && <span className="tag weak">{agent.errors} error{agent.errors === 1 ? "" : "s"}</span>}
            </div>
          </div>
          <div className="bh-ctl"><AgentButtons agent={agent} /></div>
        </div>
        <div className="mt-grid">
          <MetricTile label="Last run" value={ago(agent.last_run)} sub={agent.last_ok ? `last success ${ago(agent.last_ok)}` : "no success yet"} />
          <MetricTile label="Next run" value={until(agent.next_run)} sub={cadence(agent.interval)} />
          <MetricTile label="Runs" value={agent.runs} sub="since the engine started" />
          <MetricTile label="Errors" value={agent.errors} tone={agent.errors ? "down" : ""} sub={agent.errors ? "see the log below" : "none so far"} />
        </div>
      </Card>
      <div className="bento">
        <Card title="What it does" className="span-7 rise">
          {error ? <ErrorBox error={error} what="the explanation" /> : isLoading || !e ? <Skeleton rows={3} /> : (
            <>
              <ul className="does-list">{e.does.map((d) => <li key={d}>{d}</li>)}</ul>
              <p className="fact-note">Produces: <b>{e.produces}</b></p>
            </>
          )}
        </Card>
        <Card title="Status" className="span-5 rise">
          <div className="facts">
            <div className="fact"><span className="k">State</span><span className="v"><StateBadge state={agent.state} /></span></div>
            <div className="fact"><span className="k">Last run</span><span className="v">{ago(agent.last_run)}</span></div>
            <div className="fact"><span className="k">Next run</span><span className="v">{until(agent.next_run)}</span></div>
            <div className="fact"><span className="k">Runs</span><span className="v">{agent.runs}</span></div>
            <div className="fact"><span className="k">Errors</span><span className={`v ${agent.errors ? "down" : ""}`}>{agent.errors}</span></div>
          </div>
          {agent.last_message && <p className="fact-note">Last result: <b>{agent.last_message}</b></p>}
          {agent.last_error && <p className="fact-note down">Last error: {agent.last_error}</p>}
        </Card>
      </div>
      <BotLog id={agent.name} withSignals={false} />
    </div>
  );
}

export default function BotPage({ id }: { id: string }) {
  const live = useLive();
  const agent = live?.status.agents.find((a) => a.name === id);
  const isSupport = SUPPORT_AGENTS.includes(id);
  const { data: bot, error, isLoading } = useApi<StrategyDetail>(isSupport ? null : `/strategies/${id}`);

  if (isSupport) return agent ? <SupportAgentPage agent={agent} /> : <div className="page"><Skeleton rows={6} /></div>;
  if (error) return <div className="page"><ErrorBox error={error} what="this bot" /></div>;
  if (isLoading || !bot) return <div className="page"><Skeleton rows={8} /></div>;
  return <StrategyPage key={bot.key} bot={bot} agent={agent} />;
}
