import "../styles/risk.css";
import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowCounterClockwise } from "@phosphor-icons/react";
import { api, useApi } from "../lib/api";
import { useLive } from "../lib/live";
import { useStrategies, isFast } from "../lib/hooks";
import type { PlatformStatus, Profile, Settings as SettingsPayload } from "../lib/types";
import { sameValue } from "../lib/params";
import { GLOSSARY } from "../lib/glossary";
import { money, pct } from "../lib/format";
import { Button, Empty, ErrorBox, InfoTip, Panel, Skeleton, Switch } from "../components/ui";
import { DataTable, type Column } from "../components/DataTable";
import { Meter } from "../components/Meter";
import { toast, toastError } from "../components/toast";

const KNOWN_PRESETS = ["conservative", "moderate", "aggressive"] as const;
type PresetName = (typeof KNOWN_PRESETS)[number];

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

type Draft = Record<LimitKey, unknown>;

function pickLimits(p: Profile): Draft {
  return Object.fromEntries(LIMITS.map((l) => [l.key, p[l.key]])) as Draft;
}

function formatLimitValue(v: unknown, def: LimitDef): string {
  if (def.kind === "bool") return v ? "On" : "Off";
  if (def.kind === "int") return String(v);
  return pct(Number(v), def.key === "risk_per_trade" ? 2 : 1);
}

function contextFor(key: LimitKey, value: number, s: PlatformStatus, openPositions: number): string | null {
  switch (key) {
    case "risk_per_trade":
      return `= ${money(value * s.equity)} at risk per trade at the current equity`;
    case "max_positions":
      return `${openPositions} open right now`;
    case "daily_loss_limit":
      return `Lost today: ${pct(Math.max(0, -s.day_pnl_pct))}`;
    case "drawdown_halve":
    case "drawdown_halt":
    case "drawdown_hard_off":
      return `Now: ${pct(s.drawdown)}`;
    default:
      return null;
  }
}

function LimitControl({ def, value, onChange }: { def: LimitDef; value: number; onChange: (v: number) => void }) {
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
      <input
        className="input num"
        inputMode="decimal"
        value={text}
        onChange={(e) => setText(e.target.value)}
        onBlur={(e) => commit(e.target.value)}
        onKeyDown={(e) => e.key === "Enter" && commit((e.target as HTMLInputElement).value)}
        aria-label={def.label}
      />
      <span className="unit">{isPct ? "%" : ""}</span>
    </>
  );
}

