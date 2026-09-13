import { useEffect, useRef, useState } from "react";
import { AreaSeries, ColorType, CrosshairMode, LineStyle, createChart, type Time, type UTCTimestamp } from "lightweight-charts";
import { CHART_COLORS } from "./CandleChart";
import { money } from "../lib/format";
import { DeltaPill } from "./visual";

const dayFmt = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", year: "numeric" });
const timeFmt = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });

/** Equity over time: blue gradient area, dotted crosshair and a floating glass tooltip with the change vs the start. */
export function EquityChart({ points, height = 260, base, intraday = true, color = "#9b87f5" }: {
  points: { time: number; value: number }[]; height?: number; base?: number; intraday?: boolean; color?: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [tip, setTip] = useState<{ x: number; y: number; t: number; v: number } | null>(null);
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
    const seen = new Set<number>();
    const data = points.filter((p) => (seen.has(p.time) ? false : (seen.add(p.time), true))).sort((a, b) => a.time - b.time);
    s.setData(data.map((p) => ({ time: p.time as UTCTimestamp as Time, value: p.value })));
    s.createPriceLine({ price: baseValue, color: "rgba(255,255,255,0.18)", lineStyle: LineStyle.Dashed, lineWidth: 1, axisLabelVisible: false, title: "" });
    chart.timeScale().fitContent();
    chart.subscribeCrosshairMove((p) => {
      if (!p.time || !p.point) return setTip(null);
      const d = p.seriesData.get(s) as { value?: number } | undefined;
      if (d?.value === undefined) return setTip(null);
      setTip({ x: p.point.x, y: s.priceToCoordinate(d.value) ?? p.point.y, t: p.time as number, v: d.value });
    });
    return () => chart.remove();
  }, [points, baseValue, intraday, color]);

  const w = box.current?.clientWidth ?? 0;
  return (
    <div className="chart-box" style={{ height, minHeight: 0 }}>
      <div ref={box} style={{ position: "absolute", inset: 0 }} />
      {tip && (
        <div className="chart-tip" style={{ left: Math.min(Math.max(8, tip.x + 14), Math.max(8, w - 190)), top: Math.max(6, tip.y - 70) }}>
          <span className="t">{(intraday ? timeFmt : dayFmt).format(new Date(tip.t * 1000))}</span>
          <span className="v">{money(tip.v, 2)} <DeltaPill pct={baseValue ? tip.v / baseValue - 1 : null} /></span>
        </div>
      )}
    </div>
  );
}
