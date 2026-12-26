"""The MCP server: البستاني as tools that an AI assistant calls by itself.

It serves the search of the public API, cut down for a language model: "network"
is 1.5 MB on /api/v1/search/aggregated, about 3 KB here. It has no search of its
own: app.py hands over its functions (build_server), so that a tool and the
endpoint it stands for cannot disagree.

Mounted at /mcp by app.py, over the "Streamable HTTP" transport, stateless: two
replicas of four workers serve the site, and the requests of one conversation
reach any of them.
"""

import logging
import re
from collections.abc import Callable
from typing import Annotated
from urllib.parse import urlencode

from fastapi import HTTPException
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import ToolAnnotations
from pydantic import BaseModel, Field
from starlette.applications import Starlette

logger = logging.getLogger(__name__)

SITE_URL = "https://wikitermbase.toolforge.org/"

# The same cap as the gadget and the site, under the API's MAX_QUERY_LENGTH.
MAX_TERM_LENGTH = 200
DEFAULT_LIMIT = 5
MAX_LIMIT = 20
MAX_SOURCES = 3  # Dictionaries quoted per result.
MAX_DOMAINS = 8  # Domains offered to narrow a search.
MAX_BODY_SIZE = 64 * 1024  # A call is a few hundred bytes; the SDK allows 4 MiB.

INSTRUCTIONS = """
البستاني (Al-Bustani) looks up Arabic, English and French terms in published Arabic
specialised dictionaries. Use it to find or check the established Arabic equivalent of a
technical term instead of relying on memory, and name the dictionaries an answer comes from.
When it has no result for a term, say so: do not present a translation of your own as attested.
""".strip()

SEARCH_DESCRIPTION = """
Look up a term in Arabic specialised dictionaries and get its Arabic, English and French
equivalents, with the dictionaries that attest them. Works from any of the three languages.

Search one term at a time, as a dictionary would list it ("machine learning", not a sentence).
The words are matched as a phrase; English plurals and British/American spellings are handled.
If nothing is found, try a shorter or more general term. Words of one or two letters are not
indexed: write an abbreviation out ("artificial intelligence", not "AI").

Each result is one Arabic term. `suggested` marks the one that reliable dictionaries agree on;
when none has it, the evidence is thin or divided, so present the alternatives. Results with
`exact` false only contain the term in a longer expression, or in a definition. When a term has
several senses, pass `domain` to keep the dictionaries of one subject.

`citation` is wikitext for Arabic Wikipedia: use it only when writing an article there, and always
inside a reference, <ref>{{…}}</ref>, or the whole citation shows up in the middle of the text.
""".strip()

DOMAINS_DESCRIPTION = """
List the subjects of the dictionaries (medicine, computing, law…). The `domain` of each is the
value that search_term takes to search within that subject only.
""".strip()


def _is_none(value) -> bool:
    return value is None


# An absent value is left out of the result instead of being sent as null.
OPTIONAL = {"default": None, "exclude_if": _is_none}


class Source(BaseModel):
    dictionary: str
    arabic: str | None = Field(**OPTIONAL, description="As printed there.")
    english: str | None = Field(**OPTIONAL, description="As printed there.")
    page: int | None = Field(**OPTIONAL)
    url: str | None = Field(
        **OPTIONAL, description="The page in a scan, or the entry online."
    )
    citation: str | None = Field(
        **OPTIONAL, description="Arabic Wikipedia wikitext, to put inside <ref></ref>."
    )


class Term(BaseModel):
    arabic: str | None = Field(**OPTIONAL)
    english: str
    french: str | None = Field(**OPTIONAL)
    suggested: bool
    exact: bool = Field(
        description="The searched term itself is listed as an equivalent."
    )
    number_dictionaries: int = Field(
        description="Dictionaries attesting it: those listing the searched term itself when `exact`."
    )
    sources: list[Source] = Field(
        description=f"At most {MAX_SOURCES} of them, the best first."
    )


class SearchResult(BaseModel):
    number_results: int = Field(description="In all, before `limit`.")
    results: list[Term]
    domains: dict[str, int] = Field(
        description="Results per `domain`, the largest first, whatever `domain` was asked."
    )
    more_url: str = Field(
        description="All the results, on the website, for the reader."
    )


class Domain(BaseModel):
    domain: str
    arabic: str
    english: str | None = Field(**OPTIONAL)
    number_dictionaries: int


class DomainList(BaseModel):
    domains: list[Domain]


def citation(occurrence: dict) -> str | None:
    """The wikitext citing a dictionary entry on Arabic Wikipedia, the same as
    citationTemplate() of frontend/src/citations.js: a missing page is asked
    for with {{بلص}}, except in a web glossary, which has none."""
    item = occurrence.get("dictionary_wikidata_id")
    if not item:
        return None
    page = occurrence.get("page")
    if not page and occurrence.get("dictionary_dict_type") != "thesaurus":
        page = "{{بلص}}"
    return f"{{{{استشهاد بويكي بيانات|{item}{f'|ص={page}' if page else ''}}}}}"


PARENTHESES_RE = re.compile(r"\s*\([^()]*\)")


def without_parentheses(occurrence: dict) -> dict:
    """The entry without what a dictionary adds to its translations: "Machine
    Learning (ML)" lists "machine learning"."""
    return {
        **occurrence,
        **{
            field: PARENTHESES_RE.sub("", occurrence[field])
            for field in ("english", "french")
            if occurrence.get(field)
        },
    }