function ProfileSegmented({ value, onChange }: { value: string; onChange: (name: PresetName) => void }) {
  return (
    <div className="seg profile-seg" role="group" aria-label="Risk profile preset">
      {KNOWN_PRESETS.map((id) => (
        <button key={id} type="button" aria-pressed={value === id} onClick={() => onChange(id)}>
          {id[0].toUpperCase() + id.slice(1)}
        </button>
      ))}
      <button type="button" disabled aria-pressed={value === "custom"} aria-label="Custom: one or more limits differ from every preset">
        Custom
      </button>
    </div>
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
  { key: "fast_risk_per_trade", label: "Risk per trade (fast bots)", help: "Share of equity risked on one intraday trade. Set by the profile.", value: (p) => pct(p.fast_risk_per_trade, 2) },
  { key: "fast_max_positions", label: "Max open positions (fast bots)", help: "Most intraday positions one fast bot can hold at once. Set by the profile.", value: (p) => String(p.fast_max_positions) },
  { key: "fast_max_day_trades", label: "Max trades per day (fast bots)", help: "Most entries one fast bot can take in a session. Set by the profile.", value: (p) => String(p.fast_max_day_trades) },
  { key: "fast_daily_loss", label: "Daily loss limit (fast bots)", help: "Stops a fast bot's new entries for the day past this loss. Set by the profile.", value: (p) => pct(p.fast_daily_loss, 1) },
  { key: "intraday_flatten_loss", label: "Flatten on intraday loss", help: "Closes a fast bot's open positions early if the day's loss passes this. Set by the profile.", value: (p) => pct(p.intraday_flatten_loss, 1) },
];

export default function Risk() {
  const qc = useQueryClient();
  const live = useLive();
  const settingsQ = useApi<SettingsPayload>("/settings");
  const { data: strategies } = useStrategies();

  const [draft, setDraft] = useState<Draft | null>(null);
  const [savingLimits, setSavingLimits] = useState(false);
  const [allocDraft, setAllocDraft] = useState<Record<string, number>>({});
  const [savingAlloc, setSavingAlloc] = useState(false);

  const profile = settingsQ.data?.profile ?? null;
  useEffect(() => {
    if (profile) setDraft(pickLimits(profile));
  }, [profile]);

  useEffect(() => {
    if (strategies) setAllocDraft(Object.fromEntries(strategies.map((s) => [s.key, s.weight])));
  }, [strategies]);

  if (settingsQ.isLoading || !live || !profile || !draft) return <div className="page"><Skeleton rows={10} /></div>;
  if (settingsQ.error) return <div className="page"><ErrorBox error={settingsQ.error} what="risk settings" /></div>;

  const settings = settingsQ.data as SettingsPayload;
  const s = live.status;

  const basePresetKey: PresetName = (KNOWN_PRESETS as readonly string[]).includes(profile.name) ? (profile.name as PresetName) : "moderate";

  const choosePreset = async (name: PresetName) => {
    try {
      await api.put("/settings/profile", { name });
      toast(`Switched to the ${name} profile.`);
      qc.invalidateQueries({ queryKey: ["/settings"] });
    } catch (e) {
      toastError(e);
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
    { key: "label", header: "Limit", render: (l) => <span>{l.label}<InfoTip term={l.term} label={l.label} /></span> },
    { key: "conservative", header: <span className={basePresetKey === "conservative" && profile.name !== "custom" ? "active-col" : ""}>Conservative</span>, align: "right", render: (l) => formatLimitValue(settings.profiles.conservative[l.key], l) },
    { key: "moderate", header: <span className={basePresetKey === "moderate" && profile.name !== "custom" ? "active-col" : ""}>Moderate</span>, align: "right", render: (l) => formatLimitValue(settings.profiles.moderate[l.key], l) },
    { key: "aggressive", header: <span className={basePresetKey === "aggressive" && profile.name !== "custom" ? "active-col" : ""}>Aggressive</span>, align: "right", render: (l) => formatLimitValue(settings.profiles.aggressive[l.key], l) },
    { key: "current", header: <span className={profile.name === "custom" ? "active-col" : ""}>Current</span>, align: "right", render: (l) => formatLimitValue(profile[l.key], l) },
  ];

  const allocTotal = Object.values(allocDraft).reduce((a, b) => a + b, 0);
  const allocDenom = Math.max(1, allocTotal);
  const remainder = Math.max(0, 1 - allocTotal);
  const allocDirty = (strategies ?? []).some((st) => Math.abs((allocDraft[st.key] ?? 0) - st.weight) > 1e-9);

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

  const allocCols: Column<NonNullable<typeof strategies>[number]>[] = [
    { key: "bot", header: "Bot", render: (st) => <div className="cell-title">{st.name}</div> },
    { key: "kind", header: "Type", render: (st) => <span className="tag">{isFast(st) ? "Intraday" : "Swing"}</span> },
    {
      key: "pct",
      header: "Capital",
      align: "right",
      render: (st) => (
        <AllocInput value={allocDraft[st.key] ?? 0} label={`${st.name} capital, percent of the account`} onCommit={(v) => setAllocDraft((d) => ({ ...d, [st.key]: v }))} />
      ),
    },
    { key: "approx", header: "≈ Amount", align: "right", render: (st) => money((allocDraft[st.key] ?? 0) * s.equity) },
  ];

  return (
    <div className="page">
      <p className="prose">
        The risk manager checks every trade before it is placed, and reviews the whole account once a minute. These
        limits apply across every bot, not to just one, and they are the last line of defense if several bots lose
        money at the same time.
      </p>

      <Panel title="Risk profile" sub="Pick a preset, or edit the limits below to build a custom profile">
        <div className="profile-panel-head">
          <ProfileSegmented value={profile.name} onChange={choosePreset} />
          {profile.name === "custom" && <span className="chip">Custom, edited from a preset</span>}
        </div>
        <DataTable label="Profile comparison" columns={compareCols} rows={LIMITS} rowKey={(l) => l.key} />
      </Panel>

      <Panel title="Limits" sub="Editing any value below switches the account to a custom profile" flush>
        {LIMITS.map((l) => {
          const isDirty = dirtyLimits.includes(l.key);
          const isCustomValue = !sameValue(draft[l.key], settings.profiles[basePresetKey][l.key]);
          const ctx = l.kind === "bool" ? null : contextFor(l.key, Number(draft[l.key]), s, live.positions.length);
          return (
            <div className="param" key={l.key}>
              <div>
                <div className="lbl">
                  {isDirty && <span className="dirty-dot" title="Unsaved change" />}
                  {l.label}
                  {isCustomValue && (
                    <button
                      className="reset-one"
                      title={`Back to the ${basePresetKey} value`}
                      aria-label={`Reset ${l.label} to the ${basePresetKey} preset value`}
                      onClick={() => setDraft((d) => ({ ...(d as Draft), [l.key]: settings.profiles[basePresetKey][l.key] }))}
                    >
                      <ArrowCounterClockwise size={13} />
                    </button>
                  )}
                </div>
                <p className="help">
                  {GLOSSARY[l.term]} {ctx && <span className="faint">{ctx}.</span>}
                </p>
              </div>
              <div className="ctl">
                {l.kind === "bool" ? (
                  <Switch checked={!!draft[l.key]} onChange={(v) => setDraft((d) => ({ ...(d as Draft), [l.key]: v }))} label={l.label} />
                ) : (
                  <LimitControl def={l} value={Number(draft[l.key])} onChange={(v) => setDraft((d) => ({ ...(d as Draft), [l.key]: v }))} />
                )}
              </div>
            </div>
          );
        })}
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
      </Panel>

      <Panel title="What happens as drawdown grows" sub={`${profile.name} profile`}>
        <ol className="rules">
          <li>Normally, every bot sizes new trades at its full setting.</li>
          <li>At {pct(profile.drawdown_halve)} below the equity peak, every new position is opened at half size.</li>
          <li>At {pct(profile.drawdown_halt)}, no new trades open until the drawdown improves; open positions are still managed.</li>
          <li>At {pct(profile.drawdown_hard_off)}, every bot switches off until you turn trading back on.</li>
        </ol>
        <div style={{ display: "grid", gap: 20, marginTop: 20 }}>
          <Meter
            label="Drawdown from peak"
            value={s.drawdown}
            max={profile.drawdown_hard_off}
            marks={[{ at: profile.drawdown_halve, label: "Halve" }, { at: profile.drawdown_halt, label: "Halt" }, { at: profile.drawdown_hard_off, label: "Off" }]}
            note="New positions are half size past the first mark, blocked past the second, and every bot switches off at the last."
          />
          <Meter
            label="Loss today"
            value={Math.max(0, -s.day_pnl_pct)}
            max={profile.daily_loss_limit}
            note={`At ${pct(profile.daily_loss_limit, 0)} lost in one day, no new trades until tomorrow.`}
          />
        </div>
      </Panel>

      <Panel title="Intraday limits" sub="Read-only: set by the profile above" flush>
        {INTRADAY_ROWS.map((r) => (
          <div className="param" key={r.key}>
            <div>
              <div className="lbl">{r.label}</div>
              <p className="help">{r.help}</p>
            </div>
            <div className="ctl"><span className="intraday-value">{r.value(profile)}</span></div>
          </div>
        ))}
      </Panel>

      <Panel title="Capital allocation" sub="How much of the account each bot may use" info="capital">
        {!strategies ? (
          <Skeleton rows={4} />
        ) : strategies.length === 0 ? (
          <Empty title="No bots configured">Bots will appear here once at least one is running.</Empty>
        ) : (
          <>
            <div className="cap-bar" role="img" aria-label="Capital allocation by bot">
              {strategies.map((st, i) => (
                <button
                  key={st.key}
                  type="button"
                  className="cap-bar-seg"
                  style={{ flexBasis: `${((allocDraft[st.key] ?? st.weight) / allocDenom) * 100}%`, backgroundColor: i % 2 === 0 ? "var(--bg-3)" : "var(--line-2)" }}
                  aria-label={`${st.name}: ${pct(allocDraft[st.key] ?? st.weight, 0)} of the account`}
                />
              ))}
              {remainder > 0.0005 && <div className="cap-bar-remainder" style={{ flexBasis: `${(remainder / allocDenom) * 100}%` }} aria-hidden="true" />}
            </div>
            <div className="cap-legend">
              <span>Allocated {pct(allocTotal, 0)}</span>
              {remainder > 0.0005 && <span>Unallocated {pct(remainder, 0)}</span>}
            </div>
            <p className="prose" style={{ marginTop: 16 }}>
              A bot set to 0% keeps watching and logging what it would have done, but it never places a trade.
            </p>
            <DataTable label="Capital allocation" columns={allocCols} rows={strategies} rowKey={(st) => st.key} />
            <div className="alloc-total">
              <span>Total allocated: <strong>{pct(allocTotal, 0)}</strong></span>
              {allocTotal > 1.0005 && <span className="chip warn">Over 100%: bots could together use more than the full account if many trade near their limits at once.</span>}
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
      </Panel>

      <p className="prose">
        {GLOSSARY.killSwitch} The kill switch lives in the top bar so it is always one click away, no matter which page
        you are on.
      </p>
    </div>
  );
}
