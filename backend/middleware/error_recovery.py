"""Phase 8 — error recovery: retry / fallback / reactive-compact / max-token.

``code.py`` ships a hand-rolled ``with_retry`` / ``RecoveryState`` /
``run_with_recovery`` block that the agent loop calls around every model
invocation. It does four things:

1. **Retry** transient failures (HTTP 429, 529, timeouts, connection
   resets) with exponential backoff.
2. **Fall back** to a cheaper model after N consecutive failures, then
   eventually fail loudly.
3. **Reactively compact** the conversation when the provider says
   ``prompt_too_long`` and retry. Only do this once per turn — if it
   fails twice in a row we surface the error rather than spinning.
4. **Escalate** ``max_tokens`` when the model stops mid-message, then
   ask it to "continue from where you left off" once before giving up.

LangChain 1.x already ships ``ModelRetryMiddleware`` and
``ModelFallbackMiddleware`` (1)+(2). We configure them with our own
exception classifier so we retry only on transient failures, never on
schema or validation errors. (3) and (4) need custom middleware.

The four pieces compose. Outermost-to-innermost order in the lead's
middleware list:

    ModelRetryMiddleware            (transient: 429/529/timeout)
    ModelFallbackMiddleware         (after retries exhausted on a model)
    ReactiveCompactMiddleware       (prompt_too_long → compact + retry)
    MaxTokensEscalationMiddleware   (truncated AIMessage → max_tokens bump)

Why this order: retry is a *pure transient* mechanism — if it succeeds,
nothing else has to fire. Fallback only matters when retries on the
*current* model are exhausted; sitting outside reactive-compact means
the fallback model also gets a compacted prompt if we needed one. The
max-token middleware sits innermost because it inspects the response
``AIMessage`` (a successful call from retry's POV) — the layers above
just pass through.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from langchain.agents.middleware import (
    AgentMiddleware,
    ModelFallbackMiddleware,
    ModelRequest,
    ModelResponse,
    ModelRetryMiddleware,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from backend.config import fallback_model_identifier, settings
from backend.services import summarizer


# --- exception / response classifiers ---------------------------------------


# We deliberately match on substrings of the exception class name *and*
# its string representation rather than importing concrete exceptions
# from every provider library. This keeps the module model-agnostic and
# survives renames in upstream SDKs.

_RATE_LIMIT_HINTS = (
    "ratelimiterror",
    "rate_limit",
    "rate limit",
    "too many requests",
    "429",
)

_OVERLOAD_HINTS = (
    "overloaded",
    "overloadederror",
    "service unavailable",
    "529",
    "503",
)

_TIMEOUT_HINTS = (
    "timeout",
    "timed out",
    "apitimeout",
    "connection reset",
    "connection aborted",
    "remotedisconnected",
)

_PROMPT_TOO_LONG_HINTS = (
    "prompt_too_long",
    "prompt is too long",
    "context length exceeded",
    "context_length_exceeded",
    "maximum context length",
    "max_tokens_to_sample",
    "string too long",
    "too many tokens",
    "request too large",
)


def _exc_signature(exc: BaseException) -> str:
    """Return a lowercase string blending the exception's class name and message.

    Substring lookups against this single blob give us reasonable
    classification across providers without hardcoding their libraries.
    """
    return f"{type(exc).__name__} {exc}".lower()


def is_transient_failure(exc: BaseException) -> bool:
    """True for 429 / 5xx / timeout-ish errors that warrant a retry.

    Deliberately *excludes* prompt_too_long: those go through the
    reactive-compact path, not the retry path.
    """
    if is_prompt_too_long(exc):
        return False
    blob = _exc_signature(exc)
    return any(
        h in blob for h in _RATE_LIMIT_HINTS + _OVERLOAD_HINTS + _TIMEOUT_HINTS
    )


def is_prompt_too_long(exc: BaseException) -> bool:
    """True when the provider says the prompt won't fit the context window."""
    blob = _exc_signature(exc)
    return any(h in blob for h in _PROMPT_TOO_LONG_HINTS)


