/* auto-invest dashboard: plain JS, REST + WebSocket, lightweight-charts v5. */
const $ = (id) => document.getElementById(id);
const fmt$ = (v) => (v == null ? "–" : v.toLocaleString(undefined, { style: "currency", currency: "USD", maximumFractionDigits: 0 }));
const fmt2 = (v) => (v == null ? "–" : Number(v).toFixed(2));
const pct = (v, d = 1) => (v == null ? "–" : (v * 100).toFixed(d) + "%");
const signed = (v, f) => `<span class="${v > 0 ? "pos" : v < 0 ? "neg" : ""}">${v > 0 ? "+" : ""}${f(v)}</span>`;
const api = async (path, opts = {}) => {
  const r = await fetch("/api" + path, { headers: { "Content-Type": "application/json" }, ...opts });
  if (!r.ok) throw new Error((await r.json()).detail || r.statusText);
  return r.json();
};

const C = getComputedStyle(document.documentElement);
const col = (n) => C.getPropertyValue(n).trim();
const chartOpts = (h) => ({
  height: h, layout: { background: { color: col("--surface") }, textColor: col("--ink-2"), fontFamily: col("--font") },
  grid: { vertLines: { color: col("--grid") }, horzLines: { color: col("--grid") } },
  rightPriceScale: { borderColor: col("--line") }, timeScale: { borderColor: col("--line"), timeVisible: true },
  crosshair: { mode: 1 }, autoSize: true,
});

// ---------- charts ----------
const LW = window.LightweightCharts;
const equityChart = LW.createChart($("equityChart"), chartOpts(300));
const equitySeries = equityChart.addSeries(LW.AreaSeries, { lineColor: col("--s1"), topColor: "rgba(57,135,229,.35)", bottomColor: "rgba(57,135,229,0)", lineWidth: 2, priceFormat: { type: "price", precision: 0, minMove: 1 } });
const candleChart = LW.createChart($("candles"), chartOpts(380));
const candles = candleChart.addSeries(LW.CandlestickSeries, { upColor: col("--s3"), downColor: col("--s8"), borderVisible: false, wickUpColor: col("--s3"), wickDownColor: col("--s8") });
const volume = candleChart.addSeries(LW.HistogramSeries, { color: "rgba(137,135,129,.35)", priceFormat: { type: "volume" }, priceScaleId: "vol" });
candleChart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
const markers = LW.createSeriesMarkers(candles, []);
let stopLine = null, targetLine = null;
const fanChart = LW.createChart($("fanChart"), chartOpts(220));
const fanSeries = {};
for (const [k, color, w] of [["5", col("--line"), 1], ["25", col("--s7"), 1], ["50", col("--s1"), 2], ["75", col("--s7"), 1], ["95", col("--line"), 1]]) {
  fanSeries[k] = fanChart.addSeries(LW.LineSeries, { color, lineWidth: w, priceLineVisible: false, lastValueVisible: k === "50" });
}

async function loadEquity() {
  const rows = await api("/equity");
  if (!rows.length) return;
  const seen = new Set(); const data = [];
  for (const r of rows) { const t = Math.floor(new Date(r.ts + "Z").getTime() / 1000); if (!seen.has(t)) { seen.add(t); data.push({ time: t, value: r.equity }); } }
  equitySeries.setData(data); equityChart.timeScale().fitContent();
}

