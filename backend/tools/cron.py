"""Three cron tools mirroring ``code.py``: schedule / list / cancel.

The actual scheduler lives in :mod:`backend.services.cron_scheduler`;
these tools are thin wrappers that translate exceptions into agent-
friendly strings.

Whenever a job's wall-clock minute matches, ``CronInjectMiddleware``
(Phase 6) drains the queue *before* the next model call and injects the
job's prompt as a user message tagged ``[Scheduled]``.
"""

from __future__ import annotations

from langchain_core.tools import tool

from backend.services import cron_scheduler


@tool
def schedule_cron(
    cron: str,
    prompt: str,
    recurring: bool = True,
    durable: bool = False,
) -> str:
    """Register a cron-style scheduled job.

    Args:
        cron: Standard 5-field cron expression
            ``minute hour day-of-month month day-of-week``. Supported
            syntax per field: ``*``, ``*/N``, ``a,b,c``, ``a-b``, an
            integer.
        prompt: The text that will be injected as a user message every
            time the schedule fires. Be specific — e.g.
            ``"Check the deploy status and summarize."``
        recurring: ``True`` (default) keeps firing until cancelled;
            ``False`` makes it a one-shot reminder.
        durable: When ``True`` the job is persisted to
            ``.scheduled_tasks.json`` and survives a process restart.
    """
    scheduler = cron_scheduler.get_scheduler()
    try:
        job = scheduler.schedule(
            cron=cron, prompt=prompt, recurring=recurring, durable=durable
        )
    except ValueError as e:
        return f"Error: {e}"
    persistence = "durable" if durable else "session-only"
    cadence = "recurring" if recurring else "one-shot"
    return (
        f"Scheduled {job.id}: {cron!r} → {prompt!r} ({cadence}, {persistence})"
    )


@tool
def list_crons() -> str:
    """List every registered cron job (recurring + one-shot, durable + session)."""
    scheduler = cron_scheduler.get_scheduler()
    jobs = scheduler.list_jobs()
    if not jobs:
        return "No cron jobs scheduled."
    lines = []
    for job in jobs:
        cadence = "recurring" if job.recurring else "one-shot"
        persistence = "durable" if job.durable else "session"
        lines.append(
            f"  {job.id}: {job.cron!r} → {job.prompt[:60]!r} "
            f"[{cadence}, {persistence}]"
        )
    return "\n".join(lines)


@tool
def cancel_cron(job_id: str) -> str:
    """Cancel a previously-scheduled cron job by ID."""
    scheduler = cron_scheduler.get_scheduler()
    if scheduler.cancel(job_id):
        return f"Cancelled {job_id}"
    return f"Cron job {job_id} not found"


PHASE6_CRON_TOOLS = [schedule_cron, list_crons, cancel_cron]