def is_max_tokens_stop(message: Any) -> bool:
    """True when an ``AIMessage`` was truncated by the model's max-token cap.

    Different providers stash the stop reason in different places; we
    look in both ``response_metadata`` (LangChain canonical) and
    ``additional_kwargs`` (some adapters use this) and accept the
    variants OpenAI / Anthropic / DeepSeek emit.
    """
    if not isinstance(message, AIMessage):
        return False
    md = getattr(message, "response_metadata", {}) or {}
    extras = getattr(message, "additional_kwargs", {}) or {}
    candidates = (
        md.get("stop_reason"),
        md.get("finish_reason"),
        extras.get("stop_reason"),
        extras.get("finish_reason"),
    )
    return any(
        isinstance(c, str) and c.lower() in {"max_tokens", "length"}
        for c in candidates
    )


# --- constructors for the LangChain-provided middleware ----------------------


def build_retry_middleware(
    *,
    max_retries: int = 3,
    initial_delay: float = 1.0,
    backoff_factor: float = 2.0,
    max_delay: float = 30.0,
) -> ModelRetryMiddleware:
    """Configured ``ModelRetryMiddleware`` for transient failures only.

    Defaults (3 retries, 1 → 2 → 4 → 8 s plus jitter, capped at 30 s)
    match ``code.py``'s ``with_retry``.
    """
    return ModelRetryMiddleware(
        max_retries=max_retries,
        retry_on=is_transient_failure,
        initial_delay=initial_delay,
        backoff_factor=backoff_factor,
        max_delay=max_delay,
        jitter=True,
        # If retries exhaust, surface the exception. ModelFallbackMiddleware
        # sitting outside this layer will get a chance to swap models
        # before we give up.
        on_failure="error",
    )


def build_fallback_middleware() -> ModelFallbackMiddleware | None:
    """Build ``ModelFallbackMiddleware`` when ``FALLBACK_MODEL_NAME`` is set.

    Returns ``None`` otherwise so the factory can simply skip wiring it
    in. We don't fall back to "the same model" — that would be
    indistinguishable from another retry.
    """
    fallback_id = fallback_model_identifier()
    if not fallback_id:
        return None
    return ModelFallbackMiddleware(fallback_id)


# --- ReactiveCompactMiddleware ----------------------------------------------


REACTIVE_COMPACT_MARKER = "[reactive-compact applied — full history preserved on disk]"


class ReactiveCompactMiddleware(AgentMiddleware):
    """Recover from ``prompt_too_long`` by compacting once, then retrying.

    Strategy:

    * Catch a ``prompt_too_long``-shaped exception from the inner
      handler.
    * Summarize the current conversation via the summarizer service.
    * Replace ``request.messages`` with a single ``HumanMessage`` that
      says "here's a summary of the conversation so far" + the
      generated summary; keep the system message intact.
    * Retry the handler exactly **once**. If it fails again with the
      same shape, propagate.

    The original message log is **not** touched — we only mutate the
    ``ModelRequest`` for this one call. The summarizer-based
    auto-compaction (``SummarizationMiddleware``) is a higher-level
    invariant: this layer is a *safety net* for when the heuristic
    threshold doesn't fire fast enough.
    """

    def __init__(self, model: BaseChatModel | None = None) -> None:
        super().__init__()
        # The summarizer needs a model. Default to building one lazily
        # at call time so the middleware can be instantiated cheaply
        # in tests; pass an explicit model when you have one.
        self._explicit_model = model

    def _resolve_model(self, request: ModelRequest) -> BaseChatModel:
        # Prefer the model already attached to the request — that's what
        # the rest of the stack will use, and we want consistent
        # provider behavior. Fall back to whatever was passed at
        # construction time (test-friendly), then to a freshly built
        # one.
        if request.model is not None:
            return request.model
        if self._explicit_model is not None:
            return self._explicit_model
        from backend.agent.model_builder import build_model

        return build_model()

    def _compact_request(self, request: ModelRequest) -> ModelRequest:
        """Return a new ``ModelRequest`` with messages replaced by a summary."""
        model = self._resolve_model(request)
        try:
            summary = summarizer.summarize_messages(model, request.messages)
        except Exception as exc:  # noqa: BLE001
            # Summarizer itself failed (e.g. provider also rejecting our
            # request). Fall back to a cheap textual digest so we have
            # *something* shorter to retry with — better than re-raising
            # the original prompt_too_long unchanged.
            summary = (
                f"(summarizer unavailable: {type(exc).__name__}; "
                "showing only recent messages)"
            )
        new_messages = [
            HumanMessage(content=f"{REACTIVE_COMPACT_MARKER}\n\n{summary}")
        ]
        return request.override(messages=new_messages)

    def wrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], ModelResponse],
    ) -> ModelResponse:
        try:
            return handler(request)
        except Exception as exc:  # noqa: BLE001
            if not is_prompt_too_long(exc):
                raise
            # One reactive compact + retry. If the retry also fails,
            # let it propagate (do *not* loop — that's how runaway
            # billing happens).
            compacted = self._compact_request(request)
            return handler(compacted)


