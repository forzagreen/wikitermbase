"""What Sentry keeps of the traffic, and how a trace says where it comes from.

Only searches are traced, so that the quota is not spent on static files. Each
trace has the tags `referer.source` (SOURCES) and `client`.
"""

import re

from starlette.requests import Request

try:
    from . import plain_html
except ImportError:
    import plain_html  # pytest imports `app` with backend/ on sys.path

API_SEARCH = "/api/v1/search/aggregated"
MCP = "/mcp"

# In the user agent of the gadget's browser tests (gadget/tests/matrix.js),
# which search the live site from ar.wikipedia, as a reader does.
TEST_AGENT = "wikitermbase-tests"

# The site a search was sent from, by the start of its Referer.
REFERER_SOURCES = {
    "https://ar.wikipedia.org/": "arwiki",
    "https://ar.wiktionary.org/": "arwiktionary",
    "https://wikitermbase.toolforge.org/": "toolforge",
}
LOCAL_RE = re.compile(r"https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?(/|$)")


def source(scope: dict) -> str | None:
    """Where a search comes from, None for a request that is not traced.

    test, mcp, plain (a search page read without JavaScript, by an assistant
    that opens a link for instance), then by referer: arwiki, arwiktionary,
    toolforge, dev (a local copy of the site), other, none.
    """
    if scope.get("type") != "http":
        return None
    request = Request(scope)
    path = request.url.path
    plain = (
        path in (plain_html.HOME, plain_html.RAW_SEARCH)
        and request.query_params.get("q", "").strip()
        and plain_html.wants_data(request.headers, request.query_params)
    )
    if path not in (API_SEARCH, MCP) and not plain:
        return None
    if TEST_AGENT in request.headers.get("user-agent", ""):
        return "test"
    if path == MCP:
        return "mcp"
    if plain:
        return "plain"
    referer = request.headers.get("referer", "")
    for start, name in REFERER_SOURCES.items():
        if referer.startswith(start):
            return name
    if LOCAL_RE.match(referer):
        return "dev"
    return "other" if referer else "none"


# "Mozilla/5.0 … (KHTML, like Gecko; compatible; Claude-User/1.0; +…)"
COMPATIBLE_RE = re.compile(r"compatible;\s*([^\s/;()]+)")
PRODUCT_RE = re.compile(r"[^\s/;()]+")


def client(user_agent: str) -> str:
    """The program that sent a request, without its version: "Claude-User",
    "python-httpx", or "browser" for any of them (Sentry has its own `browser`)."""
    if match := COMPATIBLE_RE.search(user_agent):
        return match[1][:200]
    if user_agent.startswith("Mozilla/"):
        return "browser"
    match = PRODUCT_RE.search(user_agent)
    return match[0][:200] if match else "none"  # Sentry caps tag values at 200


def traces_sampler(sampling_context: dict) -> float:
    scope = sampling_context.get("asgi_scope") or {}
    return 1.0 if source(scope) else 0.0


def before_send_transaction(event: dict, _hint: dict) -> dict | None:
    """Keep of /mcp the calls of a tool, for which Sentry's MCP integration adds
    a span. An assistant also connects and lists the tools, without searching."""
    if not event.get("transaction", "").endswith(MCP):
        return event
    if not any(span.get("op") == "mcp.server" for span in event.get("spans", ())):
        return None
    # The route is not one of FastAPI's: Sentry names it by its whole URL.
    event["transaction"] = MCP
    event["transaction_info"] = {"source": "route"}
    return event
