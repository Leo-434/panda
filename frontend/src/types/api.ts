/**
 * Backend API response types.
 *
 * Hand-mirrored from the FastAPI route schemas in
 * ``backend/api/routes_*.py``. When the backend ships a new field,
 * extend the matching type here. We don't auto-generate from
 * OpenAPI yet — the surface is small enough that hand-typing keeps
 * comments readable.
 */

// --- /info ------------------------------------------------------------------

export interface McpServerInfo {
  name: string;
  enabled: boolean;
  tool_count: number;
  error: string | null;
}

export interface AgentInfo {
  model: string;
  thread_id: string;
  checkpoint_db: string;
  mcp_servers: McpServerInfo[];
  tools: string[];
}

export interface HealthResponse {
  status: "ok";
}

// --- /threads ---------------------------------------------------------------

export interface ThreadSummary {
  thread_id: string;
  title: string;
  created_at: number;
  updated_at: number;
  message_count: number;
}

export interface ChatMessage {
  id: string | null;
  type: "human" | "ai" | "tool" | "system" | string;
  content: string;
  tool_calls?: Array<{
    id: string | null;
    name: string;
    args: Record<string, unknown>;
  }>;
  tool_call_id?: string;
  name?: string;
}

export interface ThreadDetail extends ThreadSummary {
  messages: ChatMessage[];
}

// --- /tasks -----------------------------------------------------------------

export interface TaskRecord {
  id: string;
  subject: string;
  description: string;
  status: "pending" | "in_progress" | "completed";
  owner: string | null;
  blockedBy: string[];
  worktree: string | null;
  can_start: boolean;
}

// --- /teammates -------------------------------------------------------------

export interface TeammateRecord {
  name: string;
  role: string;
  alive: boolean;
  stop_requested: boolean;
  waiting_plan_request_id: string | null;
  started_at: number;
  uptime_seconds: number;
  finished_at: number | null;
}

export interface PendingProtocol {
  request_id: string;
  type: "shutdown" | "plan_approval";
  sender: string;
  target: string;
  status: "pending" | "approved" | "rejected";
  payload_preview: string;
  feedback: string;
  created_at: number;
}

export interface TeammatesResponse {
  teammates: TeammateRecord[];
  pending_protocol: PendingProtocol[];
}

// --- /chat (SSE) ------------------------------------------------------------

export type StreamEventKind =
  | "text"
  | "tool_call"
  | "tool_result"
  | "error"
  | "permission_required"
  | "end";

export interface TextEventPayload {
  text: string;
}

export interface ToolCallEventPayload {
  name: string;
  args: Record<string, unknown>;
  tool_call_id: string | null;
}

export interface ToolResultEventPayload {
  name: string;
  tool_call_id: string | null;
  content: string;
}

export interface ErrorEventPayload {
  message: string;
}

/**
 * SSE ``permission_required`` payload (Phase F5b).
 *
 * Emitted when ``PermissionMiddleware`` interrupts the graph for HITL
 * approval of a destructive tool call. The frontend pauses local
 * streaming, surfaces a dialog, and resumes via ``POST /chat/resume``
 * with ``{approve, feedback?}``. ``interrupt_id`` is the LangGraph
 * interrupt id (informational — the resume targets the thread, not
 * the interrupt).
 */
export interface PermissionRequiredEventPayload {
  tool_name: string;
  args: Record<string, unknown>;
  reason: string;
  detail?: string;
  tool_call_id: string | null;
  interrupt_id: string | null;
}

/** Body for ``POST /chat/resume``. */
export interface ResumeChatRequest {
  approve: boolean;
  feedback?: string;
  thread_id?: string;
}

/** Body for ``POST /agent/tick``. */
export interface TickRequest {
  thread_id?: string;
}

// --- /runtime/* -------------------------------------------------------------

export interface CronJobRecord {
  id: string;
  cron: string;
  prompt: string;
  recurring: boolean;
  durable: boolean;
}

export interface CronListResponse {
  crons: CronJobRecord[];
}

export interface SkillRecord {
  name: string;
  description: string;
  /** Path relative to the repo root (best effort). */
  path: string;
}

export interface SkillListResponse {
  skills: SkillRecord[];
}

export interface McpToolRecord {
  name: string;
  description: string;
}

export interface McpServerDetail {
  name: string;
  enabled: boolean;
  error: string | null;
  tools: McpToolRecord[];
}

export interface McpListResponse {
  servers: McpServerDetail[];
}

// --- /pending ---------------------------------------------------------------

export interface PendingCounts {
  cron_queued: number;
  bg_completed: number;
  inbox_messages: number;
  has_pending: boolean;
}

export type StreamEventPayload =
  | TextEventPayload
  | ToolCallEventPayload
  | ToolResultEventPayload
  | ErrorEventPayload
  | PermissionRequiredEventPayload
  | Record<string, never>;
