/**
 * Turn-item state model.
 *
 * The chat panel renders a flat list of "items" — user messages, AI
 * text bubbles, and tool call/result cards — that map onto the SSE
 * events from ``POST /chat`` and to the historical messages we load
 * from ``GET /threads/{id}``.
 *
 * Why a flat list (not a nested "turn" structure)? Because LangGraph
 * may interleave AI text and tool calls within one turn:
 *
 *     ai-text "Let me check that"
 *     tool_call { bash, ls src/ }
 *     tool_result { file1.ts\nfile2.ts }
 *     ai-text "Found 2 files."
 *
 * A flat list with stable per-item ids renders that interleave
 * correctly without juggling nested arrays. Each event-applier below
 * is a *pure* function: ``(prev, payload) → next`` so the store
 * stays a thin holder and tests can exercise the logic directly.
 */

import type {
  ChatMessage,
  ErrorEventPayload,
  TextEventPayload,
  ToolCallEventPayload,
  ToolResultEventPayload,
} from "@/types/api";

// --- types ------------------------------------------------------------------

export type TurnItem =
  | UserItem
  | AiTextItem
  | ToolItem
  | ErrorItem;

export interface UserItem {
  id: string;
  kind: "user";
  content: string;
}

export interface AiTextItem {
  id: string;
  kind: "ai-text";
  content: string;
  /** True while the stream is still appending to this item. */
  streaming: boolean;
}

export interface ToolItem {
  id: string;
  kind: "tool";
  toolCallId: string | null;
  name: string;
  args: Record<string, unknown>;
  /** ``null`` while still pending. */
  result: string | null;
  status: "pending" | "done" | "error";
}

export interface ErrorItem {
  id: string;
  kind: "error";
  message: string;
}


// --- id helper --------------------------------------------------------------

let _idCounter = 0;
export function newItemId(prefix: string = "item"): string {
  // We intentionally don't use crypto.randomUUID — these ids are
  // ephemeral (Zustand only) and a counter is easier to debug.
  _idCounter += 1;
  return `${prefix}_${_idCounter.toString(36)}_${Date.now().toString(36)}`;
}


// --- event appliers ---------------------------------------------------------


/**
 * Append a user message at the end. Returns the new list and the new
 * item's id (so the caller can also start an empty AI item that
 * follows it).
 */
export function applyUserMessage(
  prev: TurnItem[],
  content: string,
): { items: TurnItem[]; id: string } {
  const id = newItemId("user");
  return { items: [...prev, { id, kind: "user", content }], id };
}


/**
 * Append a text chunk to the *most recent* streaming AI text item, OR
 * start a new one if the previous tail wasn't a streaming AI text
 * item (e.g. it was a tool card).
 *
 * Returns the new list. We tolerate empty chunks (some providers
 * emit them) by no-op'ing.
 */
export function applyText(
  prev: TurnItem[],
  payload: TextEventPayload,
): TurnItem[] {
  const chunk = payload.text ?? "";
  if (!chunk) return prev;

  const tail = prev[prev.length - 1];
  if (tail && tail.kind === "ai-text" && tail.streaming) {
    // Mutate immutably: replace the tail with an extended copy.
    const next = prev.slice(0, -1);
    next.push({ ...tail, content: tail.content + chunk });
    return next;
  }

  return [
    ...prev,
    {
      id: newItemId("ai"),
      kind: "ai-text",
      content: chunk,
      streaming: true,
    },
  ];
}


/**
 * Push a new pending tool card.
 */
export function applyToolCall(
  prev: TurnItem[],
  payload: ToolCallEventPayload,
): TurnItem[] {
  return [
    ...prev,
    {
      id: newItemId("tool"),
      kind: "tool",
      toolCallId: payload.tool_call_id ?? null,
      name: payload.name ?? "tool",
      args: payload.args ?? {},
      result: null,
      status: "pending",
    },
  ];
}


/**
 * Resolve a pending tool card by ``tool_call_id``.
 *
 * If we can't find a matching pending card (older history, ids out
 * of sync), we append a synthetic tool card so the result still
 * shows up. This keeps the UI honest even when the backend's id
 * tracking is imperfect.
 */
export function applyToolResult(
  prev: TurnItem[],
  payload: ToolResultEventPayload,
): TurnItem[] {
  const callId = payload.tool_call_id;
  const idx = callId
    ? prev.findIndex(
        (it) =>
          it.kind === "tool" &&
          it.toolCallId === callId &&
          it.status === "pending",
      )
    : -1;

  if (idx === -1) {
    // No matching pending card — synthesize one.
    return [
      ...prev,
      {
        id: newItemId("tool"),
        kind: "tool",
        toolCallId: callId ?? null,
        name: payload.name ?? "tool",
        args: {},
        result: payload.content ?? "",
        status: "done",
      },
    ];
  }

  const next = [...prev];
  const target = next[idx] as ToolItem;
  next[idx] = {
    ...target,
    result: payload.content ?? "",
    status: "done",
  };
  return next;
}


/**
 * Append an error item.
 */
export function applyError(
  prev: TurnItem[],
  payload: ErrorEventPayload,
): TurnItem[] {
  return [
    ...prev,
    {
      id: newItemId("err"),
      kind: "error",
      message: payload.message ?? "(unknown error)",
    },
  ];
}


/**
 * Clear the ``streaming`` flag on any in-flight AI text item.
 *
 * Called on the SSE ``end`` event and on user-cancellation.
 */
export function applyEnd(prev: TurnItem[]): TurnItem[] {
  return prev.map((it) =>
    it.kind === "ai-text" && it.streaming ? { ...it, streaming: false } : it,
  );
}


// --- backend history adapter -----------------------------------------------


/**
 * Convert the messages array from ``GET /threads/{id}`` into
 * ``TurnItem[]`` so the same components can render history and live
 * streaming.
 *
 * Backend message shapes (see ``thread_store._serialize_message``):
 *   {type:"human"|"ai"|"tool"|"system", content, tool_calls?, tool_call_id?, name?}
 *
 * We render:
 *   * ``human``           → UserItem
 *   * ``ai`` w/ content   → AiTextItem (streaming=false)
 *   * ``ai`` w/ tool_calls → one ToolItem per call (status=pending; gets
 *     resolved when the matching tool message comes through)
 *   * ``tool``            → resolves the most recent pending ToolItem
 *     with that tool_call_id
 *   * ``system``          → skipped (the system prompt is rebuilt every
 *     turn by PromptAssemblyMiddleware; surfacing it confuses the user)
 */
export function historyToTurnItems(messages: ChatMessage[]): TurnItem[] {
  let items: TurnItem[] = [];
  for (const msg of messages) {
    if (msg.type === "system") continue;

    if (msg.type === "human") {
      items.push({
        id: newItemId("user"),
        kind: "user",
        content: msg.content,
      });
      continue;
    }

    if (msg.type === "tool") {
      items = applyToolResult(items, {
        name: msg.name ?? "tool",
        tool_call_id: msg.tool_call_id ?? null,
        content: msg.content,
      });
      continue;
    }

    if (msg.type === "ai") {
      if (msg.content.trim()) {
        items.push({
          id: newItemId("ai"),
          kind: "ai-text",
          content: msg.content,
          streaming: false,
        });
      }
      for (const tc of msg.tool_calls ?? []) {
        items.push({
          id: newItemId("tool"),
          kind: "tool",
          toolCallId: tc.id ?? null,
          name: tc.name,
          args: tc.args ?? {},
          result: null,
          status: "pending",
        });
      }
    }
  }
  return items;
}
