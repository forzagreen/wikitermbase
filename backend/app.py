import configparser
import contextlib
import dataclasses
import itertools
import logging
import os
import re
import time
from collections import Counter
from collections.abc import Callable
from functools import lru_cache
from typing import Literal

import sentry_sdk
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import OperationalError, ProgrammingError, SQLAlchemyError
from sqlalchemy.orm import scoped_session, sessionmaker
from sqlalchemy.pool import QueuePool

try:
    # gunicorn backend.app:app
    from . import domain_tree, mcp_server, morphology, plain_html, tracing
    from .stems import (
        arabic_forms,
        fold_arabic,
        form_words,
        says_something,
        stem_words,
    )
except ImportError:
    import domain_tree  # pytest imports `app` with backend/ on sys.path
    import mcp_server
    import morphology
    import plain_html
    import tracing
    from stems import (
        arabic_forms,
        fold_arabic,
        form_words,
        says_something,
        stem_words,
    )

# ToolsDB gives a tool 20 connections in all (max_user_connections), and every
# gunicorn worker has its own pool: 2 pods of 4 workers, 3 pods while a deploy
# rolls, so 12 pools at most. One connection each stays under the limit, with
# room for a DB import and a session by hand. A request that finds it busy
# waits for it (POOL_TIMEOUT) instead of failing on the server's limit; it is
# only held while the SQL runs.
POOL_SIZE = 1
POOL_RECYCLE = 3600  # Recycle connections after 1 hour
MAX_OVERFLOW = 0
POOL_TIMEOUT = 30
RETRY_COUNT = 3

# Don't return Arabterm URIs in the results
DISABLE_ARABTERM_URIS = False
# Disable descriptions in all results
DISABLE_DESCRIPTIONS = False

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FRONTEND_DIST = os.path.join(BASE_DIR, "frontend", "dist")
INDEX_HTML = os.path.join(FRONTEND_DIST, "index.html")
ASSETS_DIR = os.path.join(FRONTEND_DIST, "assets")
ICONS_DIR = os.path.join(FRONTEND_DIST, "icons")
WEB_MANIFEST = os.path.join(FRONTEND_DIST, "manifest.webmanifest")
FAVICON = os.path.join(FRONTEND_DIST, "favicon.ico")
ROBOTS_TXT = os.path.join(FRONTEND_DIST, "robots.txt")
LLMS_TXT = os.path.join(FRONTEND_DIST, "llms.txt")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger(__name__)


def setup_sentry():
    """Setup Sentry (only in Toolforge)."""
    if "TOOL_REPLICA_USER" not in os.environ:  # Toolforge only
        return

    sentry_sdk.init(
        dsn="https://8b5085bb300d843114fe9414af77ed76@o91475.ingest.us.sentry.io/4508865550286848",
        # Do not track PII (Personally Identifiable Information)
        send_default_pii=False,
        traces_sampler=tracing.traces_sampler,
        before_send_transaction=tracing.before_send_transaction,
    )


setup_sentry()

APP_DESCRIPTION = """
Read-only, public, unauthenticated API powering [البستاني (Al-Bustani)](https://wikitermbase.toolforge.org)
and the «مسرد الويكي» gadget of Arabic Wikipedia
— a multilingual (Arabic / English / French) terminology lookup service designed to
standardise vocabulary on [Arabic Wikipedia](https://ar.wikipedia.org/wiki/ويكيبيديا:مسرد_الويكي).

Backed by a MariaDB full-text search (`MATCH ... AGAINST` in natural-language mode) over a
dataset curated in the [arabterm](https://github.com/forzagreen/arabterm) repository.

**Need all the data, or many terms?** Please download it instead of sending many searches: the
whole database is on [Hugging Face](https://huggingface.co/datasets/forzagreen/arabterm) (Parquet)
and in the [arabterm](https://github.com/forzagreen/arabterm) repository (SQLite, SQL dumps),
under CC BY 4.0, updated whenever this service is.

AI assistants can use the search as tools through the MCP server at
`https://wikitermbase.toolforge.org/mcp` ([presentation](https://wikitermbase.toolforge.org/ai)).

Source code: [github.com/forzagreen/wikitermbase](https://github.com/forzagreen/wikitermbase).
""".strip()

TAGS_METADATA = [
    {
        "name": "Search",
        "description": "Full-text lookup over the term database.",
    },
    {
        "name": "Metadata",
        "description": "Information about dictionaries, their domains and dataset statistics.",
    },
    {
        "name": "Morphology",
        "description": "Morphological analysis of Arabic terms (farahidi) and the verbs of their roots (arabic-morphology).",
    },
    {
        "name": "Health",
        "description": "Liveness and readiness probes for monitoring.",
    },
]


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    # /mcp (see the end of this module) answers only while this runs. It is
    # started in each worker, after the fork.
    async with mcp_tools.session_manager.run():
        yield


