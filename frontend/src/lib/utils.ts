/**
 * Tiny utilities used everywhere.
 *
 * ``cn(...inputs)`` is shadcn/ui's canonical class-name merger:
 * it's ``clsx`` + ``tailwind-merge`` so conflicting Tailwind classes
 * resolve last-wins. Every shadcn-generated component imports
 * ``cn`` from here.
 */

import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
