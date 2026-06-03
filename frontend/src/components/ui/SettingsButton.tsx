/**
 * Settings button (Phase F6).
 *
 * Gear icon; click opens the ``SettingsSheet``. Owns the open state
 * locally so the top bar stays stateless.
 */

import { Settings } from "lucide-react";
import { useState } from "react";

import { SettingsSheet } from "@/components/settings/SettingsSheet";

export function SettingsButton() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-label="Open settings"
        title="Settings"
        className="inline-flex size-8 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
      >
        <Settings className="size-4" />
      </button>
      <SettingsSheet open={open} onOpenChange={setOpen} />
    </>
  );
}