app = FastAPI(
    lifespan=lifespan,
    title="WikiTermBase API",
    summary="Multilingual (Arabic / English / French) terminology lookup for Arabic Wikipedia.",
    description=APP_DESCRIPTION,
    version="1.0.0",
    contact={
        "name": "forzagreen",
        "url": "https://github.com/forzagreen/wikitermbase",
    },
    license_info={
        "name": "MIT",
        "url": "https://github.com/forzagreen/wikitermbase/blob/main/LICENSE",
    },
    openapi_tags=TAGS_METADATA,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def tag_source(request: Request, call_next):
    source = tracing.source(request.scope)
    if source:
        sentry_sdk.set_tag("referer.source", source)
        sentry_sdk.set_tag("referer", request.headers.get("referer", "")[:200])
        agent = request.headers.get("user-agent", "")
        sentry_sdk.set_tag("client", tracing.client(agent))
    return await call_next(request)


def setup_db_engine():
    hostname = "localhost"
    port = 3306
    database = "arabterm"

    if "TOOL_REPLICA_USER" in os.environ:
        # Toolforge — works for both the legacy python3.13 uWSGI webservice
        # (which used to read $HOME/replica.my.cnf) and the Build Service
        # backend (where $HOME is not the tool data dir, but TOOL_REPLICA_USER
        # / TOOL_REPLICA_PASSWORD are still injected as env vars).
        logger.info("We are on Toolforge")
        user = os.environ["TOOL_REPLICA_USER"]
        password = os.environ["TOOL_REPLICA_PASSWORD"]
        hostname = "tools.db.svc.wikimedia.cloud"
        database = f"{user}__arabterm"
    elif os.environ.get("HOME") == "/home/runner":  # Github Actions
        logger.info("We are on Github Actions")
        user, password = "test", "test"
    else:  # localhost
        logger.info("We are on localhost")
        config = configparser.ConfigParser()
        config.read("./var/local.cnf")
        user = config["client"]["user"]
        password = config["client"]["password"]

    engine = create_engine(
        f"mysql+pymysql://{user}:{password}@{hostname}:{port}/{database}",
        poolclass=QueuePool,
        pool_size=POOL_SIZE,
        max_overflow=MAX_OVERFLOW,
        pool_timeout=POOL_TIMEOUT,
        pool_recycle=POOL_RECYCLE,
        pool_pre_ping=True,  # Enable connection health checks
    )

    return engine


# Create the engine and session factory
mariadb_engine = setup_db_engine()


@event.listens_for(mariadb_engine, "connect")
def _force_read_only_session(dbapi_connection, connection_record):
    # MariaDB rejects DML/DDL on non-temp tables for the rest of the session.
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("SET SESSION TRANSACTION READ ONLY")
        dbapi_connection.commit()
    finally:
        cursor.close()


Session = scoped_session(sessionmaker(bind=mariadb_engine))


def execute_with_retry(query, params=None, max_retries=RETRY_COUNT):
    """Execute a read-only query with retry logic."""
    session = Session()
    try:
        for attempt in range(max_retries):
            try:
                result = session.execute(query, params)
                return result
            except OperationalError as e:
                if attempt == max_retries - 1:  # Last attempt
                    raise
                # If error is about connection, retry
                if "MySQL server has gone away" in str(e):
                    session.expire_all()  # Clear any stale state
                    continue
                raise
            except SQLAlchemyError:
                raise
    finally:
        session.close()


# A page of an archive.org scan, or of a PDF (`….pdf#page=12`).
SCAN_PAGE_URL = re.compile(
    r"https://archive\.org/details/.+/page/n\d+(/|$)|https?://.+\.pdf#page=\d+$"
)


# `t.id` is a deterministic tiebreak: InnoDB relevance is close to a raw term
# frequency, so most rows of a broad query tie on it (80% for "نظام"). Without
# it, two runs could order groups differently and the paginated windows of
# /api/v1/search/aggregated would overlap or skip.
SEARCH_SQL = """
        SELECT
            t.*,
            d.name_arabic as dictionary_name_arabic,
            d.name_tech as dictionary_name_tech,
            d.wikidata_id as dictionary_wikidata_id,
            d.dict_type as dictionary_dict_type,
            d.tier as dictionary_tier,
            d.archive_org_url as dictionary_archive_org_url,
            d.page_offset as dictionary_page_offset,
            MATCH({columns})
            AGAINST(:query IN NATURAL LANGUAGE MODE) as relevance
        FROM {tables}
        JOIN dictionary d ON t.dictionary_id = d.id
        WHERE MATCH({columns})
        AGAINST(:query IN NATURAL LANGUAGE MODE)
        {condition}
        ORDER BY relevance DESC, t.id
    """
WORD_COLUMNS = "t.arabic, t.english, t.french, t.description"
SEARCH_WORDS = text(
    SEARCH_SQL.format(columns=WORD_COLUMNS, tables="term t", condition="")
)
# The same search in the index of forms and stems (see stems.py).
STEM_TABLES = "term_stem s JOIN term t ON t.id = s.term_id"
# Without the rows that SEARCH_WORDS gives: most of them, and they take longer to
# send than to find.
SEARCH_FORMS = text(
    SEARCH_SQL.format(
        columns="s.forms",
        tables=STEM_TABLES,
        condition=f"""AND NOT MATCH({WORD_COLUMNS})
        AGAINST(:words IN NATURAL LANGUAGE MODE)""",
    )
)
SEARCH_STEMS = text(
    SEARCH_SQL.format(columns="s.stems", tables=STEM_TABLES, condition="")
)
# What MariaDB answers without that index: unknown column, no such table, no
# fulltext index on the column.
NO_INDEX_ERRORS = (1054, 1146, 1191)


def search_index(search, params: dict[str, str]) -> list:
    """The rows of SEARCH_FORMS or SEARCH_STEMS; none for an empty query, or when
    the index is not there (a dump imported without stem_dump.py)."""
    if not params["query"]:
        return []
    try:
        return execute_with_retry(search, params).mappings().all()
    except (OperationalError, ProgrammingError) as e:
        if e.orig.args[0] not in NO_INDEX_ERRORS:
            raise
        logger.warning("Search without the forms and stems: %s", e.orig)
        return []


def search_terms_mariadb(
    query_text: str, include_descriptions: bool = True
) -> list[dict]:
    """Search for terms in the MariaDB database: the words of the query, then
    their other forms, and related words when there is nothing else.

    Arabic always needs the forms: a word is written with «ال» or without, with
    its hamza or without. In English and French the plurals and spellings of
    expand_query() do. Several words without quotes already find every term that
    has one of them.

    Stems are the last resort in every language, since they bring noise: "universe"
    for "university", «مكتب» for «مكتبة».

    The index of forms could answer alone. The words are still asked for first, so
    that an index that is missing or older than the terms hides none of them.
    """
    words = fulltext_query(query_text)
    results = list(execute_with_retry(SEARCH_WORDS, {"query": words}).mappings().all())
    match = "words" if results else "none"

    is_phrase = _is_quoted(query_text) or len(query_text.split()) == 1
    if is_phrase and ARABIC_RE.search(query_text):
        forms = search_index(
            SEARCH_FORMS, {"query": forms_query(query_text), "words": words}
        )
        if forms:
            match = "words+forms" if results else "forms"
            results += forms
    if not results:
        results = list(search_index(SEARCH_STEMS, {"query": stems_query(query_text)}))
        if results:
            match = "stems"
    # How much the index of forms and stems helps real searches.
    sentry_sdk.set_tag("search.match", match)

    # Remove excluded fields
    excluded_fields = {"created_at", "updated_at"}
    if (not include_descriptions) or DISABLE_DESCRIPTIONS:
        excluded_fields.add("description")
    terms = [
        {k: v for k, v in row.items() if k not in excluded_fields and v is not None}
        for row in results
    ]
    # The scan's URL and offset are only needed to build `page_url`; they
    # would repeat the same two values in every row of a dictionary.
    for term in terms:
        page_url = archive_page_url(
            term.pop("dictionary_archive_org_url", None),
            term.pop("dictionary_page_offset", None),
            term.get("page"),
        )
        # The term's own link to the scan is exact, the offset may drift.
        if term.get("page") is not None and is_scan_page_url(term.get("uri")):
            page_url = term["uri"]
        if page_url:
            term["page_url"] = page_url
        year = publication_year(term.get("dictionary_name_arabic"))
        if year is not None:
            term["dictionary_publication_year"] = year
    return terms


# The year at the end of a dictionary's name: «… (الأمم المتحدة، 2002)».
PUBLICATION_YEAR = re.compile(r"(?<!\d)(1[5-9]\d\d|20\d\d)\)?\s*$")


def publication_year(name_arabic: str | None) -> int | None:
    """Year a dictionary was published, read off the end of its Arabic name.

    arabterm has no column for it: its convention is to end `name_arabic` with
    the year of the edition, which is the publication date (P577) of the
    dictionary's Wikidata item. None for the web glossaries, which have no
    date, and for the few dictionaries whose date is unknown.
    """
    match = PUBLICATION_YEAR.search(name_arabic or "")
    return int(match.group(1)) if match else None


def is_scan_page_url(uri: str | None) -> bool:
    """Whether a term's `uri` is a page of the dictionary's scan or PDF.

    arabterm stores one per term, instead of `archive_org_url` / `page_offset`
    on the dictionary, when no single offset fits the scan (unnumbered plates
    in the middle of khatib_scientific_technical, for example), or when the
    dictionary is a PDF on its publisher's site (damascus_quality, citra_ict).
    Other `uri`s are the term's entry on a website.
    """
    return bool(uri and SCAN_PAGE_URL.match(uri))


def archive_page_url(
    archive_org_url: str | None, page_offset: int | None, page: int | None
) -> str | None:
    """Link to the printed `page` in a dictionary's archive.org scan.

    archive.org numbers the pages of the file from 0 (`n0` is the first page)
    and printed page p is page p + page_offset of the file (Wikidata's "file
    page offset", P8330), so the page is `n{p + page_offset - 1}`. The Cite Q
    module on Arabic Wikipedia builds the same link for {{استشهاد بويكي بيانات}}.
    None when the dictionary has no scan or no offset, or the term no page.
    """
    if not archive_org_url or page_offset is None or page is None:
        return None
    n = page + page_offset - 1
    if n < 0:
        return archive_org_url
    return f"{archive_org_url}/page/n{n}/mode/1up"


# Each dictionary has a browsable page on the arabterm GitHub Pages site,
# keyed by its `name_tech` slug (e.g. `ksaa_music`).
ARABTERM_PAGES_URL = "https://forzagreen.github.io/arabterm/"


def arabterm_url(name_tech: str | None) -> str | None:
    """Public arabterm page for a dictionary, or None when it has no slug."""
    if not name_tech:
        return None
    return f"{ARABTERM_PAGES_URL}{name_tech}/"


# --- Domains -----------------------------------------------------------------
#
# What a dictionary is about («رياضيات», «طب»): arabterm's `domain` table, one
# row per value of "main subject" (P921) on the dictionaries' Wikidata items,
# linked to the dictionaries by `dictionary_domain`. A dictionary has one
# domain or several. The search endpoints tag every result with the domains of
# its dictionary, say how many results each domain has, and can keep only the
# results of some domains (`domain=`).

# The two tables hold a few dozen rows and change only with a DB import, so
# they are read at most once per DOMAINS_TTL seconds, not on every search.
DOMAINS_TTL = 300


@dataclasses.dataclass(frozen=True)
class DomainIndex:
    # Every domain: the `domain` row plus `number_dictionaries` and
    # `number_terms`, the most used first.
    domains: list[dict] = dataclasses.field(default_factory=list)
    # dictionary id -> the tags of its domains, [{"name_tech", "name_arabic"}].
    by_dictionary: dict[int, list[dict]] = dataclasses.field(default_factory=dict)

    @property
    def names(self) -> dict[str, str]:
        """Arabic name of every domain, by slug, in the order of `domains`."""
        return {d["name_tech"]: d["name_arabic"] for d in self.domains}


def fetch_domain_index() -> DomainIndex:
    """Read the domains and what dictionaries they tag.

    A database imported from a dump that predates the domains has neither
    table: the index is then empty and search works as before, untagged.
    """
    try:
        domains = {
            row["id"]: {**row, "number_dictionaries": 0, "number_terms": 0}
            for row in execute_with_retry(
                text(
                    "SELECT id, name_tech, name_arabic, name_english, name_french,"
                    " wikidata_id FROM `domain` ORDER BY id"
                )
            )
            .mappings()
            .all()
        }
        links = (
            execute_with_retry(
                text(
                    "SELECT dd.dictionary_id, dd.domain_id, d.nbr_entries"
                    " FROM dictionary_domain dd"
                    " JOIN dictionary d ON d.id = dd.dictionary_id"
                    " ORDER BY dd.dictionary_id, dd.domain_id"
                )
            )
            .mappings()
            .all()
        )
    except SQLAlchemyError:
        logger.warning("No domain tables in the database: results are not tagged")
        return DomainIndex()

    by_dictionary: dict[int, list[dict]] = {}
    for link in links:
        domain = domains.get(link["domain_id"])
        if domain is None:
            continue
        domain["number_dictionaries"] += 1
        domain["number_terms"] += link["nbr_entries"] or 0
        by_dictionary.setdefault(link["dictionary_id"], []).append(
            {"name_tech": domain["name_tech"], "name_arabic": domain["name_arabic"]}
        )
    ordered = sorted(
        domains.values(), key=lambda d: (-d["number_dictionaries"], d["id"])
    )
    return DomainIndex(domains=ordered, by_dictionary=by_dictionary)


_domain_index_cache: tuple[float, DomainIndex] | None = None


def domain_index() -> DomainIndex:
    """fetch_domain_index(), cached for DOMAINS_TTL seconds."""
    global _domain_index_cache
    now = time.monotonic()
    if _domain_index_cache is None or now >= _domain_index_cache[0]:
        _domain_index_cache = (now + DOMAINS_TTL, fetch_domain_index())
    return _domain_index_cache[1]


def tag_terms(terms: list[dict], index: DomainIndex) -> None:
    """Give every term the domains of its dictionary, as `dictionary_domains`.
    A term whose dictionary has none is left without the key."""
    for term in terms:
        tags = index.by_dictionary.get(term.get("dictionary_id"))
        if tags:
            term["dictionary_domains"] = tags


def filter_terms_by_domain(terms: list[dict], selected: list[str]) -> list[dict]:
    """The terms whose dictionary has one of the `selected` domains (slugs);
    all of them when nothing is selected. Expects tagged terms (tag_terms)."""
    if not selected:
        return terms
    wanted = set(selected)
    return [
        term
        for term in terms
        if any(tag["name_tech"] in wanted for tag in term.get("dictionary_domains", ()))
    ]


def validate_domains(selected: list[str] | None, index: DomainIndex) -> list[str]:
    """The `domain` query values, deduplicated; 422 on one that is not a
    domain of this database."""
    selected = list(dict.fromkeys(selected or []))
    unknown = [slug for slug in selected if slug not in index.names]
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown domain: {', '.join(unknown)}. See /api/v1/domains.",
        )
    return selected


