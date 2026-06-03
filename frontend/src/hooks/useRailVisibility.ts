/**
 * ``useRailVisibility`` — small Zustand store so any component can
 * read the right-rail's visibility flag and call ``toggle()``.
 *
 * Why Zustand instead of React state lifted to MainLayout? Because
 * the toggle button lives in ``Chat.tsx``'s top bar and the panel
 * itself lives in ``App.tsx``'s MainLayout — they're siblings, not
 * parent/child. A tiny store is cheaper than threading props or
 * reaching for React Context for one boolean.
 */

import { create } from "zustand";

import {
  readStoredVisibility,
  setStoredVisibility,
  type RailVisibility,
} from "@/lib/railVisibility";

interface RailState {
  visibility: RailVisibility;
  toggle: () => void;
  setVisibility: (v: RailVisibility) => void;
}

export const useRailVisibility = create<RailState>((set, get) => ({
  visibility: readStoredVisibility(),
  toggle: () => {
    const next: RailVisibility =
      get().visibility === "visible" ? "hidden" : "visible";
    setStoredVisibility(next);
    set({ visibility: next });
  },
  setVisibility: (v) => {
    setStoredVisibility(v);
    set({ visibility: v });
  },
}));
