/**
 * Health indicator (Phase F6).
 *
 * Polls ``GET /healthz`` every 30 s and renders a green / red /
 * gray dot accordingly. Replaces the F1 dot, which was bound to
 * ``info.isError`` — that worked, but ``/info`` is much heavier
 * than ``/healthz`` (it touches the registry + checkpointer) and
 * we don't want to refetch it just to detect a backend bounce.
 *
 * Three states:
 *
 *   * **emerald** — last fetch succeeded
 *   * **red** — last fetch errored (network or 5xx)
 *   * **muted** — never fetched yet (initial load)
 */

import { useQuery } from "@tanstack/react-query";

import { fetchHealth } from "@/api/info";
import { cn } from "@/lib/utils";

const POLL_MS = 30_000;


export function HealthIndicator() {
  const q = useQuery({
    queryKey: ["healthz"],
    queryFn: fetchHealth,
    refetchInterval: POLL_MS,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
    retry: 1,
    // Treat the slow path as still-healthy from the user's POV;
    // only flip red when we have an actual error.
    staleTime: 0,
  });

  let label = "checking…";
  let color = "bg-muted-foreground/40";
  if (q.isSuccess) {
    label = "backend OK";
    color = "bg-emerald-500";
  } else if (q.isError) {
    label = "backend unreachable";
    color = "bg-destructive";
  }

  return (
    <span
      className={cn("inline-block size-2 rounded-full", color)}
      title={label}
      aria-label={label}
    />
  );
}
