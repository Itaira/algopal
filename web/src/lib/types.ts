// Shapes returned by the FastAPI backend (auto_invest/api/routes.py).

export type AgentState = "running" | "paused" | "error" | "stopped" | "idle" | string;

export interface AgentStatus {
  name: string;
  state: AgentState;
  interval: number;
  runs: number;
  errors: number;
  last_error: string | null;
  last_run: string | null;
  last_ok: string | null;
  next_run: string | null;
  last_message: string;
  weight?: number;
  enabled?: boolean;
  timeframe?: "daily" | "5m" | "1m";
}

export interface Profile {
  name: string;
  risk_per_trade: number;
  max_positions: number;
  daily_loss_limit: number;
  intraday_flatten_loss: number;
  drawdown_halve: number;
  drawdown_halt: number;
  drawdown_hard_off: number;
  max_position_pct: number;
  max_sector_pct: number;
  max_correlated: number;
  corr_limit: number;
  losing_streak_cooldown: number;
  cooldown_hours: number;
  sentiment_veto: boolean;
  kelly_cap: boolean;
  fast_risk_per_trade: number;
  fast_max_positions: number;
  fast_max_day_trades: number;
  fast_daily_loss: number;
  allocations: Record<string, number>;
}

export interface MarketClock {
  open: boolean;
  now_et: string;
  next_open: string;
  close_et: string | null;
  minutes_to_close: number | null;
  note: string;
}

export interface PlatformStatus {
  mode: string;
  broker: string;
  equity: number;
  cash: number;
  drawdown: number;
  day_pnl_pct: number;
  halted: boolean;
  manual_halt: boolean;
  standby?: boolean;
  breaker: { allowed: boolean; halt: boolean; size_multiplier: number; reasons: string[] };
  regime_on: boolean;
  regime: { spy?: number; sma200?: number; mom12?: number; risk_on?: boolean };
  profile: Profile;
  allocations: Record<string, number>;
  market_open: boolean;
  market: MarketClock;
  intraday: { symbols?: string[]; items?: StockInPlay[]; session?: string };
  stream: { kind: string; symbols: number; last_update: string | null };
  started_at: string | null;
  agents: AgentStatus[];
}

export interface Position {
  symbol: string;
  strategy: string;
  qty: number;
  avg_price: number;
  stop: number;
  target: number | null;
  opened: string;
  price: number;
  unrealized: number;
  unrealized_pct: number;
  notional: number;
  [k: string]: unknown;
}

export interface LogLine { id: number; ts: string; agent: string; level: string; message: string }

export interface StatusPayload { status: PlatformStatus; positions: Position[]; logs: LogLine[]; ts: string }

export interface ParamMeta {
  label: string;
  help: string;
  kind: "int" | "float" | "pct" | "money" | "bool" | "choice" | "time" | "time_range" | "symbols" | "optional_float" | "optional_int";
  min?: number;
  max?: number;
  step?: number;
  unit?: string;
  choices?: string[];
  group: "Entry" | "Exit" | "Risk" | "Filters" | "Timing";
  opt?: unknown[];
  default: unknown;
}

export interface Overlay { type: "sma" | "ema" | "donchian" | "donchian_low" | "bb" | "kc" | "vwap" | "rsi"; length?: number; k?: number; label: string; levels?: number[] }

export interface StrategyExplain {
  summary: string;
  buys_when: string[];
  sells_when: string[];
  risk: string;
  edge: string;
  fails_when: string;
  holding: string;
}

export interface StrategyDetail {
  key: string;
  name: string;
  timeframe: "daily" | "5m" | "1m";
  evidence: "strong" | "moderate" | "weak";
  evidence_note: string;
  description: string;
  doc_ref: string;
  default_weight: number;
  params: Record<string, unknown>;
  defaults: Record<string, unknown>;
  overrides: Record<string, unknown>;
  meta: Record<string, ParamMeta>;
  explain: StrategyExplain;
  overlays: Overlay[];
  weight: number;
  enabled: boolean;
}

export interface AgentExplain { summary: string; does: string[]; produces: string }

export interface Signal {
  id: number;
  strategy: string;
  symbol: string;
  ts: string;
  side: string;
  entry: number;
  stop: number;
  target: number | null;
  strength: number;
  acted: boolean;
  meta: Record<string, unknown>;
}

export interface WatchedSymbol { symbol: string; held: boolean; price: number | null; last_signal: Signal | null }

export interface Trade {
  symbol: string;
  strategy: string;
  qty: number;
  avg_price: number;
  exit_price: number | null;
  realized_pnl: number | null;
  pnl_pct: number | null;
  opened: string;
  closed: string | null;
  exit_reason: string | null;
  [k: string]: unknown;
}

export interface Order { id: string; symbol: string; side: string; qty: number; status: string; created: string; [k: string]: unknown }

export interface EquityPoint { ts: string; equity: number; cash: number; day_pnl: number; drawdown: number }

export interface StrategyStats {
  trades: number;
  realized: number;
  unrealized: number;
  open: number;
  win_rate: number | null;
  profit_factor: number | null;
  expectancy: number | null;
  weight: number;
}

export interface Bar { time: number; open: number; high: number; low: number; close: number; volume: number }
export interface BarMarker { time: number; side: "buy" | "sell"; price: number; strategy: string; reason?: string }
export interface BarsPayload { symbol: string; interval: string; bars: Bar[]; markers: BarMarker[]; stop: number | null; target: number | null }

export interface BacktestMetrics {
  n_trades: number;
  total_return: number;
  cagr: number;
  sharpe: number;
  sortino: number;
  max_drawdown: number;
  volatility: number;
  start: string;
  end: string;
  bars: number;
  win_rate: number;
  profit_factor: number;
  expectancy: number;
  avg_win: number;
  avg_loss: number;
  avg_hold_bars: number;
  avg_r: number;
  interest_earned?: number;
  interest_return?: number;
  total_return_ex_interest?: number;
  cash_yield_avg?: number;
  return_per_dd?: number | null;
}

