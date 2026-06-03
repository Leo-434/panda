/**
 * Right-rail visibility persistence.
 *
 * The right rail (Tasks + Teammates panels) can be hidden so the
 * chat takes the full width — useful on smaller screens or when the
 * user just wants more reading area. The visibility state is
 * persisted to ``localStorage["rail-visibility"]`` so it sticks
 * across reloads.
 *
 * This module mirrors ``lib/theme.ts``'s pattern intentionally:
 * a string-valued localStorage key (``"visible"`` | ``"hidden"``)
 * with a fixed default. Tests can flip it directly without going
 * through React state.
 */

export type RailVisibility = "visible" | "hidden";

const STORAGE_KEY = "rail-visibility";
const DEFAULT_VISIBILITY: RailVisibility = "visible";


export function readStoredVisibility(): RailVisibility {
  if (typeof window === "undefined") return DEFAULT_VISIBILITY;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (raw === "visible" || raw === "hidden") return raw;
  } catch {
    // ignore unavailable
  }
  return DEFAULT_VISIBILITY;
}


export function setStoredVisibility(v: RailVisibility): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(STORAGE_KEY, v);
  } catch {
    // ignore
  }
}
