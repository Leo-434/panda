# learn-agent — frontend

ChatGPT-style web UI for the [learn-agent](../README.md) backend.

* React 19 + Vite 6 + TypeScript
* Tailwind CSS v4 (CSS-first; no `tailwind.config.js`)
* shadcn/ui (`new-york` style, neutral palette) — generate primitives
  on demand with `npx shadcn@latest add <component>`
* React Router 7, Zustand, TanStack Query 5
* `@microsoft/fetch-event-source` for `POST /chat` SSE consumption
  (browser `EventSource` doesn't support POST)
* `react-markdown` + `rehype-highlight` for streamed-message rendering

This package is currently the **Step 2 skeleton**. The actual chat UI
lands in Phase F1 (see [docs/16-frontend.md](../docs/16-frontend.md)).

## Quick start

```bash
# 1. backend (in another terminal, from repo root)
cd ..
uv run uvicorn backend.server:app --reload   # :8000

# 2. frontend
cd frontend
npm install
npm run dev                                   # :5173
```

Open http://localhost:5173/. The placeholder page hits `/healthz` and
`/info` through the Vite proxy, which forwards to the FastAPI backend
on :8000. If you see a green health dot and a populated "Agent info"
block, the toolchain is working end-to-end.

## Scripts

| Command | What it does |
|---|---|
| `npm run dev` | Vite dev server with HMR + backend proxy |
| `npm run build` | TypeScript build + production Vite bundle to `dist/` |
| `npm run preview` | Serve `dist/` locally (smoke-test the prod bundle) |
| `npm run typecheck` | `tsc --noEmit` only |

## How the dev proxy works

`vite.config.ts` proxies these paths to `http://127.0.0.1:8000` so
the browser never sees a CORS preflight:

```
/healthz  /info  /chat  /threads  /tasks  /teammates
```

When the backend gains a new top-level route, add it to
`proxyPaths` in `vite.config.ts`.

## Repo layout

```
src/
  main.tsx              ← root: React Query + Router + <App />
  App.tsx               ← <Routes>; Phase F1 mounts <Chat /> here
  index.css             ← Tailwind v4 + shadcn theme tokens (light/dark)
  vite-env.d.ts         ← Vite/CSS module ambient types
  api/                  ← thin fetch wrappers, one file per route group
    client.ts           ← apiFetch + ApiError
    info.ts threads.ts tasks.ts teammates.ts chat.ts
  components/           ← chat / sidebar / rail / ui (shadcn)
  hooks/                ← useChatStream stub (Phase F1)
  lib/utils.ts          ← cn() helper
  routes/               ← page components
    HomePlaceholder.tsx ← Step 2 placeholder
  store/chat.ts         ← Zustand store stub (Phase F1)
  types/api.ts          ← TS mirrors of backend response shapes
```

## Production deploy (Phase F7)

The plan is to `npm run build` and have FastAPI mount `dist/` via
`StaticFiles` so the whole project ships from one process. Until
Phase F7 lands, run dev and prod side-by-side.

## Adding shadcn/ui components

`components.json` is already configured. To add a Button:

```bash
npx shadcn@latest add button
```

The CLI writes to `src/components/ui/button.tsx` and uses the `cn`
helper from `src/lib/utils.ts`. Already-installed dependencies
(`class-variance-authority`, `clsx`, `tailwind-merge`,
`tw-animate-css`, `lucide-react`) cover what shadcn expects.

## Conventions

Same as the backend's:

* Every file gets a top-of-file docstring saying what it's for and
  which phase introduced it.
* Tests in `tests/` (Vitest, added in Phase F1+).
* Types live next to the code that uses them — except cross-cutting
  backend mirrors which live in `src/types/api.ts`.
* No untyped fetch calls. Everything goes through `apiFetch`.
