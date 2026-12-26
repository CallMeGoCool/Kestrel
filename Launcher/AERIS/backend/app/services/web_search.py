"""
AERIS-local web search service.

This is an isolated AERIS implementation. It does not modify or import the
existing ResearchAssistant search service.

Environment variables are read from the process environment and, when
present, from backend/.env and AERIS/.env. Existing process variables win.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 12
DEFAULT_MAX_RESULTS = 8
MAX_RESULTS_LIMIT = 20


def _environment_file_paths() -> tuple[Path, ...]:
    """Return shared and AERIS-local environment files in precedence order.

    The shared ResearchAssistant file is the single preferred home for
    provider credentials. AERIS-local files remain supported as fallbacks
    for existing installations. Existing process environment always wins.
    """
    backend_root = Path(__file__).resolve().parents[2]
    aeris_root = backend_root.parent
    workspace_root = backend_root.parents[2]
    shared_env = workspace_root / "Projects" / "ResearchAssistant" / ".env"
    return (
        shared_env,
        aeris_root / ".env",
        backend_root / ".env",
    )


def _load_env_files() -> None:
    """Load simple KEY=VALUE entries without requiring python-dotenv."""
    for env_path in _environment_file_paths():
        if not env_path.is_file():
            continue
        try:
            for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value
        except OSError:
            # Never log environment values; the path alone is safe to report.
            logger.warning("Unable to read environment file: %s", env_path)


def provider_status() -> dict[str, Any]:
    """Expose provider readiness without ever returning credential values."""
    providers = (
        ("tavily", "TAVILY_API_KEY", True),
        ("exa", "EXA_API_KEY", True),
        ("langsearch", "LANGSEARCH_API_KEY", True),
        ("firecrawl", "FIRECRAWL_API_KEY", True),
        ("serpapi", "SERPAPI_KEY", True),
        ("github", "GITHUB_PAT", False),
        ("arxiv", None, False),
    )
    return {
        "shared_env_path": str(_environment_file_paths()[0]),
        "providers": [
            {
                "id": name,
                "configured": bool(os.getenv(key)) if key else True,
                "requires_key": requires_key,
            }
            for name, key, requires_key in providers
        ],
        "default_order": list(GENERAL_FALLBACK_ORDER),
    }


_load_env_files()


class SearchServiceError(RuntimeError):
    """Raised when no configured search provider can complete a search."""


def _request_json(
    method: str,
    url: str,
    *,
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    request_headers = {"Accept": "application/json", **(headers or {})}
    body = None
    if payload is not None:
        request_headers.setdefault("Content-Type", "application/json")
        body = json.dumps(payload).encode("utf-8")

    request = Request(url, data=body, headers=request_headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            decoded = json.loads(response.read().decode("utf-8"))
            if not isinstance(decoded, dict):
                raise SearchServiceError("Search provider returned an invalid response.")
            return decoded
    except HTTPError as exc:
        # Do not expose response bodies: providers may echo request details.
        raise SearchServiceError(f"Provider returned HTTP {exc.code}.") from exc
    except (URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise SearchServiceError("Provider request failed or timed out.") from exc


def _clean_results(items: list[dict[str, Any]], limit: int) -> list[dict[str, str]]:
    cleaned: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in items:
        title = str(item.get("title") or item.get("name") or "Untitled").strip()
        url = str(item.get("url") or item.get("link") or "").strip()
        snippet = str(
            item.get("content")
            or item.get("snippet")
            or item.get("text")
            or item.get("description")
            or item.get("markdown")
            or ""
        ).strip()
        if not url.startswith(("https://", "http://")) or url in seen:
            continue
        seen.add(url)
        cleaned.append({"title": title[:500], "url": url, "snippet": snippet[:4000]})
        if len(cleaned) >= limit:
            break
    return cleaned


def _tavily(query: str, limit: int) -> list[dict[str, str]]:
    key = os.getenv("TAVILY_API_KEY")
    if not key:
        raise SearchServiceError("Tavily is not configured.")
    data = _request_json(
        "POST",
        "https://api.tavily.com/search",
        payload={"api_key": key, "query": query, "max_results": limit, "search_depth": "basic"},
    )
    return _clean_results(data.get("results", []), limit)


def _exa(query: str, limit: int) -> list[dict[str, str]]:
    key = os.getenv("EXA_API_KEY")
    if not key:
        raise SearchServiceError("Exa is not configured.")
    data = _request_json(
        "POST",
        "https://api.exa.ai/search",
        headers={"x-api-key": key},
        payload={"query": query, "numResults": limit, "contents": {"text": {"maxCharacters": 3000}}},
    )
    return _clean_results(data.get("results", []), limit)


def _langsearch(query: str, limit: int) -> list[dict[str, str]]:
    key = os.getenv("LANGSEARCH_API_KEY")
    if not key:
        raise SearchServiceError("LangSearch is not configured.")
    data = _request_json(
        "POST",
        "https://api.langsearch.com/v1/web-search",
        headers={"Authorization": f"Bearer {key}"},
        payload={"query": query, "count": limit},
    )
    result = data.get("data", data)
    if isinstance(result, dict):
        pages = result.get("webPages")
        if isinstance(pages, dict):
            result = pages.get("value", pages.get("results", []))
        elif isinstance(pages, list):
            result = pages
        else:
            result = result.get("results", result.get("items", []))
    return _clean_results(result if isinstance(result, list) else [], limit)


def _firecrawl(query: str, limit: int) -> list[dict[str, str]]:
    key = os.getenv("FIRECRAWL_API_KEY")
    if not key:
        raise SearchServiceError("Firecrawl is not configured.")
    data = _request_json(
        "POST",
        "https://api.firecrawl.dev/v2/search",
        headers={"Authorization": f"Bearer {key}"},
        payload={"query": query, "limit": limit},
    )
    results = data.get("data", data.get("results", []))
    if isinstance(results, dict):
        results = results.get("web", results.get("results", []))
    return _clean_results(results if isinstance(results, list) else [], limit)


def _serpapi(query: str, limit: int) -> list[dict[str, str]]:
    key = os.getenv("SERPAPI_KEY")
    if not key:
        raise SearchServiceError("SerpApi is not configured.")
    params = urlencode({"engine": "google", "q": query, "api_key": key, "num": limit})
    data = _request_json("GET", f"https://serpapi.com/search.json?{params}")
    return _clean_results(data.get("organic_results", []), limit)


def _github(query: str, limit: int) -> list[dict[str, str]]:
    params = urlencode({"q": query, "per_page": limit, "sort": "stars"})
    headers = {"Accept": "application/vnd.github+json"}
    token = os.getenv("GITHUB_PAT")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = _request_json(
        "GET",
        f"https://api.github.com/search/repositories?{params}",
        headers=headers,
    )
    items = [
        {
            "title": item.get("full_name"),
            "url": item.get("html_url"),
            "description": item.get("description") or "",
        }
        for item in data.get("items", [])
    ]
    return _clean_results(items, limit)


def _arxiv(query: str, limit: int) -> list[dict[str, str]]:
    # ArXiv is public and does not require an API key.
    from urllib.parse import quote

    url = (
        "https://export.arxiv.org/api/query?"
        + urlencode({"search_query": f"all:{query}", "start": 0, "max_results": limit})
    )
    request = Request(url, headers={"Accept": "application/atom+xml"})
    try:
        with urlopen(request, timeout=DEFAULT_TIMEOUT) as response:
            xml = response.read().decode("utf-8", errors="replace")
    except (HTTPError, URLError, TimeoutError) as exc:
        raise SearchServiceError("ArXiv request failed or timed out.") from exc

    # Parse the Atom feed with the standard library.
    import xml.etree.ElementTree as ET

    root = ET.fromstring(xml)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    items = []
    for entry in root.findall("a:entry", ns):
        title = " ".join((entry.findtext("a:title", default="", namespaces=ns)).split())
        summary = " ".join((entry.findtext("a:summary", default="", namespaces=ns)).split())
        link = next(
            (node.attrib.get("href", "") for node in entry.findall("a:link", ns)
             if node.attrib.get("rel") == "alternate"),
            "",
        )
        items.append({"title": title, "url": link, "snippet": summary})
    return _clean_results(items, limit)


PROVIDERS = {
    "tavily": _tavily,
    "exa": _exa,
    "langsearch": _langsearch,
    "firecrawl": _firecrawl,
    "serpapi": _serpapi,
}
GENERAL_FALLBACK_ORDER = ("tavily", "exa", "langsearch", "firecrawl", "serpapi")


async def search(
    query: str,
    *,
    max_results: int = DEFAULT_MAX_RESULTS,
    intent: str = "web",
    provider: str | None = None,
) -> dict[str, Any]:
    """
    Search the web and return a provider-neutral response.

    intent='web' uses general web providers; intent='academic' prefers ArXiv;
    intent='code' searches GitHub repositories first. A provider can be
    explicitly selected by name. Calls run off the event loop because the
    initial adapters use the Python standard-library HTTP client.
    """
    query = query.strip() if isinstance(query, str) else ""
    if not query:
        raise ValueError("Search query cannot be empty.")

    limit = max(1, min(int(max_results), MAX_RESULTS_LIMIT))
    intent = intent.lower().strip()

    if provider:
        candidates = (provider.lower().strip(),)
    elif intent == "academic":
        candidates = ("arxiv", "tavily", "exa", "langsearch", "firecrawl", "serpapi")
    elif intent == "code":
        candidates = ("github",) + GENERAL_FALLBACK_ORDER
    else:
        candidates = GENERAL_FALLBACK_ORDER

    results_by_provider = {**PROVIDERS, "github": _github, "arxiv": _arxiv}
    errors: list[str] = []

    for name in candidates:
        adapter = results_by_provider.get(name)
        if adapter is None:
            raise ValueError(f"Unknown search provider: {name}")
        try:
            results = await asyncio.to_thread(adapter, query, limit)
            if results:
                return {
                    "provider": name,
                    "query": query,
                    "intent": intent,
                    "count": len(results),
                    "results": results,
                }
            errors.append(f"{name}: no results")
        except SearchServiceError as exc:
            errors.append(f"{name}: {exc}")
            logger.info("AERIS search provider %s unavailable: %s", name, exc)
        except Exception:
            errors.append(f"{name}: unexpected provider error")
            logger.exception("Unexpected AERIS search provider failure: %s", name)

    raise SearchServiceError(
        "No configured search provider returned results. "
        "Configure at least one provider API key in the AERIS environment. "
        + " | ".join(errors)
    )


async def search_openwebui(query: str, max_results: int = DEFAULT_MAX_RESULTS) -> list[dict[str, Any]]:
    """Compatibility helper for Open WebUI-style search consumers."""
    response = await search(query, max_results=max_results)
    return [
        {"title": item["title"], "link": item["url"], "snippet": item["snippet"]}
        for item in response["results"]
    ]
