/**
 * ``/protocol*`` endpoints (Phase F5a backend).
 *
 * Used by the F4 right-rail's Pending Protocol section to approve
 * or reject teammate plan submissions directly, without going
 * through the lead agent's ``review_plan`` tool.
 */

import { apiFetch } from "@/api/client";
import type { PendingProtocol } from "@/types/api";

export interface ReviewBody {
  approve: boolean;
  feedback?: string;
}

export function listPendingProtocol(): Promise<{ pending: PendingProtocol[] }> {
  return apiFetch("/protocol");
}

export function reviewPlan(
  requestId: string,
  body: ReviewBody,
): Promise<PendingProtocol> {
  return apiFetch<PendingProtocol>(
    `/protocol/${encodeURIComponent(requestId)}/review`,
    {
      method: "POST",
      body: JSON.stringify(body),
    },
  );
}
