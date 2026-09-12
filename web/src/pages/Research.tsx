import "../styles/research.css";
import { useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { CaretDown, CaretUp, CircleNotch } from "@phosphor-icons/react";
import { api, useApi } from "../lib/api";
import { useStrategies } from "../lib/hooks";
import type { Backtest } from "../lib/types";
import { clockTime, day, duration, num, parseTs, pct, pctSigned, tone } from "../lib/format";
import { navigate } from "../lib/router";
import { Button, Empty, ErrorBox, Panel, Skeleton } from "../components/ui";
import { DataTable, type Column } from "../components/DataTable";
import { toast, toastError } from "../components/toast";

const BARS_LABEL: Record<string, string> = { daily: "Daily", "5m": "5-minute", "1m": "1-minute" };

interface Row extends Backtest {
  rowKey: string;
  baseKey: string;
  isVariant: boolean;
  displayName: string;
}

type SortKey = "bot" | "bars" | "period" | "trades" | "total_return" | "cagr" | "sharpe" | "max_drawdown" | "win_rate" | "profit_factor" | "avg_r" | "run";

const ACCESSORS: Record<SortKey, (r: Row) => number | string> = {
  bot: (r) => r.displayName.toLowerCase(),
  bars: (r) => r.config.timeframe,
  period: (r) => r.metrics.start,
  trades: (r) => r.metrics.n_trades,
  total_return: (r) => r.metrics.total_return,
  cagr: (r) => r.metrics.cagr,
  sharpe: (r) => r.metrics.sharpe,
  max_drawdown: (r) => r.metrics.max_drawdown,
  win_rate: (r) => r.metrics.win_rate,
  profit_factor: (r) => r.metrics.profit_factor,
  avg_r: (r) => r.metrics.avg_r,
  run: (r) => r.ts,
};

function SortHeader({ label, active, dir, onClick }: { label: string; active: boolean; dir: "asc" | "desc"; onClick: () => void }) {
  return (
    <button type="button" className="sort-th" onClick={onClick}>
      {label}
      {active && (dir === "asc" ? <CaretUp size={11} weight="bold" /> : <CaretDown size={11} weight="bold" />)}
    </button>
  );
}

export default function Research() {
  const qc = useQueryClient();
  const { data: strategies } = useStrategies();
  const { data: backtests, error, isLoading } = useApi<Backtest[]>("/backtests?summary=true");
  const [sort, setSort] = useState<{ key: SortKey; dir: "asc" | "desc" }>({ key: "sharpe", dir: "desc" });
  const [runKey, setRunKey] = useState("all");
  const [years, setYears] = useState(5);
  const [running, setRunning] = useState<string | null>(null);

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
    { key: "bot", header: <SortHeader label="Bot" active={sort.key === "bot"} dir={sort.dir} onClick={() => toggleSort("bot")} />, width: 240, render: (r) => <div className="cell-title" style={{ minWidth: 200 }}>{r.displayName}</div> },
    { key: "bars", className: "nowrap", header: <SortHeader label="Bars" active={sort.key === "bars"} dir={sort.dir} onClick={() => toggleSort("bars")} />, render: (r) => BARS_LABEL[r.config.timeframe] ?? r.config.timeframe },
    { key: "period", header: <SortHeader label="Period" active={sort.key === "period"} dir={sort.dir} onClick={() => toggleSort("period")} />, render: (r) => <span className="muted nowrap">{day(r.metrics.start)} – {day(r.metrics.end)}</span> },
    { key: "trades", header: <SortHeader label="Trades" active={sort.key === "trades"} dir={sort.dir} onClick={() => toggleSort("trades")} />, info: "trades", align: "right", render: (r) => r.metrics.n_trades },
    { key: "total_return", header: <SortHeader label="Total return" active={sort.key === "total_return"} dir={sort.dir} onClick={() => toggleSort("total_return")} />, info: "totalReturn", align: "right", render: (r) => <span className={tone(r.metrics.total_return)}>{pctSigned(r.metrics.total_return)}</span> },
    { key: "cagr", header: <SortHeader label="CAGR" active={sort.key === "cagr"} dir={sort.dir} onClick={() => toggleSort("cagr")} />, info: "cagr", align: "right", render: (r) => <span className={tone(r.metrics.cagr)}>{pctSigned(r.metrics.cagr)}</span> },
    { key: "sharpe", header: <SortHeader label="Sharpe" active={sort.key === "sharpe"} dir={sort.dir} onClick={() => toggleSort("sharpe")} />, info: "sharpe", align: "right", render: (r) => num(r.metrics.sharpe) },
    { key: "max_drawdown", header: <SortHeader label="Max drop" active={sort.key === "max_drawdown"} dir={sort.dir} onClick={() => toggleSort("max_drawdown")} />, info: "maxDrawdown", align: "right", render: (r) => <span className="down">{pct(r.metrics.max_drawdown)}</span> },
    { key: "win_rate", header: <SortHeader label="Win rate" active={sort.key === "win_rate"} dir={sort.dir} onClick={() => toggleSort("win_rate")} />, info: "winRate", align: "right", render: (r) => pct(r.metrics.win_rate, 0) },
    { key: "profit_factor", header: <SortHeader label="Profit factor" active={sort.key === "profit_factor"} dir={sort.dir} onClick={() => toggleSort("profit_factor")} />, info: "profitFactor", align: "right", render: (r) => num(r.metrics.profit_factor) },
    { key: "avg_r", header: <SortHeader label="Avg R" active={sort.key === "avg_r"} dir={sort.dir} onClick={() => toggleSort("avg_r")} />, info: "avgR", align: "right", render: (r) => num(r.metrics.avg_r) },
    { key: "run", header: <SortHeader label="Run date" active={sort.key === "run"} dir={sort.dir} onClick={() => toggleSort("run")} />, align: "right", render: (r) => <span className="muted nowrap">{day(r.ts)}</span> },
  ];

  const mainRows = sorted.filter((r) => !r.isVariant);
  const variantRows = sorted.filter((r) => r.isVariant);

  const maxAbsSharpe = Math.max(1, ...rows.map((r) => Math.abs(r.metrics.sharpe)));
  const sharpeRanked = [...rows].sort((a, b) => b.metrics.sharpe - a.metrics.sharpe);

  const runBacktest = async () => {
    const startIso = new Date().toISOString();
    setRunning(startIso);
    try {
      await api.post("/backtests/run", { strategy: runKey, years });
      toast("Backtest run finished. Results are updated below.");
      qc.invalidateQueries({ queryKey: ["/backtests?summary=true"] });
    } catch (e) {
      toastError(e);
    } finally {
      setRunning(null);
    }
  };

  const elapsed = running ? Math.max(0, (Date.now() - (parseTs(running)?.getTime() ?? Date.now())) / 1000) : 0;

  return (
    <div className="page">
      <p className="prose">
        Backtests replay each bot's own rules over past prices, with slippage and commission subtracted from every
        fill. They are a sanity check on the idea, not a forecast of future returns, and the symbol universe is
        today's index members, so companies that were removed or went bankrupt along the way are missing
        (survivorship bias).
      </p>

      <Panel title="Backtest comparison" sub="Click a row to open that bot's performance tab" flush>
        {isLoading ? (
          <Skeleton rows={6} />
        ) : error ? (
          <ErrorBox error={error} what="backtests" />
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
      </Panel>

      <Panel title="Sharpe ranking" sub="Return per unit of risk, highest first" info="sharpe">
        {isLoading ? (
          <Skeleton rows={4} />
        ) : sharpeRanked.length === 0 ? (
          <Empty title="No backtests yet">Once a backtest has run, its Sharpe ratio will show up here.</Empty>
        ) : (
          <div className="sharpe-list">
            {sharpeRanked.map((r) => {
              const v = r.metrics.sharpe;
              const posPct = v > 0 ? (Math.abs(v) / maxAbsSharpe) * 100 : 0;
              const negPct = v < 0 ? (Math.abs(v) / maxAbsSharpe) * 100 : 0;
              return (
                <div className="sharpe-row" key={r.rowKey}>
                  <span className="name" title={r.displayName}>{r.displayName}</span>
                  <div className="sharpe-track">
                    <div className="sharpe-neg"><div className={`sharpe-bar ${tone(v) || "up"}`} style={{ width: `${negPct}%`, background: "var(--down)" }} hidden={v >= 0} /></div>
                    <div className="sharpe-zero" />
                    <div className="sharpe-pos"><div className={`sharpe-bar ${tone(v) || "up"}`} style={{ width: `${posPct}%` }} hidden={v < 0} /></div>
                  </div>
                  <span className="val">{num(v)}</span>
                </div>
              );
            })}
          </div>
        )}
      </Panel>

      <Panel title="Run a backtest" sub="Replays history through a bot's current settings">
        <div className="run-row">
          <label className="run-field">
            Bot
            <select className="input" value={runKey} onChange={(e) => setRunKey(e.target.value)} aria-label="Bot to backtest" disabled={!!running}>
              <option value="all">All bots</option>
              {strategies?.map((st) => <option key={st.key} value={st.key}>{st.name}</option>)}
            </select>
          </label>
          <label className="run-field">
            Years of history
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
          <Button variant="primary" loading={!!running} disabled={!!running} onClick={runBacktest}>Run backtest</Button>
        </div>
        {running ? (
          <p className="run-status">
            <CircleNotch size={14} className="spin" />
            Started at {clockTime(running)}, running for {duration(elapsed)} so far. Daily bots take about a minute
            each; running every bot together can take 15 minutes or more.
          </p>
        ) : (
          <p className="meter-note">
            A single daily bot takes about a minute to backtest. Running "all bots" replays every one of them in turn
            and can take 15 minutes or longer, since each replays years of history bar by bar with slippage and
            commission. The request stays open until the run finishes.
          </p>
        )}
      </Panel>

      <Panel title="How to read these numbers">
        <ul className="explain-list">
          <li>Orders fill on the next bar's open after a signal fires, never the same bar's close.</li>
          <li>Every fill pays slippage plus a small per-share commission, the same as a live paper trade.</li>
          <li>Year-by-year figures come from a walk-forward split: recent years are always out of sample.</li>
          <li>Drawdown ranges come from reshuffling the same trades 5,000 times (Monte Carlo), not from new data.</li>
          <li>The symbol universe is today's index members, so failed or removed companies are missing (survivorship bias).</li>
          <li>Intraday history is short: about 7 days of 1-minute bars and 59 days of 5-minute bars.</li>
        </ul>
      </Panel>
    </div>
  );
}
