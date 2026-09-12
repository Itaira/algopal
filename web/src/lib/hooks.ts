import { useApi } from "./api";
import type { AgentExplain, AgentStatus, StrategyDetail, StrategyStats } from "./types";
import { AGENT_LABEL } from "./format";

/** Strategy list with names, explanations-lite and weights. Changes rarely. */
export const useStrategies = () =>
  useApi<(Omit<StrategyDetail, "meta" | "explain" | "overlays" | "defaults" | "overrides" | "evidence_note"> & { summary: string })[]>("/strategies", { staleTime: 60_000 });

export const useAgentExplain = () => useApi<Record<string, AgentExplain>>("/explain/agents", { staleTime: Infinity });

export const useStats = () => useApi<Record<string, StrategyStats>>("/stats", { refetchInterval: 15_000 });

export const SUPPORT_AGENTS = ["manager", "scanner", "research", "forecast", "stream", "intraday_scanner"];

export function agentLabel(name: string, strategies?: { key: string; name: string }[]): string {
  return strategies?.find((s) => s.key === name)?.name ?? AGENT_LABEL[name] ?? name;
}

export function isFast(a: Pick<AgentStatus, "timeframe">) {
  return a.timeframe === "1m" || a.timeframe === "5m";
}
