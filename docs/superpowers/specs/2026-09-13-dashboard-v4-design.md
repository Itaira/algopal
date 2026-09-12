# Dashboard v4 "Nightglass" — design contract (2026-09-13)

The user rejected v3 (hairline panels + underline tabs) as plain and template-like. v4 keeps every data
view, control and explanation from v3 and replaces the visual world and page layouts.

References (Dribbble): Ronas IT fintech app (huge light numerals, rounded action tiles, category bars),
Omega stock dashboard (floating pill nav, glass cards, allocation arc, crosshair tooltip card with delta
pills), Leverix staking wallet (compact data cards + table actions), Orizon markets (sparkline cards),
Mainstreetdata (glass hero card with inset metric cards, pill segmented controls, icon-tile sidebar).
Skills applied: high-end-visual-design (ethereal glass vibe, asymmetric bento, double-bezel cards, pill
CTAs, custom easing), dataviz (validated series palette, mark specs, one hero figure, crosshair tooltip),
ux-psychology (chunking, one headline insight, stable layout, recognition over recall), impeccable
operate-mode floor (states, focus, contrast).

## Tokens (web/src/styles/tokens.css)

| Token | Value | Role |
|---|---|---|
| `--bg` | `#07080b` + fixed ambient glows (blue top-left, violet top-right, teal bottom) + 3% noise | ground |
| `--card` | `#0e1016` with top-lit gradient `rgba(255,255,255,.05)→.015`, hairline `rgba(255,255,255,.07)`, inset top highlight | cards |
| `--shell` | `rgba(255,255,255,.025)` + hairline, padding 6px, radius 28px | outer bezel of hero cards |
| `--raise` | `rgba(255,255,255,.04)` / hover `.07` | inset tiles, rows, inputs |
| `--text-1/2/3` | `#f2f3f6` / `#9ba1ad` / `#646a77` | ink |
| `--accent` | `#5b7ff2` (strong `#819dff`, soft `rgba(91,127,242,.16)`) | actions, selection, focus, active nav |
| `--up` / `--down` | `#3ecf8e` / `#ff5d73` | gains, losses, candles (status only) |
| `--warn` | `#f0b44c` | limits, weak evidence (always with icon + words) |
| series 1–4 | `#5b7ff2` `#bd8230` `#22a08a` `#a975e0` | chart overlays in this fixed order (validator: all checks pass on `#101218`) |
| radius | 28 shell · 22 card · 14 inset · 10 control · 999 pill | concentric curves |
| type | Onest Variable (UI + figures), Geist Mono Variable (tickers, parameter values, log lines) | |
| sizes | 12 · 13 · 14 · 16 · 18 · 22 · 28 · 40 · 56 | hero figure 56/300, -0.035em, cents and "USD" dimmed |
| motion | `cubic-bezier(.32,.72,0,1)` 240–480 ms; one staggered card entrance per page; reduced-motion respected | |

## Components (restyled or new, web/src/components)

- **Top island nav** (Shell): floating glass pill centered under a 16px gutter, sticky with blur. Left:
  brand mark. Center: pill nav with Phosphor *light* icons + labels, active item = filled glass pill with
  accent dot. Right: status pills (market clock, regime, limits), mode pill, round coral kill-switch
  button. Below 900px: compact top bar + floating bottom icon dock.
- **Card** (`.card`): rounded 22, top-lit gradient, hairline, generous 20–24px padding; header = title
  (16/500) + optional sub + actions, no divider line. **Hero card** (`.card.hero`): double bezel (shell +
  core) with an accent glow in one corner.
- **Pills** everywhere for chips, segmented controls (sliding glass thumb), filters. Buttons are pills;
  primary = accent gradient with inner highlight; primary CTAs carry a trailing icon in its own circle.
- **Figure**: big proportional numerals; cents/units in `--text-3`; **DeltaPill** (`+1.2%` in up/down soft
  pill with arrow).
- **SymbolTile**: 32px rounded tile with the ticker's initials, tinted from a hashed hue at low chroma —
  stands in for company logos (refs use logos).
- **Sparkline** (SVG, 2px line + 10% area wash, last point dot) and **Arc gauge** (SVG semicircle,
  2px surface gaps between segments, rounded caps).
- **Charts**: transparent background (the card shows through), faint grid, dotted crosshair, candles in
  up/down, overlays in series order, equity as gradient area; a floating glass tooltip card with value
  and delta pill follows the crosshair.
- **Tables**: no heavy borders; 52px rows, `rgba(255,255,255,.05)` separators, row hover glass, symbol cell
  = SymbolTile + ticker + sub-line, P&L as DeltaPill.
- **No underline tabs anywhere.** Section switching = pill segmented control or a sticky pill section
  nav with scroll-spy (bot page).

## Pages

- **Overview**: asymmetric bento. Hero card (8 cols × 2 rows): "Paper account" figure, today's DeltaPill,
  a one-sentence headline insight (what matters right now), range pills, equity area chart with tooltip.
  Right column: Capital-at-work arc gauge (invested vs cash vs per-bot) and Guard-rails card (drawdown
  ladder + loss today). Then a horizontally scrolling strip of bot data cards (state, capital, backtest
  sparkline, P&L). Then the five-step pipeline as a connected flow. Then positions (7 cols) + activity
  feed (5 cols).
- **Bots**: grouped grid of bot cards (swing / intraday) with sparkline, evidence pill, key stats; support
  agents as a compact card list.
- **Bot page**: hero card (name, summary, pills, inset metric tiles for backtest and live results,
  controls: run/pause pills, enable switch, capital slider) → sticky pill section nav (Rules, Chart,
  Settings, Performance, Log) → all sections stacked on one scrolling page. Rulebook, chart with symbol
  list, settings with optimizer, performance, log — same data and behavior as v3.
- **Charts**: watchlist card (tiles, price, score) | chart card with pill toolbar | detail stack
  (position, signals, news with sentiment pills, volatility forecast).
- **Activity**: pill filter bar; log as a feed with agent tiles; trades/orders/signals as glass tables.
- **Risk**: three preset cards (select one; key numbers shown), limits card with pill sliders and live
  context, breaker ladder visual, allocation arc + editable list.
- **Research**: top-3 leaderboard cards with sparklines, sortable comparison table, run-backtest card,
  method notes.

## Unchanged contract

All API endpoints, data, explanations (glossary, param meta, rulebook templates), controls, validation,
optimizer behavior, error/empty/loading states, keyboard access and the hash routes stay as in v3.
