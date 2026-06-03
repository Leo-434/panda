/**
 * Composer (chat input).
 *
 * * Auto-grow textarea (up to a cap) using scrollHeight.
 * * Enter sends, Shift+Enter inserts a newline.
 * * Send button disabled when the value is empty *or* a stream is
 *   in flight; flips to a Stop button mid-stream.
 * * **F3 polish**: ArrowUp in an empty textarea recalls the last
 *   user message (so the user can edit + resend without retyping).
 *   The parent component decides what counts as "last" by passing
 *   ``onRecallLast`` returning the string to insert (or ``null``).
 * * The actual send/cancel handlers come from the parent — this
 *   component is dumb so it's easy to compose into different
 *   layouts later (mobile/desktop).
 */

import {
  forwardRef,
  type KeyboardEvent,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from "react";
import { Send, Square } from "lucide-react";

import { cn } from "@/lib/utils";

interface ComposerProps {
  onSend: (text: string) => void;
  onCancel: () => void;
  isStreaming: boolean;
  /** Returns the last user message text, or ``null`` if none exists. */
  onRecallLast?: () => string | null;
  placeholder?: string;
}

const MAX_HEIGHT_PX = 240;

export const Composer = forwardRef<HTMLTextAreaElement, ComposerProps>(
  function Composer(
    { onSend, onCancel, isStreaming, onRecallLast, placeholder = "Send a message…" },
    forwardedRef,
  ) {
    const [value, setValue] = useState("");
    const innerRef = useRef<HTMLTextAreaElement>(null);

    useImperativeHandle(forwardedRef, () => innerRef.current as HTMLTextAreaElement);

    // Auto-grow.
    useEffect(() => {
      const el = innerRef.current;
      if (!el) return;
      el.style.height = "0px";
      const next = Math.min(el.scrollHeight, MAX_HEIGHT_PX);
      el.style.height = `${next}px`;
      // Hide the scrollbar while content fits inside the cap; flip to
      // ``auto`` once we hit MAX_HEIGHT_PX so the user can still scroll
      // a long draft. ``resize-none`` alone leaves a default scrollbar
      // gutter visible in every browser, so we set this imperatively.
      el.style.overflowY =
        el.scrollHeight > MAX_HEIGHT_PX ? "auto" : "hidden";
    }, [value]);

    function handleKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
      // Enter to send (Shift+Enter newline; IME composing leaves alone).
      if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
        e.preventDefault();
        submit();
        return;
      }

      // ArrowUp recall — only when the textarea is empty *and* not
      // composing IME. Avoids stealing arrow nav from a partial draft.
      if (
        e.key === "ArrowUp" &&
        value === "" &&
        !e.nativeEvent.isComposing &&
        onRecallLast
      ) {
        const last = onRecallLast();
        if (last) {
          e.preventDefault();
          setValue(last);
        }
      }
    }

    function submit() {
      const trimmed = value.trim();
      if (!trimmed || isStreaming) return;
      onSend(trimmed);
      setValue("");
    }

    return (
      <div className="border-t border-border bg-background" role="region" aria-label="Composer">
        <div className="mx-auto flex max-w-3xl items-end gap-2 px-3 py-3 sm:px-6 sm:py-4">
          <div className="relative flex-1">
            <label htmlFor="composer-input" className="sr-only">
              Message the agent
            </label>
            <textarea
              id="composer-input"
              ref={innerRef}
              value={value}
              onChange={(e) => setValue(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={placeholder}
              rows={1}
              aria-label="Message"
              className={cn(
                "block w-full resize-none rounded-xl border border-border bg-card px-4 py-3 pr-12 text-sm leading-6 outline-none focus:border-ring",
                "min-h-[48px]",
              )}
              disabled={false}
            />
            <button
              type="button"
              onClick={isStreaming ? onCancel : submit}
              disabled={!isStreaming && !value.trim()}
              aria-label={isStreaming ? "Stop generating" : "Send message"}
              className={cn(
                "absolute bottom-2 right-2 flex size-8 items-center justify-center rounded-lg transition",
                isStreaming
                  ? "bg-destructive text-destructive-foreground hover:opacity-90"
                  : "bg-primary text-primary-foreground hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-30",
              )}
            >
              {isStreaming ? (
                <Square className="size-4" fill="currentColor" aria-hidden="true" />
              ) : (
                <Send className="size-4" aria-hidden="true" />
              )}
            </button>
          </div>
        </div>
        <div className="mx-auto hidden max-w-3xl px-6 pb-3 text-center text-xs text-muted-foreground sm:block">
          Enter to send · Shift+Enter for newline · / to focus · Esc to stop
        </div>
      </div>
    );
  },
);
