import { useEffect, useState, type ReactNode } from "react";
import { ChartLineUp, Flask, House, ListChecks, Pause, Play, Pulse, Robot, SlidersHorizontal, Power } from "@phosphor-icons/react";
import { useConnected, useLive, useTick } from "../lib/live";
import { etTime, money, pctSigned, until, tone } from "../lib/format";
import { href, useRoute } from "../lib/router";
import { Tooltip } from "./ui";
import { KillDialog } from "./KillDialog";
import { StandbyDialog } from "./StandbyDialog";

export const NAV = [
  { path: "/", label: "Overview", icon: House },
  { path: "/bots", label: "Bots", icon: Robot },
  { path: "/charts", label: "Charts", icon: ChartLineUp },
  { path: "/activity", label: "Activity", icon: Pulse },
  { path: "/risk", label: "Risk", icon: SlidersHorizontal },
  { path: "/research", label: "Research", icon: Flask },
  { path: "/roadmap", label: "Roadmap", icon: ListChecks },
];

function BrandMark() {
  // three rising candles in a glass tile
  return (
    <svg className="brand-mark" viewBox="0 0 30 30" aria-hidden="true">
      <defs>
        <linearGradient id="bm-g" x1="0" y1="1" x2="1" y2="0">
          <stop offset="0" stopColor="#9b87f5" />
          <stop offset="1" stopColor="#c07af2" />
        </linearGradient>
      </defs>
      <rect x="0.5" y="0.5" width="29" height="29" rx="10" fill="#14121c" stroke="rgba(255,255,255,0.12)" />
      <rect x="7" y="15" width="4" height="8" rx="2" fill="url(#bm-g)" opacity="0.5" />
      <rect x="13" y="11" width="4" height="12" rx="2" fill="url(#bm-g)" opacity="0.75" />
      <rect x="19" y="7" width="4" height="16" rx="2" fill="url(#bm-g)" />
    </svg>
  );
}

function isActive(navPath: string, routePath: string[]) {
  return navPath === "/" ? routePath.length === 0 : `/${routePath[0] ?? ""}` === navPath;
}

function StatusChips() {
  const live = useLive();
  const connected = useConnected();
  useTick(15000);
  const s = live?.status;
  if (!s) return null;
  const m = s.market;
  const b = s.breaker;
  const r = s.regime;
  const limits = s.halted ? "Trading halted" : !b.allowed ? "New entries blocked" : b.size_multiplier < 1 ? `Sizes ×${b.size_multiplier}` : "Limits clear";
  const limitsCls = s.halted || !b.allowed ? "bad" : b.size_multiplier < 1 ? "warn" : "";
  const why = s.manual_halt ? "You pressed the kill switch." : b.reasons.length ? b.reasons.join("; ") : "Daily loss and drawdown are within the limits.";
  return (
    <>
      <Tooltip text={m.note}>
        {(bind) => (
          <span className={`chip ${m.open ? "good" : ""}`} tabIndex={0} {...bind}>
            <span className={`dot ${m.open ? "running" : ""}`} />
            {m.open ? `Market open, closes ${until(m.close_et)}` : `Market closed, opens ${etTime(m.next_open)} (${until(m.next_open)})`}
          </span>
        )}
      </Tooltip>
      <Tooltip text={<>{s.regime_on ? "Risk-on: long swing bots may open trades." : "Risk-off: long swing bots will not open new trades."} {r.spy ? `SPY ${r.spy.toFixed(0)} vs its 200-day average ${r.sma200?.toFixed(0)}; 12-month return ${pctSigned(r.mom12 ?? 0)}.` : ""}</>}>
        {(bind) => <span className={`chip ${s.regime_on ? "good" : "warn"}`} tabIndex={0} {...bind}>{s.regime_on ? "Risk-on" : "Risk-off"}</span>}
      </Tooltip>
      {s.standby && (
        <Tooltip text="Every bot is paused: no market watching and no Claude news scoring, so no API tokens are used. Wake them from the top bar.">
          {(bind) => <span className="chip warn" tabIndex={0} {...bind}><span className="dot paused" />Bots paused</span>}
        </Tooltip>
      )}
      <Tooltip text={why}>
        {(bind) => <span className={`chip ${limitsCls}`} tabIndex={0} {...bind}>{limits}</span>}
      </Tooltip>
      {!connected && <span className="chip bad"><span className="dot error" />Reconnecting</span>}
    </>
  );
}

