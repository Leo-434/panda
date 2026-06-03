/**
 * Top-level layout (Phase F2; F4 adds the right rail; F7 makes it
 * responsive).
 *
 * Routes:
 *
 *   /              → redirect to /c/{newThreadId} (new chat)
 *   /c/:threadId   → MainLayout = sidebar + chat + (optional) right rail
 *
 * Why redirect from `/`? So the URL always identifies the thread
 * unambiguously. Bookmarks, browser history, and "open in new tab"
 * all work correctly because every conversation has a stable URL.
 * A brand-new chat doesn't exist on the backend yet — the SqliteSaver
 * persists it on the first ``POST /chat`` against that thread id.
 *
 * Layout breakpoints (F7):
 *
 *   * ``>= md (768px)``  inline sidebar | chat | optional rail
 *   * ``< md``           hamburger drawer + chat (rail hidden)
 *
 * The right rail (Phase F4) shows live Tasks and Teammates panels.
 * Its visibility is persisted to localStorage by ``useRailVisibility``
 * — the toggle button lives in ``Chat.tsx``'s top bar and is itself
 * hidden on mobile.
 */

import { Navigate, Route, Routes, useParams } from "react-router-dom";
import { useEffect, useMemo } from "react";

import { Chat } from "@/routes/Chat";
import { Sidebar } from "@/components/sidebar/Sidebar";
import { RightRail } from "@/components/rail/RightRail";
import { Sheet } from "@/components/ui/Sheet";
import { useMobileSidebar } from "@/hooks/useMobileSidebar";
import { generateThreadId } from "@/lib/threadId";

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<NewChatRedirect />} />
      <Route path="/c/:threadId" element={<MainLayout />} />
      {/* Anything else → fresh new chat, same as / */}
      <Route path="*" element={<NewChatRedirect />} />
    </Routes>
  );
}


function NewChatRedirect() {
  // ``useMemo`` so a single render generates one id; React Strict
  // Mode double-invokes function bodies, but useMemo gives a stable
  // value that survives the second pass.
  const id = useMemo(() => generateThreadId(), []);
  return <Navigate to={`/c/${id}`} replace />;
}


function MainLayout() {
  const { threadId } = useParams<{ threadId: string }>();
  const mobileOpen = useMobileSidebar((s) => s.open);
  const setMobileOpen = useMobileSidebar((s) => s.setOpen);

  // Close the mobile drawer whenever the active thread changes (the
  // user picked a thread or hit "+ New chat" inside the drawer).
  useEffect(() => {
    setMobileOpen(false);
  }, [threadId, setMobileOpen]);

  // ``key`` on Chat forces a fresh component instance whenever the
  // thread id changes — that gives us a clean reset of the chat
  // store + history-load effects with zero special-case logic.
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <Sidebar activeThreadId={threadId} />
      <Chat key={threadId ?? "none"} threadId={threadId} />
      <RightRail />

      {/* Mobile-only sidebar drawer (md:hidden by virtue of the trigger
          living in Chat.tsx — the Sheet itself is rendered on every
          viewport, but only opens via the mobile-only hamburger). */}
      <Sheet
        open={mobileOpen}
        onOpenChange={setMobileOpen}
        side="left"
        title="Threads"
        widthClass="w-[280px]"
      >
        <Sidebar
          activeThreadId={threadId}
          variant="embedded"
          onAfterNavigate={() => setMobileOpen(false)}
        />
      </Sheet>
    </div>
  );
}
