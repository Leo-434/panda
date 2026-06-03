/**
 * Tool-call + tool-result pair, rendered as a single collapsible card.
 *
 * Shows the tool name, args (collapsed by default), and either a
 * spinner (pending) or the truncated result (done). Click anywhere
 * on the header to expand.
 *
 * One ``<ToolCard>`` per ``ToolItem``. The pairing logic lives in
 * ``lib/turnItems`` — by the time we get here the call/result are
 * already on a single item.
 */

import { useState } from "react";
import { ChevronRight, Loader2, Wrench } from "lucide-react";

import { cn } from "@/lib/utils";
import type { ToolItem } from "@/lib/turnItems";

interface ToolCardProps {
  item: ToolItem;
}

const RESULT_PREVIEW_CHARS = 1200;

export function ToolCard({ item }: ToolCardProps) {
  const [expanded, setExpanded] = useState(false);

  const argsString = formatArgs(item.args);
  const resultText = item.result ?? "";
  const truncated =
    !expanded && resultText.length > RESULT_PREVIEW_CHARS
      ? resultText.slice(0, RESULT_PREVIEW_CHARS) +
        `\n… (${resultText.length - RESULT_PREVIEW_CHARS} more chars — click to expand)`
      : resultText;

  const tone =
    item.status === "pending"
      ? "border-cyan-500/30 bg-cyan-500/5"
      : item.status === "error"
        ? "border-destructive/30 bg-destructive/5"
        : "border-emerald-500/30 bg-emerald-500/5";

  return (
    <div
      className={cn("my-1 rounded-lg border", tone)}
      role="group"
      aria-label={`Tool call: ${item.name}`}
    >
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        aria-expanded={expanded}
        aria-label={`${expanded ? "Collapse" : "Expand"} ${item.name} tool ${item.status === "pending" ? "in progress" : item.status === "error" ? "with error" : "result"}`}
        className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm"
      >
        <ChevronRight
          className={cn(
            "size-3.5 text-muted-foreground transition-transform",
            expanded && "rotate-90",
          )}
          aria-hidden="true"
        />
        {item.status === "pending" ? (
          <Loader2
            className="size-3.5 animate-spin text-cyan-500"
            aria-hidden="true"
          />
        ) : (
          <Wrench
            className={cn(
              "size-3.5",
              item.status === "error"
                ? "text-destructive"
                : "text-emerald-500",
            )}
            aria-hidden="true"
          />
        )}
        <span className="font-mono font-medium">{item.name}</span>
        {!expanded && argsString && (
          <span className="truncate text-xs text-muted-foreground">
            {argsString}
          </span>
        )}
        {item.status === "pending" && (
          <span className="ml-auto text-xs text-muted-foreground">running…</span>
        )}
      </button>
      {expanded && (
        <div className="border-t border-border/40 px-3 py-2">
          {argsString && (
            <div className="mb-2">
              <div className="mb-1 text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
                args
              </div>
              <pre className="overflow-x-auto rounded bg-background/40 p-2 text-xs">
                {argsString}
              </pre>
            </div>
          )}
          {resultText && (
            <div>
              <div className="mb-1 text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
                result
              </div>
              <pre className="overflow-x-auto whitespace-pre-wrap break-words rounded bg-background/40 p-2 text-xs">
                {truncated}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}


function formatArgs(args: Record<string, unknown>): string {
  const entries = Object.entries(args);
  if (entries.length === 0) return "";
  return entries
    .map(([k, v]) => {
      const rendered =
        typeof v === "string"
          ? v
          : (() => {
              try {
                return JSON.stringify(v);
              } catch {
                return String(v);
              }
            })();
      const truncated =
        rendered.length > 80 ? rendered.slice(0, 80) + "…" : rendered;
      return `${k}=${truncated}`;
    })
    .join(" ");
}
