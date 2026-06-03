/**
 * Tiny ``navigator.clipboard`` wrapper exposed as a hook.
 *
 * Returns ``{ copy, copied }`` where ``copy(text)`` triggers a
 * clipboard write and ``copied`` flips to ``true`` for ~1.2 s
 * afterwards (used by the UI to swap a "copy" icon for a "✓").
 *
 * Falls back gracefully when ``navigator.clipboard`` is unavailable
 * (older Safari, non-secure contexts) by attempting a hidden
 * textarea + ``document.execCommand("copy")``.
 */

import { useCallback, useRef, useState } from "react";

export function useClipboard(timeout = 1200): {
  copy: (text: string) => Promise<boolean>;
  copied: boolean;
} {
  const [copied, setCopied] = useState(false);
  const timer = useRef<number | null>(null);

  const copy = useCallback(
    async (text: string): Promise<boolean> => {
      const ok = await tryCopy(text);
      if (ok) {
        setCopied(true);
        if (timer.current) window.clearTimeout(timer.current);
        timer.current = window.setTimeout(() => setCopied(false), timeout);
      }
      return ok;
    },
    [timeout],
  );

  return { copy, copied };
}


async function tryCopy(text: string): Promise<boolean> {
  if (typeof navigator !== "undefined" && navigator.clipboard) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // fall through to legacy path
    }
  }
  // Legacy fallback: hidden textarea + execCommand.
  if (typeof document === "undefined") return false;
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  try {
    return document.execCommand("copy");
  } catch {
    return false;
  } finally {
    document.body.removeChild(ta);
  }
}
