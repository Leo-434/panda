/**
 * Hamburger trigger for the mobile sidebar drawer (Phase F7).
 *
 * Only visible below the ``md`` breakpoint — desktop renders the
 * threads sidebar inline. Toggles the ``useMobileSidebar`` store
 * which the MainLayout's Sheet listens to.
 */

import { Menu } from "lucide-react";

import { useMobileSidebar } from "@/hooks/useMobileSidebar";

export function MobileSidebarTrigger() {
  const toggle = useMobileSidebar((s) => s.toggle);
  return (
    <button
      type="button"
      onClick={toggle}
      aria-label="Open threads"
      className="rounded-md p-2 text-muted-foreground transition hover:bg-accent hover:text-foreground md:hidden"
    >
      <Menu className="size-4" aria-hidden="true" />
    </button>
  );
}
