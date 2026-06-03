/**
 * Right-rail section frame: collapsible header + chrome.
 *
 * Every right-rail panel (Tasks / Teammates / Crons / Skills / MCP)
 * uses this so the visuals and a11y stay consistent. The header
 * itself is the disclosure button — clicking it toggles ``open``.
 *
 * The component is **uncontrolled by default** (manages its own
 * ``open`` state seeded from ``defaultOpen``). Pass ``open`` +
 * ``onOpenChange`` to make it controlled, e.g. when a parent wants
 * to remember the state in localStorage. We don't ship that
 * behavior here — defaults are fine for now and keep the panel
 * surface tiny.
 *
 * Usage:
 *
 *   <RailSection title="Tasks" count={tasks.length}>
 *     <ul>...</ul>
 *   </RailSection>
 */

import { useState, type ReactNode } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";

import { cn } from "@/lib/utils";

interface RailSectionProps {
  title: string;
  /** Optional count chip on the right; hidden when 0. */
  count?: number;
  /** Optional accent color for the count chip. ``"default"`` = muted, ``"warn"`` = amber. */
  countTone?: "default" | "warn";
  /** Initial open state when uncontrolled. */
  defaultOpen?: boolean;
  /** Controlled open state. When provided, ``onOpenChange`` is required. */
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  children: ReactNode;
}

export function RailSection({
  title,
  count,
  countTone = "default",
  defaultOpen = true,
  open,
  onOpenChange,
  children,
}: RailSectionProps) {
  const [internalOpen, setInternalOpen] = useState(defaultOpen);
  const isControlled = open !== undefined;
  const isOpen = isControlled ? open : internalOpen;

  function toggle() {
    const next = !isOpen;
    if (!isControlled) setInternalOpen(next);
    onOpenChange?.(next);
  }

  return (
    <section className="flex flex-col">
      <button
        type="button"
        onClick={toggle}
        aria-expanded={isOpen}
        className="flex shrink-0 items-center gap-2 border-b border-border px-3 py-2 text-left transition hover:bg-accent/40"
      >
        {isOpen ? (
          <ChevronDown className="size-3 text-muted-foreground" aria-hidden="true" />
        ) : (
          <ChevronRight className="size-3 text-muted-foreground" aria-hidden="true" />
        )}
        <h2 className="flex-1 text-xs font-medium uppercase tracking-wider text-muted-foreground">
          {title}
        </h2>
        {count !== undefined && count > 0 && (
          <span
            className={cn(
              "rounded-full px-2 py-0.5 text-[10px] font-medium",
              countTone === "warn"
                ? "bg-amber-500/15 text-amber-600 dark:text-amber-400"
                : "bg-muted text-muted-foreground",
            )}
          >
            {count}
          </span>
        )}
      </button>
      {isOpen && <div className="flex flex-col">{children}</div>}
    </section>
  );
}
