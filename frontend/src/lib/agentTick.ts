/**
 * Pure decision function for the idle-drain hook (Phase F8).
 *
 * Returning ``true`` means "fire ``POST /agent/tick`` now". Extracted
 * from ``useAgentTick`` so the predicate can be unit-tested without
 * mounting React. The hook itself owns timing and side-effects.
 *
 * The three guards:
 *
 * 1. ``hasPending`` — the polling endpoint says something is queued.
 * 2. ``isStreaming`` — false; we never tick on top of a real chat
 *    turn. The middlewares will drain on the next user-driven turn
 *    anyway.
 * 3. ``hasPendingPermission`` — false; there's a permission dialog
 *    open and the agent is paused on an interrupt. Don't fire a
 *    second turn against the same thread until the user resolves.
 */

export interface ShouldTickInput {
  hasPending: boolean;
  isStreaming: boolean;
  hasPendingPermission: boolean;
}

export function shouldTick({
  hasPending,
  isStreaming,
  hasPendingPermission,
}: ShouldTickInput): boolean {
  if (!hasPending) return false;
  if (isStreaming) return false;
  if (hasPendingPermission) return false;
  return true;
}
