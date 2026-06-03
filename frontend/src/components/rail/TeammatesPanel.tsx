/**
 * Teammates panel + pending protocol subsection (Phase F4; F5a wired).
 *
 * Polls ``GET /teammates`` every 5 s. The response carries:
 *
 *   * ``teammates`` — running ``TeammateRuntime`` records
 *   * ``pending_protocol`` — open ``shutdown`` / ``plan_approval``
 *     requests in the ``ProtocolRegistry``
 *
 * Plan-approval entries are now actionable: clicking Approve/Reject
 * fires ``POST /protocol/{rid}/review`` (Phase F5a backend) and
 * invalidates the ``["teammates"]`` cache so the row disappears on
 * the next poll. A small inline feedback textarea lets the user
 * leave a reason on rejection (matches the lead's
 * ``review_plan`` tool's ``feedback`` argument).
 *
 * F5b will add the *destructive-tool-call* HITL flow (a different
 * code path through SSE + ``interrupt()``).
 */

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  ArrowRight,
  ChevronRight,
  Clock,
  Hourglass,
  User,
} from "lucide-react";

import { RailSection } from "@/components/rail/RailSection";
import { listTeammates } from "@/api/teammates";
import { reviewPlan } from "@/api/protocol";
import { cn } from "@/lib/utils";
import type { PendingProtocol, TeammateRecord } from "@/types/api";

const POLL_MS = 5_000;


export function TeammatesPanel() {
  const q = useQuery({
    queryKey: ["teammates"],
    queryFn: listTeammates,
    refetchInterval: POLL_MS,
    refetchIntervalInBackground: false,
  });

  const teammates = q.data?.teammates ?? [];
  const pending = q.data?.pending_protocol ?? [];
  const totalCount = teammates.length;

  return (
    <RailSection
      title="Teammates"
      count={totalCount}
      countTone={pending.length > 0 ? "warn" : "default"}
      defaultOpen={true}
    >
      {q.isLoading && (
        <p className="px-3 py-2 text-xs text-muted-foreground">loading…</p>
      )}
      {q.isError && (
        <p className="px-3 py-2 text-xs text-destructive">
          failed to load /teammates
        </p>
      )}

      {/* ---- teammates ---- */}
      {!q.isLoading && teammates.length === 0 && (
        <p className="px-3 py-3 text-xs text-muted-foreground">
          No teammates running. Ask the agent to{" "}
          <code className="rounded bg-muted px-1 py-0.5">spawn_teammate</code>.
        </p>
      )}

      {teammates.length > 0 && (
        <ul className="space-y-1 px-2 pb-3">
          {teammates.map((t) => (
            <TeammateRow key={t.name} teammate={t} />
          ))}
        </ul>
      )}

      {/* ---- pending protocol ---- */}
      {pending.length > 0 && (
        <div className="border-t border-border">
          <div className="flex items-center justify-between px-3 py-2">
            <h3 className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
              Pending Protocol
            </h3>
            <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] font-medium text-amber-600 dark:text-amber-400">
              {pending.length}
            </span>
          </div>
          <ul className="space-y-1 px-2 pb-3">
            {pending.map((p) => (
              <PendingRow key={p.request_id} pending={p} />
            ))}
          </ul>
        </div>
      )}
    </RailSection>
  );
}


function TeammateRow({ teammate }: { teammate: TeammateRecord }) {
  const [expanded, setExpanded] = useState(false);

  return (
    <li className="rounded-md border border-border/60 bg-background/40">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center gap-2 px-2 py-1.5 text-left"
      >
        <ChevronRight
          className={cn(
            "size-3 shrink-0 text-muted-foreground transition-transform",
            expanded && "rotate-90",
          )}
        />
        <span
          className={cn(
            "size-2 shrink-0 rounded-full",
            teammate.alive
              ? teammate.waiting_plan_request_id
                ? "bg-amber-500"
                : "bg-emerald-500"
              : "bg-muted-foreground/50",
          )}
          aria-hidden
        />
        <span className="flex-1 truncate">
          <span className="text-xs font-medium">{teammate.name}</span>
          <span className="ml-2 text-[10px] text-muted-foreground">
            {teammate.role}
          </span>
        </span>
        {teammate.waiting_plan_request_id && (
          <span
            className="shrink-0 rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] text-amber-600 dark:text-amber-400"
            title={`awaiting plan ${teammate.waiting_plan_request_id}`}
          >
            <Hourglass className="-mt-0.5 mr-1 inline size-3" />
            plan
          </span>
        )}
      </button>

      {expanded && (
        <div className="space-y-1 border-t border-border/40 px-3 py-2 text-[11px]">
          <Row label="state">
            {teammate.alive
              ? teammate.stop_requested
                ? "stopping"
                : "alive"
              : "exited"}
          </Row>
          <Row label="uptime">{formatDuration(teammate.uptime_seconds)}</Row>
          {teammate.waiting_plan_request_id && (
            <Row label="awaiting">
              <code className="font-mono text-muted-foreground">
                {teammate.waiting_plan_request_id}
              </code>
            </Row>
          )}
        </div>
      )}
    </li>
  );
}


