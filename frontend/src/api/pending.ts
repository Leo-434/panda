/**
 * ``/pending`` polling + ``/agent/tick`` POST.
 *
 * The pair powers the idle-drain mechanism that surfaces cron-fired,
 * background-task, and teammate-inbox messages as proper AI replies
 * even when the user isn't typing. ``useAgentTick`` polls
 * ``getPending`` every 5 s; when ``has_pending`` flips true and no
 * chat turn is in flight, it fires ``tickAgent`` which streams a
 * regular SSE response (text / tool_call / ... / end) into the same
 * chat store.
 */

import { apiFetch } from "@/api/client";
import { streamSse, type StreamHandlers } from "@/api/sse";
import type { PendingCounts, TickRequest } from "@/types/api";

export function getPending(): Promise<PendingCounts> {
  return apiFetch<PendingCounts>("/pending");
}

export function tickAgent(
  body: TickRequest,
  handlers: StreamHandlers,
): () => void {
  return streamSse("/agent/tick", body, handlers);
}
