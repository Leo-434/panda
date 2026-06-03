/**
 * Settings sheet (Phase F6).
 *
 * Shows everything a user might want to inspect about the running
 * agent without having to read the backend logs:
 *
 *   * **Agent** — model id, current thread id, checkpoint DB path,
 *     a Refresh button to invalidate the React Query caches.
 *   * **MCP servers** — name, enabled flag, tool count, the most
 *     recent discovery error (if any).
 *   * **Tools** — collapsible list of every registered tool name
 *     (best-effort introspection from the backend).
 *
 * Data comes from ``GET /info``. We don't poll — the user opens
 * this sheet rarely; the Refresh button is enough.
 *
 * F6 deliberately *doesn't* ship a "model switcher" — that would
 * need a backend route to swap models at runtime, which isn't on
 * the roadmap.
 */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  CheckCircle2,
  ChevronRight,
  Database,
  RefreshCw,
  Server,
  Wrench,
} from "lucide-react";
import { useState } from "react";

import { Sheet } from "@/components/ui/Sheet";
import { fetchInfo } from "@/api/info";
import { cn } from "@/lib/utils";
import type { AgentInfo, McpServerInfo } from "@/types/api";

interface SettingsSheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function SettingsSheet({ open, onOpenChange }: SettingsSheetProps) {
  const queryClient = useQueryClient();
  const info = useQuery({
    queryKey: ["info"],
    queryFn: fetchInfo,
    // The Chat route also reads this query; sharing the cache is
    // intentional. We only refetch on demand here.
    enabled: open,
  });

  return (
    <Sheet
      open={open}
      onOpenChange={onOpenChange}
      title="Settings"
      description="Inspect the running agent. Read-only for now."
    >
      <div className="space-y-6">
        <RefreshHeader
          loading={info.isFetching}
          onRefresh={() => {
            void queryClient.invalidateQueries({ queryKey: ["info"] });
          }}
        />

        {info.isError && (
          <p className="text-sm text-destructive">
            Failed to load /info — backend may be offline.
          </p>
        )}

        {info.data && <AgentSection info={info.data} />}
        {info.data && <McpSection servers={info.data.mcp_servers} />}
        {info.data && <ToolsSection tools={info.data.tools} />}
      </div>
    </Sheet>
  );
}


function RefreshHeader({
  loading,
  onRefresh,
}: {
  loading: boolean;
  onRefresh: () => void;
}) {
  return (
    <div className="flex items-center justify-between">
      <p className="text-xs text-muted-foreground">
        Sourced from <code className="rounded bg-muted px-1 py-0.5">/info</code>
      </p>
      <button
        type="button"
        onClick={onRefresh}
        disabled={loading}
        className="inline-flex items-center gap-1 rounded-md border border-border bg-background px-2 py-1 text-xs text-muted-foreground transition hover:bg-accent hover:text-foreground disabled:opacity-50"
      >
        <RefreshCw
          className={cn("size-3", loading && "animate-spin")}
        />
        Refresh
      </button>
    </div>
  );
}


function AgentSection({ info }: { info: AgentInfo }) {
  return (
    <section>
      <SectionHeader icon={<Database className="size-4" />} label="Agent" />
      <dl className="mt-2 space-y-2 text-xs">
        <Row label="model">
          <span className="font-mono">{info.model}</span>
        </Row>
        <Row label="thread">
          <span className="break-all font-mono text-muted-foreground">
            {info.thread_id}
          </span>
        </Row>
        <Row label="checkpoint">
          <span className="break-all font-mono text-muted-foreground">
            {info.checkpoint_db}
          </span>
        </Row>
        <Row label="tools">
          {info.tools.length}
        </Row>
      </dl>
    </section>
  );
}


function McpSection({ servers }: { servers: McpServerInfo[] }) {
  return (
    <section>
      <SectionHeader
        icon={<Server className="size-4" />}
        label="MCP Servers"
        count={servers.length}
      />
      {servers.length === 0 ? (
        <p className="mt-2 text-xs text-muted-foreground">
          No MCP servers configured.
        </p>
      ) : (
        <ul className="mt-2 space-y-2">
          {servers.map((s) => (
            <McpRow key={s.name} server={s} />
          ))}
        </ul>
      )}
    </section>
  );
}


function McpRow({ server }: { server: McpServerInfo }) {
  return (
    <li
      className={cn(
        "rounded-md border px-3 py-2 text-xs",
        server.enabled
          ? "border-border bg-background/40"
          : "border-destructive/40 bg-destructive/5",
      )}
    >
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          {server.enabled ? (
            <CheckCircle2 className="size-3.5 text-emerald-500" />
          ) : (
            <AlertCircle className="size-3.5 text-destructive" />
          )}
          <span className="font-medium">{server.name}</span>
        </div>
        <span className="text-[10px] text-muted-foreground">
          {server.tool_count} tool{server.tool_count === 1 ? "" : "s"}
        </span>
      </div>
      {server.error && (
        <p className="mt-1.5 break-words text-[11px] text-destructive">
          {server.error}
        </p>
      )}
    </li>
  );
}


function ToolsSection({ tools }: { tools: string[] }) {
  const [expanded, setExpanded] = useState(false);
  return (
    <section>
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center gap-2 text-left"
      >
        <ChevronRight
          className={cn(
            "size-3 text-muted-foreground transition-transform",
            expanded && "rotate-90",
          )}
        />
        <SectionHeader
          icon={<Wrench className="size-4" />}
          label="Registered Tools"
          count={tools.length}
        />
      </button>
      {expanded && (
        tools.length === 0 ? (
          <p className="mt-2 text-xs text-muted-foreground">
            (Tool list unavailable — best-effort introspection.)
          </p>
        ) : (
          <ul className="mt-2 grid grid-cols-2 gap-1 text-[11px]">
            {tools.map((t) => (
              <li
                key={t}
                className="truncate rounded bg-muted/60 px-2 py-1 font-mono text-muted-foreground"
                title={t}
              >
                {t}
              </li>
            ))}
          </ul>
        )
      )}
    </section>
  );
}


function SectionHeader({
  icon,
  label,
  count,
}: {
  icon: React.ReactNode;
  label: string;
  count?: number;
}) {
  return (
    <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-wider text-muted-foreground">
      {icon}
      <span>{label}</span>
      {count !== undefined && count > 0 && (
        <span className="ml-1 rounded-full bg-muted px-1.5 py-0.5 text-[10px] normal-case">
          {count}
        </span>
      )}
    </div>
  );
}


function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[max-content_1fr] gap-x-3">
      <dt className="text-[10px] uppercase tracking-wider text-muted-foreground">
        {label}
      </dt>
      <dd>{children}</dd>
    </div>
  );
}
