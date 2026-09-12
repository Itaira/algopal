import "../styles/charts.css";
import { useEffect, useMemo, useState } from "react";
import { MagnifyingGlass } from "@phosphor-icons/react";
import { useApi } from "../lib/api";
import { useLive } from "../lib/live";
import { agentLabel, useStrategies } from "../lib/hooks";
import { setQuery, useRoute } from "../lib/router";
import type { BarsPayload, Forecast, NewsItem, Overlay, Position, Signal, StockInPlay, WatchItem } from "../lib/types";
import { ago, localDateTime, moneySigned, num, pct, pctSigned, price, tone } from "../lib/format";
import { Empty, ErrorBox, InfoTip, Panel, Segmented, Skeleton, Tooltip } from "../components/ui";
import { CandleChart } from "../components/CandleChart";

type Iv = "1m" | "5m" | "1d";
type RailTab = "watch" | "play" | "pos";
type Strategy = { key: string; name: string };

interface Sentiment { symbol: string; score: number; veto: string | null; negative_3d?: number }

const IND_STORE_KEY = "charts:indicators";
type IndKey = "sma20" | "sma50" | "sma200" | "vwap" | "bb" | "rsi";
const IND_DEFAULTS: Record<IndKey, boolean> = { sma20: false, sma50: false, sma200: false, vwap: false, bb: false, rsi: false };

function loadIndicators(): Record<IndKey, boolean> {
  try {
    const raw = localStorage.getItem(IND_STORE_KEY);
    if (raw) return { ...IND_DEFAULTS, ...JSON.parse(raw) };
  } catch {
    /* localStorage unavailable; fall back to defaults */
  }
  return { ...IND_DEFAULTS };
}

function IndToggle({ label, active, onClick, disabled, title }: { label: string; active: boolean; onClick: () => void; disabled?: boolean; title?: string }) {
  return (
    <button type="button" className="ind-toggle" aria-pressed={active} disabled={disabled} title={title} onClick={onClick}>
      {label}
    </button>
  );
}

