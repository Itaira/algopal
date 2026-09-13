import "../../styles/bot.css";
import { WatchdogBotCard } from "../../components/Watchdog";
import { useApi } from "../../lib/api";
import type { LogLine, Signal } from "../../lib/types";
import { localDateTime, price } from "../../lib/format";
import { DataTable, type Column } from "../../components/DataTable";
import { LogList } from "../../components/LogList";
import { Empty, ErrorBox, Skeleton } from "../../components/ui";
import { Card, SymbolCell } from "../../components/visual";

export function BotLog({ id, withSignals }: { id: string; withSignals: boolean }) {
  const { data: logs, isLoading, error: logError } = useApi<LogLine[]>(`/logs?agent=${id}&n=300`, { refetchInterval: 5000 });
  const { data: signals, isLoading: signalsLoading, error: signalsError } = useApi<Signal[]>(withSignals ? `/signals?strategy=${id}&n=200` : null, { refetchInterval: 15_000 });
  const cols: Column<Signal>[] = [
    { key: "t", header: "Time", render: (s) => <span className="muted nowrap">{localDateTime(s.ts)}</span> },
    { key: "sym", header: "Symbol", render: (s) => <SymbolCell symbol={s.symbol} sub={s.side === "sell" ? "Sell setup" : "Buy setup"} /> },
    { key: "e", header: "Entry", align: "right", render: (s) => price(s.entry) },
    { key: "st", header: "Stop", align: "right", render: (s) => <span className="down">{price(s.stop)}</span> },
    { key: "tg", header: "Target", align: "right", render: (s) => (s.target ? <span className="up">{price(s.target)}</span> : "–") },
    { key: "a", header: "Outcome", info: "signal", render: (s) => (s.acted ? <span className="chip good">Order placed</span> : <span className="chip">{String(s.meta?.reject_reason ?? s.meta?.reason ?? "Not taken")}</span>) },
  ];
  return (
    <>
      {withSignals && <WatchdogBotCard id={id} />}
      {withSignals && (
        <Card title="Signals" sub="Setups this bot found, and what happened to each" flush className="rise">
          {signalsError ? <div style={{ padding: "0 22px 16px" }}><ErrorBox error={signalsError} what="signals" /></div>
            : signalsLoading ? <Skeleton rows={4} />
            : <DataTable label="Signals" columns={cols} rows={signals ?? []} rowKey={(s) => String(s.id)} maxHeight={380}
                empty={<Empty title="No signals yet">A signal appears when all the buy rules are true for a stock. Then the risk manager decides whether to take it.</Empty>} />}
        </Card>
      )}
      <Card title="Log" sub="Newest first, refreshes every 5 seconds" flush className="rise">
        {logError ? <div style={{ padding: "0 22px 16px" }}><ErrorBox error={logError} what="the log" /></div>
          : isLoading ? <Skeleton rows={6} />
          : <LogList lines={logs ?? []} showAgent={false} empty="This agent writes here every time it runs, trades or changes state." />}
      </Card>
    </>
  );
}
