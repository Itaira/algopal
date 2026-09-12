import { useEffect, useRef, useState, type ReactNode } from "react";
import { CaretDoubleLeft, CaretDoubleRight, ChartLine, Flask, Gauge, Pulse, Robot, SlidersHorizontal, Power } from "@phosphor-icons/react";
import { useConnected, useLive, useTick } from "../lib/live";
import { ago, etTime, money, pctSigned, until, tone } from "../lib/format";
import { href, useRoute } from "../lib/router";
import { Button, InfoTip, Tooltip } from "./ui";
import { KillDialog } from "./KillDialog";

export const NAV = [
  { path: "/", label: "Overview", icon: Gauge },
  { path: "/bots", label: "Bots", icon: Robot },
  { path: "/charts", label: "Charts", icon: ChartLine },
  { path: "/activity", label: "Activity", icon: Pulse },
  { path: "/risk", label: "Risk", icon: SlidersHorizontal },
  { path: "/research", label: "Research", icon: Flask },
];

function BrandMark() {
  // three rising candles: the product in one glyph
  return (
    <svg className="brand-mark" viewBox="0 0 26 26" aria-hidden="true">
      <rect x="0.5" y="0.5" width="25" height="25" rx="6.5" fill="#212227" stroke="#3a3c44" />
      <line x1="7" y1="10" x2="7" y2="20" stroke="#71737b" strokeWidth="1.2" />
      <rect x="5.2" y="12.5" width="3.6" height="5" rx="0.8" fill="#71737b" />
      <line x1="13" y1="7" x2="13" y2="18" stroke="#a3a5ad" strokeWidth="1.2" />
      <rect x="11.2" y="9" width="3.6" height="6.5" rx="0.8" fill="#a3a5ad" />
      <line x1="19" y1="4.5" x2="19" y2="15" stroke="#f0993e" strokeWidth="1.2" />
      <rect x="17.2" y="6" width="3.6" height="7" rx="0.8" fill="#f0993e" />
    </svg>
  );
}

function isActive(navPath: string, routePath: string[]) {
  const first = `/${routePath[0] ?? ""}`;
  return navPath === "/" ? routePath.length === 0 : first === navPath;
}

function MarketClock() {
  const live = useLive();
  useTick(15000);
  const m = live?.status.market;
  if (!m) return null;
  const text = m.open
    ? `Market open, closes ${until(m.close_et)}`
    : `Market closed, opens ${etTime(m.next_open)} (${until(m.next_open)})`;
  return (
    <Tooltip text={m.note}>
      {(bind) => (
        <span className={`chip ${m.open ? "good" : ""}`} tabIndex={0} {...bind}>
          <span className={`dot ${m.open ? "running" : ""}`} />
          {text}
        </span>
      )}
    </Tooltip>
  );
}

function RegimeChip() {
  const s = useLive()?.status;
  if (!s) return null;
  const on = s.regime_on;
  const r = s.regime;
  const detail = r.spy ? `SPY ${r.spy.toFixed(0)} vs 200-day average ${r.sma200?.toFixed(0)}, 12-month return ${pctSigned(r.mom12 ?? 0)}.` : "";
  return (
    <Tooltip text={<>{on ? "Risk-on: long swing bots may open trades." : "Risk-off: long swing bots will not open new trades."} {detail}</>}>
      {(bind) => <span className={`chip ${on ? "good" : "warn"}`} tabIndex={0} {...bind}>{on ? "Risk-on" : "Risk-off"}</span>}
    </Tooltip>
  );
}

function BreakerChip() {
  const s = useLive()?.status;
  if (!s) return null;
  const b = s.breaker;
  const state = s.halted ? "Halted" : !b.allowed ? "Entries blocked" : b.size_multiplier < 1 ? `Sizes ×${b.size_multiplier}` : "Limits clear";
  const cls = s.halted || !b.allowed ? "bad" : b.size_multiplier < 1 ? "warn" : "";
  const why = s.manual_halt ? "You pressed the kill switch." : b.reasons.length ? b.reasons.join("; ") : "Daily loss and drawdown are within the limits.";
  return (
    <Tooltip text={why}>
      {(bind) => <span className={`chip ${cls}`} tabIndex={0} {...bind}>{state}</span>}
    </Tooltip>
  );
}

