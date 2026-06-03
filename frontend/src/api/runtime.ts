/**
 * Read-only runtime state APIs powering the right rail's
 * Crons / Skills / MCP panels.
 *
 * All three return JSON; polling cadences are the consumer's
 * responsibility (CronsPanel: 10 s, SkillsPanel: refetch on focus,
 * McpToolsPanel: 30 s).
 */

import { apiFetch } from "@/api/client";
import type {
  CronListResponse,
  McpListResponse,
  SkillListResponse,
} from "@/types/api";

export function listCrons(): Promise<CronListResponse> {
  return apiFetch<CronListResponse>("/runtime/crons");
}

export function listSkills(): Promise<SkillListResponse> {
  return apiFetch<SkillListResponse>("/runtime/skills");
}

export function listMcpServers(): Promise<McpListResponse> {
  return apiFetch<McpListResponse>("/runtime/mcp");
}
