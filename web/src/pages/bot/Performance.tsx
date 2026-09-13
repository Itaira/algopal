import { useMemo, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Play } from "@phosphor-icons/react";
import "../../styles/bot.css";
import { api, ApiError, useApi } from "../../lib/api";
import { useStats } from "../../lib/hooks";
import type { Backtest, BenchmarkStats, StrategyDetail, Trade } from "../../lib/types";
import { day, localDateTime, money, moneySigned, num, parseTs, pct, pctSigned, tone } from "../../lib/format";
import { Button, Empty, ErrorBox, InfoTip, Skeleton } from "../../components/ui";
import { Card, DeltaPill, SymbolCell } from "../../components/visual";
import { DataTable, type Column } from "../../components/DataTable";
import { EquityChart, type CompareLine } from "../../components/EquityChart";
import { CHART_COLORS } from "../../components/CandleChart";
import { toast, toastError } from "../../components/toast";

const toPoints = (rows: [string, number][] | undefined) =>
  (rows ?? []).map(([t, v]) => ({ time: Math.floor((parseTs(t.length <= 10 ? `${t}T00:00:00Z` : t)?.getTime() ?? 0) / 1000), value: v }));

const BENCH_COLORS: Record<string, string> = { spy: CHART_COLORS.series[1], sixty_forty: CHART_COLORS.series[2] };
const BENCH_NAMES: Record<string, string> = { spy: "SPY buy and hold", sixty_forty: "60/40 SPY/AGG" };

