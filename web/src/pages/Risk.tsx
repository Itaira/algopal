import "../styles/risk.css";
import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowCounterClockwise, CaretDown, CaretUp, Check, Power, Warning } from "@phosphor-icons/react";
import { api, useApi } from "../lib/api";
import { useLive } from "../lib/live";
import { useStrategies, isFast } from "../lib/hooks";
import type { PlatformStatus, Profile, Settings as SettingsPayload } from "../lib/types";
import { sameValue } from "../lib/params";
import { GLOSSARY } from "../lib/glossary";
import { money, pct } from "../lib/format";
import { Button, Empty, ErrorBox, InfoTip, Skeleton, Switch } from "../components/ui";
import { ArcGauge, Card, LegendDot } from "../components/visual";
import { DataTable, type Column } from "../components/DataTable";
import { Meter } from "../components/Meter";
import { toast, toastError } from "../components/toast";

const KNOWN_PRESETS = ["conservative", "moderate", "aggressive"] as const;
type PresetName = (typeof KNOWN_PRESETS)[number];

const PRESET_CHARACTER: Record<PresetName, string> = {
  conservative: "Smaller positions, earlier brakes",
  moderate: "Balanced sizing, brakes at the usual levels",
  aggressive: "Bigger positions, later brakes",
};

type LimitKind = "pct" | "int" | "bool";
type LimitKey =
  | "risk_per_trade"
  | "max_positions"
  | "daily_loss_limit"
  | "drawdown_halve"
  | "drawdown_halt"
  | "drawdown_hard_off"
  | "max_position_pct"
  | "max_sector_pct"
  | "sentiment_veto"
  | "kelly_cap";

interface LimitDef {
  key: LimitKey;
  label: string;
  term: string;
  kind: LimitKind;
  min?: number;
  max?: number;
  step?: number;
}

const LIMITS: LimitDef[] = [
  { key: "risk_per_trade", label: "Risk per trade", term: "riskPerTrade", kind: "pct", min: 0.0005, max: 0.05, step: 0.0005 },
  { key: "max_positions", label: "Max open positions", term: "maxPositions", kind: "int", min: 1, max: 50, step: 1 },
  { key: "daily_loss_limit", label: "Daily loss limit", term: "dailyLoss", kind: "pct", min: 0.005, max: 0.2, step: 0.005 },
  { key: "drawdown_halve", label: "Drawdown: halve new sizes", term: "ddHalve", kind: "pct", min: 0.01, max: 0.5, step: 0.005 },
  { key: "drawdown_halt", label: "Drawdown: halt new trades", term: "ddHalt", kind: "pct", min: 0.02, max: 0.6, step: 0.005 },
  { key: "drawdown_hard_off", label: "Drawdown: switch everything off", term: "ddHardOff", kind: "pct", min: 0.03, max: 0.8, step: 0.005 },
  { key: "max_position_pct", label: "Max position size", term: "maxPositionPct", kind: "pct", min: 0.01, max: 1, step: 0.01 },
  { key: "max_sector_pct", label: "Max sector exposure", term: "maxSectorPct", kind: "pct", min: 0.05, max: 1, step: 0.01 },
  { key: "sentiment_veto", label: "Skip stocks with bad news", term: "newsVeto", kind: "bool" },
  { key: "kelly_cap", label: "Cap size by Kelly", term: "kellyCap", kind: "bool" },
];
const DD_KEYS: LimitKey[] = ["drawdown_halve", "drawdown_halt", "drawdown_hard_off"];

type Draft = Record<LimitKey, unknown>;

function pickLimits(p: Profile): Draft {
  return Object.fromEntries(LIMITS.map((l) => [l.key, p[l.key]])) as Draft;
}

/** "2%" rather than "2.0%": compact numbers for the preset cards. */
const pctTrim = (v: number) => `${+(v * 100).toFixed(2)}%`;
const cap = (s: string) => s[0].toUpperCase() + s.slice(1);

function formatLimitValue(v: unknown, def: LimitDef): string {
  if (def.kind === "bool") return v ? "On" : "Off";
  if (def.kind === "int") return String(v);
  return pct(Number(v), def.key === "risk_per_trade" ? 2 : 1);
}

