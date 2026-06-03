/**
 * ``GET /teammates`` — used by the right rail's Teammates panel
 * (Phase F4).
 */

import { apiFetch } from "@/api/client";
import type { TeammatesResponse } from "@/types/api";

export function listTeammates(): Promise<TeammatesResponse> {
  return apiFetch<TeammatesResponse>("/teammates");
}
