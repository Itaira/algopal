import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowFatLinesDown, ArrowFatLinesUp, Pause, Play, Lightning } from "@phosphor-icons/react";
import { api, useApi } from "../../lib/api";
import { useLive } from "../../lib/live";
import { useAgentExplain, useStats, SUPPORT_AGENTS } from "../../lib/hooks";
import type { AgentStatus, StrategyDetail } from "../../lib/types";
import { ago, cadence, money, moneySigned, num, pct, tone, until, AGENT_LABEL, TIMEFRAME_LABEL } from "../../lib/format";
import { formatParam, parseTemplate, unitInText } from "../../lib/params";
import { setQuery, useRoute } from "../../lib/router";
import { Button, Empty, ErrorBox, EvidenceTag, InfoTip, Panel, Skeleton, Stat, StateBadge, Switch, Tabs } from "../../components/ui";
import { PositionsTable } from "../../components/PositionsTable";
import { toast, toastError } from "../../components/toast";
import { BotChart } from "./BotChart";
import { Settings } from "./Settings";
import { Performance } from "./Performance";
import { BotLog } from "./BotLog";

type Tab = "how" | "chart" | "settings" | "performance" | "log";

/** Run now / Pause / Resume, shared by strategy bots and support agents. */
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
    <div className="cap-box">
      <span>Capital <InfoTip term="capital" /></span>
      <input className={`input num${invalid ? " invalid" : ""}`} inputMode="decimal" value={val} onChange={(e) => setVal(e.target.value)} aria-label="Capital share in percent" onKeyDown={(e) => e.key === "Enter" && !invalid && save()} />
      <span>% <span className="faint">≈ {money((n / 100) * eq)}</span></span>
      {n !== current && !invalid && <Button size="sm" variant="primary" loading={saving} onClick={save}>Save</Button>}
    </div>
  );
}

function EnableSwitch({ bot }: { bot: StrategyDetail }) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  return (
    <label className="cap-box">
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
      {bot.enabled ? "Enabled" : "Disabled"}
    </label>
  );
}

/** A rule sentence with its live parameter values as clickable chips. */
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
          <button key={i} type="button" className={`pv${changed ? " changed" : ""}`} onClick={() => onParam(p.param)}
            title={`${m?.label ?? p.param}${changed ? " (changed from default " + formatParam(bot.defaults[p.param], m) + ")" : ""}. Click to change.`}>
            {formatParam(bot.params[p.param], m, unitInText(after, m))}
          </button>
        );
      })}
    </>
  );
}

function HowItWorks({ bot, agent, onParam }: { bot: StrategyDetail; agent?: AgentStatus; onParam: (p: string) => void }) {
  const live = useLive();
  const { data: stats } = useStats();
  const st = stats?.[bot.key];
  const e = bot.explain;
  const positions = live?.positions.filter((p) => p.strategy === bot.key) ?? [];
  return (
    <>
      <Panel title="Rulebook" sub="Highlighted values are the current settings; click one to change it" flush>
        <div className="rulebook">
          <div className="rule-col buy">
            <h3><span className="glyph"><ArrowFatLinesUp size={14} weight="fill" /></span>Buys when all of these are true</h3>
            <ol className="rules">{e.buys_when.map((r) => <li key={r}><span><Rule text={r} bot={bot} onParam={onParam} /></span></li>)}</ol>
          </div>
          <div className="rule-col sell">
            <h3><span className="glyph"><ArrowFatLinesDown size={14} weight="fill" /></span>Sells at the first of these</h3>
            <ol className="rules any">{e.sells_when.map((r) => <li key={r}><span><Rule text={r} bot={bot} onParam={onParam} /></span></li>)}</ol>
          </div>
        </div>
        <div className="rule-foot">
          <div><h4>Risk control</h4><p><Rule text={e.risk} bot={bot} onParam={onParam} /></p></div>
          <div><h4>Why it can work</h4><p>{e.edge}</p></div>
          <div><h4>When it struggles</h4><p>{e.fails_when}</p></div>
        </div>
      </Panel>

      <div className="stat-strip">
        <Stat label="Closed trades" info="trades" value={st?.trades ?? 0} sub="since the engine started trading" />
        <Stat label="Win rate" info="winRate" value={pct(st?.win_rate, 0)} />
        <Stat label="Profit factor" info="profitFactor" value={num(st?.profit_factor)} />
        <Stat label="Avg per trade" info="expectancy" value={moneySigned(st?.expectancy)} tone={tone(st?.expectancy)} />
        <Stat label="Realized" info="realized" value={moneySigned(st?.realized ?? 0)} tone={tone(st?.realized)} />
        <Stat label="Unrealized" info="unrealized" value={moneySigned(st?.unrealized ?? 0)} tone={tone(st?.unrealized)} />
      </div>

      <div className="grid-main-side">
        <Panel title="Open positions" flush>
          <PositionsTable positions={positions} showBot={false} />
        </Panel>
        <Panel title="Schedule and evidence">
          <dl className="kv">
            <dt>Holds</dt><dd>{e.holding}</dd>
            <dt>Looks at</dt><dd>{TIMEFRAME_LABEL[bot.timeframe]}</dd>
            {agent && <><dt>Checks</dt><dd>{cadence(agent.interval)}</dd></>}
            {agent && <><dt>Last run</dt><dd>{ago(agent.last_run)}</dd></>}
            {agent?.next_run && <><dt>Next run</dt><dd>{until(agent.next_run)}</dd></>}
            <dt>Evidence <InfoTip term="evidence" /></dt><dd><EvidenceTag level={bot.evidence} /></dd>
          </dl>
          <p className="meter-note" style={{ marginTop: 12 }}>{bot.evidence_note}</p>
          {agent?.last_message && <p className="meter-note" style={{ marginTop: 8 }}>Last result: <span style={{ color: "var(--text-1)" }}>{agent.last_message}</span></p>}
        </Panel>
      </div>
    </>
  );
}