async function loadChart() {
  const sym = $("symbol").value.trim().toUpperCase(); const iv = $("interval").value;
  try {
    const d = await api(`/bars/${sym}?interval=${iv}&limit=${iv === "1d" ? 300 : 400}`);
    candles.setData(d.bars); volume.setData(d.bars.map((b) => ({ time: b.time, value: b.volume, color: b.close >= b.open ? "rgba(25,158,112,.4)" : "rgba(230,103,103,.4)" })));
    const times = new Set(d.bars.map((b) => b.time));
    const snap = (t) => { let best = d.bars[0]?.time; for (const b of d.bars) if (b.time <= t) best = b.time; return best; };
    markers.setMarkers(d.markers.filter(() => d.bars.length).map((m) => ({ time: snap(m.time), position: m.side === "buy" ? "belowBar" : "aboveBar", color: m.side === "buy" ? col("--s3") : col("--s2"), shape: m.side === "buy" ? "arrowUp" : "arrowDown", text: `${m.side === "buy" ? "B" : "S"} ${m.strategy}${m.reason ? " " + m.reason : ""}` })).sort((a, b) => a.time - b.time));
    if (stopLine) candles.removePriceLine(stopLine); if (targetLine) candles.removePriceLine(targetLine); stopLine = targetLine = null;
    if (d.stop) stopLine = candles.createPriceLine({ price: d.stop, color: col("--s8"), lineStyle: 2, title: "stop" });
    if (d.target) targetLine = candles.createPriceLine({ price: d.target, color: col("--s3"), lineStyle: 2, title: "target" });
    candleChart.timeScale().fitContent();
    $("chartInfo").textContent = `${d.bars.length} bars · last ${fmt2(d.bars.at(-1).close)}`;
    loadForecast(sym);
  } catch (e) { $("chartInfo").textContent = e.message; }
}

async function loadForecast(sym) {
  const f = await api(`/forecast/${sym}`);
  if (!f.garch) { $("garch").textContent = "No forecast yet (forecast agent runs after the first scan)."; for (const s of Object.values(fanSeries)) s.setData([]); return; }
  const g = f.garch;
  $("garch").innerHTML = `<b>${sym}</b> GARCH(1,1) vol forecast: 1d <b>${pct(g.annualized[0])}</b> · 10d <b>${pct(g.annualized.at(-1))}</b> (ann.) · realized 20d ${pct(g.realized_20d)}${g.persistence ? ` · persistence ${fmt2(g.persistence)}` : ""}`;
  if (f.fan && f.fan.percentiles && f.fan.percentiles["50"]) {
    const t0 = Math.floor(Date.now() / 1000 / 86400) * 86400;
    for (const k of Object.keys(fanSeries)) fanSeries[k].setData(f.fan.percentiles[k].map((v, i) => ({ time: t0 + (i + 1) * 86400, value: v })));
    fanChart.timeScale().fitContent();
    $("garch").innerHTML += ` · 30d median move ${signed(f.fan.expected_move_pct, (v) => pct(v))} · P(up) ${pct(f.fan.prob_up, 0)}`;
  }
}

// ---------- status ----------
function renderStatus(p) {
  const s = p.status;
  const mode = $("mode"); mode.textContent = s.mode; mode.className = "badge " + (s.mode === "SIM" ? "sim" : s.mode.includes("LIVE") ? "live" : "paper");
  $("market").textContent = s.market_open ? "market open" : "market closed"; $("market").className = "badge " + (s.market_open ? "on" : "");
  $("regime").textContent = s.regime_on ? "regime: risk-on" : "regime: risk-off"; $("regime").className = "badge " + (s.regime_on ? "on" : "off");
  $("regime").title = s.regime && s.regime.spy ? `SPY ${fmt2(s.regime.spy)} vs SMA200 ${fmt2(s.regime.sma200)}; 12m ${pct(s.regime.mom12)}` : "";
  const b = s.breaker; $("breaker").textContent = s.manual_halt ? "HALTED (kill switch)" : b.halt ? "breaker: HALT" : b.size_multiplier < 1 ? `breaker: size ×${b.size_multiplier}` : "breaker: clear";
  $("breaker").className = "badge " + (s.manual_halt || b.halt ? "off" : b.size_multiplier < 1 ? "" : "on");
  $("breakerReasons").textContent = b.reasons.join(" · ");
  $("equity").textContent = fmt$(s.equity); $("cash").textContent = fmt$(s.cash);
  $("daypnl").innerHTML = signed(s.day_pnl_pct, (v) => pct(v, 2)); $("dd").innerHTML = `<span class="${s.drawdown > 0.05 ? "neg" : ""}">${pct(s.drawdown)}</span>`;
  $("npos").textContent = p.positions.length;
  $("kill").hidden = s.manual_halt; $("resume").hidden = !s.manual_halt;
  renderAgents(s.agents); renderPositions(p.positions); renderLog(p.logs);
}