export default function Charts() {
  const route = useRoute();
  const live = useLive();
  const { data: strategies } = useStrategies();
  const { data: watchlist, isLoading: watchLoading, error: watchError } = useApi<WatchItem[]>("/watchlist", { refetchInterval: 120_000 });

  const sym = (route.query.get("symbol") || watchlist?.[0]?.symbol || "SPY").toUpperCase();
  const iv = (route.query.get("iv") as Iv) || "1d";
  const intraday = iv !== "1d";

  const [railTab, setRailTab] = useState<RailTab>("watch");
  const [search, setSearch] = useState("");
  const [ind, setInd] = useState<Record<IndKey, boolean>>(loadIndicators);
  useEffect(() => {
    try {
      localStorage.setItem(IND_STORE_KEY, JSON.stringify(ind));
    } catch {
      /* localStorage unavailable; toggles just won't persist */
    }
  }, [ind]);
  const toggle = (k: IndKey) => setInd((d) => ({ ...d, [k]: !d[k] }));

  const overlays: Overlay[] = useMemo(() => {
    const list: Overlay[] = [];
    if (ind.sma20) list.push({ type: "sma", length: 20, label: "SMA 20" });
    if (ind.sma50) list.push({ type: "sma", length: 50, label: "SMA 50" });
    if (ind.sma200) list.push({ type: "sma", length: 200, label: "SMA 200" });
    if (ind.vwap && intraday) list.push({ type: "vwap", label: "VWAP" });
    if (ind.bb) list.push({ type: "bb", length: 20, k: 2, label: "Bollinger 20/2" });
    if (ind.rsi) list.push({ type: "rsi", length: 14, label: "RSI 14", levels: [30, 70] });
    return list;
  }, [ind, intraday]);

  const limit = intraday ? 1200 : 400;
  const { data: bars, error: barsError, isLoading: barsLoading } = useApi<BarsPayload>(
    `/bars/${sym}?interval=${iv}&limit=${limit}`,
    { refetchInterval: intraday ? 30_000 : undefined },
  );

  const inPlay = live?.status.intraday.items ?? [];
  const positions = live?.positions ?? [];

  const selectSymbol = (s: string) => setQuery("symbol", s.toUpperCase());
  const onSearchKey = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key !== "Enter") return;
    const v = search.trim().toUpperCase();
    if (v) {
      selectSymbol(v);
      setSearch("");
    }
  };

  return (
    <div className="page">
      <Panel flush>
        <div className="charts-layout">
          <div className="rail">
            <div className="rail-controls">
              <Segmented<RailTab>
                label="Symbol source"
                value={railTab}
                onChange={setRailTab}
                options={[{ id: "watch", label: "Watchlist" }, { id: "play", label: "In play" }, { id: "pos", label: "Positions" }]}
              />
              <div className="search">
                <MagnifyingGlass size={14} />
                <input
                  className="input"
                  placeholder="Jump to symbol"
                  aria-label="Jump to a symbol"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  onKeyDown={onSearchKey}
                />
              </div>
            </div>

            {railTab === "watch" &&
              (watchLoading ? (
                <Skeleton rows={8} />
              ) : watchError ? (
                <ErrorBox error={watchError} what="the watchlist" />
              ) : !watchlist?.length ? (
                <Empty title="No watchlist yet">The scanner builds this list from the S&P 500 every 15 minutes.</Empty>
              ) : (
                <div role="listbox" aria-label="Watchlist">
                  {watchlist.map((w) => (
                    <button key={w.symbol} className="sym-row" role="option" aria-selected={w.symbol === sym} aria-current={w.symbol === sym} onClick={() => selectSymbol(w.symbol)}>
                      <span className="sym">{w.symbol}</span>
                      <span className="num muted">{num(w.score, 2)}</span>
                      <span className="meta">Rank {w.rank}, volume {num(w.rvol, 1)}× normal</span>
                    </button>
                  ))}
                </div>
              ))}

            {railTab === "play" &&
              (!live ? (
                <Skeleton rows={8} />
              ) : !inPlay.length ? (
                <Empty title="Nothing in play right now">The stocks-in-play scanner runs 09:35 to 10:30 ET on market days.</Empty>
              ) : (
                <div role="listbox" aria-label="Stocks in play">
                  {inPlay.map((s: StockInPlay) => (
                    <button key={s.symbol} className="sym-row" role="option" aria-selected={s.symbol === sym} aria-current={s.symbol === sym} onClick={() => selectSymbol(s.symbol)}>
                      <span className="sym">{s.symbol}</span>
                      <span className="num muted">{s.price != null ? price(s.price) : "–"}</span>
                      <span className="meta">
                        {s.score != null ? `Score ${num(s.score, 2)}, ` : ""}
                        {s.rvol != null ? `volume ${num(s.rvol, 1)}× normal, ` : ""}
                        {s.gap != null ? `gap ${pctSigned(s.gap)}` : ""}
                      </span>
                    </button>
                  ))}
                </div>
              ))}

            {railTab === "pos" &&
              (!live ? (
                <Skeleton rows={8} />
              ) : !positions.length ? (
                <Empty title="No open positions">When a bot buys a stock, it shows up here with its bot and profit or loss.</Empty>
              ) : (
                <div role="listbox" aria-label="Open positions">
                  {positions.map((p: Position) => (
                    <button key={`${p.strategy}-${p.symbol}`} className="sym-row" role="option" aria-selected={p.symbol === sym} aria-current={p.symbol === sym} onClick={() => selectSymbol(p.symbol)}>
                      <span className="sym">{p.symbol}</span>
                      <span className={`num ${tone(p.unrealized)}`}>{moneySigned(p.unrealized)}</span>
                      <span className="meta">{agentLabel(p.strategy, strategies)}, {p.qty} shares</span>
                    </button>
                  ))}
                </div>
              ))}
          </div>

          <div className="chart-col">
            <div className="chart-toolbar">
              <span className="title">{sym}</span>
              <Segmented<Iv> label="Bar size" value={iv} onChange={(v) => setQuery("iv", v)} options={[{ id: "1m", label: "1 min" }, { id: "5m", label: "5 min" }, { id: "1d", label: "Daily" }]} />
              <div className="ind-toggles" role="group" aria-label="Chart indicators">
                <IndToggle label="SMA 20" active={ind.sma20} onClick={() => toggle("sma20")} />
                <IndToggle label="SMA 50" active={ind.sma50} onClick={() => toggle("sma50")} />
                <IndToggle label="SMA 200" active={ind.sma200} onClick={() => toggle("sma200")} />
                <IndToggle label="VWAP" active={ind.vwap} onClick={() => toggle("vwap")} disabled={!intraday} title={intraday ? undefined : "VWAP needs a 1-minute or 5-minute chart"} />
                <IndToggle label="Bollinger 20/2" active={ind.bb} onClick={() => toggle("bb")} />
                <IndToggle label="RSI 14" active={ind.rsi} onClick={() => toggle("rsi")} />
              </div>
              <span style={{ flex: 1 }} />
              {bars?.stop != null && <span className="chip bad">Stop {price(bars.stop)}</span>}
              {bars?.target != null && <span className="chip good">Target {price(bars.target)}</span>}
            </div>
            {barsError ? (
              <div style={{ padding: 16 }}>
                <ErrorBox error={barsError} what="price bars" />
              </div>
            ) : barsLoading || !bars ? (
              <Skeleton rows={10} height={30} />
            ) : bars.bars.length === 0 ? (
              <Empty title="No bars for this symbol">Try a different interval, or check that the ticker is correct.</Empty>
            ) : (
              <CandleChart viewKey={`charts-${sym}-${iv}`} bars={bars.bars} intraday={intraday} overlays={overlays} markers={bars.markers} stop={bars.stop} target={bars.target} height={560} />
            )}
          </div>

          <div className="side">
            <PositionSection sym={sym} positions={positions} strategies={strategies} />
            <SignalsSection sym={sym} strategies={strategies} />
            <NewsSection sym={sym} />
            <ForecastSection sym={sym} />
          </div>
        </div>
      </Panel>
    </div>
  );
}

