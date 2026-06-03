/**
 * Right-rail show/hide button (Phase F4).
 *
 * Renders a panel-right icon; clicking flips
 * ``useRailVisibility``'s persisted state. The icon style nudges
 * visually so the user can tell whether the rail is currently
 * open (filled) or closed (outline).
 */

import { PanelRight, PanelRightClose } from "lucide-react";

import { useRailVisibility } from "@/hooks/useRailVisibility";

export function RailToggle() {
  const visibility = useRailVisibility((s) => s.visibility);
  const toggle = useRailVisibility((s) => s.toggle);
  const visible = visibility === "visible";
  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={visible ? "Hide right panel" : "Show right panel"}
      title={visible ? "Hide panel" : "Show panel"}
      className="hidden md:inline-flex size-8 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
    >
      {visible ? (
        <PanelRightClose className="size-4" />
      ) : (
        <PanelRight className="size-4" />
      )}
    </button>
  );
}
