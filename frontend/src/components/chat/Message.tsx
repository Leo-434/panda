/**
 * One message bubble — user or AI text.
 *
 * Tool cards render via separate components; this only handles the
 * "human" and "ai-text" item kinds. AI bubbles get a hover-revealed
 * "copy" button (Phase F3) so the user can grab the rendered reply
 * verbatim. The button copies the *raw* markdown source, not the
 * rendered HTML — that's what the user typed if they paste back
 * elsewhere.
 */

import { Check, Copy } from "lucide-react";

import { Markdown } from "@/components/chat/Markdown";
import { useClipboard } from "@/hooks/useClipboard";
import { cn } from "@/lib/utils";
import type { AiTextItem, UserItem } from "@/lib/turnItems";

interface UserMessageProps {
  item: UserItem;
}

export function UserMessage({ item }: UserMessageProps) {
  return (
    <div className="flex justify-end">
      <div className="max-w-[80%] whitespace-pre-wrap break-words rounded-2xl bg-primary px-4 py-2 text-primary-foreground">
        {item.content}
      </div>
    </div>
  );
}


interface AiMessageProps {
  item: AiTextItem;
}

export function AiMessage({ item }: AiMessageProps) {
  const { copy, copied } = useClipboard();

  return (
    <div className="group/aimsg relative flex">
      <div
        className={cn(
          "max-w-full flex-1 break-words text-foreground",
          item.streaming &&
            "after:ml-1 after:inline-block after:h-4 after:w-1.5 after:animate-pulse after:bg-foreground/60 after:align-middle after:content-['']",
        )}
      >
        {item.content ? (
          <Markdown text={item.content} />
        ) : (
          <span className="text-muted-foreground">…</span>
        )}
      </div>
      {/* Hide the copy button while still streaming — the content
          will keep changing under the user's hand. Reappears the
          moment the ``end`` event clears the streaming flag. */}
      {!item.streaming && item.content && (
        <button
          type="button"
          onClick={() => void copy(item.content)}
          aria-label={copied ? "Copied" : "Copy message"}
          title={copied ? "Copied" : "Copy"}
          className="absolute -top-1 right-0 inline-flex items-center gap-1 rounded border border-border/40 bg-background/60 px-2 py-1 text-xs text-muted-foreground opacity-0 transition group-hover/aimsg:opacity-100 hover:text-foreground"
        >
          {copied ? <Check className="size-3" /> : <Copy className="size-3" />}
          {copied ? "copied" : "copy"}
        </button>
      )}
    </div>
  );
}
