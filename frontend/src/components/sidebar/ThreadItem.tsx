/**
 * One row in the threads sidebar (Phase F2; F3 polish).
 *
 * States:
 *   * normal   — clickable link to ``/c/:threadId``
 *   * active   — highlighted; matches the current URL ``:threadId``
 *   * hovered  — reveals Rename + Delete icon buttons
 *   * editing  — title swapped for an inline input; Enter saves
 *                via ``PATCH /threads/:id``, Esc cancels
 *   * deleting — opens a Radix ``ConfirmDialog`` (F3); on confirm
 *                calls ``DELETE /threads/:id`` and (if active) the
 *                Sidebar redirects to a fresh new-chat URL
 *
 * Keeping the row dumb about its own list position lets ``Sidebar``
 * own the bucketing logic; this component only receives a single
 * ``ThreadSummary`` and event callbacks.
 */

import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Pencil, Trash2 } from "lucide-react";

import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { cn } from "@/lib/utils";
import type { ThreadSummary } from "@/types/api";

interface ThreadItemProps {
  thread: ThreadSummary;
  active: boolean;
  onRename: (newTitle: string) => Promise<void> | void;
  onDelete: () => Promise<void> | void;
  /** F7: optional callback fired when the user clicks the row Link.
   *  Mobile drawer uses this to dismiss itself after picking a thread. */
  onNavigate?: () => void;
}

export function ThreadItem({
  thread,
  active,
  onRename,
  onDelete,
  onNavigate,
}: ThreadItemProps) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(thread.title);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  // Sync the draft when the underlying title changes (another tab
  // renamed it; React Query refetches; we'd otherwise overwrite).
  useEffect(() => {
    if (!editing) setDraft(thread.title);
  }, [thread.title, editing]);

  // Auto-focus the input when entering edit mode.
  useEffect(() => {
    if (editing) {
      inputRef.current?.focus();
      inputRef.current?.select();
    }
  }, [editing]);

  function startEdit(e: React.MouseEvent) {
    e.preventDefault();
    e.stopPropagation();
    setDraft(thread.title);
    setEditing(true);
  }

  async function commitRename(e?: FormEvent) {
    e?.preventDefault();
    const next = draft.trim();
    if (!next || next === thread.title) {
      setEditing(false);
      return;
    }
    try {
      await onRename(next);
    } finally {
      setEditing(false);
    }
  }

  function openDeleteConfirm(e: React.MouseEvent) {
    e.preventDefault();
    e.stopPropagation();
    setConfirmOpen(true);
  }

  return (
    <li
      className={cn(
        "group relative rounded-md transition-colors",
        active
          ? "bg-accent text-accent-foreground"
          : "hover:bg-accent/60",
      )}
    >
      {editing ? (
        <form
          onSubmit={commitRename}
          className="flex items-center gap-1 px-2 py-1.5"
        >
          <input
            ref={inputRef}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onBlur={() => commitRename()}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.preventDefault();
                setEditing(false);
              }
            }}
            className="w-full rounded border border-border bg-background px-1.5 py-0.5 text-sm outline-none focus:border-ring"
          />
        </form>
      ) : (
        <Link
          to={`/c/${thread.thread_id}`}
          aria-current={active ? "page" : undefined}
          onClick={() => onNavigate?.()}
          className="flex items-center justify-between px-2 py-1.5"
        >
          <span className="truncate text-sm">{thread.title}</span>
          <span className="ml-2 flex shrink-0 gap-0.5 opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100">
            <button
              type="button"
              onClick={startEdit}
              className="rounded p-1 text-muted-foreground hover:bg-accent hover:text-foreground"
              aria-label="Rename"
            >
              <Pencil className="size-3.5" />
            </button>
            <button
              type="button"
              onClick={openDeleteConfirm}
              className="rounded p-1 text-muted-foreground hover:bg-destructive/20 hover:text-destructive"
              aria-label="Delete"
            >
              <Trash2 className="size-3.5" />
            </button>
          </span>
        </Link>
      )}

      <ConfirmDialog
        open={confirmOpen}
        onOpenChange={setConfirmOpen}
        title={`Delete "${thread.title}"?`}
        description="This conversation will be permanently removed from the local checkpointer. This cannot be undone."
        confirmLabel="Delete"
        destructive
        onConfirm={onDelete}
      />
    </li>
  );
}
