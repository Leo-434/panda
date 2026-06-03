/**
 * Scrollable message list with ChatGPT-style auto-scroll behavior.
 *
 * Rules (matched from ChatGPT):
 *
 *   1. **Stick to bottom while streaming** — when new items arrive
 *      and the user is at-or-near the bottom (within ~80 px), scroll
 *      to bottom on every update.
 *   2. **Stop sticking when the user scrolls up** by more than ~80 px.
 *      A "jump to bottom" button appears.
 *   3. **Resume sticking** the moment the user scrolls back to within
 *      ~80 px of the bottom.
 *
 * A common bug here is using IntersectionObserver on the bottom
 * sentinel — but that mis-fires when the page first mounts (the
 * sentinel becomes visible during initial render). We just track
 * scroll position imperatively with a single ``onScroll`` handler.
 */

import { useEffect, useRef, useState } from "react";
import { ArrowDown } from "lucide-react";

import { AiMessage, UserMessage } from "@/components/chat/Message";
import { ToolCard } from "@/components/chat/ToolCard";
import { cn } from "@/lib/utils";
import type { TurnItem } from "@/lib/turnItems";

interface MessageListProps {
  items: TurnItem[];
  emptyHint?: React.ReactNode;
}

const STICK_THRESHOLD_PX = 80;

export function MessageList({ items, emptyHint }: MessageListProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [stickToBottom, setStickToBottom] = useState(true);

  // Auto-scroll on new content while sticking.
  useEffect(() => {
    if (!stickToBottom) return;
    const el = containerRef.current;
    if (!el) return;
    el.scrollTop = el.scrollHeight;
  }, [items, stickToBottom]);

  function handleScroll() {
    const el = containerRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    setStickToBottom(distanceFromBottom <= STICK_THRESHOLD_PX);
  }

  function jumpToBottom() {
    const el = containerRef.current;
    if (!el) return;
    el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
    setStickToBottom(true);
  }

  return (
    <div className="relative flex flex-1 flex-col overflow-hidden">
      <div
        ref={containerRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto"
        role="log"
        aria-live="polite"
        aria-label="Conversation"
      >
        <div className="mx-auto flex max-w-3xl flex-col gap-4 px-3 py-6 sm:px-6 sm:py-8">
          {items.length === 0 && emptyHint}
          {items.map((item) => (
            <ItemRow key={item.id} item={item} />
          ))}
        </div>
      </div>
      <button
        type="button"
        onClick={jumpToBottom}
        aria-label="Jump to bottom"
        className={cn(
          "absolute bottom-4 right-4 flex size-9 items-center justify-center rounded-full border border-border bg-card text-foreground shadow-md transition sm:right-6",
          stickToBottom
            ? "pointer-events-none opacity-0"
            : "opacity-100 hover:bg-accent",
        )}
      >
        <ArrowDown className="size-4" aria-hidden="true" />
      </button>
    </div>
  );
}


function ItemRow({ item }: { item: TurnItem }) {
  switch (item.kind) {
    case "user":
      return <UserMessage item={item} />;
    case "ai-text":
      return <AiMessage item={item} />;
    case "tool":
      return <ToolCard item={item} />;
    case "error":
      return (
        <div
          className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive"
          role="alert"
        >
          ⚠ {item.message}
        </div>
      );
  }
}