function renderAgents(agents) {
  const el = $("agents"); el.innerHTML = "";
  for (const a of agents) {
    const strat = a.timeframe !== undefined;
    const card = document.createElement("div"); card.className = "card";
    card.innerHTML = `<div class="name"><span>${a.name}${strat ? ` <span class="muted">${a.timeframe}</span>` : ""}</span><span class="state ${a.state}">${a.state}</span></div>
      <div class="meta">${strat ? `slice ${pct(a.weight, 0)}${a.enabled ? "" : " · disabled"} · ` : ""}every ${a.interval >= 3600 ? a.interval / 3600 + "h" : a.interval >= 60 ? a.interval / 60 + "m" : a.interval + "s"} · runs ${a.runs} · errors ${a.errors}</div>
      <div class="msg" title="${(a.last_error || "").replace(/"/g, "'")}">${a.last_message || a.last_error || ""}</div>
      <div class="meta">last ${a.last_run ? new Date(a.last_run + "Z").toLocaleTimeString() : "–"}</div>
      <div class="row"><button class="small" data-act="run">Run now</button>
        ${a.state === "paused" ? `<button class="small" data-act="resume">Resume</button>` : `<button class="small" data-act="pause">Pause</button>`}
        ${strat ? (a.enabled ? `<button class="small" data-act="disable">Disable</button>` : `<button class="small" data-act="enable">Enable</button>`) : ""}</div>`;
    card.querySelectorAll("button").forEach((btn) => btn.onclick = async () => { await api(`/agents/${a.name}/${btn.dataset.act}`, { method: "POST" }); refresh(); });
    el.appendChild(card);
  }
}

