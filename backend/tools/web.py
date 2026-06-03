"""Web search and page fetch tools (Phase F9).

Two thin ``@tool`` wrappers around :mod:`backend.services.web_search`:

* ``web_search`` — top N results for a free-form query.
* ``fetch_url`` — clean, plain-text body of a single URL.

Both surface ``WebSearchError`` as a normal-looking tool result with
``"Error: ..."`` so the model can recover (e.g. retry with a
different query, or fall back to ``bash curl``) instead of crashing.

The factory only registers these tools when ``TAVILY_API_KEY`` is
non-empty (see ``backend.agent.factory._web_tools_if_configured``).
That way, an installation without a key never advertises a search
capability the model cannot actually use.
"""

from __future__ import annotations

from langchain_core.tools import tool

# Aliased import: the @tool decorator below rebinds ``web_search``
# at module scope, so referring to the service inside the tool body
# requires a different name to avoid a self-referential loop.
from backend.services import web_search as web_search_service

# Cap chars per result (search) and total chars per page (fetch_url).
# These keep the tool output bounded so the agent doesn't blow its
# context window on a noisy site. The agent can call ``fetch_url``
# again on a more specific URL if it needs more detail.
SEARCH_CONTENT_CHAR_CAP = 600
FETCH_PAGE_CHAR_CAP = 12_000


@tool
def web_search(query: str, max_results: int = 5) -> str:
    """Search the live web for information not in your training data.

    Use this when the user asks about recent events, current API
    documentation, library versions, news, weather, or any fact that
    might have changed after your training cutoff. Pick a focused
    keyword query — the search engine works best with 2–8 specific
    terms, not a full sentence.

    Returns a numbered list of hits, each with title, URL, and a short
    snippet. Follow up with ``fetch_url(<url>)`` if you need a full
    page.

    Args:
        query: The search query (2–8 terms tends to work best).
        max_results: How many hits to return (1–10; default 5).
    """
    try:
        results = web_search_service.search(query=query, max_results=max_results)
    except web_search_service.WebSearchError as exc:
        return f"Error: {exc}"

    if not results:
        return f"No results for {query!r}."

    lines: list[str] = [f"Top {len(results)} results for {query!r}:"]
    for i, row in enumerate(results, start=1):
        snippet = row.content.strip()
        if len(snippet) > SEARCH_CONTENT_CHAR_CAP:
            snippet = snippet[:SEARCH_CONTENT_CHAR_CAP].rstrip() + "…"
        lines.append(f"\n{i}. {row.title}")
        lines.append(f"   {row.url}")
        if snippet:
            lines.append(f"   {snippet}")
    return "\n".join(lines)


@tool
def fetch_url(url: str) -> str:
    """Fetch the cleaned plain-text body of one web page.

    Use this **after** ``web_search`` when you need the full content
    of a specific result, not just its snippet. The page goes through
    Tavily's extract pipeline — JS rendering and main-content
    extraction are handled server-side, so what you get is just the
    article body without nav / ads / comments.

    Long pages are truncated to ~12 000 characters. If you need more,
    re-fetch with a different anchor URL (e.g. a section permalink).

    Args:
        url: Absolute URL (must include ``http://`` or ``https://``).
    """
    try:
        page = web_search_service.extract(url=url)
    except web_search_service.WebSearchError as exc:
        return f"Error: {exc}"

    body = page.content.strip()
    if len(body) > FETCH_PAGE_CHAR_CAP:
        body = body[:FETCH_PAGE_CHAR_CAP].rstrip() + (
            f"\n\n… (truncated; {len(page.content) - FETCH_PAGE_CHAR_CAP} more chars)"
        )
    return f"Fetched: {page.url}\n\n{body}"


WEB_TOOLS = [web_search, fetch_url]
"""Public list — included by the factory when Tavily is configured."""