def domain_facets(counts: Counter, index: DomainIndex, count_key: str) -> list[dict]:
    """`counts` (by domain slug) as the response's `domains` list: the domains
    that have results, the largest first, ties in the order of the index."""
    order = {slug: i for i, slug in enumerate(index.names)}
    return [
        {"name_tech": slug, "name_arabic": index.names[slug], count_key: count}
        for slug, count in sorted(
            counts.items(), key=lambda item: (-item[1], order.get(item[0], 0))
        )
        if slug in index.names
    ]


def normalise_arabic(text: str) -> str:
    """Normalise Arabic text by removing diacritics and unwanted characters."""
    # Remove diacritics
    text = re.sub(r"[\u064B-\u0652]", "", text)
    # Remove tatweel
    text = re.sub(r"\u0640", "", text)
    # Remove AL prefix for all words
    text = re.sub(r"\bال", "", text)

    # Replace أ and إ and آ with ا
    text = re.sub(r"[\u0623\u0625\u0622]", "\u0627", text)

    # Remove anything inside parentheses
    text = re.sub(r"\(.*?\)", "", text)
    # Replace non-Arabic and non-Latin characters with space
    text = re.sub(r"[^\u0600-\u06FFA-Za-z\s]", " ", text)
    # Strip and remove extra spaces
    text = re.sub(r"\s+", " ", text.strip())
    return text


def normalise_english(text: str) -> str:
    """Normalise English text by removing unwanted characters."""
    # Strip and remove extra spaces
    text = re.sub(r"\s+", " ", text.strip())
    return text


def normalise_french(text: str) -> str:
    """Normalise French text by removing unwanted characters."""
    # Remove '(m.)', '(f.)', '[m.]', '[f.]'
    text = re.sub(r"\(m\.\)|\(f\.\)|\[m\.\]|\[f\.\]", "", text)
    # Strip and remove extra spaces
    text = re.sub(r"\s+", " ", text.strip())
    return text


# Separator characters this dataset uses to pack multiple synonymous
# translations into a single field: ';', '/', and the Arabic '،' / '؛'.
# Deliberately excludes the plain ',' -- entries also use it for headword
# inversion ("profile, hydraulic") and gender/POS annotations
# ("vitesse commerciale, f"), so splitting on it would fabricate bogus terms.
# A balanced <...> is one unit: a separator inside it belongs to a qualifier
# ("تشغيل, <لنقاط، لجهاز>") and does not start a new translation.
TRANSLATION_RE = re.compile(r"(?:<[^<>]*>|[^;/،؛])+")

# Dictionaries whose <...> is a qualifier giving the sense of a term
# ("تعديل, <لبند>", "تقادم <لرنان>", "يحمى, فعل <مهمات>"). It is not part of the
# term, so it is ignored when grouping. Not every dictionary qualifies: in
# others <...> wraps a proper name that is the term ("عدد <آبي>", Abbe number).
QUALIFIER_DICTIONARIES = {"electropedia"}
# From the "<", or from the comma before it, to the end of the translation.
QUALIFIER_RE = re.compile(r"\s*(?:,[^<]*)?<.*", re.DOTALL)


def split_translations(value: str) -> list[str]:
    """Split a field that may pack multiple synonymous translations into its
    individual parts (see TRANSLATION_RE), trimming incidental whitespace."""
    return [part.strip() for part in TRANSLATION_RE.findall(value) if part.strip()]


def _strip_query_quotes(query: str) -> str:
    # The frontend and gadget both send q=`"${term}"` (literal quotes). They
    # reach MariaDB as-is, where InnoDB treats them as a phrase search even in
    # NATURAL LANGUAGE MODE (`"data system"` matches 6 rows, unquoted it ORs
    # the tokens and matches thousands). Our own exact-match comparison needs
    # the bare term.
    query = query.strip()
    if len(query) >= 2 and query[0] == query[-1] == '"':
        query = query[1:-1].strip()
    return query


def _is_quoted(query: str) -> bool:
    query = query.strip()
    return len(query) >= 2 and query[0] == query[-1] == '"'


# --- Query expansion ---------------------------------------------------------
#
# The fulltext index has no stemming and knows nothing about British/American
# spelling, so "telescopes", "colour centre" or "e-mails" return nothing while
# "telescope", "color center" and "e-mail" are in the database. expand_query()
# derives a few spelling variants of the query and the database is asked for
# all of them at once. Variants are added, never substituted: a wrong guess
# ("axes" -> "axe", "ax" and "axis") costs one lookup of a phrase that matches
# nothing, and the query as typed still ranks first (see query_match_rank).
# Only Latin-script tokens are touched; Arabic passes through unchanged (that
# branch is planned in docs/ideas/search-robustness.md).

MAX_QUERY_VARIANTS = 8
# Product of the per-token candidates that is sorted and capped; bounds the
# work on long queries.
MAX_VARIANT_COMBINATIONS = 64

# Longest `q` the search endpoints accept. A term is a few words; a pasted
# article is not a query, and InnoDB rejects phrases over 128 words with a
# 500 ("Too many words in a FTS phrase or proximity search"). The gadget and
# the UI cap the typed text at 200 so the quotes they add around it still fit.
MAX_QUERY_LENGTH = 256

# Plurals no suffix rule gets right: Greek and Latin neuters, -ix/-ex words
# (a rule would turn "devices" into "devix") and -f/-fe words (likewise
# "valves"). The rules in singular_candidates cover -s/-es/-ies, -ae, -i,
# -ses/-sis and -aux.
IRREGULAR_PLURALS = {
    "apices": "apex",
    "appendices": "appendix",
    "automata": "automaton",
    "bacteria": "bacterium",
    "calves": "calf",
    "children": "child",
    "codices": "codex",
    "corpora": "corpus",
    "cortices": "cortex",
    "criteria": "criterion",
    "curricula": "curriculum",
    "data": "datum",
    "feet": "foot",
    "genera": "genus",
    "halves": "half",
    "helices": "helix",
    "hooves": "hoof",
    "indices": "index",
    "knives": "knife",
    "leaves": "leaf",
    "lemmata": "lemma",
    "loaves": "loaf",
    "matrices": "matrix",
    "maxima": "maximum",
    "media": "medium",
    "men": "man",
    "mice": "mouse",
    "minima": "minimum",
    "momenta": "momentum",
    "optima": "optimum",
    "ova": "ovum",
    "phenomena": "phenomenon",
    "quanta": "quantum",
    "radices": "radix",
    "schemata": "schema",
    "sheaves": "sheaf",
    "shelves": "shelf",
    "spectra": "spectrum",
    "stomata": "stoma",
    "strata": "stratum",
    "taxa": "taxon",
    "teeth": "tooth",
    "vertices": "vertex",
    "vortices": "vortex",
    "women": "woman",
}

# Plain (British, American) substrings that differ; applied in both
# directions anywhere in the token, so "haematology" and "sulphates" work too.
SPELLING_PAIRS = [
    ("aluminium", "aluminum"),
    ("aeroplane", "airplane"),
    ("aesth", "esth"),
    ("aetiolog", "etiolog"),
    ("amoeb", "ameb"),
    ("anaem", "anem"),
    ("archaeo", "archeo"),
    ("artefact", "artifact"),
    ("caesium", "cesium"),
    ("coeliac", "celiac"),
    ("diarrhoe", "diarrhe"),
    ("draught", "draft"),
    ("faecal", "fecal"),
    ("faeces", "feces"),
    ("foetal", "fetal"),
    ("foetus", "fetus"),
    ("grey", "gray"),
    ("gynaec", "gynec"),
    ("haem", "hem"),
    ("homoeo", "homeo"),
    ("judgement", "judgment"),
    ("kerb", "curb"),
    ("leukaem", "leukem"),
    ("manoeuv", "maneuv"),
    ("mollusc", "mollusk"),
    ("mould", "mold"),
    ("oedem", "edem"),
    ("oesoph", "esoph"),
    ("oestr", "estr"),
    ("orthopaed", "orthoped"),
    ("paediatr", "pediatr"),
    ("plough", "plow"),
    ("sceptic", "skeptic"),
    ("speciality", "specialty"),
    ("sulph", "sulf"),
]

# Regex rules for the productive British/American families, each written in
# both directions. Stems are listed where a suffix alone would be ambiguous
# ("motor" must not become "motour", "science" must not become "sciense").
_OUR_STEMS = r"(arm|behavi|col|endeav|fav|flav|harb|hon|hum|lab|neighb|od|rig|rum|sav|tum|vap|vig)"
_RE_STEMS = r"(calib|cent|fib|goit|lit|lust|met|mit|nit|och|somb|spect|theat|tit)"
_OGUE_STEMS = r"(anal|catal|dial|epil|homol|monol|prol)"
_ENCE_STEMS = r"(def|lic|off|pret)"
SPELLING_RULES = [
    # oxidise, organisation, analyser; analyse, catalyse
    (r"is(e|ed|es|ing|er|ers|ation|ations|able)$", r"iz\1"),
    (r"iz(e|ed|es|ing|er|ers|ation|ations|able)$", r"is\1"),
    (r"ys(e|ed|es|ing|er|ers)$", r"yz\1"),
    (r"yz(e|ed|es|ing|er|ers)$", r"ys\1"),
    # colour, vapour, behaviour (and colourimeter, vaporisation)
    (rf"^{_OUR_STEMS}our", r"\1or"),
    (rf"^{_OUR_STEMS}or", r"\1our"),
    # centre, fibre, kilometre, litre, calibre, titre
    (rf"{_RE_STEMS}re(s|d)?$", r"\1er\2"),
    (rf"{_RE_STEMS}er(s|d)?$", r"\1re\2"),
    # modelling, labelled, signalling, traveller
    (r"([aeiou])ll(ed|ing|er|ers|ation)$", r"\1l\2"),
    (r"([aeiou])l(ed|ing|er|ers|ation)$", r"\1ll\2"),
    # catalogue, analogue, dialogue (not analogy, analogous)
    (rf"^{_OGUE_STEMS}ogue", r"\1og"),
    (rf"^{_OGUE_STEMS}og(?=s?$|ed$)", r"\1ogue"),
    # programme, kilogramme
    (r"gramme(s)?$", r"gram\1"),
    (r"gram(s)?$", r"gramme\1"),
    # defence, licence, offence, pretence
    (rf"^{_ENCE_STEMS}ence", r"\1ense"),
    (rf"^{_ENCE_STEMS}ense", r"\1ence"),
    # tyre, disc (anchored: "entire", "discount")
    (r"^tyre(s)?$", r"tire\1"),
    (r"^tire(s)?$", r"tyre\1"),
    (r"^disc(s)?$", r"disk\1"),
    (r"^disk(s)?$", r"disc\1"),
    # British ae/oe digraphs, for words missing from SPELLING_PAIRS. The
    # reverse direction is not generalisable ("e" -> "ae" anywhere).
    (r"ae", "e"),
    (r"oe", "e"),
]


