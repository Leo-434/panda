/**
 * ``/threads*`` endpoints (Phase 9.5 backend).
 *
 * Used by Phase F2's sidebar (list / select / rename / delete) and
 * Phase F1's chat panel (load history when ``/c/:threadId``).
 */

import { apiFetch } from "@/api/client";
import type { ThreadDetail, ThreadSummary } from "@/types/api";

export function listThreads(): Promise<{ threads: ThreadSummary[] }> {
  return apiFetch("/threads");
}

export function getThread(threadId: string): Promise<ThreadDetail> {
  return apiFetch<ThreadDetail>(`/threads/${encodeURIComponent(threadId)}`);
}

export function deleteThread(
  threadId: string,
): Promise<{ deleted: boolean; thread_id: string }> {
  return apiFetch(`/threads/${encodeURIComponent(threadId)}`, {
    method: "DELETE",
  });
}

export function renameThread(
  threadId: string,
  title: string,
): Promise<ThreadSummary> {
  return apiFetch<ThreadSummary>(
    `/threads/${encodeURIComponent(threadId)}`,
    {
      method: "PATCH",
      body: JSON.stringify({ title }),
    },
  );
}
