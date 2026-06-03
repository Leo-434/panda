/**
 * Slide-in side sheet (Phase F6, F7-extended).
 *
 * Built on the same Radix Dialog primitive ``ConfirmDialog`` already
 * uses. Differs only in framing: a tall full-height panel that
 * slides in from one side instead of a centered modal. shadcn/ui
 * exposes the same idea as ``Sheet`` — we replicate the contract so
 * a future ``npx shadcn@latest add sheet`` would compose cleanly.
 *
 * F6 used this only for the right-side Settings drawer. F7 reuses
 * it for the mobile-only left-side Sidebar drawer, hence the
 * optional ``side`` prop.
 *
 * Usage:
 *
 *   <Sheet open={isOpen} onOpenChange={setOpen} side="left"
 *          title="Threads">
 *     <SidebarContent />
 *   </Sheet>
 */

import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { type ReactNode } from "react";

import { cn } from "@/lib/utils";

type SheetSide = "right" | "left";

interface SheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: ReactNode;
  description?: ReactNode;
  children: ReactNode;
  /** Which edge the sheet slides in from (default ``right``). */
  side?: SheetSide;
  /** Tailwind width class for desktop (default ``w-[420px]``).
   *  On narrow viewports we fall through to ``max-w-full``. */
  widthClass?: string;
}

export function Sheet({
  open,
  onOpenChange,
  title,
  description,
  children,
  side = "right",
  widthClass = "w-[420px]",
}: SheetProps) {
  const isLeft = side === "left";
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-background/70 backdrop-blur-sm data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=closed]:animate-out data-[state=closed]:fade-out-0" />
        <Dialog.Content
          className={cn(
            "fixed top-0 z-50 flex h-full max-w-full flex-col bg-card shadow-xl",
            widthClass,
            isLeft
              ? "left-0 border-r border-border data-[state=open]:animate-in data-[state=open]:slide-in-from-left data-[state=closed]:animate-out data-[state=closed]:slide-out-to-left"
              : "right-0 border-l border-border data-[state=open]:animate-in data-[state=open]:slide-in-from-right data-[state=closed]:animate-out data-[state=closed]:slide-out-to-right",
          )}
        >
          <header className="flex shrink-0 items-start justify-between border-b border-border px-5 py-4">
            <div>
              <Dialog.Title className="text-base font-semibold">
                {title}
              </Dialog.Title>
              {description && (
                <Dialog.Description className="mt-1 text-xs text-muted-foreground">
                  {description}
                </Dialog.Description>
              )}
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                aria-label="Close"
                className="-mr-2 -mt-1 rounded-md p-2 text-muted-foreground hover:bg-accent hover:text-foreground"
              >
                <X className="size-4" />
              </button>
            </Dialog.Close>
          </header>
          <div className="flex-1 overflow-y-auto p-5">{children}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
