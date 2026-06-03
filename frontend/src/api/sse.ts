/**
 * Shared SSE driver for ``POST /chat``, ``POST /chat/resume``, and
 * ``POST /agent/tick``.
 *
 * The browser's native ``EventSource`` only supports GET, but all three
 * agent endpoints are POST (the body carries either a user message,
 * a permission verdict, or a thread id). We use
 * ``@microsoft/fetch-event-source`` — the canonical "POST + SSE"
 * helper — so each call streams a 200 ``text/event-stream`` response
 * frame-by-frame.
 *
 * The three callers all consume the **same** SSE event grammar
 * (text / tool_call / tool_result / permission_required / error / end),
 * so they share both the dispatch switch and the abort-on-cancel
 * lifecycle. Splitting this out of ``api/chat.ts`` keeps the wrappers
 * 1-line thin and means a new event type only changes one switch.
 */

import { fetchEventSource } from "@microsoft/fetch-event-source";

import type {
  StreamEventKind,
  StreamEventPayload,
  TextEventPayload,
  ToolCallEventPayload,
  ToolResultEventPayload,
  ErrorEventPayload,
  PermissionRequiredEventPayload,
} from "@/types/api";

export interface StreamHandlers {
  onText?: (payload: TextEventPayload) => void;
  onToolCall?: (payload: ToolCallEventPayload) => void;
  onToolResult?: (payload: ToolResultEventPayload) => void;
  onError?: (payload: ErrorEventPayload) => void;
  /** F5b: a destructive tool call needs HITL approval. */
  onPermissionRequired?: (payload: PermissionRequiredEventPayload) => void;
  /** Fires once when the server emits ``event: end``. */
  onEnd?: () => void;
  /** Network-level errors (lost connection, 5xx, etc.). */
  onTransportError?: (err: unknown) => void;
}

/**
 * POST ``url`` with ``body`` and dispatch every SSE event to ``handlers``.
 * Returns an abort function the caller can use to cancel the stream.
 */
export function streamSse(
  url: string,
  body: unknown,
  handlers: StreamHandlers,
): () => void {
  const ctrl = new AbortController();

  void fetchEventSource(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: ctrl.signal,
    openWhenHidden: true,
    onmessage(ev) {
      const kind = ev.event as StreamEventKind;
      let payload: StreamEventPayload = {};
      try {
        payload = ev.data ? JSON.parse(ev.data) : {};
      } catch {
        // Non-JSON data — keep payload empty and let the handler decide.
      }
      switch (kind) {
        case "text":
          handlers.onText?.(payload as TextEventPayload);
          break;
        case "tool_call":
          handlers.onToolCall?.(payload as ToolCallEventPayload);
          break;
        case "tool_result":
          handlers.onToolResult?.(payload as ToolResultEventPayload);
          break;
        case "error":
          handlers.onError?.(payload as ErrorEventPayload);
          break;
        case "permission_required":
          handlers.onPermissionRequired?.(
            payload as PermissionRequiredEventPayload,
          );
          break;
        case "end":
          handlers.onEnd?.();
          break;
        default:
          // Unknown event kind: ignore. Forward-compatible with new
          // backend events.
          break;
      }
    },
    onerror(err) {
      handlers.onTransportError?.(err);
      // Returning nothing makes the lib retry. We don't want auto-
      // reconnect for chat — if the backend died mid-stream, a
      // resume would replay the user's message. Throw to abort.
      throw err;
    },
  }).catch((err: unknown) => {
    const isAbort =
      err instanceof DOMException && err.name === "AbortError";
    if (!isAbort) handlers.onTransportError?.(err);
  });

  return () => ctrl.abort();
}