function SupportAgentPage({ agent }: { agent: AgentStatus }) {
  const { data: ex } = useAgentExplain();
  const e = ex?.[agent.name];
  return (
    <div className="page">
      <div className="bot-head">
        <div>
          <h2>{AGENT_LABEL[agent.name] ?? agent.name}</h2>
          {e && <p className="lede">{e.summary}</p>}
          <div className="bot-meta"><StateBadge state={agent.state} /><span className="tag">Support agent</span><span className="tag">Runs {cadence(agent.interval)}</span></div>
        </div>
        <div className="bot-controls"><AgentButtons agent={agent} /></div>
      </div>
      <div className="grid-main-side">
        <Panel title="What it does">
          {e ? <ul className="explain-list">{e.does.map((d) => <li key={d}>{d}</li>)}</ul> : <Skeleton rows={3} />}
          {e && <p className="meter-note" style={{ marginTop: 12 }}>Produces: {e.produces}</p>}
        </Panel>
        <Panel title="Status">
          <dl className="kv">
            <dt>Last run</dt><dd>{ago(agent.last_run)}</dd>
            <dt>Next run</dt><dd>{until(agent.next_run)}</dd>
            <dt>Runs</dt><dd>{agent.runs}</dd>
            <dt>Errors</dt><dd className={agent.errors ? "down" : ""}>{agent.errors}</dd>
          </dl>
          {agent.last_error && <p className="meter-note down" style={{ marginTop: 10 }}>Last error: {agent.last_error}</p>}
        </Panel>
      </div>
      <BotLog id={agent.name} withSignals={false} />
    </div>
  );
}

export default function BotPage({ id }: { id: string }) {
  const live = useLive();
  const route = useRoute();
  const tab = (route.query.get("tab") as Tab) || "how";
  const agent = live?.status.agents.find((a) => a.name === id);
  const isSupport = SUPPORT_AGENTS.includes(id);
  const { data: bot, error, isLoading } = useApi<StrategyDetail>(isSupport ? null : `/strategies/${id}`);
  const [focusParam, setFocusParam] = useState<string | null>(null);

  if (isSupport) return agent ? <SupportAgentPage agent={agent} /> : <div className="page"><Skeleton rows={6} /></div>;
  if (error) return <div className="page"><ErrorBox error={error} what="this bot" /></div>;
  if (isLoading || !bot) return <div className="page"><Skeleton rows={8} /></div>;

  const goParam = (p: string) => {
    setFocusParam(p);
    setQuery("tab", "settings");
  };

  return (
    <div className="page">
      <div className="bot-head">
        <div>
          <h2>{bot.name}</h2>
          <p className="lede">{bot.explain.summary}</p>
          <div className="bot-meta">
            {agent && <StateBadge state={agent.state} enabled={bot.enabled} />}
            <EvidenceTag level={bot.evidence} />
            <span className="tag">{bot.timeframe === "daily" ? "Swing" : "Intraday"}</span>
            <span className="tag">Holds {bot.explain.holding.toLowerCase()}</span>
            {Object.keys(bot.overrides).length > 0 && <span className="tag mode">{Object.keys(bot.overrides).length} custom settings</span>}
          </div>
        </div>
        <div className="bot-controls">
          {agent && <AgentButtons agent={agent} />}
          <div className="btn-row"><EnableSwitch bot={bot} /><CapitalControl key={bot.weight} bot={bot} /></div>
        </div>
      </div>

      <Tabs<Tab>
        label="Bot sections"
        value={tab}
        onChange={(t) => setQuery("tab", t === "how" ? undefined : t)}
        tabs={[
          { id: "how", label: "How it works" },
          { id: "chart", label: "Chart" },
          { id: "settings", label: "Settings", count: Object.keys(bot.meta).length },
          { id: "performance", label: "Performance" },
          { id: "log", label: "Log" },
        ]}
      />

      {tab === "how" && <HowItWorks bot={bot} agent={agent} onParam={goParam} />}
      {tab === "chart" && <BotChart bot={bot} />}
      {tab === "settings" && <Settings bot={bot} focus={focusParam} onFocused={() => setFocusParam(null)} />}
      {tab === "performance" && <Performance bot={bot} />}
      {tab === "log" && <BotLog id={bot.key} withSignals />}
      {!agent && <Empty title="This bot is not running in the engine" />}
    </div>
  );
}
