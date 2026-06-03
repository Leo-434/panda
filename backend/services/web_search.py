"""Web search via Tavily.

Tavily is an LLM-friendly search API: results come pre-cleaned with
short content snippets, and an optional ``extract`` endpoint returns
a single page's content as plain text. Both are perfect for an agent
that needs to research without spinning up its own scraper.

This module is the **service layer** — pure functions, no LangChain
imports, callable from a unit test without a model. The matching
LangChain ``@tool`` wrappers live in :mod:`backend.tools.web` and
just format the dataclass results into a model-friendly string.

Configuration:

* ``TAVILY_API_KEY`` (env var or ``.env``) — required. When unset,
  every call raises :class:`WebSearchError`. The agent factory uses
  ``is_configured()`` to skip registering the tools at all when no
  key is present, so the model never sees a feature it can't use.

API surface:

* :func:`search` — full-text search across the web.
* :func:`extract` — fetch the cleaned text of one URL.

Both wrap Tavily's HTTP API via the ``httpx`` client that's already
in our dependency tree (FastAPI's ``TestClient`` pulls it in).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from backend.config import settings

TAVILY_BASE_URL = "https://api.tavily.com"
DEFAULT_TIMEOUT_SECONDS = 20.0
MAX_RESULTS_CAP = 10


class WebSearchError(RuntimeError):
    """Raised for any failure in the search/extract workflow.

    Tools catch this and return the message verbatim so the agent
    sees a clear "why it failed" string rather than a stack trace.
    """


@dataclass(frozen=True)
class SearchResult:
    """One row from a Tavily search response."""

    title: str
    url: str
    content: str
    score: float


@dataclass(frozen=True)
class FetchedPage:
    """The cleaned body of one URL, returned by Tavily's extract API."""

    url: str
    content: str


# --- public helpers ---------------------------------------------------------


def is_configured() -> bool:
    """Whether ``TAVILY_API_KEY`` is non-empty."""
    return bool(_api_key())


def search(query: str, max_results: int = 5) -> list[SearchResult]:
    """Run a Tavily search and return up to ``max_results`` rows.

    Args:
        query: Free-form text. Tavily handles tokenization; we don't
            need to do any pre-processing.
        max_results: Cap at ``MAX_RESULTS_CAP`` (10) — both to bound
            token cost on the agent side and because Tavily charges
            per-result on premium tiers.

    Raises:
        WebSearchError: API key missing, HTTP error, or malformed body.
    """
    if not query or not query.strip():
        raise WebSearchError("web_search requires a non-empty query")
    capped = max(1, min(int(max_results), MAX_RESULTS_CAP))
    body = _post(
        "/search",
        {
            "query": query.strip(),
            "max_results": capped,
            # ``basic`` is fast + free-tier friendly; ``advanced`` is
            # twice the cost. The agent can re-search with a different
            # query if it needs more depth.
            "search_depth": "basic",
            # We don't ask for the auto-summary "answer" — agents do
            # better with raw snippets they can reason over.
            "include_answer": False,
            "include_raw_content": False,
        },
    )
    rows = body.get("results") or []
    if not isinstance(rows, list):
        raise WebSearchError(f"tavily: unexpected results shape: {type(rows).__name__}")
    out: list[SearchResult] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        out.append(
            SearchResult(
                title=str(row.get("title") or ""),
                url=str(row.get("url") or ""),
                content=str(row.get("content") or ""),
                score=float(row.get("score") or 0.0),
            )
        )
    return out


def extract(url: str) -> FetchedPage:
    """Fetch a single URL's cleaned content via Tavily's extract API.

    Tavily handles JS rendering, ad-blocking, and main-content
    extraction server-side; the result is plain text that's already
    suitable for an LLM context window.

    Raises:
        WebSearchError: API key missing, URL invalid, HTTP error, or
            Tavily reports the URL as unfetchable.
    """
    if not url or not url.strip():
        raise WebSearchError("fetch_url requires a non-empty url")
    body = _post(
        "/extract",
        {"urls": [url.strip()], "include_images": False},
    )
    failed = body.get("failed_results") or []
    if isinstance(failed, list) and failed:
        # Tavily returns ``[{"url": "...", "error": "..."}]``.
        first = failed[0] if isinstance(failed[0], dict) else {}
        why = first.get("error") or "unknown extract failure"
        raise WebSearchError(f"tavily extract failed for {url}: {why}")

    rows = body.get("results") or []
    if not rows:
        raise WebSearchError(f"tavily extract returned no content for {url}")
    first = rows[0] if isinstance(rows[0], dict) else {}
    content = str(first.get("raw_content") or first.get("content") or "")
    if not content.strip():
        raise WebSearchError(f"tavily extract returned empty content for {url}")
    return FetchedPage(url=str(first.get("url") or url), content=content)


# --- internals --------------------------------------------------------------


def _api_key() -> str:
    """Return the configured key or empty string. Read fresh each call.

    Reading via ``settings`` rather than caching at import time means
    tests can monkeypatch the singleton without spelunking through
    module globals, and a key set after process start (e.g. via a
    test-only fixture) is honored on next call.
    """
    return settings.tavily_api_key.strip()


def _post(path: str, body: dict[str, Any]) -> dict[str, Any]:
    """POST to Tavily and return the JSON body. Centralized error shaping.

    Why a single helper: the two public functions both want the same
    auth header injection, the same timeout, and the same error
    translation. Keeping it here means tests can monkeypatch this
    one function instead of httpx itself.
    """
    key = _api_key()
    if not key:
        raise WebSearchError(
            "TAVILY_API_KEY is not set; web search is disabled"
        )
    payload = {"api_key": key, **body}
    try:
        with httpx.Client(timeout=DEFAULT_TIMEOUT_SECONDS) as client:
            response = client.post(f"{TAVILY_BASE_URL}{path}", json=payload)
    except httpx.HTTPError as exc:
        raise WebSearchError(f"tavily network error: {exc}") from exc

    if response.status_code == 401:
        raise WebSearchError("tavily: API key was rejected (401)")
    if response.status_code == 429:
        raise WebSearchError("tavily: rate limit exceeded (429) — try again later")
    if response.status_code >= 400:
        raise WebSearchError(
            f"tavily: HTTP {response.status_code}: {response.text[:200]}"
        )
    try:
        data = response.json()
    except ValueError as exc:
        raise WebSearchError(f"tavily: invalid JSON response: {exc}") from exc
    if not isinstance(data, dict):
        raise WebSearchError(f"tavily: unexpected response shape: {type(data).__name__}")
    return data