/** One side of the benchmark comparison (bot, SPY buy and hold, 60/40), measured on the same dates. */
export interface BenchmarkStats {
  label?: string;
  total_return: number;
  cagr: number;
  sharpe: number;
  max_drawdown: number;
  return_per_dd: number | null;
  excess_return?: number;
  excess_cagr?: number;
}
export interface Benchmarks { bot: BenchmarkStats; spy?: BenchmarkStats; sixty_forty?: BenchmarkStats }

export interface Backtest {
  strategy: string;
  metrics: BacktestMetrics;
  params: Record<string, unknown>;
  config: { starting_cash: number; slippage: number; commission: number; profile: string; symbols: string[]; timeframe: string; cash_yield?: string };
  equity?: [string, number][];
  benchmarks?: Benchmarks;
  benchmark_equity?: { spy?: [string, number][]; sixty_forty?: [string, number][] };
  trades?: Record<string, unknown>[];
  monte_carlo?: { p5_dd: number; p50_dd: number; p95_dd: number; worst_dd: number; p5_final: number; p50_final: number; p95_final: number; n_trades: number; n_paths: number };
  walk_forward?: { test_start: string; test_end: string; oos_return: number }[];
  intraday?: { sessions: number; profitable_days: number; avg_day_pnl: number; worst_day: number; best_day: number; trades_per_day: number };
  note: string;
  ts: string;
}

export interface SegmentMetrics { ret: number | null; sharpe: number | null; calmar?: number | null; max_dd: number | null; trades: number; win_rate: number | null; profit_factor: number | null }
export interface OptimizeRow { params: Record<string, unknown>; is: SegmentMetrics | null; oos: SegmentMetrics | null; error?: string | null; rank?: number }
export interface OptimizeJob {
  id: string;
  key: string;
  mode: "quick" | "thorough";
  objective?: "sharpe" | "calmar";
  status: "loading" | "running" | "done" | "error" | "cancelled";
  created: string;
  finished: string | null;
  done: number;
  total: number;
  eta_s: number | null;
  elapsed_s: number;
  symbols: number;
  varied: string[];
  baseline: Record<string, unknown>;
  rows: OptimizeRow[];
  recommended: number | null;
  reason: string;
  split_date: string | null;
  period: [string, string] | null;
  notes: string[];
  error: string | null;
  workers: number;
}

export interface NewsItem { id: string; symbol: string; title: string; url: string; published: string; source: string; score: number; confidence: number; reason: string; scorer: string }
export interface WatchItem { symbol: string; rank: number; score: number; adv: number; atr_pct: number; momentum: number; rvol: number; updated: string }
export interface StockInPlay { symbol: string; score?: number; rvol?: number; gap?: number; price?: number; catalyst?: string; [k: string]: unknown }

export interface Forecast {
  symbol: string;
  garch: { horizon: number; realized_20d: number; daily_pct: number[]; annualized: number[]; method: string; persistence: number; ts: string } | null;
  fan: { days: number; last: number; n_paths: number; percentiles: Record<string, number[]>; prob_up: number; expected_move_pct: number; ts: string } | null;
  note: string;
}

export interface Settings {
  profile: Profile;
  profiles: Record<string, Profile>;
  allocations: Record<string, number>;
  mode: string;
  broker: string;
  sentiment_model: string;
  sentiment_scorer: string;
  daily_execution: string;
  data_provider: string;
  live_allowed: boolean;
}

export interface IntradayPayload {
  watchlist: { symbols?: string[]; items?: StockInPlay[]; session?: string };
  agents: Record<string, { trades_today: number; open: number; realized_today: number; unrealized: number; win_rate_today: number | null; day_blocked: boolean; weight: number; state: string }>;
  trades_today: Trade[];
  stream: { kind: string; symbols: string[]; last_update: string | null };
  tick_seconds: number;
  commission_per_share: number;
}

export interface RoadmapItem { id: string; title: string; text: string; done: boolean; line: number }
export interface RoadmapPhase { id: string; label: string; title: string; note: string; items: RoadmapItem[]; done: number; total: number }
export interface Roadmap {
  title: string;
  intro: string;
  criteria: string;
  footer: string;
  phases: RoadmapPhase[];
  done: number;
  total: number;
  next: { phase: string; id: string; title: string } | null;
  path: string;
}

export interface WatchdogCategory { distance: number; mu: number; sigma: number; z: number; p: number; threshold: number }
export interface WatchdogReport {
  key: string;
  status: "scored" | "idle" | "warming_up" | "no_baseline" | "error";
  level: "normal" | "watch" | "alert" | "critical" | "warming_up" | "idle";
  risk: number | null;
  anomaly?: number | null;
  reason: string;
  period?: string;
  events?: number;
  sensitivity?: number;
  sensitivity_factor?: number;
  matched?: boolean;
  categories?: Record<string, WatchdogCategory>;
  rare_tokens?: { token: string; count: number; rarity: number }[];
  model?: { sessions: number; clusters: number; unclustered: number; cluster_sizes: number[]; periods: [string, string] | null; trades_per_session: number; vocabulary: number };
  calibration?: { holdout: number; alert_rate: number | null; mean_risk: number | null; max_risk?: number };
  history?: { period: string; risk: number | null; events: number }[];
  session_unit?: "day" | "week";
  checked?: string;
}
export interface WatchdogAll { results: Record<string, WatchdogReport>; last_run: string | null; interval: number; auto_pause: boolean; levels: Record<string, number> }