def _pair_rules(uk: str, us: str) -> list[tuple[re.Pattern, str]]:
    # When the American form is a suffix of the British one ("estr" in
    # "oestr"), the US -> UK rule must not fire on a token that is already
    # British, or "oestrogen" would yield "ooestrogen".
    us_pattern = re.escape(us)
    if uk.endswith(us):
        us_pattern = rf"(?<!{re.escape(uk[: -len(us)])}){us_pattern}"
    return [(re.compile(re.escape(uk)), us), (re.compile(us_pattern), uk)]


SPELLING_RULES = [(re.compile(p), r) for p, r in SPELLING_RULES] + [
    rule for uk, us in SPELLING_PAIRS for rule in _pair_rules(uk, us)
]

# A word of Latin letters (accents included), optionally hyphenated or
# apostrophised; never digits ("3d", "h2o") or Arabic script.
LATIN_WORD_RE = re.compile(r"[^\W\d_]+(?:['\-][^\W\d_]+)*")
ARABIC_RE = re.compile(r"[\u0600-\u06FF]")


def singular_candidates(token: str) -> list[str]:
    """Possible singulars of a lowercase English/French token, best guess
    first; empty when it does not look like a plural.

    Where the suffix is ambiguous every reading is returned ("axes" -> "axe",
    "ax", "axis"; "lenses" -> "lense", "lens") and the database decides which
    exists.
    """
    if token in IRREGULAR_PLURALS:
        return [IRREGULAR_PLURALS[token]]
    if len(token) < 4 or token.endswith(("ss", "us", "is", "ics")):
        return []
    if token.endswith("ies"):  # categories -> category
        return [token[:-3] + "y"]
    if token.endswith("ae"):  # formulae -> formula
        return [token[:-1]]
    if token.endswith("i"):  # radii -> radius
        return [token[:-1] + "us"]
    if token.endswith("aux"):  # réseaux -> réseau, chevaux -> cheval
        return [token[:-1], token[:-3] + "al"]
    if token.endswith("x"):  # jeux -> jeu
        return [token[:-1]]
    if token.endswith("s"):  # telescopes -> telescope
        candidates = [token[:-1]]
        # -es is a suffix of its own only after a sibilant or -o: boxes,
        # gases, lenses, matches, volcanoes (but phases -> phase only).
        if token.endswith(("ses", "xes", "zes", "ches", "shes", "oes")):
            candidates.append(token[:-2])
        # Greek -sis plurals: analyses, hypotheses, diagnoses, axes.
        if token.endswith(("ses", "xes")) and token[-4] in "aeiouy":
            candidates.append(token[:-2] + "is")
        return candidates
    return []


def spelling_candidates(token: str) -> list[str]:
    """The other-side-of-the-Atlantic spellings of a lowercase token, if
    any rule in SPELLING_RULES applies to it."""
    candidates = []
    for pattern, replacement in SPELLING_RULES:
        if pattern.search(token):
            candidate = pattern.sub(replacement, token)
            if candidate != token and candidate not in candidates:
                candidates.append(candidate)
    return candidates


def token_candidates(token: str) -> list[str]:
    """`token` (lowercased) first, then its hyphen-free, singular and
    alternative-spelling forms, deduplicated."""
    token = token.casefold()
    if not LATIN_WORD_RE.fullmatch(token) or ARABIC_RE.search(token):
        return [token]
    bases = [token]
    if "-" in token:
        bases.append(token.replace("-", ""))  # e-mail -> email
    singulars = [s for base in bases for s in singular_candidates(base)]
    candidates = bases + singulars
    candidates += [s for form in bases + singulars for s in spelling_candidates(form)]
    return list(dict.fromkeys(candidates))


@lru_cache(maxsize=1024)
def expand_query(query: str) -> tuple[str, ...]:
    """The bare query as typed, followed by up to MAX_QUERY_VARIANTS - 1
    variants of it (singulars, British/American spellings, hyphens removed),
    fewest changed tokens first.

    Cached: the aggregation compares every result row against these.
    """
    bare = _strip_query_quotes(query)
    tokens = bare.split()
    if not tokens or '"' in bare:
        # Empty, or a query with its own phrase operators: leave it alone.
        return (bare,)

    per_token = [token_candidates(token) for token in tokens]
    combinations = itertools.islice(
        itertools.product(*per_token), MAX_VARIANT_COMBINATIONS
    )
    ranked = sorted(
        combinations,
        key=lambda combo: sum(
            word != candidates[0] for word, candidates in zip(combo, per_token)
        ),
    )
    variants = [bare]
    for combo in ranked:
        variant = " ".join(combo)
        if variant != bare.casefold() and variant not in variants:
            variants.append(variant)
    return tuple(variants[:MAX_QUERY_VARIANTS])


def fulltext_query(query: str) -> str:
    """What is sent to MATCH ... AGAINST for `query`: the query itself when it
    has no variants, otherwise the query and its variants.

    A quoted query is a phrase search (see _strip_query_quotes), and several
    quoted phrases in natural-language mode match the union of the phrases, so
    each variant is quoted too and the phrase semantics survive. An unquoted
    query already ORs its tokens; the variants' tokens just join the bag.
    """
    variants = expand_query(query)
    if len(variants) == 1:
        return query
    if _is_quoted(query):
        return " ".join(f'"{variant}"' for variant in variants)
    return " ".join(
        dict.fromkeys(word for variant in variants for word in variant.split())
    )


# InnoDB refuses phrases of more words (MAX_QUERY_LENGTH bounds those of
# fulltext_query, but the index can have a word per letter).
MAX_PHRASE_WORDS = 128


def forms_query(query: str) -> str:
    """What is sent to MATCH ... AGAINST on the forms for `query`."""
    return _index_query(query, form_words)


def stems_query(query: str) -> str:
    """What is sent to MATCH ... AGAINST on the stems for `query`."""
    return _index_query(query, stem_words)


def _index_query(query: str, as_indexed: Callable[[str], list[str]]) -> str:
    """The query and its variants as the index has them, as phrases or as a bag of
    words like fulltext_query(). Empty when there is nothing to look up."""
    variants = expand_query(query)
    if '"' in variants[0]:
        return ""  # Its own phrase operators.
    indexed = [as_indexed(variant) for variant in variants]
    if _is_quoted(query) or len(indexed[0]) == 1:
        phrases = [
            " ".join(words)
            for words in indexed
            if says_something(words) and len(words) <= MAX_PHRASE_WORDS
        ]
        return " ".join(f'"{phrase}"' for phrase in dict.fromkeys(phrases))
    # The padded words («في», "of") say nothing outside of a phrase, and each is
    # in tens of thousands of terms.
    words = [word for words in indexed for word in words if not word.endswith("_")]
    return " ".join(dict.fromkeys(words))


# How closely a term's translation matches the query (see query_match_rank).
MATCH_AS_TYPED = 2
MATCH_VARIANT = 1
NO_MATCH = 0


def query_match_rank(term: dict, query: str) -> int:
    """MATCH_AS_TYPED when one of the term's translations is exactly the
    query, MATCH_VARIANT when it is exactly one of the query's variants (see
    expand_query: "boundary conditions" -> "boundary condition") or the query in
    another form (see arabic_forms: «مكتبات» -> «مكتبة»), else
    NO_MATCH.

    Compares against every part of a multi-translation field (see
    split_translations), not just the field as a whole, so a query like
    "telescope" matches a term whose english is "reflecting telescope"
    only if "telescope" is itself one of the listed synonyms.
    """
    variants = expand_query(query)
    query_typed = variants[0]
    if not query_typed:
        return NO_MATCH

    rank = NO_MATCH
    if term.get("arabic"):
        query_ar, query_forms = _arabic_query_keys(query_typed)
        for variant, _raw_part in arabic_memberships(term):
            if query_ar and fold_arabic(variant) == query_ar:
                return MATCH_AS_TYPED
            if query_forms and arabic_forms(variant) == query_forms:
                rank = MATCH_VARIANT

    return max(rank, _translation_match_rank(term, variants))


@lru_cache(maxsize=1024)
def _arabic_query_keys(query_typed: str) -> tuple[str, str]:
    """The query as it is compared with Arabic terms: as typed, and its forms
    (empty for a query without Arabic)."""
    query_ar = normalise_arabic(query_typed)
    if not ARABIC_RE.search(query_ar):
        return query_ar, ""
    return fold_arabic(query_ar), arabic_forms(query_ar)


