import "../styles/research.css";
import { hueFor, hueStyle } from "../lib/hue";
import { useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { CalendarBlank, CaretDown, CaretUp, ChartLineUp, CircleNotch, Clock, Coins, PiggyBank, Play, Shuffle, Timer, Warning } from "@phosphor-icons/react";
import { api } from "../lib/api";
import { useTick } from "../lib/live";
import { useBacktestSummary, useStrategies, type BacktestSummary } from "../lib/hooks";
import { clockTime, day, duration, num, parseTs, pct, pctSigned, tone } from "../lib/format";
import { GLOSSARY } from "../lib/glossary";
import { href, navigate } from "../lib/router";
import { Empty, ErrorBox, Skeleton } from "../components/ui";
import { Card, DeltaPill, Sparkline } from "../components/visual";
import { DataTable, type Column } from "../components/DataTable";
import { toast, toastError } from "../components/toast";

const BARS_LABEL: Record<string, string> = { daily: "Daily", "5m": "5-minute", "1m": "1-minute" };
const BACKTESTS_KEY = "/backtests?summary=true";

interface Row extends BacktestSummary {
  rowKey: string;
  baseKey: string;
  isVariant: boolean;
  displayName: string;
}

type SortKey = "bot" | "bars" | "period" | "trades" | "total_return" | "cagr" | "sharpe" | "max_drawdown" | "vs_spy" | "rdd" | "win_rate" | "profit_factor" | "avg_r" | "run";

const NA = -1e9;   // rows without a benchmark sort last

const ACCESSORS: Record<SortKey, (r: Row) => number | string> = {
  bot: (r) => r.displayName.toLowerCase(),
  bars: (r) => r.config.timeframe,
  period: (r) => r.metrics.start,
  trades: (r) => r.metrics.n_trades,
  total_return: (r) => r.metrics.total_return,
  cagr: (r) => r.metrics.cagr,
  sharpe: (r) => r.metrics.sharpe,
  max_drawdown: (r) => r.metrics.max_drawdown,
  vs_spy: (r) => r.benchmarks?.spy?.excess_return ?? NA,
  rdd: (r) => r.benchmarks?.bot?.return_per_dd ?? NA,
  win_rate: (r) => r.metrics.win_rate,
  profit_factor: (r) => r.metrics.profit_factor,
  avg_r: (r) => r.metrics.avg_r,
  run: (r) => r.ts,
};

function SortHeader({ label, active, dir, onClick }: { label: string; active: boolean; dir: "asc" | "desc"; onClick: () => void }) {
  return (
    <button type="button" className={`sort-th${active ? " on" : ""}`} onClick={onClick}>
      {label}
      {active && (dir === "asc" ? <CaretUp size={11} weight="bold" /> : <CaretDown size={11} weight="bold" />)}
    </button>
  );
}

/** A light big percent figure, the way the references set headline numbers. */
function PctFigure({ value, size = "lg" }: { value: number; size?: "lg" | "md" }) {
  const sign = value > 0 ? "+" : value < 0 ? "−" : "";
  const [int, dec] = Math.abs(value * 100).toFixed(1).split(".");
  return (
    <span className={`figure ${size} ${tone(value)}`} aria-label={pctSigned(value)}>
      {sign && <span>{sign}</span>}
      <span>{int}</span>
      <span className="dec">.{dec}%</span>
    </span>
  );
}

function LeaderCard({ r, rank }: { r: Row; rank: number }) {
  return (
    <a className={`card lead-card rise${rank === 1 ? " glow" : ""}`} style={hueStyle(hueFor(r.baseKey))} href={href(`/bots/${r.baseKey}`, { tab: "performance" })} aria-label={`${r.displayName}, ranked ${rank} by Sharpe. Open its performance section.`}>
      <span className="lead-top">
        <span className={`rank r${rank}`} aria-hidden="true">{rank}</span>
        <span className="lead-name">
          {r.displayName}
          <span className="lead-sub">{BARS_LABEL[r.config.timeframe] ?? r.config.timeframe} bars, {day(r.metrics.start)} to {day(r.metrics.end)}</span>
        </span>
      </span>
      <Sparkline values={r.spark ?? []} width={300} height={60} label={`Backtest equity curve, ${pctSigned(r.metrics.total_return)} over the period`} />
      <span className="lead-fig">
        <PctFigure value={r.metrics.total_return} />
        <span className="k" title={GLOSSARY.totalReturn}>Total return</span>
      </span>
      <span className="lead-stats">
        <span title={GLOSSARY.sharpe}><span className="k">Sharpe</span><span className="v">{num(r.metrics.sharpe)}</span></span>
        <span title={GLOSSARY.maxDrawdown}><span className="k">Max drop</span><span className="v down">{pct(r.metrics.max_drawdown)}</span></span>
        <span title={GLOSSARY.excessReturn}><span className="k">vs SPY</span><span className={`v ${tone(r.benchmarks?.spy?.excess_return)}`}>{r.benchmarks?.spy ? pctSigned(r.benchmarks.spy.excess_return) : "–"}</span></span>
      </span>
    </a>
  );
}

const NOTES: { icon: typeof Clock; text: string }[] = [
  { icon: Clock, text: "Orders fill on the next bar's open after a signal fires, never the same bar's close." },
  { icon: Coins, text: "Every fill pays slippage plus a small per-share commission, the same as a live paper trade." },
  { icon: PiggyBank, text: "Cash not invested earns the 13-week T-bill rate of each day (about 0% in 2021, 5% in 2023), as a broker sweep would pay." },
  { icon: ChartLineUp, text: "Every result sits next to SPY buy-and-hold and a 60/40 SPY/AGG portfolio over exactly the same dates." },
  { icon: CalendarBlank, text: "Year-by-year figures come from a walk-forward split: recent years are always out of sample." },
  { icon: Shuffle, text: "Drawdown ranges come from reshuffling the same trades 5,000 times (Monte Carlo), not from new data." },
  { icon: Warning, text: "The symbol universe is today's index members, so failed or removed companies are missing (survivorship bias)." },
  { icon: Timer, text: "Intraday history is short: about 7 days of 1-minute bars and 59 days of 5-minute bars." },
];

export default function Research() {
  const qc = useQueryClient();
  const { data: strategies } = useStrategies();
  const { data: backtests, error, isLoading } = useBacktestSummary();
  const [sort, setSort] = useState<{ key: SortKey; dir: "asc" | "desc" }>({ key: "sharpe", dir: "desc" });
  const [runKey, setRunKey] = useState("all");
  const [years, setYears] = useState(5);
  const [running, setRunning] = useState<string | null>(null);
  useTick(running ? 1000 : 60_000);

  const rows: Row[] = useMemo(() => {
    return (backtests ?? []).map((bt) => {
      const isVariant = bt.strategy.includes("__");
      const [baseKey, variant] = isVariant ? bt.strategy.split("__") : [bt.strategy, ""];
      const botName = strategies?.find((s) => s.key === baseKey)?.name ?? baseKey;
      return {
        ...bt,
        rowKey: bt.strategy,
        baseKey,
        isVariant,
        displayName: isVariant ? `${botName} (variant: ${variant})` : botName,
      };
    });
  }, [backtests, strategies]);

  const sorted = useMemo(() => {
    const acc = ACCESSORS[sort.key];
    return [...rows].sort((a, b) => {
      const av = acc(a);
      const bv = acc(b);
      const c = av < bv ? -1 : av > bv ? 1 : 0;
      return sort.dir === "asc" ? c : -c;
    });
  }, [rows, sort]);

  const toggleSort = (key: SortKey) => setSort((cur) => (cur.key === key ? { key, dir: cur.dir === "asc" ? "desc" : "asc" } : { key, dir: "desc" }));

  const open = (r: Row) => navigate(`/bots/${r.baseKey}`, { tab: "performance" });

  const cols: Column<Row>[] = [
    {
      key: "bot",
      header: <SortHeader label="Bot" active={sort.key === "bot"} dir={sort.dir} onClick={() => toggleSort("bot")} />,
      width: 300,
      render: (r) => (
        <span className="bot-cell">
          <Sparkline values={r.spark ?? []} width={64} height={24} />
          <span style={{ minWidth: 0 }}>
            <span className="cell-title">{r.displayName}</span>
            <span className="cell-sub">{r.isVariant ? "Parameter variant" : `${r.metrics.n_trades} trades`}</span>
          </span>
        </span>
      ),
    },
    { key: "bars", className: "nowrap", header: <SortHeader label="Bars" active={sort.key === "bars"} dir={sort.dir} onClick={() => toggleSort("bars")} />, render: (r) => <span className="tag">{BARS_LABEL[r.config.timeframe] ?? r.config.timeframe}</span> },
    { key: "period", header: <SortHeader label="Period" active={sort.key === "period"} dir={sort.dir} onClick={() => toggleSort("period")} />, render: (r) => <span className="muted nowrap">{day(r.metrics.start)} to {day(r.metrics.end)}</span> },
    { key: "trades", header: <SortHeader label="Trades" active={sort.key === "trades"} dir={sort.dir} onClick={() => toggleSort("trades")} />, info: "trades", align: "right", render: (r) => r.metrics.n_trades },
    { key: "total_return", header: <SortHeader label="Total return" active={sort.key === "total_return"} dir={sort.dir} onClick={() => toggleSort("total_return")} />, info: "totalReturn", align: "right", render: (r) => <DeltaPill pct={r.metrics.total_return} /> },
    { key: "cagr", header: <SortHeader label="CAGR" active={sort.key === "cagr"} dir={sort.dir} onClick={() => toggleSort("cagr")} />, info: "cagr", align: "right", render: (r) => <span className={tone(r.metrics.cagr)}>{pctSigned(r.metrics.cagr)}</span> },
    { key: "sharpe", header: <SortHeader label="Sharpe" active={sort.key === "sharpe"} dir={sort.dir} onClick={() => toggleSort("sharpe")} />, info: "sharpe", align: "right", render: (r) => <b className="sharpe-cell">{num(r.metrics.sharpe)}</b> },
    { key: "max_drawdown", header: <SortHeader label="Max drop" active={sort.key === "max_drawdown"} dir={sort.dir} onClick={() => toggleSort("max_drawdown")} />, info: "maxDrawdown", align: "right", render: (r) => <span className="down">{pct(r.metrics.max_drawdown)}</span> },
    { key: "vs_spy", header: <SortHeader label="vs SPY" active={sort.key === "vs_spy"} dir={sort.dir} onClick={() => toggleSort("vs_spy")} />, info: "excessReturn", align: "right", render: (r) => <DeltaPill pct={r.benchmarks?.spy?.excess_return} title="Total return minus SPY buy-and-hold over the same dates" /> },
    {
      key: "rdd", header: <SortHeader label="Return ÷ drop" active={sort.key === "rdd"} dir={sort.dir} onClick={() => toggleSort("rdd")} />, info: "returnPerDrawdown", align: "right",
      render: (r) => {
        const b = r.benchmarks;
        const mine = b?.bot?.return_per_dd;
        const spy = b?.spy?.return_per_dd;
        const beat = mine != null && spy != null && mine > spy;
        return <span className="rdd-cell"><b className={beat ? "up" : ""}>{num(mine)}</b>{spy != null && <span className="cell-sub">SPY {num(spy)}</span>}</span>;
      },
    },
    { key: "win_rate", header: <SortHeader label="Win rate" active={sort.key === "win_rate"} dir={sort.dir} onClick={() => toggleSort("win_rate")} />, info: "winRate", align: "right", render: (r) => pct(r.metrics.win_rate, 0) },
    { key: "profit_factor", header: <SortHeader label="Profit factor" active={sort.key === "profit_factor"} dir={sort.dir} onClick={() => toggleSort("profit_factor")} />, info: "profitFactor", align: "right", render: (r) => num(r.metrics.profit_factor) },
    { key: "avg_r", header: <SortHeader label="Avg R" active={sort.key === "avg_r"} dir={sort.dir} onClick={() => toggleSort("avg_r")} />, info: "avgR", align: "right", render: (r) => num(r.metrics.avg_r) },
    { key: "run", header: <SortHeader label="Run date" active={sort.key === "run"} dir={sort.dir} onClick={() => toggleSort("run")} />, align: "right", render: (r) => <span className="muted nowrap">{day(r.ts)}</span> },
  ];

  const mainRows = sorted.filter((r) => !r.isVariant);
  const variantRows = sorted.filter((r) => r.isVariant);
  // Only tests with enough evidence can lead: daily bars over years and 30+ trades. A few weeks of intraday
  // data can produce a spectacular Sharpe from luck alone.
  const MIN_TRADES = 30;
  const leaders = [...rows.filter((r) => !r.isVariant && r.config.timeframe === "daily" && r.metrics.n_trades >= MIN_TRADES)]
    .sort((a, b) => b.metrics.sharpe - a.metrics.sharpe).slice(0, 3);

  const maxAbsSharpe = Math.max(1, ...rows.map((r) => Math.abs(r.metrics.sharpe)));

  // the market over the daily bots' window (they share the same years), from the most recent daily run
  const dailyMain = mainRows.filter((r) => r.config.timeframe === "daily" && r.benchmarks?.spy);
  // the window most daily bots share (the anomaly scanner learns for an extra year), latest run within it
  const starts = dailyMain.map((r) => r.metrics.start);
  const common = starts.sort((a, b) => starts.filter((s) => s === b).length - starts.filter((s) => s === a).length)[0];
  const market = [...dailyMain].filter((r) => r.metrics.start === common).sort((a, b) => (a.ts < b.ts ? 1 : -1))[0];
  const beatReturn = dailyMain.filter((r) => (r.benchmarks?.spy?.excess_return ?? -1) > 0).length;
  const beatRdd = dailyMain.filter((r) => {
    const mine = r.benchmarks?.bot?.return_per_dd;
    const spy = r.benchmarks?.spy?.return_per_dd;
    return mine != null && spy != null && mine > spy;
  }).length;
  const sharpeRanked = [...rows].sort((a, b) => b.metrics.sharpe - a.metrics.sharpe);

  const runBacktest = async () => {
    const startIso = new Date().toISOString();
    setRunning(startIso);
    try {
      await api.post("/backtests/run", { strategy: runKey, years });
      toast("Backtest run finished. Results are updated below.");
      qc.invalidateQueries({ queryKey: [BACKTESTS_KEY] });
    } catch (e) {
      toastError(e);
    } finally {
      setRunning(null);
    }
  };

  const elapsed = running ? Math.max(0, (Date.now() - (parseTs(running)?.getTime() ?? Date.now())) / 1000) : 0;

  return (
    <div className="page">
      <div className="page-head rise">
        <div>
          <h1>Research</h1>
          <p>
            Backtests replay each bot's own rules over past prices, with slippage and commission subtracted from every fill. They are a
            sanity check on the idea, not a forecast of future returns, and the symbol universe is today's index members, so companies
            that were removed or went bankrupt along the way are missing (survivorship bias).
          </p>
        </div>
        {rows.length > 0 && <span className="chip">{mainRows.length} bots, {variantRows.length} variants tested</span>}
      </div>

      <section aria-label="Top bots by Sharpe" className="rise">
        {isLoading ? (
          <div className="lead-grid">
            {[0, 1, 2].map((i) => <div key={i} className="card lead-card"><Skeleton rows={4} height={18} /></div>)}
          </div>
        ) : error ? (
          <ErrorBox error={error} what="backtests" />
        ) : leaders.length === 0 ? (
          <Card title="Leaderboard" sub="The three bots with the best return per unit of risk">
            <Empty title="No backtests yet">Run a backtest below and the best three bots will appear here.</Empty>
          </Card>
        ) : (
          <>
            <div className="lead-grid">
              {leaders.map((r, i) => <LeaderCard key={r.rowKey} r={r} rank={i + 1} />)}
            </div>
            <p className="meter-note" style={{ padding: "0 4px" }}>
              Ranked by Sharpe among bots tested on years of daily bars with at least {MIN_TRADES} trades. Intraday tests cover only a few
              weeks, so a high Sharpe there can be luck; compare them in the table below instead.
            </p>
          </>
        )}
      </section>

      <Card title="Backtest comparison" sub="Click a row to open that bot's performance section. Click a heading to sort." flush className="rise">
        {isLoading ? (
          <Skeleton rows={6} />
        ) : error ? (
          <div style={{ padding: "6px 22px 14px" }}><ErrorBox error={error} what="backtests" /></div>
        ) : (
          <DataTable
            label="Backtest comparison"
            columns={cols}
            rows={sorted}
            rowKey={(r) => r.rowKey}
            onRowClick={open}
            groups={[
              { label: "Bots", rows: mainRows },
              { label: "Variants", rows: variantRows },
            ]}
            empty={<Empty title="No backtests yet">Run a backtest below to see how a bot would have done historically.</Empty>}
          />
        )}
      </Card>

      <div className="bento">
        <Card title="Sharpe ranking" sub="Return per unit of risk, highest first. Above 1 is good for a single strategy." info="sharpe" className="span-7 rise">
          {isLoading ? (
            <Skeleton rows={4} />
          ) : sharpeRanked.length === 0 ? (
            <Empty title="No backtests yet">Once a backtest has run, its Sharpe ratio will show up here.</Empty>
          ) : (
            <div className="sharpe-list">
              {sharpeRanked.map((r, i) => {
                const v = r.metrics.sharpe;
                const w = (Math.abs(v) / maxAbsSharpe) * 100;
                return (
                  <a className="sharpe-row" key={r.rowKey} href={href(`/bots/${r.baseKey}`, { tab: "performance" })} aria-label={`${r.displayName}: Sharpe ${num(v)}`}>
                    <span className="pos">{i + 1}</span>
                    <span className="name" title={r.displayName}>{r.displayName}</span>
                    <span className="sharpe-track" aria-hidden="true">
                      <span className="side neg">{v < 0 && <span className="bar down" style={{ width: `${w}%` }} />}</span>
                      <span className="zero" />
                      <span className="side pos">{v > 0 && <span className="bar up" style={{ width: `${w}%` }} />}</span>
                    </span>
                    <span className={`val ${tone(v)}`}>{num(v)}</span>
                  </a>
                );
              })}
            </div>
          )}
        </Card>

        <div className="span-5 stack">
          {market?.benchmarks?.spy && (
            <Card title="The market, same dates" info="benchmark" sub={`Daily bots' window, ${day(market.metrics.start)} to ${day(market.metrics.end)}`} className="rise">
              <div className="mkt-rows">
                {([["SPY buy and hold", market.benchmarks.spy, "#bd8230"], ["60/40 SPY/AGG", market.benchmarks.sixty_forty, "#c060d4"]] as const).map(([name, s, c]) => s && (
                  <div className="mkt-row" key={name}>
                    <span className="mkt-name"><i style={{ background: c }} />{name}</span>
                    <span className="mkt-fig"><span className="k">Total</span><span className={`v ${tone(s.total_return)}`}>{pctSigned(s.total_return)}</span></span>
                    <span className="mkt-fig"><span className="k">Max drop</span><span className="v down">{pct(s.max_drawdown)}</span></span>
                    <span className="mkt-fig"><span className="k">Return ÷ drop</span><span className="v">{num(s.return_per_dd)}</span></span>
                  </div>
                ))}
              </div>
              <p className="run-note">
                <b>{beatReturn} of {dailyMain.length}</b> daily bots made more than SPY over the period; <b>{beatRdd} of {dailyMain.length}</b> earned more per unit of
                drawdown. Bots keep most of the account in cash, so the second comparison is the fairer one for them.
              </p>
            </Card>
          )}
          <Card title="Run a backtest" sub="Replays history through a bot's current settings" className="rise">
            <div className="run-form">
              <label className="run-field">
                <span>Bot</span>
                <select className="input" value={runKey} onChange={(e) => setRunKey(e.target.value)} aria-label="Bot to backtest" disabled={!!running}>
                  <option value="all">All bots</option>
                  {strategies?.map((st) => <option key={st.key} value={st.key}>{st.name}</option>)}
                </select>
              </label>
              <label className="run-field years">
                <span>Years of history</span>
                <input
                  className="input num"
                  type="number"
                  min={1}
                  max={15}
                  value={years}
                  disabled={!!running}
                  onChange={(e) => setYears(Math.min(15, Math.max(1, Math.round(Number(e.target.value)) || 1)))}
                  aria-label="Years of history"
                />
              </label>
              <button type="button" className="btn primary cta" onClick={runBacktest} disabled={!!running} aria-busy={!!running || undefined}>
                {running ? "Running" : "Run backtest"}
                <span className="cta-ico">{running ? <CircleNotch size={16} className="spin" /> : <Play size={14} weight="fill" />}</span>
              </button>
            </div>
            {running ? (
              <p className="run-status" role="status">
                <CircleNotch size={14} className="spin" />
                <span>Started at {clockTime(running)}, running for {duration(elapsed)} so far. Daily bots take a few seconds to half a minute each; running every bot together takes a minute or two.</span>
              </p>
            ) : (
              <p className="run-note">
                Most daily bots backtest in a few seconds, since indicators are computed once per stock; the anomaly scanner takes about half a
                minute and running all bots a minute or two, plus the time to download missing prices. The request stays open until the run finishes.
              </p>
            )}
          </Card>

          <Card title="How to read these numbers" className="rise">
            <ul className="notes">
              {NOTES.map((n) => (
                <li key={n.text}><span className="note-ico" aria-hidden="true"><n.icon size={16} weight="light" /></span><span>{n.text}</span></li>
              ))}
            </ul>
          </Card>
        </div>
      </div>
    </div>
  );
}
