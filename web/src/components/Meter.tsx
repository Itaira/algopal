import { pct } from "../lib/format";

/** A limit meter: how much of a risk budget is used, with the thresholds marked on the track. */
export function Meter({ label, value, max, marks = [], note }: { label: string; value: number; max: number; marks?: { at: number; label: string }[]; note?: string }) {
  const frac = Math.min(1, Math.max(0, value / max));
  const hit = marks.filter((m) => value >= m.at).length;
  const cls = hit === 0 ? (frac > 0.5 ? "warn" : "") : "bad";
  return (
    <div className="meter">
      <div className="meter-head">
        <span>{label}</span>
        <span className="now">{pct(value)} <span className="faint">of {pct(max, 0)}</span></span>
      </div>
      <div className="meter-track" role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={max} aria-valuenow={value}>
        <div className={`meter-fill ${cls}`} style={{ width: `${frac * 100}%` }} />
        {marks.map((m) => <span key={m.label} className="meter-mark" style={{ left: `calc(${(m.at / max) * 100}% - 1px)` }} title={`${m.label} at ${pct(m.at, 0)}`} />)}
      </div>
      {marks.length > 0 && (
        <div className="meter-scale" aria-hidden="true">
          {marks.map((m) => <span key={m.label} style={{ left: `${(m.at / max) * 100}%` }}>{m.label} {pct(m.at, 0)}</span>)}
        </div>
      )}
      {note && <p className="meter-note">{note}</p>}
    </div>
  );
}
