/**
 * Permission approval dialog (Phase F5b).
 *
 * Surfaces a ``permission_required`` SSE event as a Radix modal. The
 * agent has paused mid-turn on a destructive tool call (rm, chmod
 * 777, mcp__deploy__*, ...); the user reads the proposed command and
 * clicks **Approve** or **Deny**. Either click POSTs to ``/chat/resume``
 * which lets the LangGraph turn continue (or returns a denial
 * ToolMessage if rejected).
 *
 * Visual contract matches ``ConfirmDialog`` (Radix + shadcn idiom)
 * but with:
 *
 *   * a monospace command preview block,
 *   * an optional feedback textarea (recorded with the denial),
 *   * a cancel-aware busy state — both buttons disable while the
 *     resume request is in flight.
 */

import * as Dialog from "@radix-ui/react-dialog";
import { useEffect, useRef, useState } from "react";

import { cn } from "@/lib/utils";
import type { PermissionRequiredEventPayload } from "@/types/api";

interface PermissionDialogProps {
  pending: PermissionRequiredEventPayload | null;
  onResolve: (approve: boolean, feedback?: string) => void;
}

export function PermissionDialog({
  pending,
  onResolve,
}: PermissionDialogProps) {
  const [feedback, setFeedback] = useState("");
  const [busy, setBusy] = useState(false);
  const lastSeenIdRef = useRef<string | null>(null);

  // Reset feedback whenever a brand-new permission request lands. We key
  // on tool_call_id (or interrupt_id as fallback) so re-renders don't
  // wipe a half-typed feedback.
  useEffect(() => {
    if (!pending) return;
    const key = pending.tool_call_id ?? pending.interrupt_id ?? "_";
    if (lastSeenIdRef.current !== key) {
      lastSeenIdRef.current = key;
      setFeedback("");
      setBusy(false);
    }
  }, [pending]);

  const open = pending !== null;

  function decide(approve: boolean) {
    if (busy) return;
    setBusy(true);
    onResolve(approve, feedback.trim() || undefined);
    // Parent clears ``pending`` immediately; this component unmounts on
    // the next render, so we don't need to flip ``busy`` back.
  }

  const detail =
    pending?.detail ??
    (pending?.tool_name && pending.args
      ? `${pending.tool_name}(${JSON.stringify(pending.args)})`
      : "");

  return (
    <Dialog.Root
      open={open}
      onOpenChange={(o) => {
        // Esc / click-outside acts as a Deny so the agent unblocks.
        if (!o && pending) decide(false);
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-background/70 backdrop-blur-sm data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=closed]:animate-out data-[state=closed]:fade-out-0" />
        <Dialog.Content
          className={cn(
            "fixed left-1/2 top-1/2 z-50 w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 rounded-lg border border-border bg-card p-6 shadow-xl",
            "data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95",
            "data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=closed]:zoom-out-95",
          )}
          aria-describedby="permission-detail"
        >
          <Dialog.Title className="text-base font-semibold">
            Approve tool call?
          </Dialog.Title>
          <Dialog.Description className="mt-2 text-sm text-muted-foreground">
            {pending?.reason ??
              "The agent wants to run a tool that may have side effects."}
          </Dialog.Description>

          {pending && (
            <div
              id="permission-detail"
              className="mt-4 space-y-3 text-sm"
            >
              <div>
                <div className="text-xs uppercase tracking-wider text-muted-foreground">
                  tool
                </div>
                <div className="font-mono">{pending.tool_name}</div>
              </div>
              <div>
                <div className="text-xs uppercase tracking-wider text-muted-foreground">
                  detail
                </div>
                <pre className="mt-1 max-h-40 overflow-auto rounded-md border border-border bg-background/40 p-2 font-mono text-xs whitespace-pre-wrap break-words">
                  {detail}
                </pre>
              </div>
              <label className="block">
                <span className="text-xs uppercase tracking-wider text-muted-foreground">
                  feedback (optional)
                </span>
                <textarea
                  value={feedback}
                  onChange={(e) => setFeedback(e.target.value)}
                  rows={2}
                  placeholder="Recorded with a denial; ignored on approval."
                  disabled={busy}
                  className="mt-1 w-full resize-y rounded-md border border-border bg-background px-2 py-1.5 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
                />
              </label>
            </div>
          )}

          <div className="mt-6 flex justify-end gap-2">
            <button
              type="button"
              onClick={() => decide(false)}
              disabled={busy}
              className="rounded-md bg-destructive px-3 py-1.5 text-sm font-medium text-destructive-foreground transition hover:opacity-90 disabled:opacity-50"
            >
              Deny
            </button>
            <button
              type="button"
              onClick={() => decide(true)}
              disabled={busy}
              className="rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-primary-foreground transition hover:opacity-90 disabled:opacity-50"
            >
              {busy ? "…" : "Approve"}
            </button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
