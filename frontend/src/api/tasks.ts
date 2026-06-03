/**
 * ``/tasks*`` endpoints — used by the right rail's Tasks panel
 * (Phase F4).
 */

import { apiFetch } from "@/api/client";
import type { TaskRecord } from "@/types/api";

export function listTasks(): Promise<{ tasks: TaskRecord[] }> {
  return apiFetch("/tasks");
}

export function getTask(taskId: string): Promise<TaskRecord> {
  return apiFetch<TaskRecord>(`/tasks/${encodeURIComponent(taskId)}`);
}