/** Live context for a limit: what the number means against the account right now. */
function contextFor(key: LimitKey, value: number, s: PlatformStatus, openPositions: number): { text: string; warn: boolean } | null {
  const lossToday = Math.max(0, -s.day_pnl_pct);
  switch (key) {
    case "risk_per_trade":
      return { text: `${money(value * s.equity)} at risk per trade at today's equity`, warn: false };
    case "max_positions":
      return { text: `${openPositions} open right now`, warn: openPositions >= value };
    case "daily_loss_limit":
      return { text: `Lost today: ${pct(lossToday)}`, warn: lossToday >= value };
    case "drawdown_halve":
    case "drawdown_halt":
    case "drawdown_hard_off":
      return { text: `Drawdown now: ${pct(s.drawdown)}`, warn: s.drawdown >= value };
    default:
      return null;
  }
}

/** Which step of the breaker ladder the account is on. */
function zoneOf(dd: number, p: Pick<Profile, "drawdown_halve" | "drawdown_halt" | "drawdown_hard_off">) {
  if (dd >= p.drawdown_hard_off) return { word: "Everything off", chip: "bad", color: "var(--down)" };
  if (dd >= p.drawdown_halt) return { word: "No new trades", chip: "bad", color: "var(--down)" };
  if (dd >= p.drawdown_halve) return { word: "Half size", chip: "warn", color: "var(--warn)" };
  return { word: "Full size", chip: "good", color: "var(--up)" };
}