export function Shell({ title, crumb, children }: { title: string; crumb?: ReactNode; children: ReactNode }) {
  const route = useRoute();
  const live = useLive();
  const connected = useConnected();
  useTick(10000);
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("rail") === "1");
  const [kill, setKill] = useState(false);
  const mainRef = useRef<HTMLElement>(null);
  const pathKey = route.path.join("/");
  useEffect(() => { mainRef.current?.scrollTo(0, 0); }, [pathKey]);
  const s = live?.status;
  const dayPnl = s ? s.day_pnl_pct : null;
  const modeLabel = s ? (s.mode === "SIM" ? "Paper" : s.mode === "IBKR PAPER" ? "IBKR paper" : s.mode === "IBKR LIVE" ? "LIVE money" : s.mode) : "";

  return (
    <div className={`shell${collapsed ? " collapsed" : ""}`}>
      <aside className="rail" aria-label="Main navigation">
        <div className="brand">
          <BrandMark />
          <div>
            <div className="brand-name">auto-invest</div>
            <div className="brand-sub">Trading control room</div>
          </div>
        </div>
        <nav className="nav">
          {NAV.map((n) => (
            <a key={n.path} href={href(n.path)} aria-current={isActive(n.path, route.path) ? "page" : undefined} title={collapsed ? n.label : undefined}>
              <n.icon size={18} weight={isActive(n.path, route.path) ? "fill" : "regular"} />
              <span>{n.label}</span>
            </a>
          ))}
        </nav>
        <div className="rail-foot">
          <div className="row" title={connected ? "Receiving live updates every 3 seconds" : "Connection lost, retrying"}>
            <span className={`dot ${connected ? "running" : "error"}`} />
            <span className="label">{connected ? "Live" : "Reconnecting"}</span>
          </div>
          {s?.started_at && <div className="row label faint">Engine started {ago(s.started_at)}</div>}
          <button className="collapse-btn" onClick={() => { setCollapsed(!collapsed); localStorage.setItem("rail", collapsed ? "0" : "1"); }} aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}>
            {collapsed ? <CaretDoubleRight size={14} /> : <CaretDoubleLeft size={14} />}
            <span className="label">Collapse</span>
          </button>
        </div>
      </aside>

      <header className="top">
        <div className="top-title">
          <h1>{title}</h1>
          {crumb && <span className="crumb">{crumb}</span>}
        </div>
        <div className="top-group hide-narrow">
          <MarketClock />
          <RegimeChip />
          <BreakerChip />
        </div>
        <span className="vr hide-narrow" />
        {s && (
          <div className="top-group">
            <div className="top-figure hide-narrow">
              <span className="k">Equity <InfoTip term="equity" /></span>
              <span className="v">{money(s.equity)}</span>
            </div>
            <div className="top-figure">
              <span className="k">Today</span>
              <span className={`v ${tone(dayPnl)}`}>{pctSigned(dayPnl, 2)}</span>
            </div>
            <Tooltip text="Mode: paper money unless you explicitly enable live trading with Interactive Brokers.">
              {(bind) => <span className="tag mode" tabIndex={0} {...bind}>{modeLabel}</span>}
            </Tooltip>
            {s.halted ? (
              <Button variant="primary" size="sm" icon={<Power size={14} weight="bold" />} onClick={() => setKill(true)}>Resume</Button>
            ) : (
              <Button variant="danger" size="sm" icon={<Power size={14} weight="bold" />} onClick={() => setKill(true)} title="Stop all trading">Kill switch</Button>
            )}
          </div>
        )}
      </header>

      <main className="main" id="main" ref={mainRef}>{children}</main>
      <KillDialog open={kill} onClose={() => setKill(false)} halted={!!s?.halted} />
      {s?.halted && <span className="sr-only" role="status">Trading is halted.</span>}
    </div>
  );
}