def has_arabic_query(term: dict, query: str) -> bool:
    """True when the Arabic of the term has the words of an Arabic query as they
    were typed, whatever their hamzas and «ال», and not only other forms."""
    query_typed = expand_query(query)[0]
    if not term.get("arabic") or not ARABIC_RE.search(query_typed):
        return False
    words = f" {_arabic_query_keys(query_typed)[0]} "
    return any(
        words in f" {fold_arabic(variant)} "
        for variant, _raw_part in arabic_memberships(term)
    )


def query_matches_term(term: dict, query: str) -> bool:
    """True when the term translates the query or one of its variants."""
    return query_match_rank(term, query) > NO_MATCH


def _translation_match_rank(term: dict, variants: tuple[str, ...]) -> int:
    """English/French half of query_match_rank; `variants` come from
    expand_query, the query as typed first."""
    rank = NO_MATCH
    for field, normaliser in (
        ("english", normalise_english),
        ("french", normalise_french),
    ):
        value = term.get(field)
        if not value:
            continue
        parts = {normaliser(part).casefold() for part in split_translations(value)}
        for i, variant in enumerate(variants):
            variant_norm = normaliser(variant).casefold()
            if variant_norm and variant_norm in parts:
                rank = max(rank, MATCH_AS_TYPED if i == 0 else MATCH_VARIANT)
                break
    return rank


# Display/ranking order for dictionary types within a result group.
# Anything missing or not in this map (e.g. not-yet-classified dictionaries)
# sorts after all known types.
DICT_TYPE_ORDER = {"terminology": 0, "language": 1, "thesaurus": 2}
UNRANKED_TIER = 999  # Sorts after every real tier (1..5) when tier is missing.


def occurrence_sort_key(term: dict):
    type_priority = DICT_TYPE_ORDER.get(
        term.get("dictionary_dict_type"), len(DICT_TYPE_ORDER)
    )
    tier = term.get("dictionary_tier")
    tier_priority = tier if tier is not None else UNRANKED_TIER
    return (type_priority, tier_priority, term.get("dictionary_wikidata_id") is None)


# Election of the "suggested translation" (the UI's «الترجمة المقترحة» badge).
# Every dictionary that gives the query itself as a translation of a group's
# Arabic term votes for that group, with a weight of 6 - tier (tier 1 = 5 votes,
# tier 5 or unranked = 1). The leading group is suggested only when its score
# reaches SUGGESTION_MIN_SCORE (one tier-1 dictionary, or several lesser ones
# agreeing; a lone web glossary is not enough) and is at least
# SUGGESTION_MARGIN times the runner-up's. A contested query -- two senses
# ("bank": مصرف / ضفة) or two rival terms ("gene": مورثة / جين) -- gets no
# suggestion rather than an arbitrary one.
SUGGESTION_MIN_SCORE = 5
SUGGESTION_MARGIN = 1.5


def dictionary_vote(term: dict) -> int:
    tier = term.get("dictionary_tier")
    if tier is None:
        return 1
    return max(6 - tier, 1)


def suggestion_score(variant: str, occurences: list[dict], query: str) -> int:
    """Votes for the group of normalised Arabic `variant` as the translation
    of `query`.

    Only occurrences translating the query itself count, so neither a related
    phrase ("Netscape Navigator" for "Netscape") nor another sense filed under
    the same Arabic term adds weight. For an Arabic query that means the group
    of that very term: a packed row like "تلسكوب، مقراب" matches "مقراب", but
    must not make تلسكوب its suggested translation. Each dictionary votes
    once, however many entries it has.
    """
    variants = expand_query(query)
    if not variants[0]:
        return 0
    is_query_variant = normalise_arabic(variants[0]) == variant
    votes = {}
    for term in occurences:
        if is_query_variant or _translation_match_rank(term, variants) > NO_MATCH:
            votes[term["dictionary_id"]] = dictionary_vote(term)
    return sum(votes.values())


def elect_suggested_group(scores: list[int]) -> int | None:
    """Index of the winning score, or None when no group qualifies."""
    ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
    if not ranked or scores[ranked[0]] < SUGGESTION_MIN_SCORE:
        return None
    runner_up = scores[ranked[1]] if len(ranked) > 1 else 0
    if scores[ranked[0]] < SUGGESTION_MARGIN * runner_up:
        return None
    return ranked[0]


def arabic_memberships(term: dict) -> list[tuple[str, str]]:
    """The groups a term with an Arabic value belongs to, as (normalised
    variant, raw part) pairs: one per distinct part of its `arabic` field
    (see split_translations), in order, without its qualifier if it has one
    (see QUALIFIER_DICTIONARIES). The row itself keeps the qualifier."""
    has_qualifiers = term.get("dictionary_name_tech") in QUALIFIER_DICTIONARIES
    seen_variants = set()
    pairs = []
    for raw_part in split_translations(term["arabic"]):
        if has_qualifiers:
            raw_part = QUALIFIER_RE.sub("", raw_part)
        variant = normalise_arabic(raw_part)
        if variant and variant not in seen_variants:
            seen_variants.add(variant)
            pairs.append((variant, raw_part))
    return pairs or [(normalise_arabic(term["arabic"]), term["arabic"])]


def count_groups_by_domain(results: list[dict]) -> Counter:
    """How many groups aggregate_terms() would return for each domain alone.

    A group is in a domain when one of its occurrences comes from a dictionary
    of that domain, and filtering the rows on a domain keeps exactly those
    groups, so the counts are read off the group keys without aggregating
    once per domain. Expects tagged terms (tag_terms).
    """
    domains_by_variant: dict[str, set[str]] = {}
    counts: Counter = Counter()
    for term in results:
        slugs = [tag["name_tech"] for tag in term.get("dictionary_domains", ())]
        if not slugs or not (term.get("english") or "").strip():
            continue  # aggregate_terms ignores rows without English
        if "arabic" not in term:
            counts.update(slugs)  # a group of its own
            continue
        for variant, _raw_part in arabic_memberships(term):
            domains_by_variant.setdefault(variant, set()).update(slugs)
    for slugs in domains_by_variant.values():
        counts.update(slugs)
    return counts


def group_domains(occurences: list[dict]) -> list[dict]:
    """The domains of a group's dictionaries, as tags, the domain of most of
    its dictionaries first (ties: in order of appearance)."""
    dictionaries_by_slug: dict[str, set] = {}
    names: dict[str, str] = {}
    for term in occurences:
        for tag in term.get("dictionary_domains", ()):
            dictionaries_by_slug.setdefault(tag["name_tech"], set()).add(
                term.get("dictionary_id")
            )
            names[tag["name_tech"]] = tag["name_arabic"]
    return [
        {"name_tech": slug, "name_arabic": names[slug]}
        for slug in sorted(
            dictionaries_by_slug, key=lambda s: -len(dictionaries_by_slug[s])
        )
    ]


def aggregate_terms(results: list[dict], query: str = "") -> list[dict]:
    """Aggregate terms by arabic term (after cleaning it)."""
    # Ignore rows without an English value (NULL, empty or whitespace-only):
    # every group elects an English headline, and such rows are data errors
    # tracked upstream (arabterm's validation_baseline.json) until fixed. They
    # must not break the search in the meantime.
    results = [term for term in results if (term.get("english") or "").strip()]

    # Rank rows that are an exact match for the query (on any one of their
    # possibly multiple translations) -- as typed above one of its variants
    # (see query_match_rank) -- so those groups can be bubbled to the top
    # regardless of how many dictionaries carry a merely-related phrase.
    # Keyed by object identity rather than mutating `term`, so this internal
    # rank never leaks into the API response.
    match_rank_by_id = {id(term): query_match_rank(term, query) for term in results}
    # The rows of an Arabic query that do not only have other forms of it.
    typed_ids = {id(term) for term in results if has_arabic_query(term, query)}

    # Normalise arabic terms. A single field may pack several synonymous
    # spellings/terms (see split_translations); each part independently
    # looks for (or starts) its own group by exact normalised match. A
    # packed row therefore contributes a separate virtual occurrence to
    # every group its parts belong to -- e.g. "مِقراب؛ راصدة" adds one
    # occurrence to the (pre-existing) "مقراب" group and another to a
    # standalone "راصدة" group, without merging those two groups together.
    results_with_arabic = [term for term in results if "arabic" in term]

    # For each term: list of (normalised_variant, raw_part) pairs, one per
    # distinct part of its arabic field (deduplicated, order preserved).
    memberships_by_id = {
        id(term): arabic_memberships(term) for term in results_with_arabic
    }

    # variant -> list of (term, raw_part) contributed by that variant.
    groups_dict = dict()
    for term in results_with_arabic:
        for variant, raw_part in memberships_by_id[id(term)]:
            groups_dict.setdefault(variant, []).append((term, raw_part))

    groups = []
    suggestion_scores = []
    for variant, entries in groups_dict.items():
        raw_parts = [raw_part for _term, raw_part in entries]
        groups.append(
            {
                # Elect the raw (unnormalised) spelling used most often to
                # reach this group, so a packed field like "تلسكوب، مِقْراب"
                # doesn't become the displayed headline for either group.
                "arabic_normalised": Counter(raw_parts).most_common(1)[0][0],
                "occurences": [term for term, _raw_part in entries],
            }
        )
        suggestion_scores.append(
            suggestion_score(variant, groups[-1]["occurences"], query)
        )

    # Flag the suggested translation, if any (see SUGGESTION_MIN_SCORE). Only
    # groups with an Arabic term are candidates: the ones added below have
    # nothing to suggest.
    suggested_index = elect_suggested_group(suggestion_scores)
    if suggested_index is not None:
        groups[suggested_index]["suggested"] = True

    # Add terms without arabic as separate groups with one occurence
    results_without_arabic = [term for term in results if "arabic" not in term]
    groups.extend([{"occurences": [term]} for term in results_without_arabic])

    for group in groups:
        # Add unique dictionaries ids
        group["dictionary_ids"] = sorted(
            list(set(term["dictionary_id"] for term in group["occurences"]))
        )

        # Elect an english term (normalised), the most used one. Every entry
        # has one: rows without english were dropped above.
        english_terms = [normalise_english(x["english"]) for x in group["occurences"]]
        group["english_normalised"] = Counter(english_terms).most_common(1)[0][0]

        # Elect a french term (normalised) among entries with french.
        french_terms = [
            normalise_french(x["french"])
            for x in group["occurences"]
            if x.get("french")
        ]
        if french_terms:
            group["french_normalised"] = Counter(french_terms).most_common(1)[0][0]

        # Order occurences by dictionary type (terminology, then language, then
        # thesaurus; anything else/unclassified last), then by tier ascending
        # (tier 1 = most reliable first, unranked last). Ties keep relevance
        # order, but bubble entries without a QID to the end.
        group["occurences"].sort(key=occurrence_sort_key)

    # Add total relevance
    groups.sort(key=lambda x: len(x["occurences"]), reverse=True)
    for group in groups:
        group["total_relevance"] = sum(
            variant["relevance"] for variant in group["occurences"]
        )

    # Sort by: the suggested translation, then exact match (a group where some
    # occurrence's translation exactly equals the query as typed, then one of
    # its variants), then number of unique dictionaries, then total relevance.
    # For an Arabic query, the dictionaries that have its words as typed in their
    # Arabic count first: a group found through another form, or in a description,
    # comes after them, however many dictionaries it has.
    groups.sort(
        key=lambda x: (
            x.get("suggested", False),
            max(match_rank_by_id[id(term)] for term in x["occurences"]),
            len({t["dictionary_id"] for t in x["occurences"] if id(t) in typed_ids}),
            len(x["dictionary_ids"]),
            x["total_relevance"],
        ),
        reverse=True,
    )
    return groups