function LimitControl({ def, value, onChange, invalid }: { def: LimitDef; value: number; onChange: (v: number) => void; invalid?: boolean }) {
  const isPct = def.kind === "pct";
  const scale = isPct ? 100 : 1;
  const digits = def.key === "risk_per_trade" ? 2 : isPct ? 2 : 0;
  const [text, setText] = useState(() => String(+(value * scale).toFixed(digits)));
  useEffect(() => setText(String(+(value * scale).toFixed(digits))), [value, scale, digits]);
  const lo = def.min ?? 0;
  const hi = def.max ?? Math.max(lo + 1, value * 2);
  const fill = ((value - lo) / (hi - lo)) * 100;
  const commit = (raw: string) => {
    const n = Number(raw) / scale;
    if (raw.trim() !== "" && Number.isFinite(n)) onChange(def.kind === "int" ? Math.round(n) : n);
    else setText(String(+(value * scale).toFixed(digits)));
  };
  return (
    <>
      <input
        type="range"
        className="range"
        min={lo}
        max={hi}
        step={def.step}
        value={Math.min(hi, Math.max(lo, value))}
        style={{ ["--fill" as string]: `${Math.min(100, Math.max(0, fill))}%` }}
        onChange={(e) => onChange(Number(e.target.value))}
        aria-label={`${def.label} slider`}
      />
      <span className="num-wrap">
        <input
          className={`input num${invalid ? " invalid" : ""}`}
          inputMode="decimal"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onBlur={(e) => commit(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && commit((e.target as HTMLInputElement).value)}
          aria-label={def.label}
          aria-invalid={invalid || undefined}
        />
        {isPct && <span className="unit">%</span>}
      </span>
    </>
  );
}

function PresetCard({ id, p, active, busy, onPick }: { id: PresetName; p: Profile; active: boolean; busy: boolean; onPick: (id: PresetName) => void }) {
  return (
    <button type="button" role="radio" aria-checked={active} className={`preset-card${active ? " active" : ""}`} onClick={() => onPick(id)} disabled={busy}>
      <span className="preset-head">
        <span className="name">{cap(id)}</span>
        <span className="check" aria-hidden="true"><Check size={12} weight="bold" /></span>
      </span>
      <span className="character">{PRESET_CHARACTER[id]}</span>
      <span className="nums">
        <span><span className="k">Risk per trade</span><span className="v">{pctTrim(p.risk_per_trade)}</span></span>
        <span><span className="k">Max positions</span><span className="v">{p.max_positions}</span></span>
        <span><span className="k">Daily loss</span><span className="v">{pctTrim(p.daily_loss_limit)}</span></span>
        <span><span className="k">Drawdown halt</span><span className="v">{pctTrim(p.drawdown_halt)}</span></span>
      </span>
    </button>
  );
}

function AllocInput({ value, onCommit, label }: { value: number; onCommit: (v: number) => void; label: string }) {
  const [text, setText] = useState(() => String(+(value * 100).toFixed(2)));
  useEffect(() => setText(String(+(value * 100).toFixed(2))), [value]);
  const commit = (raw: string) => {
    const n = Number(raw);
    if (raw.trim() !== "" && Number.isFinite(n)) onCommit(Math.max(0, n) / 100);
    else setText(String(+(value * 100).toFixed(2)));
  };
  return (
    <input
      className="input num alloc-input"
      inputMode="decimal"
      value={text}
      onChange={(e) => setText(e.target.value)}
      onBlur={(e) => commit(e.target.value)}
      onKeyDown={(e) => e.key === "Enter" && commit((e.target as HTMLInputElement).value)}
      aria-label={label}
    />
  );
}

const INTRADAY_ROWS: { key: string; label: string; help: string; value: (p: Profile) => string }[] = [
  { key: "fast_risk_per_trade", label: "Risk per trade", help: "Share of equity risked on one intraday trade.", value: (p) => pct(p.fast_risk_per_trade, 2) },
  { key: "fast_max_positions", label: "Max open positions", help: "Most intraday positions one fast bot can hold at once.", value: (p) => String(p.fast_max_positions) },
  { key: "fast_max_day_trades", label: "Max trades per day", help: "Most entries one fast bot can take in a session.", value: (p) => String(p.fast_max_day_trades) },
  { key: "fast_daily_loss", label: "Daily loss limit", help: "Stops a fast bot's new entries for the day past this loss.", value: (p) => pct(p.fast_daily_loss, 1) },
  { key: "intraday_flatten_loss", label: "Flatten on intraday loss", help: "Closes a fast bot's open positions early if the day's loss passes this.", value: (p) => pct(p.intraday_flatten_loss, 1) },
];

/* neutral greys for the allocation arc; the hovered bot turns accent */
const NEUTRAL = ["rgb(189 179 224 / 0.16)", "rgb(189 179 224 / 0.32)", "rgb(189 179 224 / 0.22)", "rgb(189 179 224 / 0.4)"];

export default function Risk() {
  const qc = useQueryClient();
  const live = useLive();
  const settingsQ = useApi<SettingsPayload>("/settings");
  const { data: strategies } = useStrategies();

  const [draft, setDraft] = useState<Draft | null>(null);
  const [savingLimits, setSavingLimits] = useState(false);
  const [switching, setSwitching] = useState(false);
  const [compareOpen, setCompareOpen] = useState(false);
  const [allocDraft, setAllocDraft] = useState<Record<string, number>>({});
  const [savingAlloc, setSavingAlloc] = useState(false);
  const [hot, setHot] = useState<string | null>(null);

  const profile = settingsQ.data?.profile ?? null;
  useEffect(() => {
    if (profile) setDraft(pickLimits(profile));
  }, [profile]);

  useEffect(() => {
    if (strategies) setAllocDraft(Object.fromEntries(strategies.map((s) => [s.key, s.weight])));
  }, [strategies]);

  if (settingsQ.error) return <div className="page"><ErrorBox error={settingsQ.error} what="risk settings" /></div>;
  if (settingsQ.isLoading || !live || !profile || !draft) return <div className="page"><Skeleton rows={10} /></div>;

  const settings = settingsQ.data as SettingsPayload;
  const s = live.status;
  const isCustom = profile.name === "custom";
  const basePresetKey: PresetName = (KNOWN_PRESETS as readonly string[]).includes(profile.name) ? (profile.name as PresetName) : "moderate";

  const choosePreset = async (name: PresetName) => {
    setSwitching(true);
    try {
      await api.put("/settings/profile", { name });
      toast(`Switched to the ${name} profile.`);
      qc.invalidateQueries({ queryKey: ["/settings"] });
    } catch (e) {
      toastError(e);
    } finally {
      setSwitching(false);
    }
  };

  const dirtyLimits = LIMITS.map((l) => l.key).filter((k) => !sameValue(draft[k], profile[k]));
  const ddOrderOk = Number(draft.drawdown_halve) < Number(draft.drawdown_halt) && Number(draft.drawdown_halt) < Number(draft.drawdown_hard_off);

  const saveLimits = async () => {
    setSavingLimits(true);
    try {
      const body = Object.fromEntries(dirtyLimits.map((k) => [k, draft[k]]));
      await api.put("/settings/profile", body);
      toast(`Saved ${dirtyLimits.length} limit${dirtyLimits.length === 1 ? "" : "s"}.`);
      qc.invalidateQueries({ queryKey: ["/settings"] });
    } catch (e) {
      toastError(e);
    } finally {
      setSavingLimits(false);
    }
  };

  const compareCols: Column<LimitDef>[] = [
    { key: "label", header: "Limit", render: (l) => <span className="cell-title">{l.label}<InfoTip term={l.term} label={l.label} /></span> },
    ...KNOWN_PRESETS.map<Column<LimitDef>>((id) => ({
      key: id,
      header: <span className={basePresetKey === id && !isCustom ? "active-col" : ""}>{cap(id)}</span>,
      align: "right",
      render: (l) => formatLimitValue(settings.profiles[id][l.key], l),
    })),
    { key: "current", header: <span className={isCustom ? "active-col" : ""}>Current</span>, align: "right", render: (l) => <b className="cur-col">{formatLimitValue(profile[l.key], l)}</b> },
  ];

  /* breaker ladder: the live drawdown against the three thresholds; the draft is used so edits preview instantly */
  const ladder = { drawdown_halve: Number(draft.drawdown_halve), drawdown_halt: Number(draft.drawdown_halt), drawdown_hard_off: Number(draft.drawdown_hard_off) };
  const off = Math.max(ladder.drawdown_hard_off, 0.0001);
  const ddFrac = Math.min(1, s.drawdown / off);
  const zone = zoneOf(s.drawdown, ladder);
  const lossToday = Math.max(0, -s.day_pnl_pct);

  /* capital allocation */
  const allocTotal = Object.values(allocDraft).reduce((a, b) => a + b, 0);
  const remainder = Math.max(0, 1 - allocTotal);
  const allocDirty = (strategies ?? []).some((st) => Math.abs((allocDraft[st.key] ?? 0) - st.weight) > 1e-9);
  const colorOf = (key: string, i: number) => (hot === key ? "var(--accent)" : NEUTRAL[i % NEUTRAL.length]);

  const saveAlloc = async () => {
    setSavingAlloc(true);
    try {
      await api.put("/settings/allocations", { allocations: allocDraft });
      toast("Capital allocation saved.");
      qc.invalidateQueries({ queryKey: ["/strategies"] });
    } catch (e) {
      toastError(e);
    } finally {
      setSavingAlloc(false);
    }
  };

  return (
    <div className="page">
      <div className="page-head rise">
        <div>
          <h1>Risk</h1>
          <p>
            The risk manager checks every trade before it is placed and reviews the whole account once a minute. These limits apply
            across every bot, not to just one, and they are the last line of defense if several bots lose money at the same time.
          </p>
        </div>
        <div className="btn-row">
          <span className={`chip ${s.halted ? "bad" : s.breaker.allowed ? "good" : "warn"}`}>
            {s.halted ? "Trading halted" : s.breaker.allowed ? "All limits clear" : "New entries blocked"}
          </span>
          <span className="chip">{cap(profile.name)} profile</span>
        </div>
      </div>

      <section className="rise" aria-label="Risk profile">
        <div className={`preset-grid${isCustom ? " has-custom" : ""}`} role="radiogroup" aria-label="Risk profile preset">
          {KNOWN_PRESETS.map((id) => (
            <PresetCard key={id} id={id} p={settings.profiles[id]} active={!isCustom && profile.name === id} busy={switching} onPick={choosePreset} />
          ))}
          {isCustom && (
            <div className="preset-card custom active" aria-current="true">
              <span className="preset-head">
                <span className="name">Custom</span>
                <span className="check" aria-hidden="true"><Check size={12} weight="bold" /></span>
              </span>
              <span className="character">Edited from a preset. Pick a preset card to go back.</span>
              <span className="nums">
                <span><span className="k">Risk per trade</span><span className="v">{pctTrim(profile.risk_per_trade)}</span></span>
                <span><span className="k">Max positions</span><span className="v">{profile.max_positions}</span></span>
                <span><span className="k">Daily loss</span><span className="v">{pctTrim(profile.daily_loss_limit)}</span></span>
                <span><span className="k">Drawdown halt</span><span className="v">{pctTrim(profile.drawdown_halt)}</span></span>
              </span>
            </div>
          )}
        </div>
      </section>

      <Card
        title="Compare all limits"
        sub="Every limit for each preset, next to the value in force now"
        flush
        className="rise"
        actions={
          <Button size="sm" variant="ghost" aria-expanded={compareOpen} aria-controls="compare-table" icon={compareOpen ? <CaretUp size={13} /> : <CaretDown size={13} />} onClick={() => setCompareOpen((o) => !o)}>
            {compareOpen ? "Hide" : "Show"}
          </Button>
        }
      >
        <div id="compare-table" hidden={!compareOpen}>
          <DataTable label="Profile comparison" columns={compareCols} rows={LIMITS} rowKey={(l) => l.key} />
        </div>
        {!compareOpen && <p className="compare-closed">Ten limits, three presets and the current values, side by side.</p>}
      </Card>

      <div className="bento">
        <Card title="Limits" sub="Editing any value switches the account to a custom profile" flush className="span-8 rise limits-card">
          <div className="limits">
            {LIMITS.map((l) => {
              const isDirty = dirtyLimits.includes(l.key);
              const isCustomValue = !sameValue(draft[l.key], settings.profiles[basePresetKey][l.key]);
              const ctx = l.kind === "bool" ? null : contextFor(l.key, Number(draft[l.key]), s, live.positions.length);
              const ddInvalid = !ddOrderOk && DD_KEYS.includes(l.key);
              return (
                <div className={`param limit-row${isDirty ? " dirty" : ""}`} key={l.key}>
                  <div>
                    <div className="lbl">
                      {isDirty && <span className="dirty-dot" title="Unsaved change" />}
                      {l.label}
                      {isCustomValue && (
                        <button
                          type="button"
                          className="reset-one"
                          title={`Back to the ${basePresetKey} value`}
                          aria-label={`Reset ${l.label} to the ${basePresetKey} preset value`}
                          onClick={() => setDraft((d) => ({ ...(d as Draft), [l.key]: settings.profiles[basePresetKey][l.key] }))}
                        >
                          <ArrowCounterClockwise size={13} />
                        </button>
                      )}
                    </div>
                    <p className="help">{GLOSSARY[l.term]}</p>
                    {ctx && <span className={`ctx${ctx.warn ? " warn" : ""}`}>{ctx.warn && <Warning size={12} weight="bold" />}{ctx.text}</span>}
                    {l.key === "drawdown_hard_off" && !ddOrderOk && (
                      <p className="row-error" role="alert">Drawdown limits must increase in order: halve, then halt, then switch off.</p>
                    )}
                  </div>
                  <div className="ctl">
                    {l.kind === "bool" ? (
                      <Switch checked={!!draft[l.key]} onChange={(v) => setDraft((d) => ({ ...(d as Draft), [l.key]: v }))} label={l.label} />
                    ) : (
                      <LimitControl def={l} value={Number(draft[l.key])} invalid={ddInvalid} onChange={(v) => setDraft((d) => ({ ...(d as Draft), [l.key]: v }))} />
                    )}
                  </div>
                </div>
              );
            })}
          </div>
          {dirtyLimits.length > 0 && (
            <div className="save-bar" role="region" aria-label="Unsaved risk limit changes">
              <span className="msg">
                {dirtyLimits.length} unsaved change{dirtyLimits.length === 1 ? "" : "s"}: {dirtyLimits.map((k) => LIMITS.find((l) => l.key === k)?.label ?? k).join(", ")}
                {!ddOrderOk && <><br /><span className="error-note">Drawdown limits must increase in order: halve, then halt, then switch off.</span></>}
              </span>
              <Button variant="ghost" onClick={() => setDraft(pickLimits(profile))}>Discard</Button>
              <Button variant="primary" loading={savingLimits} disabled={!ddOrderOk} onClick={saveLimits}>Save changes</Button>
            </div>
          )}
        </Card>

        <div className="span-4 stack">
          <Card title="Circuit breaker" info="breaker" sub={dirtyLimits.some((k) => DD_KEYS.includes(k)) ? "Previewing unsaved thresholds" : `${cap(profile.name)} profile`} className="rise">
            <div className="breaker">
              <div className="gauge-wrap">
                <ArcGauge label={`Drawdown ${pct(s.drawdown)} of the ${pct(off, 0)} switch-off level`} size={220} thickness={16} segments={[{ value: ddFrac, color: zone.color, label: `Drawdown ${pct(s.drawdown)}` }]}>
                  <span className="k">Drawdown from peak <InfoTip term="drawdown" /></span>
                  <span className="figure md">{(s.drawdown * 100).toFixed(1)}<span className="dec">%</span></span>
                </ArcGauge>
                <span className={`chip ${zone.chip}`}>{zone.word}</span>
              </div>

              <div className="ladder" role="img" aria-label={`Ladder: full size below ${pct(ladder.drawdown_halve)}, half size to ${pct(ladder.drawdown_halt)}, no new trades to ${pct(off)}, then everything off. Drawdown now ${pct(s.drawdown)}.`}>
                <div className="ladder-track">
                  <span className="zone full" style={{ flexGrow: Math.max(0.0001, ladder.drawdown_halve) }} />
                  <span className="zone half" style={{ flexGrow: Math.max(0.0001, ladder.drawdown_halt - ladder.drawdown_halve) }} />
                  <span className="zone halt" style={{ flexGrow: Math.max(0.0001, off - ladder.drawdown_halt) }} />
                  <span className="ladder-now" style={{ left: `${ddFrac * 100}%` }} />
                </div>
                <div className="ladder-marks" aria-hidden="true">
                  <span style={{ left: `${(ladder.drawdown_halve / off) * 100}%` }}>Halve {pctTrim(ladder.drawdown_halve)}</span>
                  <span style={{ left: `${(ladder.drawdown_halt / off) * 100}%` }}>Halt {pctTrim(ladder.drawdown_halt)}</span>
                  <span className="end">Off {pctTrim(off)}</span>
                </div>
              </div>

              <ol className="ladder-steps">
                <li><span className="zdot full" /><span><b>Full size.</b> Below {pct(ladder.drawdown_halve)} from the equity peak, every bot sizes new trades at its full setting.</span></li>
                <li><span className="zdot half" /><span><b>Half size.</b> From {pct(ladder.drawdown_halve)}, every new position is opened at half size.</span></li>
                <li><span className="zdot halt" /><span><b>No new trades.</b> From {pct(ladder.drawdown_halt)}, nothing new opens until the drawdown improves; open positions are still managed.</span></li>
                <li><span className="zdot off" /><span><b>Everything off.</b> At {pct(off)}, every bot switches off until you turn trading back on.</span></li>
              </ol>

              <Meter
                label="Loss today"
                value={lossToday}
                max={profile.daily_loss_limit}
                note={`At ${pct(profile.daily_loss_limit, 0)} lost in one day, no new trades until tomorrow.`}
              />
            </div>
          </Card>
        </div>
      </div>

      <div className="bento">
        <Card title="Capital allocation" info="capital" sub="How much of the account each bot may use" flush className="span-7 rise alloc-card">
          {!strategies ? (
            <Skeleton rows={5} />
          ) : strategies.length === 0 ? (
            <Empty title="No bots configured">Bots will appear here once at least one is running.</Empty>
          ) : (
            <>
              <div className="alloc-top">
                <div className="gauge-wrap">
                  <ArcGauge
                    label={`Capital allocated to bots: ${pct(allocTotal, 0)} of equity`}
                    size={230}
                    thickness={18}
                    segments={strategies.map((st, i) => ({ value: allocDraft[st.key] ?? st.weight, color: colorOf(st.key, i), label: `${st.name}: ${pct(allocDraft[st.key] ?? st.weight, 0)}` }))}
                  >
                    <span className="k">Allocated to bots</span>
                    <span className={`figure md${allocTotal > 1.0005 ? " down" : ""}`}>{(allocTotal * 100).toFixed(0)}<span className="dec">%</span></span>
                  </ArcGauge>
                </div>
                <div className="alloc-summary">
                  <LegendDot color={hot ? "var(--accent)" : NEUTRAL[1]} label={hot ? strategies.find((st) => st.key === hot)?.name ?? "Bot" : "Allocated to bots"} value={hot ? money((allocDraft[hot] ?? 0) * s.equity) : money(allocTotal * s.equity)} />
                  <LegendDot color="rgb(189 179 224 / 0.07)" label="Unallocated" value={`${pct(remainder, 0)}, ${money(remainder * s.equity)}`} />
                  <p className="faint" style={{ fontSize: "var(--fs-12)", lineHeight: 1.55 }}>
                    Shares are of total equity ({money(s.equity)}). A bot set to 0% keeps watching and logging what it would have done, but it never places a trade.
                  </p>
                  {allocTotal > 1.0005 && (
                    <span className="chip warn"><Warning size={13} weight="bold" />Over 100%: bots could together use more than the full account.</span>
                  )}
                </div>
              </div>

              <div className="alloc-list" role="list" aria-label="Capital per bot">
                <div className="alloc-row head" aria-hidden="true">
                  <span />
                  <span>Bot</span>
                  <span className="r">Share</span>
                  <span className="r">Amount</span>
                </div>
                {strategies.map((st, i) => {
                  const v = allocDraft[st.key] ?? 0;
                  const dirty = Math.abs(v - st.weight) > 1e-9;
                  return (
                    <div
                      role="listitem"
                      key={st.key}
                      className={`alloc-row${hot === st.key ? " hot" : ""}${dirty ? " dirty" : ""}`}
                      onMouseEnter={() => setHot(st.key)}
                      onMouseLeave={() => setHot((h) => (h === st.key ? null : h))}
                      onFocus={() => setHot(st.key)}
                      onBlur={() => setHot((h) => (h === st.key ? null : h))}
                    >
                      <span className="sw" style={{ background: colorOf(st.key, i) }} aria-hidden="true" />
                      <span className="who">
                        <span className="n">{st.name}</span>
                        <span className="tag">{isFast(st) ? "Intraday" : "Swing"}</span>
                      </span>
                      <span className="share">
                        <AllocInput value={v} label={`${st.name} capital, percent of the account`} onCommit={(n) => setAllocDraft((d) => ({ ...d, [st.key]: n }))} />
                        <span className="unit">%</span>
                      </span>
                      <span className="amt num">{money(v * s.equity)}</span>
                    </div>
                  );
                })}
              </div>

              <div className="alloc-total">
                <span>Total allocated</span>
                <b className={allocTotal > 1.0005 ? "down" : ""}>{pct(allocTotal, 0)}</b>
                <span className="faint">of {money(s.equity)}</span>
                {allocTotal > 1.0005 && <span className="chip warn"><Warning size={13} weight="bold" />Over 100%: bots could together use more than the full account if many trade near their limits at once.</span>}
              </div>
              {allocDirty && (
                <div className="save-bar" role="region" aria-label="Unsaved capital allocation changes">
                  <span className="msg">Capital allocation has unsaved changes.</span>
                  <Button variant="ghost" onClick={() => setAllocDraft(Object.fromEntries(strategies.map((st) => [st.key, st.weight])))}>Discard</Button>
                  <Button variant="primary" loading={savingAlloc} onClick={saveAlloc}>Save changes</Button>
                </div>
              )}
            </>
          )}
        </Card>

        <div className="span-5 stack">
          <Card title="Intraday limits" sub="Set by the profile, not editable here" flush className="rise">
            <div className="facts">
              {INTRADAY_ROWS.map((r) => (
                <div className="fact" key={r.key}>
                  <div>
                    <div className="lbl">{r.label}</div>
                    <p className="help">{r.help}</p>
                  </div>
                  <span className="val">{r.value(profile)}</span>
                </div>
              ))}
            </div>
          </Card>

          <Card title="Kill switch" info="killSwitch" className="rise">
            <div className="kill">
              <span className={`kill-ico${s.halted ? " on" : ""}`} aria-hidden="true"><Power size={20} weight="bold" /></span>
              <div>
                <p>{GLOSSARY.killSwitch}</p>
                <p className="faint" style={{ marginTop: 8 }}>It lives in the top bar so it is always one click away, no matter which page you are on.</p>
                <span className={`chip ${s.halted ? "bad" : "good"}`} style={{ marginTop: 12 }}>{s.halted ? (s.manual_halt ? "Halted by you" : "Halted by the breaker") : "Trading allowed"}</span>
              </div>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
