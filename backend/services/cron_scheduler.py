"""Cron scheduler: 5-field cron expressions fired into the agent loop.

This is a teaching reimplementation, deliberately small. We parse a
5-field cron string (``minute hour day-of-month month day-of-week``)
ourselves rather than depend on ``croniter`` — the parser fits in <100
lines, makes the supported syntax obvious, and lets the unit tests
double as documentation.

Supported syntax per field:

* ``*``               — any value
* ``*/N``             — every N (must divide cleanly)
* ``a,b,c``           — explicit list
* ``a-b``             — inclusive range
* a single integer    — exact match

Bounds (per field, 0-indexed where it matters):

* minute       0..59
* hour         0..23
* day-of-month 1..31
* month        1..12
* day-of-week  0..6, where 0 = Sunday (matches `cron(8)`)

Lifecycle:

* The scheduler runs as a background thread (`start_scheduler`),
  ticking once a second. On each tick it walks every registered job,
  asks ``cron_matches`` whether *now* matches the schedule, and if so
  appends the job to ``cron_queue`` (deduped per ``YYYY-MM-DD HH:MM``
  marker so a job that matches two seconds in the same minute fires
  exactly once).
* `consume_cron_queue()` drains the queue. Called by
  ``CronInjectMiddleware`` immediately before each model call.
* Durable jobs are written to ``.scheduled_tasks.json``. They survive
  process restart; session-only jobs do not.
"""

from __future__ import annotations

import json
import random
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from backend.config import DURABLE_CRON_PATH, settings


# --- data --------------------------------------------------------------------


@dataclass
class CronJob:
    """One scheduled job. Persisted to disk only when ``durable=True``."""

    id: str
    cron: str
    prompt: str
    recurring: bool = True
    durable: bool = False


def _new_job_id() -> str:
    return f"cron_{random.randint(0, 999999):06d}"


# --- parsing & matching ------------------------------------------------------

# Per-field bounds and human names. Used by both validate and match.
_FIELD_BOUNDS: list[tuple[int, int]] = [
    (0, 59),  # minute
    (0, 23),  # hour
    (1, 31),  # day-of-month
    (1, 12),  # month
    (0, 6),   # day-of-week
]
_FIELD_NAMES: list[str] = ["minute", "hour", "day-of-month", "month", "day-of-week"]


def _validate_field(spec: str, lo: int, hi: int) -> str | None:
    """Return an error string or ``None`` if ``spec`` is valid for [lo, hi]."""
    spec = spec.strip()
    if not spec:
        return "empty field"
    if spec == "*":
        return None
    if spec.startswith("*/"):
        step = spec[2:]
        if not step.isdigit() or int(step) <= 0:
            return f"invalid step {spec!r}"
        return None
    if "," in spec:
        for part in spec.split(","):
            err = _validate_field(part, lo, hi)
            if err:
                return err
        return None
    if "-" in spec:
        left, right = spec.split("-", 1)
        if not (left.isdigit() and right.isdigit()):
            return f"invalid range {spec!r}"
        a, b = int(left), int(right)
        if a < lo or b > hi or a > b:
            return f"range {spec!r} out of bounds [{lo}, {hi}]"
        return None
    if not spec.isdigit():
        return f"invalid field {spec!r}"
    value = int(spec)
    if value < lo or value > hi:
        return f"value {value} out of bounds [{lo}, {hi}]"
    return None


def validate_cron(expression: str) -> str | None:
    """Return ``None`` if valid, else a human-readable error string."""
    fields = expression.strip().split()
    if len(fields) != 5:
        return f"expected 5 fields, got {len(fields)}"
    for spec, (lo, hi), name in zip(fields, _FIELD_BOUNDS, _FIELD_NAMES, strict=True):
        err = _validate_field(spec, lo, hi)
        if err:
            return f"{name}: {err}"
    return None


def _field_matches(spec: str, value: int) -> bool:
    """True if ``value`` satisfies one cron field (already-validated)."""
    spec = spec.strip()
    if spec == "*":
        return True
    if spec.startswith("*/"):
        step = int(spec[2:])
        return step > 0 and value % step == 0
    if "," in spec:
        return any(_field_matches(part, value) for part in spec.split(","))
    if "-" in spec:
        left, right = spec.split("-", 1)
        return int(left) <= value <= int(right)
    return value == int(spec)


def cron_matches(expression: str, dt: datetime) -> bool:
    """Whether the cron expression fires at the wall-clock minute of ``dt``.

    Day-of-month and day-of-week have ``cron(8)``-style OR semantics: when
    both are restrictive, either matching is enough; when only one is
    restrictive, only that one applies; when both are ``*``, the date
    constraint trivially holds.
    """
    fields = expression.strip().split()
    if len(fields) != 5:
        return False
    minute, hour, dom, month, dow = fields
    if not (
        _field_matches(minute, dt.minute)
        and _field_matches(hour, dt.hour)
        and _field_matches(month, dt.month)
    ):
        return False
    # Map Python weekday: Monday=0..Sunday=6 → cron Sunday=0..Saturday=6
    cron_dow = (dt.weekday() + 1) % 7
    if dom == "*" and dow == "*":
        return True
    if dom == "*":
        return _field_matches(dow, cron_dow)
    if dow == "*":
        return _field_matches(dom, dt.day)
    return _field_matches(dom, dt.day) or _field_matches(dow, cron_dow)


