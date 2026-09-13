import "../styles/charts.css";
import { useEffect, useMemo, useState } from "react";
import { ArrowSquareOut, Lightbulb, MagnifyingGlass, Wallet } from "@phosphor-icons/react";
import { useApi } from "../lib/api";
import { useLive } from "../lib/live";
import { agentLabel, useStrategies } from "../lib/hooks";
import { setQuery, useRoute } from "../lib/router";
import type { Bar, BarsPayload, Forecast, NewsItem, Overlay, Position, Signal, StockInPlay, WatchItem } from "../lib/types";
import { ago, localDateTime, moneySigned, num, pct, pctSigned, price, tone } from "../lib/format";
import { Empty, ErrorBox, InfoTip, Segmented, Skeleton, Tooltip } from "../components/ui";
import { Card, DeltaPill, Figure, SymbolTile } from "../components/visual";
import { CandleChart } from "../components/CandleChart";

type Iv = "1m" | "5m" | "1d";
type RailTab = "watch" | "play" | "pos";
type Strategy = { key: string; name: string };

interface Sentiment { symbol: string; score: number; veto: string | null; negative_3d?: number }

const IV_WORDS: Record<Iv, string> = { "1m": "1-minute bars", "5m": "5-minute bars", "1d": "Daily bars" };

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

const etDate = new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" });
const utcDay = new Intl.DateTimeFormat("en-US", { timeZone: "UTC", month: "short", day: "numeric" });
/** Daily bars are stamped at UTC midnight, so show them as a date; intraday bars as a local time. */
const barWhen = (t: number, intraday: boolean) => (intraday ? localDateTime(new Date(t * 1000).toISOString()) : utcDay.format(new Date(t * 1000)));

/** Last close and the previous session's close, so the head can show a day change from the bars alone. */
function dayChange(bars: Bar[], intraday: boolean): { last: number; prev: number | null; at: number } | null {
  if (!bars.length) return null;
  const last = bars[bars.length - 1];
  if (!intraday) {
    const p = bars[bars.length - 2];
    return { last: last.close, prev: p ? p.close : null, at: last.time };
  }
  const today = etDate.format(new Date(last.time * 1000));
  for (let i = bars.length - 2; i >= 0; i--) {
    if (etDate.format(new Date(bars[i].time * 1000)) !== today) return { last: last.close, prev: bars[i].close, at: last.time };
  }
  return { last: last.close, prev: null, at: last.time };
}

function IndToggle({ label, active, onClick, disabled, title }: { label: string; active: boolean; onClick: () => void; disabled?: boolean; title?: string }) {
  return (
    <button type="button" className="ind-toggle" aria-pressed={active} disabled={disabled} title={title} onClick={onClick}>
      {label}
    </button>
  );
}

