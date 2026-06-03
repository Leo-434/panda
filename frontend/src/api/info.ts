/**
 * ``GET /healthz`` and ``GET /info``.
 */

import { apiFetch } from "@/api/client";
import type { AgentInfo, HealthResponse } from "@/types/api";

export function fetchHealth(): Promise<HealthResponse> {
  return apiFetch<HealthResponse>("/healthz", { timeoutMs: 5_000 });
}

export function fetchInfo(): Promise<AgentInfo> {
  return apiFetch<AgentInfo>("/info");
}
