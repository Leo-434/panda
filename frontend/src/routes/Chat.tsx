/**
 * Main chat panel (Phase F2 layout, F3 polish, F4 right rail, F6 settings).
 *
 * Receives the active ``threadId`` from the parent route component.
 * The MainLayout passes ``key={threadId}`` so this whole subtree
 * re-mounts cleanly on every navigation — that's how we reset the
 * Zustand store + re-run the history-load effect without any
 * special-case logic.
 *
 * Layout:
 *
 *   ┌──────────────────────────────────────┐
 *   │ TopBar  (model · thread · ●OK · ⚙)   │
 *   ├──────────────────────────────────────┤
 *   │   <MessageList />  (flex-1)          │
 *   ├──────────────────────────────────────┤
 *   │ <Composer />                         │
 *   └──────────────────────────────────────┘
 *
 * On mount:
 *   1. ``GET /info``           — model badge
 *   2. ``GET /threads/{id}``   — load history (404 → empty / new chat)
 *   3. seed the Zustand store with ``historyToTurnItems(messages)``
 *
 * Subsequent turns append to that store. ``useChatStream`` invalidates
 * the threads queries on each ``end`` event so the sidebar refreshes.
 *
 * F3 polish wired in here:
 *   * `<ThemeToggle>` in the top bar.
 *   * Esc cancels streaming, "/" focuses the composer (via
 *     `useChatShortcuts`).
 *   * ArrowUp in an empty composer recalls the last user message.
 *
 * F4 wired in here:
 *   * `<RailToggle>` in the top bar (visibility persisted by
 *     `useRailVisibility`).
 *
 * F6 wired in here:
 *   * `<HealthIndicator>` polls `/healthz` every 30 s.
 *   * `<SettingsButton>` opens the SettingsSheet showing model
 *     id, MCP servers, registered tools, checkpoint path.
 */

import { useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";

import { Composer } from "@/components/chat/Composer";
import { MessageList } from "@/components/chat/MessageList";
import { PermissionDialog } from "@/components/chat/PermissionDialog";
import { HealthIndicator } from "@/components/ui/HealthIndicator";
import { MobileSidebarTrigger } from "@/components/ui/MobileSidebarTrigger";
import { RailToggle } from "@/components/ui/RailToggle";
import { SettingsButton } from "@/components/ui/SettingsButton";
import { ThemeToggle } from "@/components/ui/ThemeToggle";
import { fetchInfo } from "@/api/info";
import { getThread } from "@/api/threads";
import { historyToTurnItems } from "@/lib/turnItems";
import { useChatStore } from "@/store/chat";
import { useAgentTick } from "@/hooks/useAgentTick";
import { useChatStream } from "@/hooks/useChatStream";
import { useChatShortcuts } from "@/hooks/useChatShortcuts";
import { ApiError } from "@/api/client";

interface ChatProps {
  threadId: string | undefined;
}

export function Chat({ threadId }: ChatProps) {
  const info = useQuery({
    queryKey: ["info"],
    queryFn: fetchInfo,
    refetchOnMount: false,
  });

  const history = useQuery({
    queryKey: ["thread", threadId],
    queryFn: () => getThread(threadId as string),
    enabled: Boolean(threadId),
    retry: (failureCount, err) => {
      if (err instanceof ApiError && err.status === 404) return false;
      return failureCount < 2;
    },
  });

  const items = useChatStore((s) => s.items);
  const setItems = useChatStore((s) => s.setItems);
  const pendingPermission = useChatStore((s) => s.pendingPermission);

  useEffect(() => {
    if (!threadId) return;
    if (history.isLoading) return;
    const messages = history.data?.messages ?? [];
    setItems(historyToTurnItems(messages));
  }, [threadId, history.data, history.isLoading, setItems]);

  const { send, cancel, resume, isStreaming } = useChatStream(threadId);
  const composerRef = useRef<HTMLTextAreaElement>(null);

  // Idle-drain: when cron / bg / inbox messages queue up while no
  // user turn is in flight, this hook fires /agent/tick to surface
  // them as a normal AI bubble.
  useAgentTick(threadId);

  useChatShortcuts({
    composerRef,
    onCancelStream: cancel,
    isStreaming,
  });

  function recallLastUserMessage(): string | null {
    const list = useChatStore.getState().items;
    for (let i = list.length - 1; i >= 0; i--) {
      const it = list[i];
      if (it.kind === "user") return it.content;
    }
    return null;
  }

  return (
    <div className="flex flex-1 flex-col bg-background">
      <TopBar model={info.data?.model} threadId={threadId} />
      <MessageList
        items={items}
        emptyHint={
          info.isLoading || history.isFetching ? (
            <p className="text-center text-sm text-muted-foreground">loading…</p>
          ) : info.isError ? (
            <BackendDownHint />
          ) : (
            <EmptyHint />
          )
        }
      />
      <Composer
        ref={composerRef}
        onSend={send}
        onCancel={cancel}
        isStreaming={isStreaming}
        onRecallLast={recallLastUserMessage}
        placeholder={
          info.isError
            ? "Backend offline — start uvicorn and refresh"
            : "Send a message…"
        }
      />
      <PermissionDialog pending={pendingPermission} onResolve={resume} />
    </div>
  );
}


function TopBar({
  model,
  threadId,
}: {
  model: string | undefined;
  threadId: string | undefined;
}) {
  return (
    <header className="flex shrink-0 items-center justify-between border-b border-border bg-card px-3 py-3 text-sm md:px-6">
      <div className="flex items-center gap-2 min-w-0">
        <MobileSidebarTrigger />
        <HealthIndicator />
        <span className="font-semibold">learn-agent</span>
        {model && (
          <span className="ml-3 hidden text-muted-foreground sm:inline">
            <span className="text-xs uppercase tracking-wider">model</span>{" "}
            <span className="font-mono">{model}</span>
          </span>
        )}
      </div>
      <div className="flex items-center gap-2 text-xs text-muted-foreground">
        {threadId && (
          <span className="mr-1 hidden sm:inline">
            <span className="uppercase tracking-wider">thread</span>{" "}
            <span className="font-mono">{threadId.slice(0, 8)}…</span>
          </span>
        )}
        <ThemeToggle />
        <RailToggle />
        <SettingsButton />
      </div>
    </header>
  );
}


function EmptyHint() {
  return (
    <div className="mx-auto mt-12 max-w-md rounded-lg border border-border bg-card p-6 text-center">
      <h2 className="mb-2 text-lg font-medium">Start chatting</h2>
      <p className="text-sm text-muted-foreground">
        Ask the agent to read files, run a shell command, or kick off a
        task. Tools the model uses appear inline as collapsible cards.
      </p>
      <ul className="mx-auto mt-4 inline-block space-y-1 text-left text-xs text-muted-foreground">
        <li>· "list files in this repo"</li>
        <li>· "what does backend/agent/factory.py do?"</li>
        <li>· "create a task to write more tests for thread_store"</li>
      </ul>
    </div>
  );
}


function BackendDownHint() {
  return (
    <div className="mx-auto mt-12 max-w-md rounded-lg border border-destructive/40 bg-destructive/10 p-6 text-center">
      <h2 className="mb-2 text-lg font-medium text-destructive">
        Backend unreachable
      </h2>
      <p className="text-sm">
        Start it with{" "}
        <code className="rounded bg-background/40 px-1 py-0.5 font-mono">
          uv run uvicorn backend.server:app
        </code>{" "}
        on port 8000, then refresh.
      </p>
    </div>
  );
}
