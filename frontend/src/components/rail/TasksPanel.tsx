/**
 * Tasks panel (Phase F4 right-rail section).
 *
 * Polls ``GET /tasks`` every 5 s via React Query. We deliberately
 * don't show a loading spinner on every poll — only on the very
 * first fetch — so the panel doesn't flicker once a second.
 *
 * Tasks are grouped into four sections, in this order:
 *
 *   1. **In progress** — ``status === "in_progress"``
 *   2. **Ready** — ``pending`` *and* ``can_start === true``
 *   3. **Blocked** — ``pending`` *and* ``can_start === false`` (has
 *      unmet ``blockedBy``)
 *   4. **Completed** — ``status === "completed"``
 *
 * Within each group we keep the backend's order (descending by id,
 * so newest first). Each row collapses to show the description,
 * owner, blockedBy, and worktree path when expanded.
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ChevronRight,
  Circle,
  Loader2,
  CheckCircle2,
  Lock,
} from "lucide-react";

import { RailSection } from "@/components/rail/RailSection";
import { listTasks } from "@/api/tasks";
import { cn } from "@/lib/utils";
import type { TaskRecord } from "@/types/api";

const POLL_MS = 5_000;


export function TasksPanel() {
  const q = useQuery({
    queryKey: ["tasks"],
    queryFn: listTasks,
    refetchInterval: POLL_MS,
    refetchIntervalInBackground: false,
  });

  const tasks = q.data?.tasks ?? [];
  const groups = groupTasks(tasks);
  const total = tasks.length;

  return (
    <RailSection title="Tasks" count={total} defaultOpen={true}>
      {q.isLoading && (
        <p className="px-3 py-2 text-xs text-muted-foreground">loading…</p>
      )}
      {q.isError && (
        <p className="px-3 py-2 text-xs text-destructive">
          failed to load /tasks
        </p>
      )}

      {!q.isLoading && total === 0 && (
        <p className="px-3 py-3 text-xs text-muted-foreground">
          No tasks yet. Ask the agent to{" "}
          <code className="rounded bg-muted px-1 py-0.5">create_task</code>.
        </p>
      )}

      <div className="space-y-3 px-2 pb-3">
        <Group label="In progress" tasks={groups.inProgress} />
        <Group label="Ready" tasks={groups.ready} />
        <Group label="Blocked" tasks={groups.blocked} />
        <Group label="Completed" tasks={groups.completed} />
      </div>
    </RailSection>
  );
}


function Group({ label, tasks }: { label: string; tasks: TaskRecord[] }) {
  if (tasks.length === 0) return null;
  return (
    <div>
      <div className="px-2 pb-1 text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
        {label}
      </div>
      <ul className="space-y-1">
        {tasks.map((t) => (
          <TaskRow key={t.id} task={t} />
        ))}
      </ul>
    </div>
  );
}


function TaskRow({ task }: { task: TaskRecord }) {
  const [expanded, setExpanded] = useState(false);

  const blockedDimmed = task.status === "pending" && !task.can_start;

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
        />
        <StatusIcon task={task} />
        <span
          className={cn(
            "flex-1 truncate text-xs",
            blockedDimmed && "text-muted-foreground",
            task.status === "completed" &&
              "text-muted-foreground line-through decoration-muted-foreground/40",
          )}
        >
          {task.subject}
        </span>
        {task.owner && (
          <span className="shrink-0 rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {task.owner}
          </span>
        )}
      </button>

      {expanded && (
        <div className="space-y-2 border-t border-border/40 px-3 py-2 text-[11px]">
          <Row label="id">
            <code className="font-mono text-muted-foreground">{task.id}</code>
          </Row>
          {task.description && (
            <Row label="description">
              <span className="whitespace-pre-wrap break-words">
                {task.description}
              </span>
            </Row>
          )}
          {task.blockedBy.length > 0 && (
            <Row label="blocked by">
              <span className="font-mono text-muted-foreground">
                {task.blockedBy.join(", ")}
              </span>
            </Row>
          )}
          {task.worktree && (
            <Row label="worktree">
              <span className="font-mono text-muted-foreground">
                {task.worktree}
              </span>
            </Row>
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


function StatusIcon({ task }: { task: TaskRecord }) {
  if (task.status === "in_progress") {
    return (
      <Loader2
        className="mt-0.5 size-3 shrink-0 animate-spin text-blue-500"
        aria-label="in progress"
      />
    );
  }
  if (task.status === "completed") {
    return (
      <CheckCircle2
        className="mt-0.5 size-3 shrink-0 text-emerald-500"
        aria-label="completed"
      />
    );
  }
  // pending
  if (!task.can_start) {
    return (
      <Lock
        className="mt-0.5 size-3 shrink-0 text-muted-foreground"
        aria-label="blocked"
      />
    );
  }
  return (
    <Circle
      className="mt-0.5 size-3 shrink-0 text-muted-foreground"
      aria-label="ready"
    />
  );
}


// --- helpers ----------------------------------------------------------------

interface TaskGroups {
  inProgress: TaskRecord[];
  ready: TaskRecord[];
  blocked: TaskRecord[];
  completed: TaskRecord[];
}


function groupTasks(tasks: TaskRecord[]): TaskGroups {
  const out: TaskGroups = {
    inProgress: [],
    ready: [],
    blocked: [],
    completed: [],
  };
  for (const t of tasks) {
    if (t.status === "in_progress") out.inProgress.push(t);
    else if (t.status === "completed") out.completed.push(t);
    else if (t.can_start) out.ready.push(t);
    else out.blocked.push(t);
  }
  return out;
}
