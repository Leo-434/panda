/**
 * Global keyboard shortcuts for the chat panel.
 *
 * Two bindings, both ChatGPT-style:
 *
 *   - "Esc" — cancel an in-flight stream (no-op when idle).
 *   - "/"   — focus the composer textarea (no-op when the user is
 *             already typing in any text input). Replaces the
 *             browser's quick-find on macOS Safari, which is
 *             acceptable in a chat app.
 *
 * Both listen at ``document`` level. The hook returns nothing — it
 * registers/unregisters the listeners for the component's lifetime.
 *
 * The composer's own ArrowUp recall lives inside ``Composer.tsx``
 * because it's textarea-local behavior, not a global shortcut.
 */

import { useEffect, type RefObject } from "react";

interface ShortcutOptions {
  composerRef: RefObject<HTMLTextAreaElement | null>;
  onCancelStream: () => void;
  isStreaming: boolean;
}

export function useChatShortcuts({
  composerRef,
  onCancelStream,
  isStreaming,
}: ShortcutOptions): void {
  useEffect(() => {
    function handler(e: KeyboardEvent) {
      // Ignore keys typed inside any modifier combo we don't claim,
      // so browser shortcuts (Ctrl+L, Cmd+K, ...) keep working.
      if (e.metaKey || e.ctrlKey || e.altKey) return;

      // --- Esc: cancel streaming ---
      if (e.key === "Escape") {
        if (isStreaming) {
          e.preventDefault();
          onCancelStream();
        }
        return;
      }

      // --- /: focus composer ---
      if (e.key === "/") {
        if (isFocusedInTextField()) return;
        e.preventDefault();
        composerRef.current?.focus();
      }
    }

    document.addEventListener("keydown", handler);
    return () => document.removeEventListener("keydown", handler);
  }, [composerRef, onCancelStream, isStreaming]);
}


function isFocusedInTextField(): boolean {
  const el = document.activeElement;
  if (!el) return false;
  if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) {
    return true;
  }
  if (el instanceof HTMLElement && el.isContentEditable) {
    return true;
  }
  return false;
}
