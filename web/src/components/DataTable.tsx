import type { ReactNode } from "react";
import { InfoTip } from "./ui";

export interface Column<T> {
  key: string;
  header: ReactNode;
  info?: string;
  align?: "left" | "right" | "center";
  width?: number | string;
  render: (row: T, index: number) => ReactNode;
  className?: string;
}

/** Plain, dense table. Rows are clickable when onRowClick is given (keyboard too). */
export function DataTable<T>({ columns, rows, rowKey, onRowClick, selectedKey, empty, groups, label, maxHeight }: {
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T, i: number) => string;
  onRowClick?: (row: T) => void;
  selectedKey?: string | null;
  empty?: ReactNode;
  groups?: { label: ReactNode; rows: T[] }[];
  label: string;
  maxHeight?: number | string;
}) {
  const alignCls = (a?: string) => (a === "right" ? "r" : a === "center" ? "c" : "");
  const renderRow = (r: T, i: number) => {
    const k = rowKey(r, i);
    return (
      <tr
        key={k}
        className={`${onRowClick ? "clickable" : ""} ${selectedKey === k ? "selected" : ""}`}
        onClick={onRowClick ? () => onRowClick(r) : undefined}
        onKeyDown={onRowClick ? (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onRowClick(r); } } : undefined}
        tabIndex={onRowClick ? 0 : undefined}
        aria-selected={selectedKey !== undefined ? selectedKey === k : undefined}
      >
        {columns.map((c) => (
          <td key={c.key} className={`${alignCls(c.align)} ${c.className ?? ""}`}>{c.render(r, i)}</td>
        ))}
      </tr>
    );
  };
  const total = groups ? groups.reduce((s, g) => s + g.rows.length, 0) : rows.length;
  return (
    <div className="table-wrap" style={maxHeight ? { maxHeight } : undefined}>
      <table className="data" aria-label={label}>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} className={alignCls(c.align)} style={c.width ? { width: c.width } : undefined} scope="col">
                <span className="th">{c.header}{c.info && <InfoTip term={c.info} label={typeof c.header === "string" ? c.header : c.info} />}</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {total === 0 && empty ? (
            <tr><td colSpan={columns.length} style={{ padding: 0 }}>{empty}</td></tr>
          ) : groups ? (
            groups.filter((g) => g.rows.length).flatMap((g, gi) => [
              <tr key={`g${gi}`} className="group-row"><td colSpan={columns.length}>{g.label}</td></tr>,
              ...g.rows.map(renderRow),
            ])
          ) : (
            rows.map(renderRow)
          )}
        </tbody>
      </table>
    </div>
  );
}
