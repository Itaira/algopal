import { useMemo } from "react";
import { useApi } from "../../lib/api";
import type { BarsPayload, StrategyDetail, WatchedSymbol } from "../../lib/types";
import { ago, price } from "../../lib/format";
import { setQuery, useRoute } from "../../lib/router";
import { CandleChart } from "../../components/CandleChart";
import { Empty, ErrorBox, InfoTip, Panel, Segmented, Skeleton } from "../../components/ui";

type Iv = "1d" | "5m" | "1m";

export function BotChart({ bot }: { bot: StrategyDetail }) {
  const route = useRoute();
  const fast = bot.timeframe !== "daily";
  const { data: symbols, isLoading } = useApi<WatchedSymbol[]>(`/strategies/${bot.key}/symbols`, { refetchInterval: 60_000 });
  const list = useMemo(() => [...(symbols ?? [])].sort((a, b) => Number(b.held) - Number(a.held)), [symbols]);
  const sym = route.query.get("symbol") ?? list[0]?.symbol ?? null;
  const iv = (route.query.get("iv") as Iv) ?? (fast ? "1m" : "1d");
  const intraday = iv !== "1d";
  const { data: bars, error, isLoading: barsLoading } = useApi<BarsPayload>(sym ? `/bars/${sym}?interval=${iv}&limit=${intraday ? 1200 : 500}` : null, { refetchInterval: intraday ? 30_000 : 300_000 });
  const markers = useMemo(() => (bars?.markers ?? []).filter((m) => m.strategy === bot.key), [bars, bot.key]);
  // intraday indicators (VWAP) only make sense on intraday bars and daily ones on daily bars
  const overlays = useMemo(() => bot.overlays.filter((o) => (o.type === "vwap") === intraday || (o.type === "ema" && intraday)), [bot.overlays, intraday]);

  return (
    <Panel flush title="What this bot is watching" sub={symbols ? `${symbols.length} symbols` : undefined}
      actions={<InfoTip text={<>Lines drawn: {bot.overlays.map((o) => o.label).join(", ") || "none"}. These are the same indicators the bot uses in its rules. Green arrows are this bot's buys, red arrows its sells. Dashed lines mark the stop and target of an open position.</>} label="the chart" />}>
      <div className="split">
        <div className="list" role="listbox" aria-label="Symbols">
          {isLoading && <Skeleton rows={6} />}
          {!isLoading && list.length === 0 && (
            <Empty title="No symbols yet">
              {fast ? "Intraday bots get their stocks from the stocks-in-play scanner between 09:35 and 10:30 ET on market days." : "The scanner has not built a watchlist yet. It runs every 15 minutes."}
            </Empty>
          )}
          {list.map((s) => (
            <button key={s.symbol} className="sym-row" role="option" aria-selected={s.symbol === sym} aria-current={s.symbol === sym} onClick={() => setQuery("symbol", s.symbol)}>
              <span className="sym">{s.symbol}</span>
              <span className="num muted">{s.price ? price(s.price) : ""}</span>
              <span className="meta">{s.held ? "Holding" : s.last_signal ? `Signal ${ago(s.last_signal.ts)}` : "Watching"}</span>
            </button>
          ))}
        </div>
        <div style={{ minWidth: 0 }}>
          <div className="chart-toolbar">
            <span className="title">{sym ?? "–"}</span>
            <Segmented<Iv> label="Bar size" value={iv} onChange={(v) => setQuery("iv", v)} options={[{ id: "1m", label: "1 min" }, { id: "5m", label: "5 min" }, { id: "1d", label: "Daily" }]} />
            <span style={{ flex: 1 }} />
            {bars?.stop && <span className="chip bad">Stop {price(bars.stop)}</span>}
            {bars?.target && <span className="chip good">Target {price(bars.target)}</span>}
          </div>
          {error ? <div style={{ padding: 16 }}><ErrorBox error={error} what="price bars" /></div>
            : barsLoading || !bars ? (sym ? <Skeleton rows={8} height={30} /> : null)
            : <CandleChart viewKey={`${bot.key}-${sym}-${iv}`} bars={bars.bars} intraday={intraday} overlays={overlays} markers={markers} stop={bars.stop} target={bars.target} height={520} />}
        </div>
      </div>
    </Panel>
  );
}
