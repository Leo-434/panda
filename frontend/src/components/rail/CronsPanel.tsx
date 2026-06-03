/**
 * CronsPanel — every registered cron job, polled every 10 s.
 *
 * Each row collapses to ``[cron-expr] prompt-preview``; expand to see
 * the full prompt + recurring/durable flags. Backend source:
 * ``GET /runtime/crons``.
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronRight, CalendarClock } from "lucide-react";

import { RailSection } from "@/components/rail/RailSection";
import { listCrons } from "@/api/runtime";
import { cn } from "@/lib/utils";
import type { CronJobRecord } from "@/types/api";

const POLL_MS = 10_000;


export function CronsPanel() {
  const q = useQuery({
    queryKey: ["crons"],
    queryFn: listCrons,
    refetchInterval: POLL_MS,
    refetchIntervalInBackground: false,
  });

  const crons = q.data?.crons ?? [];

  return (
    <RailSection title="Crons" count={crons.length} defaultOpen={true}>
      {q.isLoading && (
        <p className="px-3 py-2 text-xs text-muted-foreground">loading…</p>
      )}
      {q.isError && (
        <p className="px-3 py-2 text-xs text-destructive">
          failed to load /runtime/crons
        </p>
      )}
      {!q.isLoading && crons.length === 0 && (
        <p className="px-3 py-3 text-xs text-muted-foreground">
          No scheduled jobs. Ask the agent to{" "}
          <code className="rounded bg-muted px-1 py-0.5">schedule_cron</code>.
        </p>
      )}

      {crons.length > 0 && (
        <ul className="space-y-1 px-2 pb-3">
          {crons.map((job) => (
            <CronRow key={job.id} job={job} />
          ))}
        </ul>
      )}
    </RailSection>
  );
}


function CronRow({ job }: { job: CronJobRecord }) {
  const [expanded, setExpanded] = useState(false);
  return (
    <li className="rounded-md border border-border/60 bg-background/40">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-start gap-2 px-2 py-1.5 text-left"
      >
        <ChevronRight
          className={cn(
            "mt-0.5 size-3 shrink-0 text-muted-foreground transition-transform",
            expanded && "rotate-90",
          )}
          aria-hidden="true"
        />
        <CalendarClock
          className="mt-0.5 size-3 shrink-0 text-blue-500"
          aria-hidden="true"
        />
        <span className="min-w-0 flex-1">
          <span className="block truncate font-mono text-[11px] text-muted-foreground">
            {job.cron}
          </span>
          <span className="block truncate text-xs">{job.prompt}</span>
        </span>
      </button>
      {expanded && (
        <div className="space-y-1 border-t border-border/40 px-3 py-2 text-[11px]">
          <Row label="id">
            <code className="font-mono text-muted-foreground">{job.id}</code>
          </Row>
          <Row label="prompt">
            <span className="whitespace-pre-wrap break-words">{job.prompt}</span>
          </Row>
          <Row label="recurring">{job.recurring ? "yes" : "no (one-shot)"}</Row>
          <Row label="durable">{job.durable ? "yes (survives restart)" : "no"}</Row>
        </div>
      )}
    </li>
  );
}


function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[max-content_1fr] gap-x-2">
      <span className="text-[10px] uppercase tracking-wider text-muted-foreground">
        {label}
      </span>
      <span>{children}</span>
    </div>
  );
}