def paginate_groups(
    groups: list[dict], offset: int = 0, limit: int | None = None
) -> list[dict]:
    """Window of `groups` starting at `offset`; everything after it when
    `limit` is None.

    Applied after aggregation on purpose: relevance ties are too massive for a
    SQL-side LIMIT, which would cut occurrences out of the top groups and
    shrink their dictionary count.
    """
    if limit is None:
        return groups[offset:]
    return groups[offset : offset + limit]


class DomainTag(BaseModel):
    """A domain as it tags a result: its slug and its Arabic name."""

    name_tech: str = Field(description="Slug, the value the `domain` parameter takes.")
    name_arabic: str


class TermResult(BaseModel):
    """A term row joined with its dictionary metadata.

    Extra fields from the underlying ``term`` and ``dictionary`` tables flow through
    transparently — the schema documents the stable subset only.
    """

    model_config = ConfigDict(extra="allow")

    id: int
    dictionary_id: int
    arabic: str | None = None
    english: str | None = None
    french: str | None = None
    description: str | None = None
    page: int | None = Field(
        None, description="Printed page of the term in the paper dictionary."
    )
    page_url: str | None = Field(
        None,
        description="The `page` in the dictionary's scan on archive.org, when it has one.",
    )
    relevance: float
    dictionary_name_arabic: str
    dictionary_name_tech: str | None = None
    dictionary_wikidata_id: str | None = None
    dictionary_dict_type: str | None = None
    dictionary_tier: int | None = None
    dictionary_publication_year: int | None = Field(
        None,
        description="Year the dictionary was published. Absent when it is not known, as for web glossaries.",
    )
    dictionary_domains: list[DomainTag] | None = Field(
        None,
        description="What the term's dictionary is about (one domain or several).",
    )


class DomainResultCount(DomainTag):
    number_results: int = Field(
        description="Results of the query in this domain, whatever `domain` selects."
    )


class DomainGroupCount(DomainTag):
    number_groups: int = Field(
        description="Groups of the query in this domain, whatever `domain` selects: the `number_groups` that `domain=<name_tech>` alone would return."
    )


class SearchResponse(BaseModel):
    q: str
    number_results: int
    domains: list[DomainResultCount] = Field(
        [],
        description="The domains that have results for `q`, the largest first. Counted before the `domain` filter, so that a client can offer the other domains.",
    )
    results: list[TermResult]


class TermGroup(BaseModel):
    """A cluster of `TermResult`s sharing the same normalised Arabic term."""

    model_config = ConfigDict(extra="allow")

    arabic_normalised: str | None = None
    english_normalised: str
    french_normalised: str | None = None
    dictionary_ids: list[int]
    domains: list[DomainTag] | None = Field(
        None,
        description="The domains of the group's dictionaries, the one of most of them first.",
    )
    total_relevance: float
    suggested: bool = Field(
        False,
        description="True for at most one group per query: the Arabic term that the dictionaries agree on as the translation of `q`. Computed over all groups, so it does not depend on `limit`/`offset`.",
    )
    occurences: list[TermResult]


class AggregatedSearchResponse(BaseModel):
    """`number_groups` is the total for the query, not the size of `groups`:
    more pages remain while `offset + len(groups) < number_groups`."""

    q: str
    number_groups: int
    offset: int = 0
    limit: int | None = None
    domains: list[DomainGroupCount] = Field(
        [],
        description="The domains that have groups for `q`, the largest first. Counted before the `domain` filter, so that a client can offer the other domains.",
    )
    groups: list[TermGroup]


class Dictionary(BaseModel):
    """A row from the ``dictionary`` table. Extra columns flow through."""

    model_config = ConfigDict(extra="allow")

    id: int
    name_arabic: str
    name_tech: str | None = None
    wikidata_id: str | None = None
    dict_type: str | None = None
    tier: int | None = None
    archive_org_url: str | None = Field(
        None, description="Scan of the paper dictionary on archive.org."
    )
    page_offset: int | None = Field(
        None,
        description="Printed page p is page p + page_offset of the scan (Wikidata P8330).",
    )
    arabterm_url: str | None = None
    publication_year: int | None = Field(
        None,
        description="Year the dictionary was published. Null when it is not known, as for web glossaries.",
    )
    domains: list[DomainTag] = Field(
        [], description="What the dictionary is about (one domain or several)."
    )


class DictionariesResponse(BaseModel):
    number: int
    dictionaries: list[Dictionary]


class Domain(BaseModel):
    """A subject that dictionaries are about: a row of the ``domain`` table."""

    name_tech: str = Field(
        description="Slug, the value the `domain` parameter of the search endpoints takes."
    )
    name_arabic: str
    name_english: str | None = None
    name_french: str | None = None
    wikidata_id: str | None = Field(
        None,
        description='The Wikidata item that the dictionaries of this domain have as "main subject" (P921).',
    )
    number_dictionaries: int
    number_terms: int = Field(
        description="Terms of the dictionaries of this domain. A dictionary with two domains counts in both."
    )


class DomainsResponse(BaseModel):
    number: int
    domains: list[Domain]


class DomainTreeNode(BaseModel):
    """A branch of the tree of domains."""

    id: str = Field(
        description="The branch's name, normalised (no article, diacritics or hamza seats): what `parents` refers to."
    )
    name_arabic: str = Field(description="The branch's name as its editors wrote it.")
    parents: list[str] = Field(
        description="The `id` of the branches right above this one; empty for a root. Mostly one: a branch written under two branches has both, the first one first."
    )
    domains: list[str] = Field(
        description="The domains (`name_tech`) this branch stands for. Empty for a branch that only groups others, or that no dictionary is tagged with yet."
    )
    wikidata_ids: list[str] = Field(
        description="Wikidata items of the subject, when the editors gave them."
    )
    dictionaries: list[int] = Field(
        description="The dictionaries (`id`) that sit on this very branch: those listed under it in the tree, then those of its `domains` that are listed nowhere."
    )
    number_dictionaries: int = Field(
        description="Distinct dictionaries on this branch and on every branch under it."
    )


class DomainTreeSource(BaseModel):
    title: str = Field(description="Title of the wiki page the tree is edited on.")
    url: str = Field(description="That page.")
    revision: int | None = Field(
        None,
        description="Revision of the page this service has a copy of. The page is not read at run time: later edits show here once the copy is refreshed.",
    )
    timestamp: str | None = Field(None, description="When that revision was saved.")


class DomainTreeResponse(BaseModel):
    source: DomainTreeSource
    number: int = Field(description="Number of branches.")
    nodes: list[DomainTreeNode] = Field(
        description="The branches in the order of the page: a branch always comes after its first parent."
    )
    unplaced_domains: list[str] = Field(
        description="Domains (`name_tech`) that no branch stands for."
    )
    unplaced_dictionaries: list[int] = Field(
        description="Dictionaries (`id`) that are on no branch: all their domains are unplaced, or they have none."
    )
    warnings: list[str] = Field(
        description="What the page says that could not be used: a branch placed under itself, a dictionary listed by hand. For the editors of the page."
    )


class StatsResponse(BaseModel):
    number_terms: int
    number_dictionaries: int


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    database: Literal["ok", "unreachable"]


class MorphologyAffix(BaseModel):
    form: str = Field(
        description="Diacritized surface form of the affix (وَ, بِال, ة, ات…)."
    )
    description: str | None = Field(
        description="The lexicon's label for its function (حرف الجر, ضمير الغائبين…)."
    )


class MorphologyReading(BaseModel):
    diacritized: str = Field(
        description="The word vowelled, without the case or mood ending."
    )
    lemma: str = Field(description="Dictionary form (vowelled).")
    root: str | None = Field(
        description="3- or 4-letter root, every hamza seat written ء; null for particles and most proper nouns."
    )
    pattern: str | None = Field(
        description="Pattern (وزن) of the lemma, e.g. فَاعُول, مُسْتَفْعَل."
    )
    stem_pattern: str | None = Field(
        description="Pattern of the stem as it appears in the word."
    )
    pos: str = Field(description="اسم / فعل / حرف")
    type: str | None = Field(
        description="Sub-type: اسم فاعل, مصدر صناعي, نسبة, اسم علم…"
    )
    features: list[str] = Field(
        description="The non-empty features in display order: pos, type, gender, number, tense, voice, person, transitivity, augmentation."
    )
    proclitics: list[MorphologyAffix]
    prefixes: list[MorphologyAffix]
    suffixes: list[MorphologyAffix]
    enclitics: list[MorphologyAffix]
    score: float = Field(
        description="farahidi's out-of-context frequency weight; most readings tie at 0."
    )


