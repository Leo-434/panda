/**
 * ``useAgentTick`` — the idle-drain hook.
 *
 * Polls ``GET /pending`` every 5 s. When something is queued AND no
 * chat turn is in flight AND no permission dialog is open, fires
 * ``POST /agent/tick`` and pipes the resulting SSE events into the
 * same chat store the regular chat stream uses. From the user's
 * perspective, a new AI bubble appears in the conversation when a
 * cron fires or a teammate sends a reply, without them having to
 * type anything.
 *
 * Single-tenant caveat: ``thread_id`` is whatever the user is
 * currently viewing. Cron / inbox queues are process-wide, so a
 * cron registered against a different thread still surfaces here.
 * In practice that's fine — the user usually views the thread they
 * scheduled the cron from.
 */

import { useCallback, useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { getPending, tickAgent } from "@/api/pending";
import { shouldTick } from "@/lib/agentTick";
import { useChatStore } from "@/store/chat";

const POLL_MS = 5_000;


export function useAgentTick(threadId: string | undefined) {
  const queryClient = useQueryClient();

  const { data } = useQuery({
    queryKey: ["pending"],
    queryFn: getPending,
    refetchInterval: POLL_MS,
    refetchIntervalInBackground: false,
  });

  const isStreaming = useChatStore((s) => s.isStreaming);
  const pendingPermission = useChatStore((s) => s.pendingPermission);

  // Same finalize / handler-builder shape as ``useChatStream`` so the
  // events land in identical state and the dialog/store invariants
  // are honored. Inlined here rather than imported from useChatStream
  // because that hook's closure captures its own ``send`` lifecycle.
  const finalize = useCallback(() => {
    const s = useChatStore.getState();
    const paused = s.pendingPermission !== null;
    if (!paused) {
      s.applyEnd();
      s.setStreaming(false, null);
    }
    void queryClient.invalidateQueries({ queryKey: ["threads"] });
    void queryClient.invalidateQueries({ queryKey: ["pending"] });
    if (threadId) {
      void queryClient.invalidateQueries({ queryKey: ["thread", threadId] });
    }
  }, [queryClient, threadId]);

  const fireTick = useCallback(() => {
    const abort = tickAgent(
      { thread_id: threadId },
      {
        onText: (payload) => useChatStore.getState().applyText(payload),
        onToolCall: (payload) =>
          useChatStore.getState().applyToolCall(payload),
        onToolResult: (payload) =>
          useChatStore.getState().applyToolResult(payload),
        onError: (payload) => useChatStore.getState().applyError(payload),
        onPermissionRequired: (payload) =>
          useChatStore.getState().setPendingPermission(payload),
        onEnd: finalize,
        onTransportError: (err) => {
          useChatStore.getState().applyError({
            message:
              err instanceof Error
                ? `${err.name}: ${err.message}`
                : `transport: ${String(err)}`,
          });
          finalize();
        },
      },
    );
    useChatStore.getState().setStreaming(true, abort);
  }, [finalize, threadId]);

  useEffect(() => {
    if (
      !shouldTick({
        hasPending: Boolean(data?.has_pending),
        isStreaming,
        hasPendingPermission: pendingPermission !== null,
      })
    ) {
      return;
    }
    fireTick();
    // We deliberately don't include ``fireTick`` in the deps — it's
    // already memoized on its own deps, and adding it can cause
    // double-fire when a poll lands at the same moment a streaming
    // state flips.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data?.has_pending, isStreaming, pendingPermission]);
}
