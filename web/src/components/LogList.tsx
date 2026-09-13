import type { LogLine } from "../lib/types";
import { clockTime, day, parseTs } from "../lib/format";
import { href } from "../lib/router";
import { agentLabel } from "../lib/hooks";
import { Empty } from "./ui";

/** Log lines, newest first. Agent names link to the bot page. */
export function LogList({ lines, strategies, showAgent = true, empty }: {
  lines: LogLine[]; strategies?: { key: string; name: string }[]; showAgent?: boolean; empty?: string;
}) {
  if (!lines.length) return <Empty title="Nothing logged yet">{empty ?? "Agents write here every time they run, trade or change state."}</Empty>;
  const today = new Date().toDateString();
  return (
    <div className="log" role="log" aria-live="off">
      {[...lines].reverse().map((l, i) => {
        const d = parseTs(l.ts);
        const sameDay = d?.toDateString() === today;
        return (
          <div key={l.id ?? `${l.ts}${i}`} className={`log-row ${l.level === "WARN" ? "WARNING" : l.level}`} style={showAgent ? undefined : { gridTemplateColumns: "64px 1fr" }}>
            <span className="t" title={d?.toLocaleString()}>{sameDay ? clockTime(l.ts) : day(l.ts)}</span>
            {showAgent && <span className="a"><a href={href(`/bots/${l.agent}`)}>{agentLabel(l.agent, strategies)}</a></span>}
            <span className="m">{l.level !== "INFO" && <b>{l.level === "ERROR" ? "Error: " : "Warning: "}</b>}{l.message}</span>
          </div>
        );
      })}
    </div>
  );
}
