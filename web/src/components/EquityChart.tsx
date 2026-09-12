import { useEffect, useRef } from "react";
import { BaselineSeries, ColorType, CrosshairMode, createChart, type Time, type UTCTimestamp } from "lightweight-charts";
import { CHART_COLORS } from "./CandleChart";
import { money } from "../lib/format";

/** Equity over time, green above the starting value and red below it. */
export function EquityChart({ points, height = 260, base, intraday = true }: { points: { time: number; value: number }[]; height?: number; base?: number; intraday?: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = box.current;
    if (!el || points.length === 0) return;
    const chart = createChart(el, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: CHART_COLORS.bg }, textColor: CHART_COLORS.text, fontFamily: "Geist Variable, system-ui, sans-serif", fontSize: 11 },
      grid: { vertLines: { visible: false }, horzLines: { color: CHART_COLORS.grid } },
      crosshair: { mode: CrosshairMode.Magnet, vertLine: { color: "#4a4c55", labelBackgroundColor: "#2a2b31" }, horzLine: { color: "#4a4c55", labelBackgroundColor: "#2a2b31" } },
      rightPriceScale: { borderColor: CHART_COLORS.line },
      timeScale: { borderColor: CHART_COLORS.line, timeVisible: intraday, secondsVisible: false },
      localization: { priceFormatter: (p: number) => money(p) },
      handleScroll: false,
      handleScale: false,
    });
    const baseValue = base ?? points[0].value;
    const s = chart.addSeries(BaselineSeries, {
      baseValue: { type: "price", price: baseValue },
      topLineColor: CHART_COLORS.up, topFillColor1: "rgba(38,166,154,0.22)", topFillColor2: "rgba(38,166,154,0.02)",
      bottomLineColor: CHART_COLORS.down, bottomFillColor1: "rgba(239,83,80,0.02)", bottomFillColor2: "rgba(239,83,80,0.22)",
      lineWidth: 2, priceLineVisible: false,
      // a flat curve would otherwise repeat one label down the axis
      autoscaleInfoProvider: (orig: () => { priceRange: { minValue: number; maxValue: number } } | null) => {
        const r = orig();
        if (!r) return r;
        const pad = Math.max((r.priceRange.maxValue - r.priceRange.minValue) * 0.1, baseValue * 0.002);
        return { priceRange: { minValue: r.priceRange.minValue - pad, maxValue: r.priceRange.maxValue + pad } };
      },
    });
    // lightweight-charts needs strictly increasing times
    const seen = new Set<number>();
    const data = points.filter((p) => (seen.has(p.time) ? false : (seen.add(p.time), true))).sort((a, b) => a.time - b.time);
    s.setData(data.map((p) => ({ time: p.time as UTCTimestamp as Time, value: p.value })));
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [points, base, intraday]);
  return <div ref={box} className="chart-box" style={{ height, minHeight: 0 }} />;
}
