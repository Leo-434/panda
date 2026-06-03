/**
 * Chat-side state.
 *
 * Holds the live ``items`` list (user messages + AI text + tool
 * cards), the streaming flag, and the abort handle for the in-flight
 * SSE connection. The mutation surface is deliberately small — the
 * pure event-applier functions in ``lib/turnItems`` do the
 * interesting work; this store just stitches them into React state.
 *
 * Phase F5b adds ``pendingPermission`` — when the backend pauses on
 * a destructive tool call, the SSE stream emits one
 * ``permission_required`` event and ends; the dialog reads this
 * field, the user clicks Approve/Deny, and ``useChatStream.resume()``
 * POSTs to ``/chat/resume`` to continue the turn.
 */

import { create } from "zustand";

import {
  applyEnd,
  applyError,
  applyText,
  applyToolCall,
  applyToolResult,
  applyUserMessage,
  type TurnItem,
} from "@/lib/turnItems";
import type {
  ErrorEventPayload,
  PermissionRequiredEventPayload,
  TextEventPayload,
  ToolCallEventPayload,
  ToolResultEventPayload,
} from "@/types/api";

interface ChatState {
  items: TurnItem[];
  isStreaming: boolean;
  /** Function the consumer calls to cancel an in-flight stream. */
  abort: (() => void) | null;
  /**
   * Set when the backend emits a ``permission_required`` event. Cleared
   * after the user approves/denies via ``/chat/resume``.
   */
  pendingPermission: PermissionRequiredEventPayload | null;

  // mutations
  setItems(items: TurnItem[]): void;
  pushUser(content: string): void;
  applyText(payload: TextEventPayload): void;
  applyToolCall(payload: ToolCallEventPayload): void;
  applyToolResult(payload: ToolResultEventPayload): void;
  applyError(payload: ErrorEventPayload): void;
  applyEnd(): void;
  setStreaming(streaming: boolean, abort: (() => void) | null): void;
  setPendingPermission(payload: PermissionRequiredEventPayload | null): void;
  reset(): void;
}

export const useChatStore = create<ChatState>((set) => ({
  items: [],
  isStreaming: false,
  abort: null,
  pendingPermission: null,

  setItems: (items) => set({ items }),

  pushUser: (content) =>
    set((s) => ({ items: applyUserMessage(s.items, content).items })),

  applyText: (payload) =>
    set((s) => ({ items: applyText(s.items, payload) })),

  applyToolCall: (payload) =>
    set((s) => ({ items: applyToolCall(s.items, payload) })),

  applyToolResult: (payload) =>
    set((s) => ({ items: applyToolResult(s.items, payload) })),

  applyError: (payload) =>
    set((s) => ({ items: applyError(s.items, payload) })),

  applyEnd: () => set((s) => ({ items: applyEnd(s.items) })),

  setStreaming: (streaming, abort) => set({ isStreaming: streaming, abort }),

  setPendingPermission: (payload) => set({ pendingPermission: payload }),

  reset: () =>
    set({
      items: [],
      isStreaming: false,
      abort: null,
      pendingPermission: null,
    }),
}));
