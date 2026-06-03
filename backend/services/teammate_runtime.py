"""Teammate-thread runtime.

A *teammate* is an autonomous agent that runs in its own daemon thread,
talks to the lead via the JSONL message bus, and can claim tasks from
the shared task graph. Phase 7 ships a single ``TeammateRuntime`` class
that owns one teammate end-to-end:

* the agent (built by ``backend.agent.factory.build_teammate_agent``)
* its conversation history (a list of LangChain messages)
* its protocol state (``waiting_plan_request_id`` when a plan is mid-
  flight; ``stop_requested`` when the lead has asked it to shut down)
* its idle behavior — once the model says "I'm done", we scan the
  task graph for an unclaimed task this teammate can take, and feed it
  in as the next user message

Why a custom loop instead of just calling ``agent.invoke`` once? Because
multi-agent coordination is intrinsically asynchronous:

1. The teammate must drain its mailbox **between** model turns.
2. ``submit_plan`` must *pause* the teammate until lead replies — a
   condition that doesn't fit the regular agent loop.
3. The teammate may run for a long time, picking up new tasks, so it
   needs an idle path that periodically re-checks the world.

Mirrors ``code.py``'s ``spawn_teammate_thread`` + ``idle_poll`` pair,
but with the LangChain ``create_agent`` doing the actual model+tool
work for each turn.
"""

from __future__ import annotations

import contextvars
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from backend.config import WORKTREES_DIR
from backend.services import message_bus, protocol, task_store

# How often the teammate polls its mailbox while idle and how long it
# stays idle before exiting. Both match ``code.py``'s defaults.
IDLE_POLL_SECONDS = 1.0
IDLE_TIMEOUT_SECONDS = 60.0
PLAN_WAIT_POLL_SECONDS = 0.5
# Cap how many model+tool turns happen for one piece of work before we
# yield back to the idle path. This is a safety belt against runaways.
MAX_TURNS_PER_TASK = 30


# --- per-thread protocol context --------------------------------------------

# The ``submit_plan`` tool needs to communicate "we just submitted plan
# req_NNNNNN" back to the runtime that owns the teammate, but tools don't
# have a direct handle to it. We thread that handle via a contextvar that
# the runtime sets on its own thread before invoking the agent.
_active_runtime: contextvars.ContextVar["TeammateRuntime | None"] = contextvars.ContextVar(
    "teammate_active_runtime", default=None
)


def current_runtime() -> "TeammateRuntime | None":
    """Return the ``TeammateRuntime`` of the currently-executing teammate
    thread, or ``None`` when called outside of one (e.g. from the lead)."""
    return _active_runtime.get()


# --- runtime ----------------------------------------------------------------


