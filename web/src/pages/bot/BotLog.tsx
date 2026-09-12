import { useApi } from "../../lib/api";
import type { LogLine, Signal } from "../../lib/types";
import { localDateTime, price } from "../../lib/format";
import { DataTable, type Column } from "../../components/DataTable";
import { LogList } from "../../components/LogList";
import { Empty, Panel, Skeleton } from "../../components/ui";

export function BotLog({ id, withSignals }: { id: string; withSignals: boolean }) {
  const { data: logs, isLoading } = useApi<LogLine[]>(`/logs?agent=${id}&n=300`, { refetchInterval: 5000 });
  const { data: signals } = useApi<Signal[]>(withSignals ? `/signals?strategy=${id}&n=200` : null, { refetchInterval: 15_000 });
  const cols: Column<Signal>[] = [
    { key: "t", header: "Time", render: (s) => <span className="muted nowrap">{localDateTime(s.ts)}</span> },
    { key: "sym", header: "Symbol", render: (s) => <span className="sym">{s.symbol}</span> },
    { key: "e", header: "Entry", align: "right", render: (s) => price(s.entry) },
    { key: "st", header: "Stop", align: "right", render: (s) => <span className="down">{price(s.stop)}</span> },
    { key: "tg", header: "Target", align: "right", render: (s) => (s.target ? <span className="up">{price(s.target)}</span> : "–") },
    { key: "a", header: "Outcome", info: "signal", render: (s) => (s.acted ? <span className="chip good">Order placed</span> : <span className="chip">{String(s.meta?.reject_reason ?? s.meta?.reason ?? "Not taken")}</span>) },
  ];
  return (
    <>
      {withSignals && (
        <Panel title="Signals" sub="Setups this bot found, and what happened to each" flush>
          <DataTable label="Signals" columns={cols} rows={signals ?? []} rowKey={(s) => String(s.id)} maxHeight={360}
            empty={<Empty title="No signals yet">A signal appears when all the buy rules are true for a stock. Then the risk manager decides whether to take it.</Empty>} />
        </Panel>
      )}
      <Panel title="Log" sub="Newest first, refreshes every 5 seconds" flush>
        {isLoading ? <Skeleton rows={6} /> : <LogList lines={logs ?? []} showAgent={false} />}
      </Panel>
    </>
  );
}
