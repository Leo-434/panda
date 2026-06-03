# learn-agent

A LangChain-based comprehensive coding agent.

`learn-agent` is a re-implementation of the teaching agent in [`code.py`](./code.py)
on top of [LangChain 1.x](https://docs.langchain.com/oss/python/langchain/overview)
and [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview). It
keeps every capability of the reference agent — task graph, worktrees, hooks,
permissions, skills, subagents, MCP, cron, background jobs, teammates,
protocols, memory, compaction, error recovery — and adds a clean separation
between **services** (pure business logic), **tools** (`@tool`-wrapped
service calls), and **middleware** (cross-cutting concerns plugged into
`create_agent`).

The goal is twofold:

1. **Phase A — CLI**: a polished terminal experience (`typer` + `rich`).
2. **Phase B — Web**: a FastAPI backend that streams the same agent loop over
   SSE, so a future React frontend can plug in without touching agent logic.

## Quick start

```bash
# 1. Install dependencies (uv resolves and installs into .venv automatically)
uv sync

# 2. Configure the model
cp .env.example .env
# edit .env — pick ONE of the examples in the file (DeepSeek / OpenAI /
# Anthropic / Qwen / OpenRouter / ...). See docs/07-model-configuration.md
# for the full reference.

# 3. Run the CLI
uv run learn-agent
# or:
uv run python -m backend.cli
```

## Status

This project is built in 9 incremental phases — see
[`docs/03-roadmap.md`](./docs/03-roadmap.md) for the full plan and
[`docs/05-phase-log.md`](./docs/05-phase-log.md) for what's actually shipped.

## Documentation

All design docs, conventions, and phase logs live in [`docs/`](./docs/).
Start with [`docs/00-overview.md`](./docs/00-overview.md).

## Repository layout (high level)

```
learn-agent/
├── backend/          Python source (services / tools / middleware / agent / cli)
├── docs/             Living design + reference docs
├── skills/           SKILL.md catalog (agent loads on demand)
├── tests/            Pytest tests
├── code.py           Original teaching reference (read-only)
└── pyproject.toml    uv-managed project
```

See [`docs/01-architecture.md`](./docs/01-architecture.md) for the full layout.

## License

For learning purposes. No license is granted.
