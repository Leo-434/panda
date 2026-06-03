/**
 * ``useMobileSidebar`` (Phase F7) — open/close state for the mobile-
 * only left drawer that wraps the threads ``Sidebar``.
 *
 * Desktop renders the sidebar inline (``md:flex``); mobile renders
 * a hamburger trigger in the top bar that toggles this store, and a
 * Radix-based Sheet that mounts the same Sidebar component inside.
 *
 * Why a tiny Zustand store rather than React state lifted to MainLayout?
 * Same answer as ``useRailVisibility``: the trigger button lives in the
 * Chat top bar, the sheet lives in ``App.tsx``'s MainLayout — they're
 * siblings, not parent/child.
 */

import { create } from "zustand";

interface MobileSidebarState {
  open: boolean;
  setOpen(open: boolean): void;
  toggle(): void;
}

export const useMobileSidebar = create<MobileSidebarState>((set, get) => ({
  open: false,
  setOpen: (open) => set({ open }),
  toggle: () => set({ open: !get().open }),
}));
