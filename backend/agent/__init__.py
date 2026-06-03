"""Agent factories.

A factory builds a fully-configured ``create_agent(...)`` instance for a
given *profile* — currently:

* ``lead``     — the main interactive agent (CLI / web user faces this)
* ``teammate`` — autonomous worker spawned by the lead (Phase 7)
* ``subagent`` — short-lived focused worker for the ``task`` tool (Phase 3)

Phase 1 only ships the lead profile with the filesystem toolset. Later
phases extend the same factory by appending more tools and middleware.
"""