@dataclass
class TeammateRuntime:
    """One teammate. Created by ``spawn`` and tracked in ``ACTIVE_TEAMMATES``."""

    name: str
    role: str
    initial_prompt: str

    # Built lazily so the constructor stays cheap and tests can avoid
    # spinning up a model just to instantiate one.
    _agent: Any = field(default=None, init=False, repr=False)
    _history: list = field(default_factory=list, init=False, repr=False)

    # Coordination flags. All only mutated from the teammate thread except
    # ``stop_requested``, which the lead may flip via the bus drain step.
    waiting_plan_request_id: str | None = field(default=None, init=False)
    stop_requested: bool = field(default=False, init=False)

    # Lifecycle
    _thread: threading.Thread | None = field(default=None, init=False, repr=False)
    started_at: float = field(default_factory=time.time, init=False)
    finished_at: float | None = field(default=None, init=False)

    # Allow the runtime to be substituted for a no-LLM stub in tests by
    # overriding ``_invoke_agent`` (default uses ``self._agent.invoke``).
    _invoke_override: Any = field(default=None, init=False, repr=False)

    # --- lifecycle ---

    def start(self) -> None:
        """Begin the teammate thread (idempotent)."""
        if self._thread is not None and self._thread.is_alive():
            return
        thread = threading.Thread(
            target=self._thread_main,
            name=f"learn-agent-teammate-{self.name}",
            daemon=True,
        )
        self._thread = thread
        thread.start()

    def join(self, timeout: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout=timeout)

    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    # --- thread body ---

    def _thread_main(self) -> None:
        """The actual loop. Bind contextvar, then call ``_run`` body."""
        token = _active_runtime.set(self)
        try:
            self._build_agent()
            self._seed_history()
            self._run()
        finally:
            self.finished_at = time.time()
            ACTIVE_TEAMMATES.pop(self.name, None)
            _active_runtime.reset(token)

    def _build_agent(self) -> None:
        # Imported lazily so ``backend.agent.factory`` can import this
        # module if it ever needs to (no circular import today, but
        # cheap insurance).
        from backend.agent.factory import build_teammate_agent

        self._agent = build_teammate_agent(name=self.name, role=self.role)

    def _seed_history(self) -> None:
        self._history = [HumanMessage(content=self.initial_prompt)]

    def _run(self) -> None:
        idle_started: float | None = None
        while not self.stop_requested:
            # Drain mailbox — protocol replies and inbox messages handled here.
            new_messages = self._drain_mailbox()
            if self.stop_requested:
                break
            if new_messages:
                self._history.extend(new_messages)
                idle_started = None  # not idle anymore

            # Plan-approval gate: wait for lead's response.
            if self.waiting_plan_request_id is not None:
                time.sleep(PLAN_WAIT_POLL_SECONDS)
                continue

            # Decide whether to call the model. We do *not* call it on
            # every loop iteration — only when there's something new in
            # the history that needs a response.
            should_invoke = self._needs_model_response()
            if should_invoke:
                self._run_one_turn()
                idle_started = None
                continue

            # Idle path: try to auto-claim an unclaimed task. If none,
            # wait for IDLE_TIMEOUT_SECONDS before exiting.
            claimed = self._try_auto_claim()
            if claimed:
                idle_started = None
                continue

            if idle_started is None:
                idle_started = time.time()
            elif time.time() - idle_started >= IDLE_TIMEOUT_SECONDS:
                self._notify_lead("Done.", msg_type="result")
                return
            time.sleep(IDLE_POLL_SECONDS)

    # --- mailbox drain & protocol ---

    def _drain_mailbox(self) -> list:
        """Drain inbox and translate each entry into history messages.

        Handles two protocol messages directly:

        * ``shutdown_request`` — sends a ``shutdown_response`` and sets
          ``stop_requested``; we exit on the next loop iteration.
        * ``plan_approval_response`` — clears ``waiting_plan_request_id``
          when the IDs match, and appends an
          ``[Plan approved|rejected] ...`` HumanMessage so the model
          sees the verdict on its next turn.

        Everything else lands as ``[Inbox from <sender>] ...`` HumanMessages.
        """
        bus = message_bus.get_bus()
        proto = protocol.get_protocol()
        messages = bus.read_inbox(self.name)
        out: list = []
        for m in messages:
            mtype = m.get("type", "message")
            meta = m.get("metadata") or {}
            req_id = meta.get("request_id", "")

            if mtype == "shutdown_request":
                bus.send(
                    self.name,
                    "lead",
                    "Shutting down.",
                    msg_type="shutdown_response",
                    metadata={"request_id": req_id, "approve": True},
                )
                proto.match_response("shutdown_response", req_id, approve=True)
                self.stop_requested = True
                return out

            if mtype == "plan_approval_response":
                approve = bool(meta.get("approve", False))
                feedback = m.get("content", "")
                proto.match_response(
                    "plan_approval_response", req_id, approve=approve, feedback=feedback
                )
                if req_id == self.waiting_plan_request_id:
                    self.waiting_plan_request_id = None
                tag = "approved" if approve else "rejected"
                body = f"[Plan {tag}{f' — {feedback}' if feedback else ''}]"
                out.append(HumanMessage(content=body))
                continue

            # Plain message / lead chatter
            sender = m.get("from", "?")
            out.append(HumanMessage(content=f"[Inbox from {sender}] {m.get('content', '')}"))
        return out

    # --- model turn ---

    def _needs_model_response(self) -> bool:
        """True iff the latest message is a user message awaiting a reply.

        We don't re-invoke the model when the last message was the
        teammate's own AI text (model said "done" already).
        """
        if not self._history:
            return False
        last = self._history[-1]
        return isinstance(last, HumanMessage) or isinstance(last, ToolMessage)

    def _run_one_turn(self) -> None:
        """One ``agent.invoke`` call. Update history with the result."""
        invoke = self._invoke_override or self._agent.invoke
        try:
            result = invoke({"messages": self._history})
        except Exception as e:  # noqa: BLE001
            # A bad turn shouldn't kill the teammate. Surface as an
            # internal AI message so the model can react on the next
            # turn (most likely with a final text message that lets us
            # idle out).
            self._history.append(
                AIMessage(content=f"[teammate error] {type(e).__name__}: {e}")
            )
            return
        new_history = result.get("messages", self._history)
        self._history = list(new_history)
        # waiting_plan_request_id may now be set by submit_plan; the loop
        # will pick that up on its next iteration and gate the model.

    # --- task claim ---

    def _try_auto_claim(self) -> bool:
        """Find one ``pending`` unowned task this teammate can claim.

        Returns ``True`` when a task was claimed and a message describing
        it was appended to history.
        """
        for task in task_store.list_tasks():
            if task.status != "pending" or task.owner is not None:
                continue
            if not task_store.can_start(task.id):
                continue
            try:
                claimed = task_store.claim_task(task.id, owner=self.name)
            except (ValueError, task_store.TaskNotFoundError):
                continue
            wt_note = ""
            if claimed.worktree:
                wt_path = WORKTREES_DIR / claimed.worktree
                wt_note = f"\nWorktree bound: {wt_path}\n"
            self._history.append(
                HumanMessage(
                    content=(
                        f"<auto-claimed>Task {claimed.id}: "
                        f"{claimed.subject}{wt_note}\n{claimed.description}"
                        "</auto-claimed>"
                    )
                )
            )
            return True
        return False

    # --- helpers used by submit_plan tool ---

    def submit_plan_request(self, plan: str) -> str:
        """Called by the ``submit_plan`` tool from inside the agent.

        Sends a ``plan_approval_request`` to the lead, registers the
        request with the protocol layer, and sets
        ``waiting_plan_request_id`` so the runtime loop blocks on the
        next iteration.
        """
        rid = protocol.new_request_id()
        protocol.get_protocol().register(
            request_id=rid,
            type_="plan_approval",
            sender=self.name,
            target="lead",
            payload=plan,
        )
        message_bus.get_bus().send(
            self.name,
            "lead",
            plan,
            msg_type="plan_approval_request",
            metadata={"request_id": rid},
        )
        self.waiting_plan_request_id = rid
        return rid

    def _notify_lead(self, content: str, msg_type: str = "message") -> None:
        message_bus.get_bus().send(self.name, "lead", content, msg_type=msg_type)


