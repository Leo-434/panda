/**
 * Threads sidebar (Phase F2).
 *
 * Layout:
 *
 *   ┌──────────────┐
 *   │ + New chat   │  ← top button
 *   ├──────────────┤
 *   │ Today        │
 *   │  · thread A  │  ← active row when /c/:threadId matches
 *   │  · thread B  │
 *   │ Yesterday    │
 *   │  · thread C  │
 *   │ …            │
 *   └──────────────┘
 *
 * Reads ``GET /threads`` via React Query (cached + invalidated after
 * each turn from ``useChatStream``). Rename / delete go through the
 * matching API helpers and either re-fetch or optimistically remove
 * the row.
 *
 * Phase F7 makes this responsive: the desktop layout keeps the inline
 * 256-px sidebar; on viewports below ``md`` the same Sidebar
 * component is rendered inside a Radix Sheet drawer. The optional
 * ``onAfterNavigate`` prop lets the drawer close itself when the
 * user picks a thread or starts a new chat.
 */

import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";

import { ThreadItem } from "@/components/sidebar/ThreadItem";
import { listThreads, deleteThread, renameThread } from "@/api/threads";
import { generateThreadId } from "@/lib/threadId";
import { BUCKET_LABELS, bucketThreadsByRecency, type ThreadBuckets }
  from "@/lib/timeBucket";
import type { ThreadSummary } from "@/types/api";

interface SidebarProps {
  activeThreadId: string | undefined;
  /** F7: notify the parent (MainLayout) that the user navigated, so the
   *  mobile drawer can dismiss itself. Desktop callers pass nothing. */
  onAfterNavigate?: () => void;
  /** F7: ``inline`` (default) renders an inline ``<aside>`` with a
   *  border + width; ``embedded`` drops the chrome so the same content
   *  fits inside a Sheet that supplies its own framing. */
  variant?: "inline" | "embedded";
}

export function Sidebar({
  activeThreadId,
  onAfterNavigate,
  variant = "inline",
}: SidebarProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const navigateAndNotify = (to: string) => {
    navigate(to);
    onAfterNavigate?.();
  };

  const threadsQuery = useQuery({
    queryKey: ["threads"],
    queryFn: listThreads,
    refetchOnWindowFocus: false,
  });

  const renameMutation = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) =>
      renameThread(id, title),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["threads"] });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => deleteThread(id),
    onSuccess: (_data, id) => {
      void queryClient.invalidateQueries({ queryKey: ["threads"] });
      // If the user just deleted the thread they were viewing, jump
      // to a fresh new chat so the URL doesn't 404 forever.
      if (id === activeThreadId) {
        navigate(`/c/${generateThreadId()}`, { replace: true });
        onAfterNavigate?.();
      }
    },
  });

  const buckets = bucketThreadsByRecency(threadsQuery.data?.threads ?? []);
  const isEmpty =
    !threadsQuery.isLoading &&
    threadsQuery.data &&
    threadsQuery.data.threads.length === 0;

  const wrapperClass =
    variant === "inline"
      ? "hidden md:flex w-64 shrink-0 flex-col border-r border-border bg-card text-card-foreground"
      : "flex h-full flex-col text-card-foreground";

  return (
    <aside className={wrapperClass} aria-label="Threads">
      <div className="shrink-0 p-3">
        <button
          type="button"
          onClick={() => navigateAndNotify(`/c/${generateThreadId()}`)}
          className="flex w-full items-center gap-2 rounded-md border border-border bg-background px-3 py-2 text-sm transition hover:bg-accent"
        >
          <Plus className="size-4" aria-hidden="true" />
          New chat
        </button>
      </div>

      <nav className="flex-1 overflow-y-auto px-2 pb-4" aria-label="Recent conversations">
        {threadsQuery.isLoading && (
          <p className="px-2 py-3 text-xs text-muted-foreground">loading…</p>
        )}
        {threadsQuery.isError && (
          <p className="px-2 py-3 text-xs text-destructive">
            failed to load threads
          </p>
        )}
        {isEmpty && (
          <p className="px-2 py-3 text-xs text-muted-foreground">
            No conversations yet — start one above.
          </p>
        )}

        {(Object.keys(buckets) as Array<keyof ThreadBuckets>).map((key) => {
          const items = buckets[key];
          if (items.length === 0) return null;
          return (
            <Bucket
              key={key}
              label={BUCKET_LABELS[key]}
              threads={items}
              activeThreadId={activeThreadId}
              onNavigate={onAfterNavigate}
              onRename={async (id, title) => {
                await renameMutation.mutateAsync({ id, title });
              }}
              onDelete={async (id) => {
                await deleteMutation.mutateAsync(id);
              }}
            />
          );
        })}
      </nav>

      {variant === "inline" && (
        <div className="shrink-0 border-t border-border px-3 py-2 text-[10px] uppercase tracking-wider text-muted-foreground">
          learn-agent · F2
        </div>
      )}
    </aside>
  );
}


interface BucketProps {
  label: string;
  threads: ThreadSummary[];
  activeThreadId: string | undefined;
  onNavigate?: () => void;
  onRename: (id: string, title: string) => Promise<void> | void;
  onDelete: (id: string) => Promise<void> | void;
}

function Bucket({
  label,
  threads,
  activeThreadId,
  onNavigate,
  onRename,
  onDelete,
}: BucketProps) {
  return (
    <div className="mt-3 first:mt-1">
      <div className="px-2 pb-1 text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
        {label}
      </div>
      <ul>
        {threads.map((t) => (
          <ThreadItem
            key={t.thread_id}
            thread={t}
            active={t.thread_id === activeThreadId}
            onNavigate={onNavigate}
            onRename={(title) => onRename(t.thread_id, title)}
            onDelete={() => onDelete(t.thread_id)}
          />
        ))}
      </ul>
    </div>
  );
}
