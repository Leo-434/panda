/**
 * App entry point.
 *
 * Mounts the React tree, sets up React Query, and installs the
 * router. Most files in this skeleton are intentionally empty stubs
 * so we can spin up the dev server end-to-end in Step 2; Phase F1+
 * fills them in.
 */

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter } from "react-router-dom";

import App from "@/App";
import "./index.css";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Sidebar / right-rail data refreshes infrequently; the chat
      // stream is not React Query's job. 10 s staleTime keeps the
      // panels reactive without hammering the backend.
      staleTime: 10_000,
      refetchOnWindowFocus: false,
    },
  },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
