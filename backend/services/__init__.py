"""Service layer: pure business logic, no LangChain dependency.

Services are intentionally framework-agnostic so that:

* ``tools/`` can wrap them as ``@tool`` for the agent
* ``api/`` can expose them as REST endpoints (Phase 9)
* tests can call them directly without spinning up an LLM

Each service owns its own filesystem layout (under the gitignored runtime
directories defined in ``backend.config``).
"""
