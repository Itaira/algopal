import { useApi } from "./api";
import type { AgentExplain, AgentStatus, Benchmarks, StrategyDetail, StrategyStats } from "./types";
import { AGENT_LABEL } from "./format";

/** Strategy list with names, explanations-lite and weights. Changes rarely. */
export const useStrategies = () =>
  useApi<(Omit<StrategyDetail, "meta" | "explain" | "overlays" | "defaults" | "overrides" | "evidence_note"> & { summary: string })[]>("/strategies", { staleTime: 60_000 });

export const useAgentExplain = () => useApi<Record<string, AgentExplain>>("/explain/agents", { staleTime: Infinity });

export const useStats = () => useApi<Record<string, StrategyStats>>("/stats", { refetchInterval: 15_000 });

export const SUPPORT_AGENTS = ["manager", "watchdog", "scanner", "research", "forecast", "stream", "intraday_scanner"];

export function agentLabel(name: string, strategies?: { key: string; name: string }[]): string {
  return strategies?.find((s) => s.key === name)?.name ?? AGENT_LABEL[name] ?? name;
}

export function isFast(a: Pick<AgentStatus, "timeframe">) {
  return a.timeframe === "1m" || a.timeframe === "5m";
}

/** Latest backtest per strategy without the heavy curves; `spark` is a 48-point equity sparkline. */
export type BacktestSummary = { strategy: string; metrics: { total_return: number; sharpe: number; max_drawdown: number; n_trades: number; win_rate: number; profit_factor: number; cagr: number; avg_r: number; start: string; end: string; interest_earned?: number; return_per_dd?: number | null }; config: { timeframe: string }; benchmarks?: Benchmarks; spark: number[]; ts: string };
export const useBacktestSummary = () => useApi<BacktestSummary[]>("/backtests?summary=true", { staleTime: 120_000 });
