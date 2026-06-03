/**
 * SkillsPanel — discoverable skills under ``skills/<name>/SKILL.md``.
 *
 * Static reference data — refetches on window focus rather than on a
 * timer. Each row shows ``name: description``; expand for the file
 * path. Backend source: ``GET /runtime/skills``.
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronRight, BookOpen } from "lucide-react";

import { RailSection } from "@/components/rail/RailSection";
import { listSkills } from "@/api/runtime";
import { cn } from "@/lib/utils";
import type { SkillRecord } from "@/types/api";


export function SkillsPanel() {
  const q = useQuery({
    queryKey: ["skills"],
    queryFn: listSkills,
    // No refetchInterval — skills change on filesystem edits, which
    // are infrequent. We refetch on window focus so a developer who
    // edited a SKILL.md and tabbed back sees it.
    refetchOnWindowFocus: true,
  });

  const skills = q.data?.skills ?? [];

  return (
    <RailSection title="Skills" count={skills.length} defaultOpen={false}>
      {q.isLoading && (
        <p className="px-3 py-2 text-xs text-muted-foreground">loading…</p>
      )}
      {q.isError && (
        <p className="px-3 py-2 text-xs text-destructive">
          failed to load /runtime/skills
        </p>
      )}
      {!q.isLoading && skills.length === 0 && (
        <p className="px-3 py-3 text-xs text-muted-foreground">
          No skills found. Add a{" "}
          <code className="rounded bg-muted px-1 py-0.5">skills/&lt;name&gt;/SKILL.md</code>.
        </p>
      )}

      {skills.length > 0 && (
        <ul className="space-y-1 px-2 pb-3">
          {skills.map((s) => (
            <SkillRow key={s.name} skill={s} />
          ))}
        </ul>
      )}
    </RailSection>
  );
}


function SkillRow({ skill }: { skill: SkillRecord }) {
  const [expanded, setExpanded] = useState(false);
  return (
    <li className="rounded-md border border-border/60 bg-background/40">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-start gap-2 px-2 py-1.5 text-left"
      >
        <ChevronRight
          className={cn(
            "mt-0.5 size-3 shrink-0 text-muted-foreground transition-transform",
            expanded && "rotate-90",
          )}
          aria-hidden="true"
        />
        <BookOpen
          className="mt-0.5 size-3 shrink-0 text-purple-500"
          aria-hidden="true"
        />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-xs font-medium">{skill.name}</span>
          <span className="block truncate text-[11px] text-muted-foreground">
            {skill.description}
          </span>
        </span>
      </button>
      {expanded && (
        <div className="border-t border-border/40 px-3 py-2 text-[11px]">
          <span className="text-[10px] uppercase tracking-wider text-muted-foreground">
            path
          </span>
          <code className="ml-2 font-mono text-muted-foreground">{skill.path}</code>
        </div>
      )}
    </li>
  );
}