# --- scheduler ---------------------------------------------------------------


class CronScheduler:
    """Process-local registry + ticker thread. One per process."""

    def __init__(self, durable_path: Path | None = None) -> None:
        self._durable_path: Path = durable_path or DURABLE_CRON_PATH
        self._jobs: dict[str, CronJob] = {}
        self._queue: list[CronJob] = []
        # ``YYYY-MM-DD HH:MM`` marker per job, so multiple ticks within the
        # same minute don't enqueue twice.
        self._last_fired: dict[str, str] = {}
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    # --- introspection ---

    def list_jobs(self) -> list[CronJob]:
        with self._lock:
            return list(self._jobs.values())

    def get(self, job_id: str) -> CronJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    # --- mutating API ---

    def schedule(
        self,
        cron: str,
        prompt: str,
        recurring: bool = True,
        durable: bool = False,
    ) -> CronJob:
        err = validate_cron(cron)
        if err:
            raise ValueError(err)
        job = CronJob(
            id=_new_job_id(),
            cron=cron.strip(),
            prompt=prompt,
            recurring=recurring,
            durable=durable,
        )
        with self._lock:
            self._jobs[job.id] = job
        if durable:
            self._save_durable()
        return job

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            job = self._jobs.pop(job_id, None)
            self._last_fired.pop(job_id, None)
        if job is None:
            return False
        if job.durable:
            self._save_durable()
        return True

    def consume_queue(self) -> list[CronJob]:
        """Drain and return whatever the ticker has enqueued so far."""
        with self._lock:
            fired = list(self._queue)
            self._queue.clear()
        return fired

    def peek_queue_size(self) -> int:
        """Number of fired-but-not-yet-drained jobs.

        Used by ``GET /pending`` so the frontend can decide whether to
        kick the lead with an idle ``/agent/tick``. Read-only mirror of
        :meth:`consume_queue`; nothing is removed.
        """
        with self._lock:
            return len(self._queue)

    # --- ticking ---

    def _tick(self, now: datetime | None = None) -> list[CronJob]:
        """One pass over registered jobs. Returns the newly-fired jobs.

        Exposed for testing; the live scheduler never calls this directly.
        """
        now = now or datetime.now()
        marker = now.strftime("%Y-%m-%d %H:%M")
        fired: list[CronJob] = []
        with self._lock:
            for job in list(self._jobs.values()):
                try:
                    matches = cron_matches(job.cron, now)
                except Exception:
                    # A bad cron string slipped past validate_cron — skip
                    # quietly to keep the ticker alive.
                    continue
                if not matches:
                    continue
                if self._last_fired.get(job.id) == marker:
                    continue
                self._queue.append(job)
                fired.append(job)
                self._last_fired[job.id] = marker
                if not job.recurring:
                    self._jobs.pop(job.id, None)
                    if job.durable:
                        # Persist outside the lock to avoid I/O while held.
                        pass
        # If a one-shot durable job was popped, write the file now.
        if any(j.durable and not j.recurring for j in fired):
            self._save_durable()
        return fired

    def _run(self) -> None:
        """Ticker loop body. Sleeps ``settings.cron_tick_seconds`` between ticks."""
        while not self._stop_event.is_set():
            try:
                self._tick()
            except Exception:
                # Never let a bad job kill the scheduler thread.
                pass
            self._stop_event.wait(timeout=settings.cron_tick_seconds)

    def start(self) -> None:
        """Start the ticker thread (idempotent)."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        thread = threading.Thread(
            target=self._run, name="learn-agent-cron", daemon=True
        )
        thread.start()
        self._thread = thread

    def stop(self) -> None:
        """Signal the ticker to stop. Used by tests."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    # --- durability ---

    def _save_durable(self) -> None:
        durable_jobs = [asdict(j) for j in self._jobs.values() if j.durable]
        try:
            self._durable_path.parent.mkdir(parents=True, exist_ok=True)
            self._durable_path.write_text(
                json.dumps(durable_jobs, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError:
            # Best-effort: a write failure shouldn't crash the agent.
            pass

    def load_durable(self) -> int:
        """Read durable jobs from disk back into memory. Returns count loaded."""
        if not self._durable_path.exists():
            return 0
        try:
            payload = json.loads(self._durable_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return 0
        loaded = 0
        for item in payload:
            try:
                job = CronJob(**item)
            except TypeError:
                continue
            if validate_cron(job.cron) is None:
                with self._lock:
                    self._jobs[job.id] = job
                loaded += 1
        return loaded


# --- module-level singleton --------------------------------------------------

_scheduler: CronScheduler | None = None
_singleton_lock = threading.Lock()


def get_scheduler() -> CronScheduler:
    """Return the process-wide ``CronScheduler`` (lazy-initialized).

    The first call also loads any durable jobs from disk and starts the
    ticker thread, so callers don't have to remember to do it themselves.
    """
    global _scheduler
    with _singleton_lock:
        if _scheduler is None:
            _scheduler = CronScheduler()
            _scheduler.load_durable()
            _scheduler.start()
        return _scheduler


def reset_scheduler() -> None:
    """Test helper: stop the scheduler thread and drop the singleton."""
    global _scheduler
    with _singleton_lock:
        if _scheduler is not None:
            _scheduler.stop()
        _scheduler = None
