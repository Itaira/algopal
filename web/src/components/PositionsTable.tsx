import type { Position } from "../lib/types";
import { money, moneySigned, pctSigned, price, tone } from "../lib/format";
import { navigate } from "../lib/router";
import { agentLabel } from "../lib/hooks";
import { DataTable, type Column } from "./DataTable";
import { Empty } from "./ui";

export function PositionsTable({ positions, strategies, showBot = true }: { positions: Position[]; strategies?: { key: string; name: string }[]; showBot?: boolean }) {
  const cols: Column<Position>[] = [
    { key: "sym", header: "Symbol", render: (p) => <span className="sym">{p.symbol}</span> },
    ...(showBot ? [{ key: "bot", header: "Bot", render: (p: Position) => <span className="muted">{agentLabel(p.strategy, strategies)}</span> }] : []),
    { key: "qty", header: "Shares", align: "right", render: (p) => p.qty },
    { key: "entry", header: "Entry", align: "right", render: (p) => price(p.avg_price) },
    { key: "px", header: "Last", align: "right", render: (p) => price(p.price) },
    { key: "stop", header: "Stop", align: "right", render: (p) => <span className="down">{price(p.stop)}</span> },
    { key: "val", header: "Value", align: "right", render: (p) => money(p.notional) },
    { key: "pnl", header: "P&L", info: "unrealized", align: "right", render: (p) => <span className={tone(p.unrealized)}>{moneySigned(p.unrealized)} <span className="faint">{pctSigned(p.unrealized_pct)}</span></span> },
  ];
  return (
    <DataTable
      label="Open positions"
      columns={cols}
      rows={positions}
      rowKey={(p) => `${p.strategy}-${p.symbol}`}
      onRowClick={(p) => navigate("/charts", { symbol: p.symbol })}
      empty={<Empty title="No open positions">When a bot buys, the position appears here with its stop and live profit or loss.</Empty>}
    />
  );
}
