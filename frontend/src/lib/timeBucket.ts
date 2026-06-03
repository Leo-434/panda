/**
 * Time-bucket a list of threads ChatGPT-style.
 *
 * Given a flat list of ``ThreadSummary`` (already sorted by
 * ``updated_at`` descending by the backend), partition them into:
 *
 *   * ``today``       — same calendar day as ``now``
 *   * ``yesterday``   — the calendar day before ``now``
 *   * ``previous7``   — older than yesterday but within the last 7
 *                       calendar days
 *   * ``older``       — everything else
 *
 * The function takes ``now`` as a parameter so tests can pin time.
 * Within each bucket the original (newest-first) order is preserved.
 *
 * We compare on calendar boundaries in the *user's local* timezone,
 * not on UTC — "today" should match what the user reads on the
 * wall clock.
 */

import type { ThreadSummary } from "@/types/api";

export interface ThreadBuckets {
  today: ThreadSummary[];
  yesterday: ThreadSummary[];
  previous7: ThreadSummary[];
  older: ThreadSummary[];
}

const DAY_MS = 24 * 60 * 60 * 1000;


/** Return the unix-second epoch of midnight on the day ``ts`` falls in (local tz). */
function startOfLocalDayMs(ts: number): number {
  const d = new Date(ts);
  d.setHours(0, 0, 0, 0);
  return d.getTime();
}


export function bucketThreadsByRecency(
  threads: ThreadSummary[],
  now: number = Date.now() / 1000,
): ThreadBuckets {
  const nowMs = now * 1000;
  const startOfToday = startOfLocalDayMs(nowMs);
  const startOfYesterday = startOfToday - DAY_MS;
  const startOf7DaysAgo = startOfToday - 7 * DAY_MS;

  const out: ThreadBuckets = {
    today: [],
    yesterday: [],
    previous7: [],
    older: [],
  };

  for (const t of threads) {
    const updatedMs = t.updated_at * 1000;
    if (updatedMs >= startOfToday) {
      out.today.push(t);
    } else if (updatedMs >= startOfYesterday) {
      out.yesterday.push(t);
    } else if (updatedMs >= startOf7DaysAgo) {
      out.previous7.push(t);
    } else {
      out.older.push(t);
    }
  }

  return out;
}


/** Renderable label for each bucket — used by the sidebar. */
export const BUCKET_LABELS: Record<keyof ThreadBuckets, string> = {
  today: "Today",
  yesterday: "Yesterday",
  previous7: "Previous 7 Days",
  older: "Older",
};