def shape_group(group: dict, match_rank: Callable[[dict], int]) -> Term:
    """A group of /api/v1/search/aggregated as one short result.

    `match_rank` says how closely an entry matches the searched term, 0 when it
    does not. A group also holds the dictionaries that give its Arabic term for
    something else ("mesh" under شبكة, in a search for "network"): they are
    neither counted nor quoted as long as one gives the term itself.
    """

    def rank(occurrence: dict) -> int:
        return match_rank(occurrence) or match_rank(without_parentheses(occurrence))

    occurrences = sorted(group["occurences"], key=rank, reverse=True)
    exact = [occurrence for occurrence in occurrences if rank(occurrence)]
    # The first entry of each dictionary; the group has the most reliable first.
    by_dictionary = {}
    for occurrence in exact or occurrences:
        by_dictionary.setdefault(occurrence["dictionary_id"], occurrence)
    return Term(
        arabic=group.get("arabic_normalised"),
        english=group["english_normalised"],
        french=group.get("french_normalised"),
        suggested=group.get("suggested", False),
        exact=bool(exact),
        number_dictionaries=len(by_dictionary),
        sources=[
            Source(
                dictionary=occurrence["dictionary_name_arabic"],
                arabic=occurrence.get("arabic"),
                english=occurrence.get("english"),
                page=occurrence.get("page"),
                url=occurrence.get("page_url") or occurrence.get("uri"),
                citation=citation(occurrence),
            )
            for occurrence in list(by_dictionary.values())[:MAX_SOURCES]
        ],
    )


def find_term(
    search: Callable[..., dict],
    match_rank: Callable[[dict, str], int],
    term: str,
    domains: list[str],
    limit: int,
) -> SearchResult:
    """Search one term and shorten what is found, for search_term and for the
    page without JavaScript (plain_html.py). `term` is a clean_term().

    An unknown domain is search()'s HTTPException, a 422.
    """
    q = f'"{term}"'
    found = search(
        q=q,
        include_descriptions=False,
        limit=limit,
        offset=0,
        domain=domains or None,
    )
    params = [("q", term), *(("domain", domain) for domain in domains)]
    return SearchResult(
        number_results=found["number_groups"],
        results=[
            shape_group(group, lambda occurrence: match_rank(occurrence, q))
            for group in found["groups"]
        ],
        domains={
            facet["name_tech"]: facet["number_groups"]
            for facet in found["domains"][:MAX_DOMAINS]
        },
        more_url=f"{SITE_URL}?{urlencode(params)}",
    )


def clean_term(term: str) -> str:
    """The term as the phrase search takes it: a quote in it would end the
    phrase."""
    return " ".join(term.replace('"', " ").split())


def build_server(
    search: Callable[..., dict],
    list_domains: Callable[[], dict],
    match_rank: Callable[[dict, str], int],
) -> MCPServer:
    """The server, on top of app.py's search_aggregated(), list_domains() and
    query_match_rank()."""
    server = MCPServer(
        "wikitermbase",
        title="البستاني: مدونة المصطلح العربي",
        instructions=INSTRUCTIONS,
        website_url=SITE_URL,
        version="0.1.0",
        log_level=None,  # app.py configures logging.
        subscriptions=False,  # Nothing here changes under a client.
    )
    read_only = ToolAnnotations(
        read_only_hint=True, idempotent_hint=True, open_world_hint=False
    )

    # Plain functions: the SDK runs them in a thread, as FastAPI does its
    # endpoints, so that a query does not hold up the event loop.
    @server.tool(
        title="Search a term",
        description=SEARCH_DESCRIPTION,
        annotations=read_only,
    )
    def search_term(
        term: Annotated[
            str,
            Field(
                min_length=1,
                max_length=MAX_TERM_LENGTH,
                description="One term, in English, French or Arabic.",
            ),
        ],
        domain: Annotated[
            str | None,
            Field(description="A subject from list_domains, e.g. `medicine`."),
        ] = None,
        limit: Annotated[
            int, Field(ge=1, le=MAX_LIMIT, description="Results to return.")
        ] = DEFAULT_LIMIT,
    ) -> SearchResult:
        term = clean_term(term)
        if not term:
            raise ToolError("The term is empty.")
        logger.info("mcp search_term term=%r domain=%r limit=%d", term, domain, limit)
        try:
            return find_term(
                search, match_rank, term, [domain] if domain else [], limit
            )
        except HTTPException as error:
            if error.status_code != 422:
                raise
            raise ToolError(
                f"Unknown domain: {domain!r}. list_domains gives the values."
            ) from error

    @server.tool(
        name="list_domains",
        title="List the subjects",
        description=DOMAINS_DESCRIPTION,
        annotations=read_only,
    )
    def domains() -> DomainList:
        logger.info("mcp list_domains")
        return DomainList(
            domains=[
                Domain(
                    domain=row["name_tech"],
                    arabic=row["name_arabic"],
                    english=row.get("name_english"),
                    number_dictionaries=row["number_dictionaries"],
                )
                for row in list_domains()["domains"]
            ]
        )

    return server


def http_app(server: MCPServer) -> Starlette:
    """The server as an ASGI app with one route, /mcp. Its session manager has
    to run for as long as the app that takes the route (app.py's lifespan)."""
    return server.streamable_http_app(
        stateless_http=True,
        json_response=True,
        max_request_body_size=MAX_BODY_SIZE,
        # Without settings the SDK answers only to localhost (421 elsewhere).
        # Checking Host and Origin protects a private server from the pages its
        # user visits; this one is public, read-only and open to every origin,
        # like the API.
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=False
        ),
    )