class MorphologyWord(BaseModel):
    word: str
    analyzed: bool = Field(
        description="False when the analyzer knows no reading (a loanword, a typo)."
    )
    readings: list[MorphologyReading] = Field(
        description="Distinct readings, the most plausible for a term first: bare readings before ones with clitics, nominal before verbal, common noun before proper noun, then by score; ties go to the reading that is its own lemma, then to اسم جامد."
    )
    roots: list[str] = Field(
        description="Distinct roots of the readings, in the readings' order."
    )


class RootVerb(BaseModel):
    verb: str = Field(description="Vowelled past form, e.g. اِسْتَعْمَرَ.")
    pattern: str = Field(
        description="Pattern name as mazini spells it (فعَل يفعُل, استفعل, تفعلل…)."
    )
    trans: Literal["l", "m", "k"] = Field(
        description="لازم (l), متعدٍّ (m), or both (k)."
    )
    deriv: Literal["basic", "deriv"] = Field(
        description="مجرد (basic) or مزيد (deriv)."
    )
    type: str = Field(
        description="Root class of a bare verb (صحيح سالم, معتل أجوف واوي…); empty otherwise."
    )


class MorphologyResponse(BaseModel):
    term: str
    words: list[MorphologyWord] = Field(
        description="The Arabic words of the term, in order (at most 8)."
    )
    verbs: dict[str, list[RootVerb]] = Field(
        description="The verbs of every root proposed by any reading, keyed by root (arabic-morphology tables). Empty list: no verb known for the root."
    )


@app.get(
    "/api/v1/search",
    tags=["Search"],
    summary="Raw full-text search",
    response_model=SearchResponse,
    response_model_exclude_none=True,
    response_description="Matching terms ordered by full-text relevance (highest first).",
)
def search(
    q: str = Query(
        ...,
        max_length=MAX_QUERY_LENGTH,
        description="Free-text query, at most 256 characters. Matched against Arabic, English, French and description fields using MariaDB `MATCH ... AGAINST` in natural-language mode. Wrap it in double quotes for a phrase search. Latin-script queries are also searched as their singular (`telescopes` → `telescope`), hyphen-free (`e-mail` → `email`) and British/American (`colour centre` → `color center`) variants; a quoted query stays a phrase search, its variants are searched as phrases too. Arabic words are found in their other forms: with or without `ال` and the hamzas, singular or regular plural (`المكتبات` → `مكتبة`). A query that finds nothing is searched again by the stems of its words (`overdamped` → `overdamping`).",
        examples=["telescope", "اشتقاق"],
    ),
    include_descriptions: bool = Query(
        True,
        description="Include each term's `description` field in the response. Set to `false` to slim the payload.",
    ),
    domain: list[str] | None = Query(
        None,
        description="Keep only the results from dictionaries of this domain: a `name_tech` from `/api/v1/domains`, e.g. `mathematics`. Repeat the parameter for several domains (`domain=physics&domain=chemistry`): a dictionary of any of them qualifies. An unknown domain is a 422.",
        examples=[["mathematics"]],
    ),
):
    """Search across all dictionaries and return individual matching terms.

    Each result includes the term's columns plus its parent dictionary's
    `name_arabic`, `wikidata_id` and domains, ordered by full-text relevance.
    For grouped/de-duplicated results, prefer `/api/v1/search/aggregated`.

    `domain` narrows the search to the dictionaries of some domains; `domains`
    counts the results of every domain before that filter.
    """
    index = domain_index()
    selected = validate_domains(domain, index)
    results = search_terms_mariadb(q, include_descriptions)
    tag_terms(results, index)
    facets = Counter(
        tag["name_tech"]
        for term in results
        for tag in term.get("dictionary_domains", ())
    )
    results = filter_terms_by_domain(results, selected)
    return {
        "q": q,
        "number_results": len(results),
        "domains": domain_facets(facets, index, "number_results"),
        "results": results,
    }


@app.get(
    "/api/v1/search/aggregated",
    tags=["Search"],
    summary="Search results aggregated by normalised Arabic term",
    response_model=AggregatedSearchResponse,
    response_model_exclude_none=True,
    response_description="Term groups, exact matches for the query first, then ordered by number of distinct dictionaries (desc), then by total relevance (desc). `number_groups` is the total for the query; `groups` is the requested window of it.",
)
def search_aggregated(
    q: str = Query(
        ...,
        max_length=MAX_QUERY_LENGTH,
        description="Free-text query, at most 256 characters. Matched against Arabic, English, French and description fields using MariaDB `MATCH ... AGAINST` in natural-language mode. Wrap it in double quotes for a phrase search. Latin-script queries are also searched as their singular (`telescopes` → `telescope`), hyphen-free (`e-mail` → `email`) and British/American (`colour centre` → `color center`) variants; a quoted query stays a phrase search, its variants are searched as phrases too. Arabic words are found in their other forms: with or without `ال` and the hamzas, singular or regular plural (`المكتبات` → `مكتبة`). A query that finds nothing is searched again by the stems of its words (`overdamped` → `overdamping`).",
        examples=["telescope", "اشتقاق"],
    ),
    include_descriptions: bool = Query(
        True,
        description="Include each term's `description` field within every occurrence. Set to `false` to slim the payload.",
    ),
    limit: int | None = Query(
        None,
        ge=1,
        le=100,
        description="Maximum number of groups to return. Omit to get every group (the default, kept for backward compatibility). Broad queries produce thousands of groups and multi-megabyte responses, so interactive clients should pass e.g. `limit=30` and page with `offset`.",
        examples=[30],
    ),
    offset: int = Query(
        0,
        ge=0,
        description="Number of groups to skip, in the order described below. The next page is `offset + len(groups)`; there is one while that is lower than `number_groups`.",
    ),
    domain: list[str] | None = Query(
        None,
        description="Keep only the results from dictionaries of this domain: a `name_tech` from `/api/v1/domains`, e.g. `mathematics`. Repeat the parameter for several domains (`domain=physics&domain=chemistry`): a dictionary of any of them qualifies. An unknown domain is a 422.",
        examples=[["mathematics"]],
    ),
):
    """Search and group results by normalised Arabic term.

    Raw matches are clustered by `normalise_arabic(arabic)` (diacritics, tatweel
    and the `ال` prefix stripped, hamza forms unified). A field packing several
    synonymous translations (separated by `;`, `/`, or the Arabic `،` / `؛`) is
    split into its parts first, and each part independently joins (or starts)
    its own group by exact normalised match — e.g. an Arabic field of
    `"مِقراب؛ راصدة"` contributes a virtual occurrence to the (pre-existing)
    `مقراب` group and another to a standalone `راصدة` group, without merging
    those two groups together. A qualifier in Electropedia (`تعديل, <لبند>`) is
    ignored for grouping and stays visible on the occurrence. Each group elects
    the most common original Arabic spelling among the parts that reached it,
    the most common
    normalised English translation, and — when present — the most common
    normalised French translation. Within a group, occurrences are ordered by
    dictionary type (`terminology`, then `language`, then `thesaurus`;
    unclassified last), then by `tier` ascending (1 = most reliable), then
    bubbling entries without a Wikidata ID to the end.

    Groups are sorted with the suggested translation first (see below), then
    exact matches — a group where some occurrence's Arabic/English/French
    translation (or one part of a multi-translation field) equals the query
    exactly, as typed before one of its variants (see `q`) — then by the
    number of distinct dictionaries that contain the term (desc), then by the
    sum of relevance scores within the group (desc). This is the endpoint
    used by the on-wiki gadget.

    **Suggested translation.** At most one group has `suggested: true`. Each
    dictionary giving the query itself (or one of its variants) as a
    translation of the group's Arabic term votes for it once, weighted by
    reliability (`6 - tier`: 5 votes for
    tier 1, 1 for tier 5 or unranked). The leading group is suggested when it
    gathers at least 5 votes and at least 1.5 times the runner-up's; a query
    with thin or contested evidence has no suggestion.

    Rows without an English value are ignored: they are data errors tracked in
    the arabterm repository. `/api/v1/search` still returns them.

    **Domains.** Every occurrence carries the domains of its dictionary
    (`dictionary_domains`) and every group those of its dictionaries
    (`domains`). `domain` keeps only the occurrences from dictionaries of the
    given domains *before* grouping, so the groups, their dictionary counts,
    the suggested translation and `number_groups` are those of a search within
    these domains. The response's `domains` lists the domains that have groups
    for `q` with their `number_groups`, counted without the filter: what a
    client needs to offer "the same search in another domain".

    **Pagination.** `limit` and `offset` select a window of the ordered groups;
    `number_groups` is always the total. Grouping and ordering are computed
    over every matching row on each request — the server keeps no state
    between pages — and the order is deterministic, so consecutive windows
    neither overlap nor skip a group.
    """
    sentry_sdk.set_tag("search.q", q[:200])  # Sentry caps tag values at 200 chars

    index = domain_index()
    selected = validate_domains(domain, index)
    # How often the domain filter is used, and for which domains.
    sentry_sdk.set_tag("search.domain", ",".join(selected)[:200] or "none")

    results = search_terms_mariadb(q, include_descriptions)
    tag_terms(results, index)
    facets = count_groups_by_domain(results)
    results = filter_terms_by_domain(results, selected)

    # Disable arabterm URIs as it's disabled in their website
    if DISABLE_ARABTERM_URIS:
        for result in results:
            if "uri" in result and "arabterm.org" in result["uri"]:
                del result["uri"]

    groups = aggregate_terms(results, q)
    number_groups = len(groups)
    page = paginate_groups(groups, offset, limit)
    for group in page:
        tags = group_domains(group["occurences"])
        if tags:
            group["domains"] = tags

    sentry_sdk.set_tag("search.number_groups", str(number_groups))
    sentry_sdk.set_measurement("search.number_groups", number_groups)
    # How often clients go past the first page, and how slow those requests are.
    sentry_sdk.set_tag("search.offset", str(offset))
    logger.info(
        "search_aggregated q=%r fulltext=%r number_groups=%d offset=%d limit=%s domain=%s",
        q,
        fulltext_query(q),
        number_groups,
        offset,
        limit,
        ",".join(selected) or None,
    )

    return {
        "q": q,
        "number_groups": number_groups,
        "offset": offset,
        "limit": limit,
        "domains": domain_facets(facets, index, "number_groups"),
        "groups": page,
    }


