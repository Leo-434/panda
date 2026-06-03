"""Middleware: cross-cutting concerns plugged into ``create_agent``.

Each phase adds modules here:

    Phase 2: prompt_assembly, permission, logging_hook, memory_injection,
             todo_reminder
    Phase 3: compaction
    Phase 6: cron_inject, background_inject
    Phase 7: inbox_inject
    Phase 8: error_recovery

See ``docs/02-feature-mapping.md`` for the full table.
"""
