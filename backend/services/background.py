"""Background task runner for slow shell commands.

The ``bash`` tool's default behavior is synchronous with a 120 s timeout
— fine for git, file edits, quick scripts. But ``pip install``,
``npm install``, ``cargo build``, full test suites, etc. routinely take
several minutes; blocking the agent on those wastes wall-clock time and
sometimes hits the timeout.

So we introduce a *background runner*: when the agent (or a heuristic)
opts in, the bash tool returns *immediately* with a placeholder
``[Background task bg_NNNN started]`` message and the work continues in
a daemon thread. When the work completes, the thread stores the result
keyed by ``bg_id``. The ``BackgroundInjectMiddleware`` (Phase 6) drains
completed results before each model call and injects them into the
conversation as ``<task_notification>`` user messages.

Mirrors ``code.py``'s ``is_slow_operation`` / ``should_run_background``
/ ``start_background_task`` / ``collect_background_results`` quartet.
"""

from __future__ import annotations

import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from backend.config import WORKDIR

# Heuristic: substrings whose presence in a bash command flags it as
# "probably slow", and warrants automatic backgrounding even when the
# agent didn't explicitly ask for it. These match ``code.py``.
SLOW_KEYWORDS: tuple[str, ...] = (
    "pip install",
    "npm install",
    "yarn install",
    "pnpm install",
    "uv sync",
    "uv pip install",
    "cargo build",
    "cargo install",
    "go build",
    "go install",
    "make ",
    "make\t",
    "docker build",
    "docker compose up",
    "docker-compose up",
    "pytest",
    "mvn ",
    "gradle ",
)

# Big upper bound — the user can always Ctrl-C the CLI to abort. Real
# multi-hour jobs should not be run from inside the agent anyway.
BACKGROUND_TIMEOUT_SECONDS = 60 * 60


def is_slow_operation(command: str) -> bool:
    """Whether ``command`` matches one of our slow heuristics."""
    if not command:
        return False
    lowered = command.lower()
    return any(keyword in lowered for keyword in SLOW_KEYWORDS)


# --- task state --------------------------------------------------------------


@dataclass
class BackgroundTask:
    """Bookkeeping for one background shell command."""

    id: str
    command: str
    cwd: str
    started_at: float
    status: str = "running"  # "running" | "completed" | "failed"
    output: str = ""
    finished_at: float | None = None
    duration_seconds: float | None = field(init=False, default=None)


# --- runner ------------------------------------------------------------------


class BackgroundTaskRunner:
    """In-memory thread pool for background shell commands.

    There is no persistence: a process restart drops in-flight jobs.
    That matches ``code.py`` and is appropriate for a CLI agent — the
    user can simply ask the agent to re-run a long step after a crash.
    """

    def __init__(self) -> None:
        self._counter = 0
        self._tasks: dict[str, BackgroundTask] = {}
        # ``deque`` so consumption is O(1) and order-preserving.
        self._completed: deque[str] = deque()
        self._lock = threading.Lock()

    def _next_id(self) -> str:
        self._counter += 1
        return f"bg_{self._counter:04d}"

    def submit(self, command: str, cwd: Path | None = None) -> BackgroundTask:
        """Kick off ``command`` in a daemon thread; return its task record."""
        with self._lock:
            task = BackgroundTask(
                id=self._next_id(),
                command=command,
                cwd=str((cwd or WORKDIR).resolve()),
                started_at=time.time(),
            )
            self._tasks[task.id] = task

        threading.Thread(
            target=self._worker,
            args=(task,),
            name=f"learn-agent-{task.id}",
            daemon=True,
        ).start()
        return task

    def _worker(self, task: BackgroundTask) -> None:
        """Run the command, capture output, mark completion."""
        try:
            result = subprocess.run(
                task.command,
                shell=True,
                cwd=task.cwd,
                capture_output=True,
                text=True,
                timeout=BACKGROUND_TIMEOUT_SECONDS,
            )
            output = (result.stdout + result.stderr).strip() or "(no output)"
            status = "completed" if result.returncode == 0 else "failed"
        except subprocess.TimeoutExpired:
            output = f"Error: background command exceeded {BACKGROUND_TIMEOUT_SECONDS}s"
            status = "failed"
        except Exception as e:  # noqa: BLE001
            output = f"Error: {type(e).__name__}: {e}"
            status = "failed"

        with self._lock:
            task.output = output
            task.status = status
            task.finished_at = time.time()
            task.duration_seconds = task.finished_at - task.started_at
            self._completed.append(task.id)

    def get(self, task_id: str) -> BackgroundTask | None:
        with self._lock:
            return self._tasks.get(task_id)

    def list_running(self) -> list[BackgroundTask]:
        with self._lock:
            return [t for t in self._tasks.values() if t.status == "running"]

    def consume_completed(self) -> list[BackgroundTask]:
        """Return finished tasks since the last call (FIFO) and forget them."""
        out: list[BackgroundTask] = []
        with self._lock:
            while self._completed:
                task_id = self._completed.popleft()
                task = self._tasks.pop(task_id, None)
                if task is not None:
                    out.append(task)
        return out

    def peek_completed_size(self) -> int:
        """Number of completed-but-not-yet-drained tasks.

        Used by ``GET /pending`` for the idle-drain mechanism. Pure
        read; matching counterpart of :meth:`consume_completed`.
        """
        with self._lock:
            return len(self._completed)


# --- module-level singleton --------------------------------------------------

_runner: BackgroundTaskRunner | None = None
_singleton_lock = threading.Lock()


def get_runner() -> BackgroundTaskRunner:
    """Return the process-wide ``BackgroundTaskRunner`` (lazy)."""
    global _runner
    with _singleton_lock:
        if _runner is None:
            _runner = BackgroundTaskRunner()
        return _runner


def reset_runner() -> None:
    """Test helper: drop the singleton (in-flight workers keep running)."""
    global _runner
    with _singleton_lock:
        _runner = None


# --- notification rendering --------------------------------------------------


def render_task_notification(task: BackgroundTask, preview_chars: int = 400) -> str:
    """Render a finished task as a ``<task_notification>`` block.

    Long outputs are truncated to ``preview_chars`` so a chatty job
    doesn't drown the next turn. The ``LargeToolResultMiddleware`` only
    sees this through the message log, not as a tool result, so we trim
    here ourselves.
    """
    body = task.output
    truncated = body if len(body) <= preview_chars else body[:preview_chars] + " …"
    duration = (
        f"{task.duration_seconds:.1f}s" if task.duration_seconds else "?"
    )
    return (
        "<task_notification>\n"
        f"  <task_id>{task.id}</task_id>\n"
        f"  <status>{task.status}</status>\n"
        f"  <duration>{duration}</duration>\n"
        f"  <command>{task.command}</command>\n"
        f"  <output>{truncated}</output>\n"
        "</task_notification>"
    )