/** The bot next to SPY buy-and-hold and a 60/40 portfolio over exactly the same dates. */
export function BenchmarkTable({ bt, color }: { bt: Backtest; color: string }) {
  const b = bt.benchmarks;
  if (!b?.spy) return null;
  const rows: { key: string; name: string; color: string; s: BenchmarkStats }[] = [
    { key: "bot", name: "This bot", color, s: b.bot },
    { key: "spy", name: BENCH_NAMES.spy, color: BENCH_COLORS.spy, s: b.spy },
    ...(b.sixty_forty ? [{ key: "sixty_forty", name: BENCH_NAMES.sixty_forty, color: BENCH_COLORS.sixty_forty, s: b.sixty_forty }] : []),
  ];
  const ex = b.spy.excess_return ?? 0;
  const botR = b.bot.return_per_dd;
  const spyR = b.spy.return_per_dd;
  const better = botR !== null && spyR !== null ? botR > spyR : null;
  return (
    <div className="bench">
      <div className="bench-head">
        <h3>Against the market <InfoTip term="benchmark" label="against the market" /></h3>
        <p>
          {ex >= 0 ? <>Beat SPY by <b className="up">{pctSigned(ex)}</b></> : <>Trailed SPY by <b className="down">{pct(Math.abs(ex))}</b></>} over the same dates.{" "}
          {better !== null && <>Return per unit of drop <b>{num(botR)}</b> against SPY's <b>{num(spyR)}</b>, {better ? "better" : "worse"} than holding the index.</>}
        </p>
      </div>
      <div className="bench-scroll">
        <table className="bench-table">
          <thead>
            <tr><th scope="col">Over the same dates</th><th scope="col">Total return</th><th scope="col">A year</th><th scope="col">Max drop</th><th scope="col">Return ÷ drop <InfoTip term="returnPerDrawdown" label="return per drop" /></th><th scope="col">Sharpe</th><th scope="col">Bot vs this</th></tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key} className={r.key === "bot" ? "me" : ""}>
                <th scope="row"><i style={{ background: r.color }} />{r.name}</th>
                <td className={tone(r.s.total_return)}>{pctSigned(r.s.total_return)}</td>
                <td className={tone(r.s.cagr)}>{pctSigned(r.s.cagr)}</td>
                <td className="down">{pct(r.s.max_drawdown)}</td>
                <td>{num(r.s.return_per_dd)}</td>
                <td>{num(r.s.sharpe)}</td>
                <td>{r.key === "bot" ? <span className="muted">–</span> : <DeltaPill pct={r.s.excess_return} title="Bot's total return minus this benchmark's" />}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** Inset metric tile: small label, big light numeral, optional sub-line. Used by the hero and the performance section. */
export function MetricTile({ label, value, sub, tone: t, info, text }: { label: string; value: ReactNode; sub?: ReactNode; tone?: "up" | "down" | ""; info?: string; text?: ReactNode }) {
  return (
    <div className="mt">
      <span className="k">{label}{(info || text) && <InfoTip term={info} text={text} label={label} />}</span>
      <span className={`v ${t ?? ""}`}>{value}</span>
      {sub !== undefined && <span className="s">{sub}</span>}
    </div>
  );
}

export function Performance({ bot }: { bot: StrategyDetail }) {
  const qc = useQueryClient();
  const { data: bt, error, isLoading } = useApi<Backtest>(`/backtests/${bot.key}`, { retry: false });
  const { data: trades, error: tradesError, isLoading: tradesLoading } = useApi<Trade[]>(`/trades?strategy=${bot.key}&n=200`, { refetchInterval: 30_000 });
  const { data: stats } = useStats();
  const st = stats?.[bot.key];
  const [running, setRunning] = useState(false);
  const points = useMemo(() => toPoints(bt?.equity), [bt]);
  const compare: CompareLine[] = useMemo(() => Object.entries(bt?.benchmark_equity ?? {})
    .map(([key, rows]) => ({ key, label: BENCH_NAMES[key] ?? key, color: BENCH_COLORS[key] ?? CHART_COLORS.series[3], points: toPoints(rows) })), [bt]);
  const missing = error instanceof ApiError && error.status === 404;

  const run = async () => {
    setRunning(true);
    toast("Backtest started. Daily bots take about a minute.");
    try {
      await api.post("/backtests/run", { strategy: bot.key, years: 5 });
      toast("Backtest finished");
      qc.invalidateQueries({ queryKey: [`/backtests/${bot.key}`] });
      qc.invalidateQueries({ queryKey: ["/backtests?summary=true"] });
    } catch (e) {
      toastError(e);
    } finally {
      setRunning(false);
    }
  };

  const m = bt?.metrics;
  const tradeCols: Column<Trade>[] = [
    { key: "sym", header: "Symbol", render: (t) => <SymbolCell symbol={t.symbol} sub={`${t.qty} shares`} /> },
    { key: "open", header: "Opened", render: (t) => <span className="muted nowrap">{localDateTime(t.opened)}</span> },
    { key: "close", header: "Closed", render: (t) => <span className="muted nowrap">{localDateTime(t.closed)}</span> },
    { key: "why", header: "Exit reason", render: (t) => <span className="muted">{t.exit_reason ?? "–"}</span> },
    { key: "pnl", header: "P&L", info: "realized", align: "right", render: (t) => <span className="nowrap"><span className={tone(t.realized_pnl)}>{moneySigned(t.realized_pnl)}</span> <DeltaPill pct={t.pnl_pct} /></span> },
  ];

  return (
    <>
      <Card title="Backtest" info="totalReturn" className="rise"
        sub={bt ? `${day(bt.metrics.start)} to ${day(bt.metrics.end)}, run ${day(bt.ts)}` : "Replays the rules over past prices, with costs"}
        actions={<Button size="sm" icon={<Play size={14} />} loading={running} onClick={run}>{bt ? "Run again with current settings" : "Run backtest"}</Button>}>
        {isLoading ? <Skeleton rows={5} /> : error && !missing ? <ErrorBox error={error} what="the backtest" /> : missing || !bt || !m ? (
          <Empty title="No backtest yet" action={<Button variant="primary" icon={<Play size={14} />} loading={running} onClick={run}>Run backtest</Button>}>
            A backtest replays the bot's rules over past prices, with costs, to show how it would have done. It is a sanity check, not a forecast.
          </Empty>
        ) : (
          <div className="perf-body">
            <div className="mt-grid auto">
              <MetricTile label="Total return" info="totalReturn" value={pctSigned(m.total_return)} tone={tone(m.total_return)} sub={`${pct(m.cagr)} a year`} />
              <MetricTile label="Sharpe" info="sharpe" value={num(m.sharpe)} sub={`Sortino ${num(m.sortino)}`} />
              <MetricTile label="Max drop" info="maxDrawdown" value={pct(m.max_drawdown)} tone="down" sub={`volatility ${pct(m.volatility)}`} />
              <MetricTile label="Trades" info="trades" value={m.n_trades} sub={`${num(m.avg_hold_bars, 1)} bars average hold`} />
              <MetricTile label="Win rate" info="winRate" value={pct(m.win_rate, 0)} sub={`avg win ${money(m.avg_win)}, loss ${money(m.avg_loss)}`} />
              <MetricTile label="Profit factor" info="profitFactor" value={num(m.profit_factor)} sub={`${moneySigned(m.expectancy)} per trade`} />
              <MetricTile label="Average R" info="avgR" value={num(m.avg_r)} sub="result in units of risk" />
              {m.interest_earned !== undefined && (
                <MetricTile label="Cash interest" info="cashInterest" value={moneySigned(m.interest_earned)} tone={tone(m.interest_earned)}
                  sub={`${pct(m.cash_yield_avg ?? 0, 1)} a year on idle cash; trading alone ${pctSigned(m.total_return_ex_interest ?? m.total_return)}`} />
              )}
            </div>
            {points.length > 1 && (
              <div className="perf-chart">
                <EquityChart points={points} height={240} base={bt.config.starting_cash} intraday={bot.timeframe !== "daily"} compare={compare} label="This bot" />
              </div>
            )}
            <BenchmarkTable bt={bt} color="#9b87f5" />
            <div className="perf-facts">
              {bt.walk_forward && bt.walk_forward.length > 0 && (
                <div className="perf-fact">
                  <h3>Year by year <InfoTip term="walkForward" label="year by year" /></h3>
                  <div className="facts">
                    {bt.walk_forward.map((w) => (
                      <div className="fact" key={w.test_start}><span className="k">{w.test_start.slice(0, 4)}</span><span className={`v ${tone(w.oos_return)}`}>{pctSigned(w.oos_return)}</span></div>
                    ))}
                  </div>
                </div>
              )}
              {bt.monte_carlo && bt.monte_carlo.n_trades > 0 && (
                <div className="perf-fact">
                  <h3>Range of drawdowns <InfoTip term="monteCarlo" label="range of drawdowns" /></h3>
                  <div className="facts">
                    <div className="fact"><span className="k">Typical</span><span className="v">{pct(bt.monte_carlo.p50_dd)}</span></div>
                    <div className="fact"><span className="k">Bad case (1 in 20)</span><span className="v down">{pct(bt.monte_carlo.p5_dd)}</span></div>
                    <div className="fact"><span className="k">Worst seen</span><span className="v down">{pct(bt.monte_carlo.worst_dd)}</span></div>
                  </div>
                </div>
              )}
              {bt.intraday && (
                <div className="perf-fact">
                  <h3>Per trading day</h3>
                  <div className="facts">
                    <div className="fact"><span className="k">Sessions</span><span className="v">{bt.intraday.sessions}</span></div>
                    <div className="fact"><span className="k">Profitable days</span><span className="v">{bt.intraday.profitable_days}</span></div>
                    <div className="fact"><span className="k">Average day</span><span className={`v ${tone(bt.intraday.avg_day_pnl)}`}>{moneySigned(bt.intraday.avg_day_pnl)}</span></div>
                    <div className="fact"><span className="k">Worst day</span><span className="v down">{money(bt.intraday.worst_day)}</span></div>
                    <div className="fact"><span className="k">Trades per day</span><span className="v">{num(bt.intraday.trades_per_day, 1)}</span></div>
                  </div>
                </div>
              )}
            </div>
            <p className="perf-note">{bt.note}</p>
          </div>
        )}
      </Card>

      <Card title="Live results" sub="On the paper account since the engine started trading" flush className="rise">
        <div className="live-tiles">
          <div className="mt-grid auto">
            <MetricTile label="Closed trades" info="trades" value={st?.trades ?? 0} sub={st?.open ? `${st.open} open now` : "none open now"} />
            <MetricTile label="Profit factor" info="profitFactor" value={num(st?.profit_factor)} />
            <MetricTile label="Average per trade" info="expectancy" value={moneySigned(st?.expectancy)} tone={tone(st?.expectancy)} />
            <MetricTile label="Realized" info="realized" value={moneySigned(st?.realized ?? 0)} tone={tone(st?.realized)} />
            <MetricTile label="Unrealized" info="unrealized" value={moneySigned(st?.unrealized ?? 0)} tone={tone(st?.unrealized)} />
          </div>
        </div>
        {tradesError ? <div style={{ padding: "0 22px 16px" }}><ErrorBox error={tradesError} what="closed trades" /></div>
          : tradesLoading ? <Skeleton rows={4} />
          : <DataTable label="Closed trades" columns={tradeCols} rows={trades ?? []} rowKey={(t, i) => `${t.symbol}-${t.opened}-${i}`}
              empty={<Empty title="No closed trades yet">Trades appear here after the bot sells. Check the log to see what it is waiting for.</Empty>} />}
      </Card>
    </>
  );
}