@app.get(
    "/api/v1/dicts",
    tags=["Metadata"],
    summary="List dictionaries",
    response_model=DictionariesResponse,
    response_description="Every dictionary indexed by the service.",
)
def list_dicts():
    """Return every dictionary in the database with its full metadata.

    Dictionaries are sorted by descending `id`, the most recently added first.

    Use the `id` of a dictionary to map `dictionary_id` values returned by the
    search endpoints back to a human-readable source name.
    """
    result = execute_with_retry(text("SELECT * FROM dictionary ORDER BY id DESC"))
    by_dictionary = domain_index().by_dictionary
    dictionaries = [
        {
            **row,
            "arabterm_url": arabterm_url(row.get("name_tech")),
            "publication_year": publication_year(row.get("name_arabic")),
            "domains": by_dictionary.get(row["id"], []),
        }
        for row in result.mappings().all()
    ]
    return {"number": len(dictionaries), "dictionaries": dictionaries}


@app.get(
    "/api/v1/domains",
    tags=["Metadata"],
    summary="List domains",
    response_model=DomainsResponse,
    response_description="Every domain that tags a dictionary.",
)
def list_domains():
    """Return the domains: the subjects the dictionaries are about.

    Domains come from "main subject" (P921) on the dictionaries' Wikidata
    items, under shorter names. They are sorted by number of dictionaries, the
    largest first. A `name_tech` is what the `domain` parameter of the search
    endpoints takes, and what `dictionary_domains` and `domains` carry in
    their results.

    The list is empty when the database predates the domains.
    """
    domains = domain_index().domains
    return {"number": len(domains), "domains": domains}


@app.get(
    "/api/v1/domains/tree",
    tags=["Metadata"],
    summary="Tree of domains",
    response_model=DomainTreeResponse,
    response_description="The domains and the dictionaries, arranged in a tree of knowledge.",
)
def get_domain_tree():
    """Return the tree the domains are arranged in, with the dictionaries
    placed on its branches.

    The tree is not in the database: it is a nested list that its editors keep
    on a wiki page (`source.url`). This service serves a copy of that page,
    refreshed on request (`source.revision`), never the live page. This
    endpoint joins it with the domains and the dictionaries: a branch stands
    for the domain whose Wikidata item is written on it, and a dictionary sits
    on the branches of its domains. Where a dictionary goes is therefore
    decided on Wikidata alone, by its main subject (P921).

    The tree is a directed acyclic graph: a branch can have two parents.
    Branches without any dictionary are returned too.
    """
    source = domain_tree.source()
    index = domain_index()
    rows = execute_with_retry(text("SELECT id FROM dictionary ORDER BY id DESC"))
    dictionaries = [
        {
            "id": row["id"],
            "domains": [
                tag["name_tech"] for tag in index.by_dictionary.get(row["id"], [])
            ],
        }
        for row in rows.mappings().all()
    ]
    tree = domain_tree.build_tree(source.outline, index.domains, dictionaries)
    return {"source": source.describe(), "number": len(tree["nodes"]), **tree}


@app.get(
    "/api/v1/stats",
    tags=["Metadata"],
    summary="Dataset statistics",
    response_model=StatsResponse,
    response_description="Total counts of terms and dictionaries.",
)
def get_stats():
    """Return the total number of terms and dictionaries currently indexed."""
    terms_count = execute_with_retry(text("SELECT COUNT(*) as count FROM term"))
    dicts_count = execute_with_retry(text("SELECT COUNT(*) as count FROM dictionary"))
    return {
        "number_terms": terms_count.scalar(),
        "number_dictionaries": dicts_count.scalar(),
    }


@app.get(
    "/api/v1/morphology",
    tags=["Morphology"],
    summary="Morphological analysis of an Arabic term",
    response_model=MorphologyResponse,
    response_description="Each word's readings (root, pattern, features, affixes) and the verbs of the proposed roots.",
)
def morphology_analysis(
    q: str = Query(
        ...,
        min_length=1,
        max_length=MAX_QUERY_LENGTH,
        description="An Arabic term (a search result's headword, typically). Only its Arabic words are analyzed, at most 8 of them; diacritics and ال are fine.",
    ),
):
    """Analyze an Arabic term word by word with [farahidi](https://github.com/forzagreen/farahidi)
    (a port of AlKhalil Morpho Sys 2) and list, for every root a reading proposes, the
    verbs of that root from the [arabic-morphology](https://github.com/M-Bakni/arabic-morphology)
    tables (CC BY 4.0). Everything is computed locally and cached; nothing is looked up online.
    The site pairs the verbs with their Wikidata lexemes and senses on the client side.
    """
    return morphology.analyze_term(q)


@app.get(
    "/healthz",
    tags=["Health"],
    summary="Health check",
    response_model=HealthResponse,
    responses={503: {"model": HealthResponse, "description": "Database unreachable"}},
    response_description="Application and database status.",
)
def healthz():
    """Liveness + readiness probe.

    Returns `200` with `status: ok` when the app is up and the MariaDB replica
    answers a trivial `SELECT 1`. Returns `503` with `status: degraded` if the
    database round-trip fails. Safe to poll from uptime monitors and Toolforge
    / Kubernetes readiness probes.
    """
    try:
        execute_with_retry(text("SELECT 1")).scalar()
        return {"status": "ok", "database": "ok"}
    except Exception:
        # Probes must always return a structured response — never a 500.
        return JSONResponse(
            status_code=503,
            content={"status": "degraded", "database": "unreachable"},
        )


# The files of the image are dated 1980: without a lifetime of their own, caches
# take them for files that never change.
ONE_HOUR = {"Cache-Control": "max-age=3600"}


@app.get("/", include_in_schema=False)
@app.get("/dictionaries", include_in_schema=False)
@app.get("/tools", include_in_schema=False)
@app.get("/ai", include_in_schema=False)
@app.get("/ui/search/raw", include_in_schema=False)
def index(request: Request):
    """The React application, with the page as text inside for who does not run
    JavaScript (plain_html.py)."""
    path = request.url.path
    # Read by hand: a parameter that FastAPI refuses would be a 422, not a page.
    params = request.query_params
    term = domains = None
    if path in (plain_html.HOME, plain_html.RAW_SEARCH):
        term = mcp_server.clean_term(params.get("q", "")[: mcp_server.MAX_TERM_LENGTH])
        domains = params.getlist("domain")
    data = None
    if plain_html.wants_data(request.headers, params):
        try:
            data = plain_data(path, term, domains, request)
        except Exception:
            # The application still works, or says what is wrong by itself.
            logger.exception("No data in the page without JavaScript")
    if data is None:
        data = plain_html.without_data(path, term or "", domains or [])
    with open(INDEX_HTML, encoding="utf-8") as shell:
        html = plain_html.fill(shell.read(), plain_html.page(path, term or "", data))
    return HTMLResponse(
        html, headers={"Cache-Control": "no-cache", "Vary": "Sec-Fetch-Mode"}
    )


def plain_data(
    path: str, term: str | None, domains: list[str] | None, request: Request
) -> str | None:
    """The search results or the dictionaries, None for a page that has neither."""
    if path == plain_html.DICTIONARIES:
        return plain_html.dictionary_list(list_dicts()["dictionaries"])
    if not term:
        return None
    # How often the page is read this way, and by which programs.
    logger.info(
        "plain search term=%r domains=%r agent=%r",
        term,
        domains,
        request.headers.get("user-agent", "")[:200],
    )
    names = domain_index().names
    known = [slug for slug in domains or () if slug in names]
    found = mcp_server.find_term(
        search_aggregated, query_match_rank, term, known, plain_html.RESULTS
    )
    return plain_html.search_results(term, known, found, names)


@app.get("/manifest.webmanifest", include_in_schema=False)
def web_manifest():
    return FileResponse(WEB_MANIFEST, media_type="application/manifest+json")


# Without it the Toolforge front proxy answers /robots.txt with its own, which
# blocks every crawler that respects it, the page fetcher of Claude included.
@app.get("/robots.txt", include_in_schema=False)
def robots_txt():
    return FileResponse(ROBOTS_TXT, media_type="text/plain", headers=ONE_HOUR)


@app.get("/llms.txt", include_in_schema=False)
def llms_txt():
    return FileResponse(LLMS_TXT, media_type="text/plain", headers=ONE_HOUR)


# Without it the Toolforge front proxy answers /favicon.ico with its own icon.
@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(FAVICON, media_type="image/x-icon")


app.mount("/assets", StaticFiles(directory=ASSETS_DIR), name="assets")
app.mount("/icons", StaticFiles(directory=ICONS_DIR), name="icons")

# The search as tools for AI assistants (MCP). The route is taken as it is, rather
# than mounted, which would serve it at /mcp/ and redirect /mcp.
mcp_tools = mcp_server.build_server(
    search=search_aggregated, list_domains=list_domains, match_rank=query_match_rank
)
app.router.routes.extend(mcp_server.http_app(mcp_tools).routes)

# The Procfile starts gunicorn with --preload, so this runs once in the master
# and the forked workers share the ~150 MB lexicon instead of loading it each.
morphology.warm()
