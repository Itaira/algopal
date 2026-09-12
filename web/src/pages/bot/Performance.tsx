import { useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, ApiError, useApi } from "../../lib/api";
import type { Backtest, StrategyDetail, Trade } from "../../lib/types";
import { day, localDateTime, money, moneySigned, num, parseTs, pct, pctSigned, tone } from "../../lib/format";
import { Button, Empty, InfoTip, Panel, Skeleton, Stat } from "../../components/ui";
import { DataTable, type Column } from "../../components/DataTable";
import { EquityChart } from "../../components/EquityChart";
import { toast, toastError } from "../../components/toast";

export function Performance({ bot }: { bot: StrategyDetail }) {
  const qc = useQueryClient();
  const { data: bt, error, isLoading } = useApi<Backtest>(`/backtests/${bot.key}`, { retry: false });
  const { data: trades } = useApi<Trade[]>(`/trades?strategy=${bot.key}&n=200`, { refetchInterval: 30_000 });
  const [running, setRunning] = useState(false);
  const points = useMemo(() => (bt?.equity ?? []).map(([t, v]) => ({ time: Math.floor((parseTs(t.length <= 10 ? `${t}T00:00:00Z` : t)?.getTime() ?? 0) / 1000), value: v })), [bt]);
  const missing = error instanceof ApiError && error.status === 404;

  const run = async () => {
    setRunning(true);
    toast("Backtest started. Daily bots take about a minute.");
    try {
      await api.post("/backtests/run", { strategy: bot.key, years: 5 });
      toast("Backtest finished");
      qc.invalidateQueries({ queryKey: [`/backtests/${bot.key}`] });
    } catch (e) {
      toastError(e);
    } finally {
      setRunning(false);
    }
  };

  const m = bt?.metrics;
  const tradeCols: Column<Trade>[] = [
    { key: "sym", header: "Symbol", render: (t) => <span className="sym">{t.symbol}</span> },
    { key: "open", header: "Opened", render: (t) => <span className="muted nowrap">{localDateTime(t.opened)}</span> },
    { key: "close", header: "Closed", render: (t) => <span className="muted nowrap">{localDateTime(t.closed)}</span> },
    { key: "qty", header: "Shares", align: "right", render: (t) => t.qty },
    { key: "why", header: "Exit reason", render: (t) => <span className="muted">{t.exit_reason ?? "–"}</span> },
    { key: "pnl", header: "P&L", align: "right", render: (t) => <span className={tone(t.realized_pnl)}>{moneySigned(t.realized_pnl)} <span className="faint">{pctSigned(t.pnl_pct)}</span></span> },
  ];

  return (
    <>
      <Panel title="Backtest" sub={bt ? `${day(bt.metrics.start)} to ${day(bt.metrics.end)}, run ${day(bt.ts)}` : undefined}
        actions={<Button size="sm" loading={running} onClick={run}>{bt ? "Run again with current settings" : "Run backtest"}</Button>}>
        {isLoading ? <Skeleton rows={5} /> : missing || !bt || !m ? (
          <Empty title="No backtest yet" action={<Button variant="primary" loading={running} onClick={run}>Run backtest</Button>}>
            A backtest replays the bot's rules over past prices, with costs, to show how it would have done. It is a sanity check, not a forecast.
          </Empty>
        ) : (
          <div style={{ display: "grid", gap: 16 }}>
            <div className="stat-strip">
              <Stat label="Total return" info="totalReturn" value={pctSigned(m.total_return)} tone={tone(m.total_return)} sub={`${pct(m.cagr)} a year`} />
              <Stat label="Sharpe" info="sharpe" value={num(m.sharpe)} />
              <Stat label="Max drop" info="maxDrawdown" value={pct(m.max_drawdown)} tone="down" />
              <Stat label="Trades" info="trades" value={m.n_trades} sub={`${num(m.avg_hold_bars, 1)} bars average hold`} />
              <Stat label="Win rate" info="winRate" value={pct(m.win_rate, 0)} />
              <Stat label="Profit factor" info="profitFactor" value={num(m.profit_factor)} />
              <Stat label="Avg R" info="avgR" value={num(m.avg_r)} />
            </div>
            {points.length > 1 && <EquityChart points={points} height={240} base={bt.config.starting_cash} intraday={bot.timeframe !== "daily"} />}
            <div className="grid-2">
              {bt.walk_forward && bt.walk_forward.length > 0 && (
                <div>
                  <h3 style={{ marginBottom: 8 }}>Year by year <InfoTip term="walkForward" /></h3>
                  <dl className="kv">{bt.walk_forward.map((w) => <><dt key={w.test_start}>{w.test_start.slice(0, 4)}</dt><dd key={w.test_end} className={tone(w.oos_return)}>{pctSigned(w.oos_return)}</dd></>)}</dl>
                </div>
              )}
              {bt.monte_carlo && bt.monte_carlo.n_trades > 0 && (
                <div>
                  <h3 style={{ marginBottom: 8 }}>Range of drawdowns <InfoTip term="monteCarlo" /></h3>
                  <dl className="kv">
                    <dt>Typical</dt><dd>{pct(bt.monte_carlo.p50_dd)}</dd>
                    <dt>Bad case (1 in 20)</dt><dd className="down">{pct(bt.monte_carlo.p5_dd)}</dd>
                    <dt>Worst seen</dt><dd className="down">{pct(bt.monte_carlo.worst_dd)}</dd>
                  </dl>
                </div>
              )}
              {bt.intraday && (
                <div>
                  <h3 style={{ marginBottom: 8 }}>Per trading day</h3>
                  <dl className="kv">
                    <dt>Sessions</dt><dd>{bt.intraday.sessions}</dd>
                    <dt>Profitable days</dt><dd>{bt.intraday.profitable_days}</dd>
                    <dt>Average day</dt><dd className={tone(bt.intraday.avg_day_pnl)}>{moneySigned(bt.intraday.avg_day_pnl)}</dd>
                    <dt>Worst day</dt><dd className="down">{money(bt.intraday.worst_day)}</dd>
                    <dt>Trades per day</dt><dd>{num(bt.intraday.trades_per_day, 1)}</dd>
                  </dl>
                </div>
              )}
            </div>
            <p className="meter-note">{bt.note}</p>
          </div>
        )}
      </Panel>
      <Panel title="Live trades" sub="Closed trades on the paper account" flush>
        <DataTable label="Closed trades" columns={tradeCols} rows={trades ?? []} rowKey={(t, i) => `${t.symbol}-${t.opened}-${i}`}
          empty={<Empty title="No closed trades yet">Trades appear here after the bot sells. Check the log to see what it is waiting for.</Empty>} />
      </Panel>
    </>
  );
}
