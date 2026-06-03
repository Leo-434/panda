/**
 * Theme hook — exposes the active theme and a toggle.
 *
 * Initial state is read from localStorage so the first paint after
 * React mounts is already correct. The inline script in
 * ``index.html`` ensures the *very first* paint (before React mounts)
 * is correct too. Without that script there'd be a one-frame flash.
 */

import { useCallback, useEffect, useState } from "react";

import { applyTheme, readStoredTheme, setTheme, type Theme } from "@/lib/theme";

export function useTheme(): {
  theme: Theme;
  setTheme: (t: Theme) => void;
  toggle: () => void;
} {
  const [theme, setLocalTheme] = useState<Theme>(() => readStoredTheme());

  // Keep the DOM in sync if state changes through React (e.g. another
  // component imperatively flipped it). The boot script handled the
  // initial paint, so this is mostly defensive.
  useEffect(() => {
    applyTheme(theme);
  }, [theme]);

  const update = useCallback((t: Theme) => {
    setTheme(t);
    setLocalTheme(t);
  }, []);

  const toggle = useCallback(() => {
    update(theme === "dark" ? "light" : "dark");
  }, [theme, update]);

  return { theme, setTheme: update, toggle };
}
