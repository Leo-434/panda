/**
 * Theme storage + DOM application.
 *
 * The frontend supports two themes: ``light`` and ``dark``. The
 * ``dark`` mode is the project's default — it's what the existing
 * shadcn theme tokens in ``index.css`` were authored against.
 *
 * Persistence:
 *
 *   * Source of truth: ``localStorage["theme"]`` (``"light"`` |
 *     ``"dark"``).
 *   * Applied as a class on ``<html>``: ``dark`` adds the class,
 *     ``light`` removes it. Tailwind's ``dark:`` variants react to
 *     that class via the ``@custom-variant dark`` declaration in
 *     ``index.css``.
 *
 * **FOUC-prevention** is handled by an inline ``<script>`` in
 * ``index.html`` that reads localStorage *before* React mounts and
 * sets the class. That script must stay in sync with this module
 * — same key, same set of values, same default.
 */

export type Theme = "light" | "dark";

const STORAGE_KEY = "theme";
const DEFAULT_THEME: Theme = "dark";


/** Read the persisted theme. Defaults to dark if unset / invalid. */
export function readStoredTheme(): Theme {
  if (typeof window === "undefined") return DEFAULT_THEME;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (raw === "light" || raw === "dark") return raw;
  } catch {
    // localStorage may be unavailable (privacy mode, sandboxed iframe).
  }
  return DEFAULT_THEME;
}


/** Persist + apply. Safe to call in any environment. */
export function setTheme(theme: Theme): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(STORAGE_KEY, theme);
  } catch {
    // ignore quota / unavailable
  }
  applyTheme(theme);
}


/** Apply ``theme`` to the DOM (toggles ``dark`` class on ``<html>``). */
export function applyTheme(theme: Theme): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  if (theme === "dark") {
    root.classList.add("dark");
  } else {
    root.classList.remove("dark");
  }
}
