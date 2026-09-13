import { useEffect, useMemo, useRef, useState } from "react";
import {
  CandlestickSeries, ColorType, CrosshairMode, HistogramSeries, LineSeries, LineStyle, createChart, createSeriesMarkers,
  type IChartApi, type IPriceLine, type ISeriesApi, type ISeriesMarkersPluginApi, type SeriesMarker, type Time, type UTCTimestamp,
} from "lightweight-charts";
import type { Bar, BarMarker, Overlay } from "../lib/types";
import * as ind from "../lib/indicators";
import { price as fmtPrice } from "../lib/format";

// Canvas cannot read CSS variables: these mirror tokens.css. Series order is fixed (validated palette).
export const CHART_COLORS = {
  up: "#5ae3ae",
  down: "#ff6b7d",
  text: "#9a93ac",
  grid: "rgba(189,179,224,0.06)",
  line: "rgba(189,179,224,0.14)",
  bg: "transparent",
  crosshair: "rgba(189,179,224,0.4)",
  label: "#1d1a27",
  series: ["#8574f5", "#bd8230", "#c060d4", "#23a07f"],
};

const et = (opts: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", hour12: false, ...opts });
const etHM = et({ hour: "2-digit", minute: "2-digit" });
const etDay = et({ month: "short", day: "numeric" });
const etFull = et({ month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
const utcDay = new Intl.DateTimeFormat("en-US", { timeZone: "UTC", month: "short", day: "numeric", year: "numeric" });

interface Props {
  bars: Bar[];
  intraday: boolean;
  overlays?: Overlay[];
  markers?: BarMarker[];
  stop?: number | null;
  target?: number | null;
  height?: number;
  showVolume?: boolean;
  /** Changes to this string rebuild the chart (and reset zoom); data refreshes with the same key keep the view. */
  viewKey: string;
}

type Line = { id: string; label: string; color: string; pane: number; data: ind.Pt[]; dashed?: boolean; levels?: number[] };

function overlayLines(bars: Bar[], overlays: Overlay[]): Line[] {
  const lines: Line[] = [];
  let ci = 0;
  const next = () => CHART_COLORS.series[ci++ % CHART_COLORS.series.length];
  overlays.forEach((o, idx) => {
    const n = o.length ?? 20;
    const uid = (base: string) => `${base}-${idx}`;
    if (o.type === "sma") lines.push({ id: uid(`sma${n}`), label: o.label, color: next(), pane: 0, data: ind.sma(bars, n) });
    else if (o.type === "ema") lines.push({ id: uid(`ema${n}`), label: o.label, color: next(), pane: 0, data: ind.ema(bars, n) });
    else if (o.type === "vwap") lines.push({ id: uid("vwap"), label: o.label, color: next(), pane: 0, data: ind.vwap(bars) });
    else if (o.type === "donchian") lines.push({ id: uid(`dch${n}`), label: o.label, color: next(), pane: 0, data: ind.donchian(bars, n, "high"), dashed: true });
    else if (o.type === "donchian_low") lines.push({ id: uid(`dcl${n}`), label: o.label, color: next(), pane: 0, data: ind.donchian(bars, n, "low"), dashed: true });
    else if (o.type === "bb" || o.type === "kc") {
      const b = o.type === "bb" ? ind.bollinger(bars, n, o.k ?? 2) : ind.keltner(bars, n, o.k ?? 1.5);
      const c = next();
      lines.push({ id: uid(`${o.type}u`), label: o.label, color: c, pane: 0, data: b.upper, dashed: o.type === "kc" });
      lines.push({ id: uid(`${o.type}l`), label: "", color: c, pane: 0, data: b.lower, dashed: o.type === "kc" });
    } else if (o.type === "rsi") lines.push({ id: uid("rsi"), label: o.label, color: CHART_COLORS.series[2], pane: 1, data: ind.rsi(bars, n), levels: o.levels });
  });
  return lines;
}

/** Snap a trade timestamp to the bar that contains it (markers must sit on an existing bar time). */
function snap(times: number[], t: number): number | null {
  let lo = 0;
  let hi = times.length - 1;
  if (hi < 0 || t < times[0]) return null;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (times[mid] <= t) lo = mid;
    else hi = mid - 1;
  }
  return times[lo];
}

export function CandleChart({ bars, intraday, overlays = [], markers = [], stop, target, height = 420, showVolume = true, viewKey }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<{ candle?: ISeriesApi<"Candlestick">; vol?: ISeriesApi<"Histogram">; lines: Map<string, ISeriesApi<"Line">>; markers?: ISeriesMarkersPluginApi<Time>; priceLines: IPriceLine[] }>({ lines: new Map(), priceLines: [] });
  const [hover, setHover] = useState<{ bar: Bar; values: Record<string, number> } | null>(null);
  const lines = useMemo(() => overlayLines(bars, overlays), [bars, overlays]);
  const hasRsi = lines.some((l) => l.pane === 1);
  const structure = `${viewKey}|${intraday}|${lines.map((l) => l.id).join(",")}|${showVolume}`;

  // build chart + series when the structure changes
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const chart = createChart(el, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: CHART_COLORS.bg }, textColor: CHART_COLORS.text, fontFamily: "Geist Mono Variable, ui-monospace, monospace", fontSize: 10, panes: { separatorColor: CHART_COLORS.line } },
      grid: { vertLines: { color: CHART_COLORS.grid }, horzLines: { color: CHART_COLORS.grid } },
      crosshair: { mode: CrosshairMode.Normal, vertLine: { color: CHART_COLORS.crosshair, style: LineStyle.Dotted, labelBackgroundColor: CHART_COLORS.label }, horzLine: { color: CHART_COLORS.crosshair, style: LineStyle.Dotted, labelBackgroundColor: CHART_COLORS.label } },
      rightPriceScale: { borderVisible: false },
      timeScale: {
        borderVisible: false, timeVisible: intraday, secondsVisible: false, rightOffset: 4,
        tickMarkFormatter: (t: Time) => {
          const d = new Date((t as number) * 1000);
          if (!intraday) return utcDay.format(d).replace(/, \d{4}$/, "");
          const hm = etHM.format(d);
          return hm === "09:30" ? etDay.format(d) : hm;
        },
      },
      localization: {
        priceFormatter: (p: number) => fmtPrice(p),
        timeFormatter: (t: Time) => {
          const d = new Date((t as number) * 1000);
          return intraday ? `${etFull.format(d)} ET` : utcDay.format(d);
        },
      },
    });
    const candle = chart.addSeries(CandlestickSeries, {
      upColor: CHART_COLORS.up, downColor: CHART_COLORS.down, borderVisible: false, wickUpColor: CHART_COLORS.up, wickDownColor: CHART_COLORS.down,
    });
    const s = { candle, vol: undefined as ISeriesApi<"Histogram"> | undefined, lines: new Map<string, ISeriesApi<"Line">>(), markers: createSeriesMarkers(candle, []), priceLines: [] as IPriceLine[] };
    if (showVolume) {
      s.vol = chart.addSeries(HistogramSeries, { priceScaleId: "vol", priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false });
      chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    }
    for (const l of lines) {
      const ser = chart.addSeries(LineSeries, {
        color: l.color, lineWidth: l.pane === 1 ? 1 : 2, lineStyle: l.dashed ? LineStyle.Dashed : LineStyle.Solid,
        priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
      }, l.pane);
      for (const lv of l.levels ?? []) ser.createPriceLine({ price: lv, color: "rgba(255,255,255,0.25)", lineStyle: LineStyle.Dotted, lineWidth: 1, axisLabelVisible: true, title: "" });
      s.lines.set(l.id, ser);
    }
    if (hasRsi) chart.panes()[1]?.setHeight(110);
    chart.subscribeCrosshairMove((p) => {
      if (!p.time || !p.seriesData) return setHover(null);
      const c = p.seriesData.get(candle) as Bar | undefined;
      if (!c) return setHover(null);
      const values: Record<string, number> = {};
      s.lines.forEach((ser, id) => {
        const v = p.seriesData.get(ser) as { value?: number } | undefined;
        if (v?.value !== undefined) values[id] = v.value;
      });
      setHover({ bar: { ...c, volume: 0 }, values });
    });
    chartRef.current = chart;
    seriesRef.current = s;
    return () => {
      chart.remove();
      chartRef.current = null;
      seriesRef.current = { lines: new Map(), priceLines: [] };
    };
  }, [structure]);

  // push data (keeps zoom on refresh)
  const lastKey = useRef("");
  useEffect(() => {
    const s = seriesRef.current;
    const chart = chartRef.current;
    if (!s.candle || !chart) return;
    const t = (x: number) => x as UTCTimestamp;
    s.candle.setData(bars.map((b) => ({ time: t(b.time), open: b.open, high: b.high, low: b.low, close: b.close })));
    s.vol?.setData(bars.map((b) => ({ time: t(b.time), value: b.volume, color: b.close >= b.open ? "rgba(90,227,174,0.22)" : "rgba(255,107,125,0.22)" })));
    for (const l of lines) s.lines.get(l.id)?.setData(l.data.map((p) => ({ time: t(p.time), value: p.value })));
    const times = bars.map((b) => b.time);
    const ms: SeriesMarker<Time>[] = [];
    for (const m of markers) {
      const at = snap(times, m.time);
      if (at === null) continue;
      ms.push(m.side === "buy"
        ? { time: t(at), position: "belowBar", shape: "arrowUp", color: CHART_COLORS.up, text: "Buy" }
        : { time: t(at), position: "aboveBar", shape: "arrowDown", color: CHART_COLORS.down, text: m.reason ? `Sell: ${m.reason}` : "Sell" });
    }
    ms.sort((a, b) => (a.time as number) - (b.time as number));
    s.markers?.setMarkers(ms);
    // stop / target lines are recreated each time
    s.priceLines.forEach((pl) => s.candle?.removePriceLine(pl));
    s.priceLines = [];
    if (stop) s.priceLines.push(s.candle.createPriceLine({ price: stop, color: CHART_COLORS.down, lineStyle: LineStyle.Dashed, lineWidth: 1, axisLabelVisible: true, title: "Stop" }));
    if (target) s.priceLines.push(s.candle.createPriceLine({ price: target, color: CHART_COLORS.up, lineStyle: LineStyle.Dashed, lineWidth: 1, axisLabelVisible: true, title: "Target" }));
    if (lastKey.current !== structure) {
      lastKey.current = structure;
      const n = bars.length;
      if (n > 0) chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, n - (intraday ? 240 : 160)), to: n + 3 });
    }
  }, [bars, lines, markers, stop, target, structure, intraday]);

  const last = bars[bars.length - 1];
  const shown = hover?.bar ?? last;
  const chg = shown ? shown.close - shown.open : 0;
  return (
    <div className="chart-box" style={{ height }}>
      {shown && (
        <div className="chart-legend">
          <span>O <b>{fmtPrice(shown.open)}</b></span>
          <span>H <b>{fmtPrice(shown.high)}</b></span>
          <span>L <b>{fmtPrice(shown.low)}</b></span>
          <span>C <b className={chg >= 0 ? "up" : "down"}>{fmtPrice(shown.close)}</b></span>
          {lines.filter((l) => l.label).map((l) => {
            const v = hover?.values[l.id] ?? l.data[l.data.length - 1]?.value;
            return (
              <span key={l.id}><i className="sw" style={{ background: l.color }} />{l.label}{v !== undefined && <> <b>{l.pane === 1 ? v.toFixed(1) : fmtPrice(v)}</b></>}</span>
            );
          })}
        </div>
      )}
      <div ref={box} style={{ position: "absolute", inset: 0 }} />
    </div>
  );
}