# --- registry ---------------------------------------------------------------

# Process-wide map of running teammates. Mutated by ``spawn`` /
# ``_thread_main`` cleanup.
ACTIVE_TEAMMATES: dict[str, TeammateRuntime] = {}
_registry_lock = threading.Lock()


def spawn(name: str, role: str, prompt: str) -> TeammateRuntime:
    """Create and start a teammate. Raises ``ValueError`` on duplicate name."""
    with _registry_lock:
        if name in ACTIVE_TEAMMATES:
            raise ValueError(f"teammate {name!r} already exists")
        runtime = TeammateRuntime(name=name, role=role, initial_prompt=prompt)
        ACTIVE_TEAMMATES[name] = runtime
    runtime.start()
    return runtime


def get(name: str) -> TeammateRuntime | None:
    with _registry_lock:
        return ACTIVE_TEAMMATES.get(name)


def list_active() -> list[TeammateRuntime]:
    with _registry_lock:
        return list(ACTIVE_TEAMMATES.values())


def reset_registry() -> None:
    """Test helper: stop the world. Existing threads are signaled to
    stop but the helper does not wait — tests that need synchronous
    teardown should ``join`` each runtime they created."""
    with _registry_lock:
        for rt in list(ACTIVE_TEAMMATES.values()):
            rt.stop_requested = True
        ACTIVE_TEAMMATES.clear()
