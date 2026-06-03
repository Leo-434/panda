/**
 * Right rail: all read-only runtime panels stacked in one
 * scrollable column.
 *
 * Visibility owned by ``useRailVisibility`` (localStorage). Each
 * panel polls its own endpoint and frames itself with ``RailSection``
 * (collapsible header with count chip). Default-open: Tasks /
 * Teammates / Crons (state-y). Default-collapsed: Skills / MCP
 * (reference-y). Mobile: ``hidden md:flex``.
 */

import { CronsPanel } from "@/components/rail/CronsPanel";
import { McpToolsPanel } from "@/components/rail/McpToolsPanel";
import { SkillsPanel } from "@/components/rail/SkillsPanel";
import { TasksPanel } from "@/components/rail/TasksPanel";
import { TeammatesPanel } from "@/components/rail/TeammatesPanel";
import { useRailVisibility } from "@/hooks/useRailVisibility";

export function RightRail() {
  const visibility = useRailVisibility((s) => s.visibility);
  if (visibility !== "visible") return null;

  return (
    <aside
      className="hidden md:flex w-80 shrink-0 flex-col overflow-y-auto border-l border-border bg-card text-card-foreground"
      aria-label="Tasks, teammates, crons, skills, MCP tools"
    >
      <TasksPanel />
      <TeammatesPanel />
      <CronsPanel />
      <SkillsPanel />
      <McpToolsPanel />
    </aside>
  );
}