function PositionSection({ sym, positions, strategies }: { sym: string; positions: Position[]; strategies?: Strategy[] }) {
  const mine = positions.filter((p) => p.symbol === sym);
  return (
    <section className="side-section">
      <h3>Position</h3>
      {mine.length === 0 ? (
        <Empty title="No bot holds this stock" />
      ) : (
        mine.map((p) => (
          <dl className="kv" key={`${p.strategy}-${p.symbol}`}>
            <dt>Bot</dt>
            <dd>{agentLabel(p.strategy, strategies)}</dd>
            <dt>Shares</dt>
            <dd>{p.qty}</dd>
            <dt>Entry</dt>
            <dd>{price(p.avg_price)}</dd>
            <dt>Stop</dt>
            <dd className="down">{price(p.stop)}</dd>
            <dt>Profit or loss</dt>
            <dd className={tone(p.unrealized)}>
              {moneySigned(p.unrealized)} <span className="faint">{pctSigned(p.unrealized_pct)}</span>
            </dd>
          </dl>
        ))
      )}
    </section>
  );
}

function SignalsSection({ sym, strategies }: { sym: string; strategies?: Strategy[] }) {
  const { data: signals, isLoading, error } = useApi<Signal[]>("/signals?n=300");
  const mine = useMemo(() => (signals ?? []).filter((s) => s.symbol === sym).sort((a, b) => (a.ts < b.ts ? 1 : -1)).slice(0, 6), [signals, sym]);
  return (
    <section className="side-section">
      <h3>
        Recent signals
        <InfoTip term="signal" label="signals" />
      </h3>
      {isLoading ? (
        <Skeleton rows={3} />
      ) : error ? (
        <ErrorBox error={error} what="signals" />
      ) : mine.length === 0 ? (
        <Empty title="No signals yet for this stock">A signal appears when a bot's buy rules are all true for it.</Empty>
      ) : (
        <ul className="signal-list">
          {mine.map((s) => (
            <li key={s.id}>
              <span className="muted">{localDateTime(s.ts)}</span>
              <span>{agentLabel(s.strategy, strategies)}</span>
              {s.acted ? <span className="chip good">Order placed</span> : <span className="chip">Not taken</span>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function NewsSection({ sym }: { sym: string }) {
  const { data: sentiment, isLoading: sLoading, error: sError } = useApi<Sentiment>(`/sentiment/${sym}`);
  const { data: news, isLoading: nLoading, error: nError } = useApi<NewsItem[]>(`/news?symbol=${sym}&n=15`);
  return (
    <section className="side-section">
      <h3>News and sentiment</h3>
      {sLoading ? (
        <Skeleton rows={1} />
      ) : sError ? (
        <ErrorBox error={sError} what="sentiment" />
      ) : (
        sentiment && (
          <div className="sentiment-row">
            <span className="muted">Sentiment</span>
            <span className={`num ${tone(sentiment.score)}`}>
              {sentiment.score > 0 ? "+" : ""}
              {num(sentiment.score, 2)}
            </span>
            {sentiment.veto && <span className="chip bad">Buying blocked: {sentiment.veto}</span>}
          </div>
        )
      )}
      {nLoading ? (
        <Skeleton rows={4} />
      ) : nError ? (
        <ErrorBox error={nError} what="news" />
      ) : !news?.length ? (
        <Empty title="No recent headlines">News research scores new headlines for this stock every few minutes.</Empty>
      ) : (
        <ul className="news-list">
          {news.map((n) => (
            <li key={n.id}>
              <a href={n.url} target="_blank" rel="noreferrer">
                {n.title}
              </a>
              <span className="meta">
                {n.source}, {ago(n.published)}
              </span>
              <Tooltip text={n.reason}>
                {(bind) => (
                  <button type="button" className={`news-score ${tone(n.score)}`} aria-label={`Why this score: ${n.reason}`} {...bind}>
                    {n.score > 0 ? "+" : ""}
                    {n.score}
                  </button>
                )}
              </Tooltip>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function ForecastSection({ sym }: { sym: string }) {
  const { data: forecast, isLoading, error } = useApi<Forecast>(`/forecast/${sym}`);
  return (
    <section className="side-section">
      <h3>
        Volatility forecast
        <InfoTip text="Estimates how much this stock might move over the next month, not which direction." label="the volatility forecast" />
      </h3>
      {isLoading ? (
        <Skeleton rows={3} />
      ) : error ? (
        <ErrorBox error={error} what="the forecast" />
      ) : !forecast ? null : !forecast.garch && !forecast.fan ? (
        <Empty title="Not enough history yet">{forecast.note}</Empty>
      ) : (
        <>
          <dl className="kv">
            {forecast.garch && (
              <>
                <dt>Annualized volatility</dt>
                <dd>{pct(forecast.garch.annualized[0])}</dd>
                <dt>Realized, last 20 days</dt>
                <dd>{pct(forecast.garch.realized_20d)}</dd>
              </>
            )}
            {forecast.fan && (
              <>
                <dt>Chance of a higher close</dt>
                <dd>{pct(forecast.fan.prob_up)}</dd>
                <dt>Expected move</dt>
                <dd>{pct(forecast.fan.expected_move_pct)}</dd>
              </>
            )}
          </dl>
          <p className="prose faint">{forecast.note}</p>
        </>
      )}
    </section>
  );
}