export function Shell({ crumb, children }: { title?: string; crumb?: ReactNode; children: ReactNode }) {
  const route = useRoute();
  const live = useLive();
  const [kill, setKill] = useState(false);
  const [standby, setStandby] = useState(false);
  const pathKey = route.path.join("/");
  useEffect(() => { window.scrollTo(0, 0); }, [pathKey]);
  const s = live?.status;
  const modeLabel = s ? (s.mode === "SIM" ? "Paper money" : s.mode === "IBKR PAPER" ? "IBKR paper" : s.mode === "IBKR LIVE" ? "LIVE money" : s.mode) : "";

  return (
    <div className="app">
      <div className="island-wrap">
        <header className="island">
          <a className="brand" href={href("/")} aria-label="KINETIC Bots home">
            <BrandMark />
            <span className="brand-name"><span className="brand-word">KINETIC</span><span className="brand-sub">Bots</span></span>
          </a>
          <nav className="nav-pill" aria-label="Main navigation">
            {NAV.map((n) => (
              <a key={n.path} href={href(n.path)} aria-current={isActive(n.path, route.path) ? "page" : undefined}>
                <n.icon size={17} weight="light" />
                <span>{n.label}</span>
              </a>
            ))}
          </nav>
          <div className="island-right">
            {s && (
              <Tooltip text="Account value (cash plus open positions) and today's change.">
                {(bind) => (
                  <span className="chip hide-narrow" tabIndex={0} {...bind} style={{ height: 38, gap: 10 }}>
                    <span style={{ color: "var(--text-1)", fontSize: "var(--fs-13)" }} className="num">{money(s.equity)}</span>
                    <span className={`num ${tone(s.day_pnl_pct)}`}>{pctSigned(s.day_pnl_pct, 2)}</span>
                  </span>
                )}
              </Tooltip>
            )}
            {s && (
              <Tooltip text="Paper money unless you explicitly enable live trading with Interactive Brokers.">
                {(bind) => <span className="tag mode hide-narrow" tabIndex={0} {...bind}>{modeLabel}</span>}
              </Tooltip>
            )}
            {s && (
              <Tooltip text={s.standby ? "Bots are paused and use no tokens. Click to wake them." : "Pause every bot's watching (prices, scanners, Claude news scoring) to stop token use."}>
                {(bind) => (
                  <button type="button" className={`standby-btn${s.standby ? " on" : ""}`} onClick={() => setStandby(true)} {...bind}
                    aria-label={s.standby ? "Wake all bots" : "Pause all bots"} aria-pressed={!!s.standby}>
                    {s.standby ? <Play size={15} weight="bold" /> : <Pause size={15} weight="bold" />}
                    <span className="lbl">{s.standby ? "Wake bots" : "Pause bots"}</span>
                  </button>
                )}
              </Tooltip>
            )}
            {s && (
              <button type="button" className={`kill-btn${s.halted ? " resume" : ""}`} onClick={() => setKill(true)} aria-label={s.halted ? "Resume trading" : "Kill switch: stop all trading"}>
                <span className="ico"><Power size={16} weight="bold" /></span>
                <span className="lbl">{s.halted ? "Resume" : "Kill switch"}</span>
              </button>
            )}
          </div>
        </header>
      </div>
      <div className="status-row">
        {crumb && <span className="crumbs">{crumb}</span>}
        <span className="spacer" />
        <StatusChips />
      </div>

      <main className="main" id="main">{children}</main>

      <nav className="dock" aria-label="Main navigation">
        {NAV.map((n) => (
          <a key={n.path} href={href(n.path)} aria-current={isActive(n.path, route.path) ? "page" : undefined} aria-label={n.label}>
            <n.icon size={20} weight={isActive(n.path, route.path) ? "fill" : "light"} />
          </a>
        ))}
      </nav>
      <KillDialog open={kill} onClose={() => setKill(false)} halted={!!s?.halted} />
      <StandbyDialog open={standby} onClose={() => setStandby(false)} standby={!!s?.standby} openPositions={live?.positions?.length ?? 0} />
      {s?.halted && <span className="sr-only" role="status">Trading is halted.</span>}
    </div>
  );
}