function renderPositions(rows) {
  const tb = $("positions").querySelector("tbody"); tb.innerHTML = "";
  if (!rows.length) tb.innerHTML = `<tr><td colspan="10" class="muted">No open positions</td></tr>`;
  for (const p of rows) {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td><a href="#" data-sym="${p.symbol}">${p.symbol}</a></td><td>${p.strategy}</td><td class="num">${p.qty}</td><td class="num">${fmt2(p.avg_price)}</td><td class="num">${fmt2(p.price)}</td><td class="num">${fmt2(p.stop)}</td><td class="num">${p.target ? fmt2(p.target) : "–"}</td><td class="num">${signed(p.unrealized, fmt$)}</td><td class="num">${signed(p.unrealized_pct, (v) => pct(v, 2))}</td><td>${new Date(p.opened + "Z").toLocaleString()}</td>`;
    tr.querySelector("a").onclick = (e) => { e.preventDefault(); $("symbol").value = p.symbol; loadChart(); };
    tb.appendChild(tr);
  }
}

function renderLog(logs) {
  const el = $("log"); const atBottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 20;
  el.innerHTML = logs.map((l) => `<div class="${l.level}"><span class="ts">${new Date(l.ts + "Z").toLocaleTimeString()}</span><span class="ag">${l.agent}</span>${l.message}</div>`).join("");
  if (atBottom) el.scrollTop = el.scrollHeight;
}

// ---------- settings ----------
const SLIDERS = { risk_per_trade: [100, "v_risk", (v) => v + "%"], max_positions: [1, "v_maxpos", (v) => v], daily_loss_limit: [100, "v_daily", (v) => v + "%"], drawdown_halve: [100, "v_halve", (v) => v + "%"], drawdown_halt: [100, "v_halt", (v) => v + "%"], drawdown_hard_off: [100, "v_off", (v) => v + "%"], max_position_pct: [100, "v_pos", (v) => v + "%"], max_sector_pct: [100, "v_sector", (v) => v + "%"] };
let settings = null;
function fillProfile(p) {
  $("profile").value = p.name; $("veto").checked = p.sentiment_veto; $("kelly").checked = p.kelly_cap;
  for (const [k, [scale, lab, f]] of Object.entries(SLIDERS)) { const el = $(k); el.value = +(p[k] * scale).toFixed(2); $(lab).textContent = f(el.value); }
}
for (const [k, [, lab, f]] of Object.entries(SLIDERS)) $(k).oninput = () => { $(lab).textContent = f($(k).value); $("profile").value = "custom"; };
$("profile").onchange = () => { if (settings && settings.profiles[$("profile").value]) fillProfile(settings.profiles[$("profile").value]); };
$("saveProfile").onclick = async () => {
  const body = { name: $("profile").value, sentiment_veto: $("veto").checked, kelly_cap: $("kelly").checked };
  for (const [k, [scale]] of Object.entries(SLIDERS)) body[k] = $(k).value / scale;
  if (body.name === "custom") delete body.name;
  try { const p = await api("/settings/profile", { method: "PUT", body: JSON.stringify(body) }); fillProfile(p); $("profileMsg").textContent = `applied (${p.name})`; }
  catch (e) { $("profileMsg").textContent = e.message; }
};
function renderAlloc(strategies) {
  const el = $("alloc"); el.innerHTML = "";
  for (const s of strategies) {
    const d = document.createElement("div"); d.className = "control";
    d.innerHTML = `<label title="${s.description || ""}"><span>${s.name} <span class="muted">(${s.evidence} evidence, ${s.timeframe})</span></span><b><input type="number" data-key="${s.key}" min="0" max="100" step="1" value="${Math.round(s.weight * 100)}" style="width:64px"> %</b></label>`;
    el.appendChild(d);
  }
}
$("saveAlloc").onclick = async () => {
  const allocations = {}; document.querySelectorAll("#alloc input").forEach((i) => allocations[i.dataset.key] = i.value / 100);
  const total = Object.values(allocations).reduce((a, b) => a + b, 0);
  await api("/settings/allocations", { method: "PUT", body: JSON.stringify({ allocations }) });
  $("allocMsg").textContent = `saved (total ${Math.round(total * 100)}% of equity)`;
};
$("kill").onclick = async () => { if (confirm("Flatten all positions and halt all strategy agents?")) { await api("/kill", { method: "POST" }); refresh(); } };
$("resume").onclick = async () => { await api("/resume", { method: "POST" }); refresh(); };
$("loadChart").onclick = loadChart; $("symbol").onkeydown = (e) => { if (e.key === "Enter") loadChart(); };
$("runBt").onclick = async () => { $("btMsg").textContent = "running…"; try { const r = await api("/backtests/run", { method: "POST", body: JSON.stringify({ strategy: "all", years: 5 }) }); $("btMsg").textContent = "done"; loadBacktests(); } catch (e) { $("btMsg").textContent = e.message; } };

// ---------- tables ----------
async function loadNews() {
  const rows = await api("/news?n=60"); const tb = $("news").querySelector("tbody"); tb.innerHTML = "";
  if (!rows.length) tb.innerHTML = `<tr><td colspan="5" class="muted">No news yet</td></tr>`;
  for (const n of rows) tb.innerHTML += `<tr><td><span class="sent ${n.score > 0 ? "p" : n.score < 0 ? "n" : "z"}">${n.score == null ? "…" : n.score > 0 ? "+1" : n.score < 0 ? "−1" : "0"}</span></td><td>${n.symbol}</td><td><a href="${n.url}" target="_blank" rel="noopener">${n.title}</a></td><td class="muted">${n.reason || ""}</td><td class="muted">${new Date(n.published + "Z").toLocaleString()}</td></tr>`;
}
async function loadStats() {
  const st = await api("/stats"); const tb = $("stats").querySelector("tbody"); tb.innerHTML = "";
  for (const [k, v] of Object.entries(st)) tb.innerHTML += `<tr><td>${k}</td><td class="num">${pct(v.weight, 0)}</td><td class="num">${v.trades}</td><td class="num">${v.win_rate == null ? "–" : pct(v.win_rate, 0)}</td><td class="num">${v.profit_factor == null ? "–" : fmt2(v.profit_factor)}</td><td class="num">${v.expectancy == null ? "–" : fmt$(v.expectancy)}</td><td class="num">${signed(v.realized, fmt$)}</td><td class="num">${signed(v.unrealized, fmt$)}</td></tr>`;
}
async function loadBacktests() {
  const rows = await api("/backtests"); const tb = $("backtests").querySelector("tbody"); tb.innerHTML = "";
  if (!rows.length) tb.innerHTML = `<tr><td colspan="9" class="muted">No backtests yet — run: python -m auto_invest.backtest run</td></tr>`;
  for (const b of rows) { const m = b.metrics || {}; const mc = b.monte_carlo || {}; tb.innerHTML += `<tr><td>${b.strategy}</td><td class="num">${signed(m.cagr, (v) => pct(v))}</td><td class="num">${fmt2(m.sharpe)}</td><td class="num neg">${pct(m.max_drawdown)}</td><td class="num">${m.n_trades ?? "–"}</td><td class="num">${pct(m.win_rate, 0)}</td><td class="num">${m.profit_factor == null ? "–" : fmt2(m.profit_factor)}</td><td class="num">${mc.p95_dd == null ? "–" : pct(mc.p95_dd)}</td><td class="muted">${m.start || ""} → ${m.end || ""}</td></tr>`; }
}
async function loadIntraday() {
  const d = await api("/intraday");
  const tb = $("fastAgents").querySelector("tbody"); tb.innerHTML = "";
  const agents = Object.entries(d.agents || {});
  if (!agents.length) tb.innerHTML = `<tr><td colspan="8" class="muted">No fast agents registered</td></tr>`;
  for (const [k, v] of agents) tb.innerHTML += `<tr><td>${k}</td><td><span class="state ${v.state}">${v.state}${v.day_blocked ? " · day cap" : ""}</span></td><td class="num">${pct(v.weight, 0)}</td><td class="num">${v.trades_today}</td><td class="num">${v.open}</td><td class="num">${v.win_rate_today == null ? "–" : pct(v.win_rate_today, 0)}</td><td class="num">${signed(v.realized_today, fmt$)}</td><td class="num">${signed(v.unrealized, fmt$)}</td></tr>`;
  $("intradayMeta").textContent = `— ${d.stream.kind} · ${d.stream.symbols.length} symbols · tick ${d.tick_seconds}s · last bar update ${d.stream.last_update ? new Date(d.stream.last_update).toLocaleTimeString() : "–"}`;
  $("fastNote").textContent = `Commission assumed $${d.commission_per_share}/share (COMMISSION_PER_SHARE; 0 for IBKR Lite). Fast agents flatten everything by 15:55 ET.`;
  const ib = $("inplay").querySelector("tbody"); ib.innerHTML = "";
  const items = (d.watchlist && d.watchlist.items) || [];
  if (!items.length) ib.innerHTML = `<tr><td colspan="6" class="muted">Scanner runs 9:35–10:30 ET on market days</td></tr>`;
  for (const it of items) { const tr = document.createElement("tr"); tr.innerHTML = `<td><a href="#" data-sym="${it.symbol}">${it.symbol}</a></td><td class="num">${fmt2(it.score)}</td><td class="num">${fmt2(it.rvol)}</td><td class="num">${signed(it.gap, (v) => pct(v, 1))}</td><td class="num">${fmt2(it.price)}</td><td>${it.catalyst ? "news" : ""}</td>`; tr.querySelector("a").onclick = (e) => { e.preventDefault(); $("symbol").value = it.symbol; $("interval").value = "1m"; loadChart(); }; ib.appendChild(tr); }
}

async function loadTrades() {
  const rows = await api("/trades?n=40"); const tb = $("trades").querySelector("tbody"); tb.innerHTML = "";
  if (!rows.length) tb.innerHTML = `<tr><td colspan="8" class="muted">No closed trades yet</td></tr>`;
  for (const t of rows) tb.innerHTML += `<tr><td>${t.symbol}</td><td>${t.strategy}</td><td class="num">${t.qty}</td><td class="num">${fmt2(t.avg_price)}</td><td class="num">${fmt2(t.exit_price)}</td><td class="num">${signed(t.realized_pnl, fmt$)}</td><td>${t.exit_reason}</td><td class="muted">${new Date(t.closed + "Z").toLocaleString()}</td></tr>`;
}

// ---------- boot ----------
async function refresh() { renderStatus(await api("/status")); }
async function slow() { await Promise.all([loadEquity(), loadNews(), loadStats(), loadBacktests(), loadTrades(), loadIntraday()]); }
async function boot() {
  settings = await api("/settings"); fillProfile(settings.profile);
  renderAlloc(await api("/strategies"));
  await refresh(); await slow(); loadChart();
  const ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws");
  ws.onmessage = (e) => renderStatus(JSON.parse(e.data));
  ws.onclose = () => setInterval(refresh, 5000);
  setInterval(slow, 30000);
}
boot().catch((e) => { document.body.insertAdjacentHTML("afterbegin", `<p class="neg">Dashboard failed to start: ${e.message}</p>`); });
