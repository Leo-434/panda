"""Model construction (split out of ``factory.py`` to avoid circular imports).

The ``compact`` and ``task`` tools need a model instance at call time; if
they import from ``factory.py``, and ``factory.py`` imports them to
register them on the agent, Python's import system trips. The fix is
straightforward: model construction has no agent-level dependencies, so
it lives in its own module that both sides can import.
"""

from __future__ import annotations

from typing import Any

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from backend.config import resolve_model_spec, settings


def _provider_kwargs(provider: str) -> dict[str, Any]:
    """Return per-provider keyword arguments for ``init_chat_model``.

    LangChain's ``init_chat_model`` reads provider env vars by default, but
    we still pass them explicitly so:

    * users get a clear error if the relevant key is missing,
    * the OpenAI provider can use ``OPENAI_BASE_URL`` (DeepSeek/Qwen/
      OpenRouter compatibility), and
    * ``DEEPSEEK_API_KEY`` is honored for the native DeepSeek provider.
    """
    p = provider.lower()
    if p == "openai":
        kwargs: dict[str, Any] = {}
        if settings.openai_api_key:
            kwargs["api_key"] = settings.openai_api_key
        if settings.openai_base_url:
            kwargs["base_url"] = settings.openai_base_url
        return kwargs
    if p == "deepseek":
        kwargs = {}
        if settings.deepseek_api_key:
            kwargs["api_key"] = settings.deepseek_api_key
        return kwargs
    if p == "anthropic":
        kwargs = {}
        if settings.anthropic_api_key:
            kwargs["api_key"] = settings.anthropic_api_key
        return kwargs
    if p in ("google_genai", "google"):
        kwargs = {}
        if settings.google_api_key:
            kwargs["api_key"] = settings.google_api_key
        return kwargs
    return {}


def build_model() -> BaseChatModel:
    """Initialize the chat model from settings.

    The provider is derived from ``MODEL_PROVIDER`` or from a
    ``provider:model`` prefix on ``MODEL_NAME``; see
    :func:`backend.config.resolve_model_spec`.
    """
    provider, model = resolve_model_spec(settings.model_name, settings.model_provider)
    return init_chat_model(model, model_provider=provider, **_provider_kwargs(provider))
