/**
 * McpToolsPanel — per-server view of MCP tools, polled every 30 s.
 *
 * Each server is one row; expand to see every tool that server
 * exposes (mono name + first-line description). The status dot mirrors
 * the SettingsSheet's idiom: green when ``enabled``, red when
 * configured but failed discovery, muted when configured but never
 * connected. Backend source: ``GET /runtime/mcp``.
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronRight, Plug } from "lucide-react";

import { RailSection } from "@/components/rail/RailSection";
import { listMcpServers } from "@/api/runtime";
import { cn } from "@/lib/utils";
import type { McpServerDetail } from "@/types/api";

const POLL_MS = 30_000;


export function McpToolsPanel() {
  const q = useQuery({
    queryKey: ["mcp-tools"],
    queryFn: listMcpServers,
    refetchInterval: POLL_MS,
    refetchIntervalInBackground: false,
  });

  const servers = q.data?.servers ?? [];

  return (
    <RailSection title="MCP" count={servers.length} defaultOpen={false}>
      {q.isLoading && (
        <p className="px-3 py-2 text-xs text-muted-foreground">loading…</p>
      )}
      {q.isError && (
        <p className="px-3 py-2 text-xs text-destructive">
          failed to load /runtime/mcp
        </p>
      )}
      {!q.isLoading && servers.length === 0 && (
        <p className="px-3 py-3 text-xs text-muted-foreground">
          No MCP servers configured.
        </p>
      )}

      {servers.length > 0 && (
        <ul className="space-y-1 px-2 pb-3">
          {servers.map((s) => (
            <McpServerRow key={s.name} server={s} />
          ))}
        </ul>
      )}
    </RailSection>
  );
}


function McpServerRow({ server }: { server: McpServerDetail }) {
  const [expanded, setExpanded] = useState(false);

  const dot = server.error
    ? "bg-destructive"
    : server.enabled
      ? "bg-emerald-500"
      : "bg-muted-foreground/50";

  return (
    <li className="rounded-md border border-border/60 bg-background/40">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center gap-2 px-2 py-1.5 text-left"
      >
        <ChevronRight
          className={cn(
            "size-3 shrink-0 text-muted-foreground transition-transform",
            expanded && "rotate-90",
          )}
          aria-hidden="true"
        />
        <Plug className="size-3 shrink-0 text-cyan-500" aria-hidden="true" />
        <span className={cn("size-2 shrink-0 rounded-full", dot)} aria-hidden="true" />
        <span className="flex-1 truncate text-xs font-medium">{server.name}</span>
        {server.tools.length > 0 && (
          <span className="shrink-0 rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {server.tools.length}
          </span>
        )}
      </button>

      {expanded && (
        <div className="space-y-2 border-t border-border/40 px-3 py-2 text-[11px]">
          {server.error && (
            <p className="rounded border border-destructive/40 bg-destructive/10 px-2 py-1 text-destructive">
              {server.error}
            </p>
          )}
          {server.tools.length === 0 ? (
            <p className="text-muted-foreground">
              {server.enabled
                ? "No tools discovered."
                : "Server disabled — tools unavailable until reconnect."}
            </p>
          ) : (
            <ul className="space-y-1">
              {server.tools.map((t) => (
                <li key={t.name}>
                  <span className="block font-mono text-[11px]">{t.name}</span>
                  {t.description && (
                    <span className="block truncate text-[11px] text-muted-foreground">
                      {t.description}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </li>
  );
}