# --- MaxTokensEscalationMiddleware ------------------------------------------


CONTINUE_PROMPT = (
    "Your previous reply was cut off because it hit the per-call "
    "max_tokens cap. Continue from where you left off, in plain "
    "text — do not re-introduce yourself or restart the response."
)


class MaxTokensEscalationMiddleware(AgentMiddleware):
    """Recover from a ``stop_reason='max_tokens'`` AIMessage.

    Two-step escalation, matching ``code.py``:

    1. Re-issue the call with ``max_tokens`` bumped to
       ``settings.escalated_max_tokens``.
    2. If the second call *also* returns truncated, append a
       ``"Continue from where you left off"`` user message and retry
       once more, then give up cleanly (the truncated message is
       returned as-is).

    The middleware is a no-op for healthy responses. We only inspect
    the *last* message in the response (the AI's reply for this turn).
    """

    def __init__(
        self,
        *,
        escalated_max_tokens: int | None = None,
    ) -> None:
        super().__init__()
        self._escalated = escalated_max_tokens or settings.escalated_max_tokens

    @staticmethod
    def _last_ai(response: ModelResponse) -> AIMessage | None:
        """Pull the last ``AIMessage`` from a ``ModelResponse``.

        ``ModelResponse.result`` is a list of messages from this turn
        (usually one ``AIMessage``, possibly plus a structured-output
        ``ToolMessage``). We defend against unexpected shapes by
        walking from the end and accepting either a list-shaped
        response or the modern ``ModelResponse`` dataclass.
        """
        if response is None:
            return None
        msgs: Any
        if isinstance(response, list):
            msgs = response
        else:
            msgs = getattr(response, "result", None) or getattr(
                response, "messages", None
            )
        if not msgs:
            return None
        for m in reversed(msgs):
            if isinstance(m, AIMessage):
                return m
        return None

    def _bumped(self, request: ModelRequest) -> ModelRequest:
        """Return a new request with ``max_tokens`` set to the escalated value."""
        new_settings = dict(request.model_settings or {})
        new_settings["max_tokens"] = self._escalated
        return request.override(model_settings=new_settings)

    def _continue_request(self, request: ModelRequest) -> ModelRequest:
        """Append the 'continue from where you left off' nudge."""
        new_messages = list(request.messages) + [HumanMessage(content=CONTINUE_PROMPT)]
        return request.override(messages=new_messages)

    def wrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], ModelResponse],
    ) -> ModelResponse:
        first = handler(request)
        first_ai = self._last_ai(first)
        if first_ai is None or not is_max_tokens_stop(first_ai):
            return first

        # Step 1: bump max_tokens.
        bumped = handler(self._bumped(request))
        bumped_ai = self._last_ai(bumped)
        if bumped_ai is None or not is_max_tokens_stop(bumped_ai):
            return bumped

        # Step 2: ask for a continuation.
        return handler(self._continue_request(self._bumped(request)))


# --- factory ----------------------------------------------------------------


def build_error_recovery_middlewares(
    *,
    enable_fallback: bool = True,
    enable_reactive_compact: bool = True,
    enable_max_tokens_escalation: bool = True,
) -> list[AgentMiddleware]:
    """Build the full Phase 8 middleware stack in outer→inner order.

    The returned list is ready to be spliced into the lead's middleware
    list; each entry is independently togglable so tests / specialized
    deployments can opt out.

    Order is fixed; see the module docstring.
    """
    out: list[AgentMiddleware] = [build_retry_middleware()]
    if enable_fallback:
        fb = build_fallback_middleware()
        if fb is not None:
            out.append(fb)
    if enable_reactive_compact:
        out.append(ReactiveCompactMiddleware())
    if enable_max_tokens_escalation:
        out.append(MaxTokensEscalationMiddleware())
    return out
