import { useEffect, useRef, useState } from "react";
import { AreaSeries, ColorType, CrosshairMode, LineSeries, LineStyle, createChart, type ISeriesApi, type Time, type UTCTimestamp } from "lightweight-charts";
import { CHART_COLORS } from "./CandleChart";
import { money } from "../lib/format";
import { DeltaPill } from "./visual";

const dayFmt = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", year: "numeric" });
const timeFmt = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });

export interface CompareLine { key: string; label: string; color: string; points: { time: number; value: number }[] }
const NO_LINES: CompareLine[] = [];

/** Equity over time: tinted area, dotted crosshair and a floating tooltip with the change vs the start. Optional
 *  comparison lines (benchmarks on the same dates) are drawn as thin lines and listed in the tooltip. */
export function EquityChart({ points, height = 260, base, intraday = true, color = "#9b87f5", compare = NO_LINES, label = "Equity" }: {
  points: { time: number; value: number }[]; height?: number; base?: number; intraday?: boolean; color?: string;
  compare?: CompareLine[]; label?: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [tip, setTip] = useState<{ x: number; y: number; t: number; v: number; others: { label: string; color: string; v: number }[] } | null>(null);
  const baseValue = base ?? points[0]?.value ?? 0;

  useEffect(() => {
    const el = box.current;
    if (!el || points.length === 0) return;
    const chart = createChart(el, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: CHART_COLORS.text, fontFamily: "Geist Mono Variable, ui-monospace, monospace", fontSize: 10 },
      grid: { vertLines: { visible: false }, horzLines: { color: CHART_COLORS.grid } },
      crosshair: {
        mode: CrosshairMode.Magnet,
        vertLine: { color: CHART_COLORS.crosshair, style: LineStyle.Dotted, labelVisible: false },
        horzLine: { visible: false, labelVisible: false },
      },
      rightPriceScale: { borderVisible: false },
      timeScale: { borderVisible: false, timeVisible: intraday, secondsVisible: false },
      localization: { priceFormatter: (p: number) => money(p) },
      handleScroll: false,
      handleScale: false,
    });
    const s = chart.addSeries(AreaSeries, {
      lineColor: color, lineWidth: 2, topColor: `${color}26`, bottomColor: `${color}26`, priceLineVisible: false,
      crosshairMarkerRadius: 5, crosshairMarkerBorderColor: "#0f0d15", crosshairMarkerBorderWidth: 2, crosshairMarkerBackgroundColor: color,
      // a flat curve would otherwise repeat one label down the axis
      autoscaleInfoProvider: (orig: () => { priceRange: { minValue: number; maxValue: number } } | null) => {
        const r = orig();
        if (!r) return r;
        const pad = Math.max((r.priceRange.maxValue - r.priceRange.minValue) * 0.12, baseValue * 0.002);
        return { priceRange: { minValue: r.priceRange.minValue - pad, maxValue: r.priceRange.maxValue + pad } };
      },
    });
    const clean = (pts: { time: number; value: number }[]) => {
      const seen = new Set<number>();
      return pts.filter((p) => (seen.has(p.time) ? false : (seen.add(p.time), true))).sort((a, b) => a.time - b.time)
        .map((p) => ({ time: p.time as UTCTimestamp as Time, value: p.value }));
    };
    const lines: { line: CompareLine; series: ISeriesApi<"Line"> }[] = compare.filter((c) => c.points.length > 1).map((c) => {
      const ls = chart.addSeries(LineSeries, { color: c.color, lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
      ls.setData(clean(c.points));
      return { line: c, series: ls };
    });
    s.setData(clean(points));
    s.createPriceLine({ price: baseValue, color: "rgba(255,255,255,0.18)", lineStyle: LineStyle.Dashed, lineWidth: 1, axisLabelVisible: false, title: "" });
    chart.timeScale().fitContent();
    chart.subscribeCrosshairMove((p) => {
      if (!p.time || !p.point) return setTip(null);
      const d = p.seriesData.get(s) as { value?: number } | undefined;
      if (d?.value === undefined) return setTip(null);
      const others = lines.map(({ line, series }) => ({ label: line.label, color: line.color, v: (p.seriesData.get(series) as { value?: number } | undefined)?.value }))
        .filter((o): o is { label: string; color: string; v: number } => o.v !== undefined);
      setTip({ x: p.point.x, y: s.priceToCoordinate(d.value) ?? p.point.y, t: p.time as number, v: d.value, others });
    });
    return () => chart.remove();
  }, [points, baseValue, intraday, color, compare]);

  const w = box.current?.clientWidth ?? 0;
  return (
    <div className="chart-box" style={{ height, minHeight: 0 }}>
      <div ref={box} style={{ position: "absolute", inset: 0 }} />
      {tip && (
        <div className="chart-tip" style={{ left: Math.min(Math.max(8, tip.x + 14), Math.max(8, w - 190)), top: Math.max(6, tip.y - 70) }}>
          <span className="t">{(intraday ? timeFmt : dayFmt).format(new Date(tip.t * 1000))}</span>
          <span className="v">{money(tip.v, 2)} <DeltaPill pct={baseValue ? tip.v / baseValue - 1 : null} /></span>
          {tip.others.length > 0 && <span className="tip-series"><i style={{ background: color }} />{label}</span>}
          {tip.others.map((o) => (
            <span className="tip-series" key={o.label}><i style={{ background: o.color }} />{o.label}<b>{money(o.v, 0)}</b><DeltaPill pct={baseValue ? o.v / baseValue - 1 : null} /></span>
          ))}
        </div>
      )}
      {compare.length > 0 && (
        <div className="chart-legend" aria-hidden="true">
          <span><i style={{ background: color }} />{label}</span>
          {compare.map((c) => <span key={c.key}><i style={{ background: c.color }} />{c.label}</span>)}
        </div>
      )}
    </div>
  );
}