function PendingRow({ pending }: { pending: PendingProtocol }) {
  const [expanded, setExpanded] = useState(false);
  const [feedback, setFeedback] = useState("");
  const queryClient = useQueryClient();

  const mutation = useMutation({
    mutationFn: ({ approve }: { approve: boolean }) =>
      reviewPlan(pending.request_id, {
        approve,
        feedback: feedback.trim() || undefined,
      }),
    onSuccess: () => {
      // Refresh the polling caches so the row disappears.
      void queryClient.invalidateQueries({ queryKey: ["teammates"] });
      void queryClient.invalidateQueries({ queryKey: ["protocol"] });
    },
  });

  const isPlanApproval = pending.type === "plan_approval";
  const reviewable = isPlanApproval && pending.status === "pending";

  return (
    <li className="rounded-md border border-amber-500/30 bg-amber-500/5">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center gap-2 px-2 py-1.5 text-left"
      >
        <ChevronRight
          className={cn(
            "size-3 shrink-0 text-muted-foreground transition-transform",
            expanded && "rotate-90",
          )}
        />
        <AlertCircle className="size-3 shrink-0 text-amber-500" />
        <span className="flex-1 truncate text-[11px]">
          <span className="font-mono text-muted-foreground">
            {pending.request_id}
          </span>
          <span className="ml-2 rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] text-amber-600 dark:text-amber-400">
            {pending.type}
          </span>
        </span>
      </button>

      {expanded && (
        <div className="space-y-2 border-t border-amber-500/20 px-3 py-2 text-[11px]">
          <Row label="from">
            <span className="inline-flex items-center gap-1">
              <User className="size-3 text-muted-foreground" />
              <span>{pending.sender}</span>
              <ArrowRight className="size-3 text-muted-foreground" />
              <span>{pending.target}</span>
            </span>
          </Row>
          {pending.payload_preview && (
            <Row label={isPlanApproval ? "plan" : "payload"}>
              <span className="block whitespace-pre-wrap rounded bg-background/40 p-2 text-[11px]">
                {pending.payload_preview}
              </span>
            </Row>
          )}
          <Row label="opened">
            <span className="inline-flex items-center gap-1">
              <Clock className="size-3 text-muted-foreground" />
              {formatRelative(pending.created_at)}
            </span>
          </Row>

          {reviewable && (
            <div className="mt-2 space-y-2">
              <textarea
                value={feedback}
                onChange={(e) => setFeedback(e.target.value)}
                placeholder="Optional feedback to send back to the teammate…"
                rows={2}
                className="block w-full resize-none rounded border border-border bg-background px-2 py-1 text-[11px] outline-none focus:border-ring"
                disabled={mutation.isPending}
              />
              {mutation.isError && (
                <p className="text-[10px] text-destructive">
                  Review failed: {String(mutation.error)}
                </p>
              )}
              <div className="flex items-center justify-end gap-2">
                <button
                  type="button"
                  onClick={() => mutation.mutate({ approve: false })}
                  disabled={mutation.isPending}
                  className="rounded border border-border bg-background px-2 py-1 text-[10px] hover:bg-accent disabled:opacity-50"
                >
                  {mutation.isPending ? "…" : "Reject"}
                </button>
                <button
                  type="button"
                  onClick={() => mutation.mutate({ approve: true })}
                  disabled={mutation.isPending}
                  className="rounded bg-primary px-2 py-1 text-[10px] font-medium text-primary-foreground hover:opacity-90 disabled:opacity-50"
                >
                  {mutation.isPending ? "…" : "Approve"}
                </button>
              </div>
            </div>
          )}

          {!reviewable && pending.type === "shutdown" && (
            <p className="mt-2 text-[10px] italic text-muted-foreground">
              Shutdown is auto-acknowledged by the teammate runtime.
            </p>
          )}
        </div>
      )}
    </li>
  );
}


function Row({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="grid grid-cols-[max-content_1fr] gap-x-2">
      <span className="text-[10px] uppercase tracking-wider text-muted-foreground">
        {label}
      </span>
      <span>{children}</span>
    </div>
  );
}


// --- helpers ----------------------------------------------------------------


function formatDuration(seconds: number): string {
  if (seconds < 60) return `${Math.floor(seconds)}s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m`;
  return `${Math.floor(seconds / 3600)}h ${Math.floor((seconds % 3600) / 60)}m`;
}


function formatRelative(ts: number): string {
  const ageS = Date.now() / 1000 - ts;
  if (ageS < 60) return `${Math.floor(ageS)}s ago`;
  if (ageS < 3600) return `${Math.floor(ageS / 60)}m ago`;
  if (ageS < 86400) return `${Math.floor(ageS / 3600)}h ago`;
  return `${Math.floor(ageS / 86400)}d ago`;
}
