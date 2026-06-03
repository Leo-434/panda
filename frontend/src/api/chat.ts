/**
 * ``POST /chat`` and ``POST /chat/resume`` — Server-Sent Events stream
 * consumers.
 *
 * The actual SSE plumbing lives in ``api/sse.ts`` since it's also
 * shared by ``api/pending.ts`` (``tickAgent``). These two functions
 * are 1-line wrappers that supply the right URL + body shape; both
 * accept the same ``StreamHandlers`` interface so their consumers
 * (``useChatStream``, ``useAgentTick``) reuse the exact same handler
 * builder.
 */

import { streamSse, type StreamHandlers } from "@/api/sse";

import type { ResumeChatRequest } from "@/types/api";

export type { StreamHandlers as StreamChatHandlers };

export interface StreamChatRequest {
  message: string;
  thread_id?: string;
}

export function streamChat(
  body: StreamChatRequest,
  handlers: StreamHandlers,
): () => void {
  return streamSse("/chat", body, handlers);
}

/**
 * Resume a turn that paused on a ``permission_required`` interrupt.
 *
 * The body is the user's verdict; the backend forwards it via
 * ``Command(resume=...)`` to LangGraph, which re-executes the paused
 * tool node. From the consumer's perspective, the resume stream
 * looks identical to a fresh ``/chat`` stream — same event grammar,
 * same handler signatures.
 */
export function resumeChat(
  body: ResumeChatRequest,
  handlers: StreamHandlers,
): () => void {
  return streamSse("/chat/resume", body, handlers);
}
