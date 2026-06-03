"""Permission gate for tool calls.

Mirrors ``code.py``'s ``permission_hook``:

* Hard deny list — commands containing any of these patterns are blocked
  unconditionally and a denial ``ToolMessage`` is returned to the model.
* Destructive list — commands that *might* be dangerous (rm, chmod 777,
  redirects into /etc, ...) are escalated to a human via a confirmer
  callback. If the user declines, we return a denial; otherwise we
  delegate to the regular handler.
* Path safety — ``write_file`` / ``edit_file`` paths are run through
  ``safe_path`` before the handler executes, so a path-escape attempt
  fails fast with a clear message.
* MCP destructive prefix — anything matching ``mcp__deploy*`` is treated
  as destructive (it's the deploy server). Phase 5 will add a per-MCP
  policy table; this Phase-2 default is intentionally conservative.

Three HITL strategies are supported via the ``confirmer`` knob:

* **callable**: synchronous callback ``(reason, detail) -> bool``. Used
  by the CLI (``input()``) and by unit tests that want a deterministic
  yes/no.
* **None** (default): call ``langgraph.types.interrupt(...)`` to pause
  the graph and surface a ``permission_required`` event to the client.
  The web backend resumes via ``Command(resume={"approve": bool, ...})``
  on a follow-up ``/chat/resume`` request.
* **``auto_deny_confirmer``**: explicit callable that always returns
  ``False``. Use this when no human is present (teammates, batch jobs).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage
from langgraph.prebuilt.tool_node import ToolCallRequest
from langgraph.types import Command, interrupt

from backend.utils.safe_path import PathEscapeError, safe_path

# Patterns that are *always* refused. Matching is substring-based to keep
# the rule simple — the goal is "stop catastrophes", not "block every
# possible variant", since the model can be reasoned with.
DENY_LIST: tuple[str, ...] = (
    "rm -rf /",
    "rm -rf ~",
    "sudo ",
    "shutdown ",
    "reboot",
    "mkfs",
    "dd if=",
    ":(){ :|:& };:",  # fork bomb
)

# Patterns that *might* be destructive — ask the user before running.
DESTRUCTIVE: tuple[str, ...] = (
    "rm ",
    "rm -",
    "> /etc/",
    "chmod 777",
    "chmod -R",
    "git push --force",
    "git reset --hard",
)

# MCP tools whose names start with one of these prefixes always go through
# HITL. Phase 5 will let the user override this per server.
DESTRUCTIVE_MCP_PREFIXES: tuple[str, ...] = ("mcp__deploy",)


Confirmer = Callable[[str, str], bool]
"""``confirmer(reason, detail) -> approve``."""


def auto_deny_confirmer(reason: str, detail: str) -> bool:
    """Confirmer that always rejects. Use for non-interactive contexts."""
    return False


class PermissionMiddleware(AgentMiddleware):
    """Block, gate, or pass tool calls based on a small policy.

    HITL strategy:

    * If a ``confirmer`` is supplied, it's called synchronously on every
      ``ask`` verdict. CLI uses this to print to the terminal.
    * If ``confirmer`` is ``None``, the middleware calls
      :func:`langgraph.types.interrupt` to pause the graph. The web
      backend's ``iter_events`` adapter forwards the interrupt as a
      ``permission_required`` SSE event; ``POST /chat/resume`` resumes
      execution with ``Command(resume=...)``.
    """

    def __init__(
        self,
        confirmer: Confirmer | None = None,
        deny_list: tuple[str, ...] = DENY_LIST,
        destructive: tuple[str, ...] = DESTRUCTIVE,
        destructive_mcp_prefixes: tuple[str, ...] = DESTRUCTIVE_MCP_PREFIXES,
    ) -> None:
        super().__init__()
        # ``None`` means "use ``interrupt()``"; an explicit callable
        # short-circuits that path.
        self._confirmer = confirmer
        self._deny = deny_list
        self._destructive = destructive
        self._mcp_destructive = destructive_mcp_prefixes

    # --- policy ---

    def _classify(self, name: str, args: dict) -> tuple[str, str | None]:
        """Return ``("deny" | "ask" | "allow", reason_or_None)``."""
        if name == "bash":
            cmd = str(args.get("command", ""))
            for pat in self._deny:
                if pat in cmd:
                    return "deny", f"matches deny-list pattern {pat!r}"
            for pat in self._destructive:
                if pat in cmd:
                    return "ask", f"matches destructive pattern {pat!r}"
            return "allow", None

        if name in ("write_file", "edit_file"):
            path = str(args.get("path", ""))
            try:
                safe_path(path)
            except PathEscapeError as e:
                return "deny", str(e)
            return "allow", None

        # MCP tools that look destructive
        for prefix in self._mcp_destructive:
            if name.startswith(prefix):
                return "ask", f"MCP tool '{name}' looks destructive"

        return "allow", None

    @staticmethod
    def _denied_message(request: ToolCallRequest, reason: str) -> ToolMessage:
        return ToolMessage(
            content=f"Permission denied: {reason}",
            tool_call_id=request.tool_call["id"],
            name=request.tool_call["name"],
            status="error",
        )

    # --- HITL adapters ---

    def _ask_via_interrupt(
        self,
        name: str,
        args: dict,
        reason: str,
        tool_call_id: str | None,
    ) -> tuple[bool, str]:
        """Pause the graph; return ``(approve, feedback)`` once resumed.

        The value passed to ``interrupt`` is what the client sees as the
        ``permission_required`` payload. The expected ``Command(resume=...)``
        shape is ``{"approve": bool, "feedback": str | None}``.

        On the first call this raises ``GraphInterrupt``; on re-execution
        after resume, ``interrupt`` returns the resume value and we
        decode it here.
        """
        payload: dict[str, Any] = {
            "tool_name": name,
            "args": args,
            "reason": reason,
            "tool_call_id": tool_call_id,
            "detail": self._format_detail(name, args),
        }
        resume_value = interrupt(payload)
        # Resume value: either a dict {"approve": ..., "feedback": ...}
        # or — for safety — anything truthy/falsy is treated as approve.
        if isinstance(resume_value, dict):
            approve = bool(resume_value.get("approve"))
            feedback = str(resume_value.get("feedback") or "")
        else:
            approve = bool(resume_value)
            feedback = ""
        return approve, feedback

    # --- middleware hook ---

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command],
    ) -> ToolMessage | Command:
        name = request.tool_call["name"]
        args = request.tool_call.get("args") or {}
        verdict, reason = self._classify(name, args)

        if verdict == "deny":
            return self._denied_message(request, reason or "blocked by policy")

        if verdict == "ask":
            tool_call_id = request.tool_call.get("id")
            if self._confirmer is not None:
                approved = self._confirmer(
                    reason or f"approve {name}?",
                    self._format_detail(name, args),
                )
                feedback = ""
            else:
                approved, feedback = self._ask_via_interrupt(
                    name, args, reason or f"approve {name}?", tool_call_id
                )
            if not approved:
                why = "user declined"
                if feedback:
                    why = f"{why}: {feedback}"
                return self._denied_message(request, why)

        return handler(request)

    @staticmethod
    def _format_detail(name: str, args: dict) -> str:
        if name == "bash":
            return str(args.get("command", ""))
        return f"{name}({args!r})"