function SymRow({ symbol, metric, metricTone, meta, selected, onSelect }: {
  symbol: string; metric: string; metricTone?: "up" | "down" | ""; meta: string; selected: boolean; onSelect: () => void;
}) {
  return (
    <button type="button" role="option" aria-selected={selected} className="ch-row" onClick={onSelect}>
      <SymbolTile symbol={symbol} />
      <span className="ch-row-main">
        <span className="t">{symbol}</span>
        <span className="m">{meta}</span>
      </span>
      <span className={`v ${metricTone ?? ""}`}>{metric}</span>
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
  const held = positions.filter((p) => p.symbol === sym);
  const watchItem = watchlist?.find((w) => w.symbol === sym);
  const playItem = inPlay.find((s) => s.symbol === sym);
  const change = useMemo(() => dayChange(bars?.bars ?? [], intraday), [bars, intraday]);
  const changePct = change && change.prev ? change.last / change.prev - 1 : null;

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
      <Card hero className="ch-hero rise">
        <div className="ch-hero-row">
          <div className="ch-ident">
            <SymbolTile symbol={sym} size="lg" />
            <div>
              <div className="ticker">{sym}</div>
              <div className="sub">
                {IV_WORDS[iv]}
                {change ? `, last bar ${barWhen(change.at, intraday)}` : ""}
              </div>
            </div>
          </div>
          <div className="ch-price">
            {barsError ? (
              <span className="figure lg">–</span>
            ) : barsLoading || !bars ? (
              <div className="skel" style={{ width: 180, height: 40 }} aria-hidden="true" />
            ) : !change ? (
              <span className="figure lg">–</span>
            ) : (
              <>
                <Figure value={change.last} size="lg" decimals={change.last >= 1000 ? 1 : 2} />
                <DeltaPill pct={changePct} size="lg" title="Change since the previous close" />
                <span className="since">
                  {change.prev !== null ? `${moneySigned(change.last - change.prev, 2)} since the previous close` : "No previous close in the loaded bars"}
                </span>
              </>
            )}
          </div>
          <div className="ch-ctx">
            {held.length ? (
              held.map((p) => (
                <span key={`${p.strategy}-${p.symbol}`} className="chip accent">
                  <Wallet size={13} weight="light" />
                  Held by {agentLabel(p.strategy, strategies)}, {p.qty} shares
                </span>
              ))
            ) : (
              <span className="chip">No bot holds this stock</span>
            )}
            {watchItem && <span className="chip">Rank {watchItem.rank} on the watchlist</span>}
            {playItem && <span className="chip warn">In play today</span>}
          </div>
        </div>
      </Card>

      <div className="ch-layout">
        <Card className="ch-rail rise">
          <div className="ch-rail-controls">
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
                aria-label="Jump to a symbol, then press Enter"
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
              <div className="ch-rail-msg"><ErrorBox error={watchError} what="the watchlist" /></div>
            ) : !watchlist?.length ? (
              <Empty title="No watchlist yet">The scanner builds this list from the S&P 500 every 15 minutes.</Empty>
            ) : (
              <div className="ch-list" role="listbox" aria-label="Watchlist">
                {watchlist.map((w) => (
                  <SymRow key={w.symbol} symbol={w.symbol} selected={w.symbol === sym} onSelect={() => selectSymbol(w.symbol)}
                    metric={num(w.score, 2)} meta={`Rank ${w.rank}, volume ${num(w.rvol, 1)}× normal`} />
                ))}
              </div>
            ))}

          {railTab === "play" &&
            (!live ? (
              <Skeleton rows={8} />
            ) : !inPlay.length ? (
              <Empty title="Nothing in play right now">The stocks-in-play scanner runs 09:35 to 10:30 ET on market days.</Empty>
            ) : (
              <div className="ch-list" role="listbox" aria-label="Stocks in play">
                {inPlay.map((s: StockInPlay) => {
                  const parts = [
                    s.score != null ? `Score ${num(s.score, 2)}` : "",
                    s.rvol != null ? `volume ${num(s.rvol, 1)}× normal` : "",
                    s.gap != null ? `gap ${pctSigned(s.gap)}` : "",
                  ].filter(Boolean);
                  return (
                    <SymRow key={s.symbol} symbol={s.symbol} selected={s.symbol === sym} onSelect={() => selectSymbol(s.symbol)}
                      metric={s.price != null ? price(s.price) : "–"} meta={parts.join(", ") || "No details yet"} />
                  );
                })}
              </div>
            ))}

          {railTab === "pos" &&
            (!live ? (
              <Skeleton rows={8} />
            ) : !positions.length ? (
              <Empty title="No open positions">When a bot buys a stock, it shows up here with its bot and profit or loss.</Empty>
            ) : (
              <div className="ch-list" role="listbox" aria-label="Open positions">
                {positions.map((p: Position) => (
                  <SymRow key={`${p.strategy}-${p.symbol}`} symbol={p.symbol} selected={p.symbol === sym} onSelect={() => selectSymbol(p.symbol)}
                    metric={moneySigned(p.unrealized)} metricTone={tone(p.unrealized)} meta={`${agentLabel(p.strategy, strategies)}, ${p.qty} shares`} />
                ))}
              </div>
            ))}
        </Card>

        <Card className="ch-chart rise">
          <div className="ch-toolbar">
            <Segmented<Iv> label="Bar size" value={iv} onChange={(v) => setQuery("iv", v)} options={[{ id: "1m", label: "1 min" }, { id: "5m", label: "5 min" }, { id: "1d", label: "Daily" }]} />
            <div className="ind-toggles" role="group" aria-label="Chart indicators">
              <IndToggle label="SMA 20" active={ind.sma20} onClick={() => toggle("sma20")} />
              <IndToggle label="SMA 50" active={ind.sma50} onClick={() => toggle("sma50")} />
              <IndToggle label="SMA 200" active={ind.sma200} onClick={() => toggle("sma200")} />
              <IndToggle label="VWAP" active={ind.vwap} onClick={() => toggle("vwap")} disabled={!intraday} title={intraday ? undefined : "VWAP needs a 1-minute or 5-minute chart"} />
              <IndToggle label="Bollinger 20/2" active={ind.bb} onClick={() => toggle("bb")} />
              <IndToggle label="RSI 14" active={ind.rsi} onClick={() => toggle("rsi")} />
            </div>
            <span className="spacer" />
            {bars?.stop != null && <span className="chip bad">Stop {price(bars.stop)}</span>}
            {bars?.target != null && <span className="chip good">Target {price(bars.target)}</span>}
          </div>
          <div className="ch-plot">
            {barsError ? (
              <div className="ch-plot-msg"><ErrorBox error={barsError} what="price bars" /></div>
            ) : barsLoading || !bars ? (
              <Skeleton rows={10} height={30} />
            ) : bars.bars.length === 0 ? (
              <Empty title="No bars for this symbol">Try a different interval, or check that the ticker is correct.</Empty>
            ) : (
              <CandleChart viewKey={`charts-${sym}-${iv}`} bars={bars.bars} intraday={intraday} overlays={overlays} markers={bars.markers} stop={bars.stop} target={bars.target} height={580} />
            )}
          </div>
        </Card>

        <div className="ch-side">
          <PositionCard sym={sym} positions={held} strategies={strategies} loading={!live} />
          <SignalsCard sym={sym} strategies={strategies} />
          <NewsCard sym={sym} />
          <ForecastCard sym={sym} />
        </div>
      </div>
    </div>
  );
}

