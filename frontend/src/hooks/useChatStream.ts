/**
 * Hook around ``streamChat`` / ``resumeChat`` for the chat composer.
 *
 * Exposes:
 *
 *   const { send, cancel, resume, isStreaming } = useChatStream(threadId);
 *
 * ``send(text)`` pushes a user message into the store, starts the
 * SSE stream, and forwards each event to the store's mutators. The
 * hook owns the abort controller for the lifetime of one turn —
 * ``cancel()`` aborts mid-stream and finalizes the items list.
 *
 * ``resume(approve, feedback?)`` (Phase F5b) is called from the
 * permission dialog after the user clicks Approve/Deny. It POSTs
 * the verdict to ``/chat/resume`` and re-enters the same SSE
 * handler chain so the rest of the turn streams normally.
 *
 * On the SSE ``end`` event we invalidate two React Query caches:
 *
 *   * ``["threads"]``           — so the sidebar (Phase F2) re-buckets
 *                                 with the new ``updated_at``, and a
 *                                 brand-new thread shows up at all.
 *   * ``["thread", threadId]``  — so any component reading the saved
 *                                 history (also F2's sidebar fetch)
 *                                 sees the new tail.
 */

import { useCallback } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { resumeChat, streamChat, type StreamChatHandlers } from "@/api/chat";
import { useChatStore } from "@/store/chat";

export function useChatStream(threadId: string | undefined) {
  const isStreaming = useChatStore((s) => s.isStreaming);
  const queryClient = useQueryClient();

  const buildHandlers = useCallback(
    (finishUp: () => void): StreamChatHandlers => ({
      onText: (payload) => useChatStore.getState().applyText(payload),
      onToolCall: (payload) =>
        useChatStore.getState().applyToolCall(payload),
      onToolResult: (payload) =>
        useChatStore.getState().applyToolResult(payload),
      onError: (payload) => useChatStore.getState().applyError(payload),
      onPermissionRequired: (payload) => {
        // The backend stream will end immediately after emitting this
        // event (the graph is paused). The dialog opens on the next
        // render and the user's verdict re-enters via ``resume``.
        useChatStore.getState().setPendingPermission(payload);
      },
      onEnd: finishUp,
      onTransportError: (err) => {
        useChatStore.getState().applyError({
          message:
            err instanceof Error
              ? `${err.name}: ${err.message}`
              : `transport: ${String(err)}`,
        });
        finishUp();
      },
    }),
    [],
  );

  const finalize = useCallback(() => {
    const s = useChatStore.getState();
    // Only flush ``streaming`` flags + clear streaming state when there
    // is NOT a pending permission request — otherwise the dialog needs
    // the AI bubble to stay marked streaming while we wait on the user.
    const paused = s.pendingPermission !== null;
    if (!paused) {
      s.applyEnd();
      s.setStreaming(false, null);
    }
    void queryClient.invalidateQueries({ queryKey: ["threads"] });
    if (threadId) {
      void queryClient.invalidateQueries({
        queryKey: ["thread", threadId],
      });
    }
  }, [queryClient, threadId]);

  const send = useCallback(
    (text: string) => {
      const trimmed = text.trim();
      if (!trimmed) return;
      const store = useChatStore.getState();
      if (store.isStreaming) return;

      store.pushUser(trimmed);

      const abort = streamChat(
        { message: trimmed, thread_id: threadId },
        buildHandlers(finalize),
      );

      useChatStore.getState().setStreaming(true, abort);
    },
    [threadId, buildHandlers, finalize],
  );

  const cancel = useCallback(() => {
    const s = useChatStore.getState();
    if (s.abort) s.abort();
    s.applyEnd();
    s.setStreaming(false, null);
    // If the user cancels while a permission dialog was open, drop
    // it — the resume cannot land on an aborted thread.
    s.setPendingPermission(null);
  }, []);

  const resume = useCallback(
    (approve: boolean, feedback?: string) => {
      const s = useChatStore.getState();
      // Clear the pending dialog up-front so the UI can dismiss
      // independent of what /chat/resume does.
      s.setPendingPermission(null);
      // Streaming flag stays true (it already is, from the original
      // send) — the resume continues the same turn.
      const abort = resumeChat(
        { approve, feedback, thread_id: threadId },
        buildHandlers(finalize),
      );
      useChatStore.getState().setStreaming(true, abort);
    },
    [threadId, buildHandlers, finalize],
  );

  return { send, cancel, resume, isStreaming };
}
