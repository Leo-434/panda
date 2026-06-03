"""learn-agent backend package.

The backend is layered so the CLI, future web server, and teammate runtimes
all build on the same primitives:

    config        environment + paths
    services/     pure business logic (no LangChain dependency)
    tools/        @tool-decorated wrappers around services
    middleware/   cross-cutting concerns plugged into create_agent
    agent/        agent factories (lead / teammate / subagent profiles)
    runtime/      session, streaming, and shared state
    cli.py        terminal entry point
    server.py     FastAPI entry point (added in Phase 9)

See docs/01-architecture.md for details.
"""

__version__ = "0.1.0"