function PositionCard({ sym, positions, strategies, loading }: { sym: string; positions: Position[]; strategies?: Strategy[]; loading: boolean }) {
  return (
    <Card title="Position" info="positions" className="rise">
      {loading ? (
        <Skeleton rows={3} />
      ) : positions.length === 0 ? (
        <Empty title="No bot holds this stock">When a bot buys {sym}, its entry, stop and live profit or loss appear here.</Empty>
      ) : (
        <div className="ch-pos-list">
          {positions.map((p) => (
            <div className="inset ch-pos" key={`${p.strategy}-${p.symbol}`}>
              <div className="ch-pos-head">
                <span className="who">{agentLabel(p.strategy, strategies)}</span>
                <DeltaPill pct={p.unrealized_pct} title="Unrealized profit or loss" />
              </div>
              <dl className="kv">
                <dt>Shares</dt>
                <dd>{p.qty}</dd>
                <dt>Entry</dt>
                <dd>{price(p.avg_price)}</dd>
                <dt>Stop</dt>
                <dd className="down">{price(p.stop)}</dd>
                {p.target != null && (
                  <>
                    <dt>Target</dt>
                    <dd className="up">{price(p.target)}</dd>
                  </>
                )}
                <dt>Profit or loss <InfoTip term="unrealized" label="unrealized profit or loss" /></dt>
                <dd className={tone(p.unrealized)}>{moneySigned(p.unrealized, 2)}</dd>
              </dl>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

function SignalsCard({ sym, strategies }: { sym: string; strategies?: Strategy[] }) {
  const { data: signals, isLoading, error } = useApi<Signal[]>("/signals?n=300");
  const mine = useMemo(() => (signals ?? []).filter((s) => s.symbol === sym).sort((a, b) => (a.ts < b.ts ? 1 : -1)).slice(0, 6), [signals, sym]);
  return (
    <Card title="Recent signals" info="signal" className="rise">
      {isLoading ? (
        <Skeleton rows={3} />
      ) : error ? (
        <ErrorBox error={error} what="signals" />
      ) : mine.length === 0 ? (
        <Empty title="No signals yet for this stock">A signal appears when a bot's buy rules are all true for it.</Empty>
      ) : (
        <ul className="ch-sig">
          {mine.map((s) => (
            <li key={s.id}>
              <span className="who">
                <b>{agentLabel(s.strategy, strategies)}</b>
                <span>{localDateTime(s.ts)}, entry {price(s.entry)}</span>
              </span>
              {s.acted ? <span className="chip good">Order placed</span> : <span className="chip">Not taken</span>}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function ScorePill({ score, reason, digits }: { score: number; reason?: string; digits: number }) {
  const text = `${score > 0 ? "+" : ""}${num(score, digits)}`;
  const t = tone(score);
  if (!reason) return <span className={`news-score ${t}`}>{text}</span>;
  return (
    <Tooltip text={reason}>
      {(bind) => (
        <button type="button" className={`news-score ${t}`} aria-label={`Score ${text}. Why: ${reason}`} {...bind}>
          {text}
        </button>
      )}
    </Tooltip>
  );
}

function NewsCard({ sym }: { sym: string }) {
  const { data: sentiment, isLoading: sLoading, error: sError } = useApi<Sentiment>(`/sentiment/${sym}`);
  const { data: news, isLoading: nLoading, error: nError } = useApi<NewsItem[]>(`/news?symbol=${sym}&n=15`);
  return (
    <Card title="News and sentiment" info="newsVeto" className="rise">
      {sLoading ? (
        <Skeleton rows={1} />
      ) : sError ? (
        <ErrorBox error={sError} what="sentiment" />
      ) : (
        sentiment && (
          <div className="ch-sent">
            <span className="lbl">Sentiment score</span>
            <ScorePill score={sentiment.score} digits={2} />
            <span className="faint">
              {sentiment.score > 0 ? "Leaning positive" : sentiment.score < 0 ? "Leaning negative" : "Neutral"}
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
                <ArrowSquareOut size={12} weight="light" aria-hidden="true" />
              </a>
              <span className="meta">{n.source}, {ago(n.published)}</span>
              <ScorePill score={n.score} reason={n.reason} digits={0} />
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function ForecastCard({ sym }: { sym: string }) {
  const { data: forecast, isLoading, error } = useApi<Forecast>(`/forecast/${sym}`);
  return (
    <Card title="Volatility forecast" className="rise"
      actions={<InfoTip text="Estimates how much this stock might move over the next month, not which direction." label="the volatility forecast" />}>
      {isLoading ? (
        <Skeleton rows={3} />
      ) : error ? (
        <ErrorBox error={error} what="the forecast" />
      ) : !forecast ? null : !forecast.garch && !forecast.fan ? (
        <Empty title="Not enough history yet">{forecast.note}</Empty>
      ) : (
        <>
          <div className="ch-fc">
            {forecast.garch && (
              <div className="inset">
                <span className="k">Expected volatility, annualized</span>
                <span className="figure md">{(forecast.garch.annualized[0] * 100).toFixed(1)}<span className="dec">%</span></span>
                <span className="s">Realized over the last 20 days: {pct(forecast.garch.realized_20d)}</span>
              </div>
            )}
            {forecast.fan && (
              <div className="inset">
                <span className="k">Chance of a higher close in {forecast.fan.days} days</span>
                <span className="figure md">{(forecast.fan.prob_up * 100).toFixed(0)}<span className="dec">%</span></span>
                <span className="s">Typical move either way: {pct(forecast.fan.expected_move_pct)}</span>
              </div>
            )}
          </div>
          <p className="ch-note">
            <Lightbulb size={15} weight="light" aria-hidden="true" />
            <span>{forecast.note}</span>
          </p>
        </>
      )}
    </Card>
  );
}
