import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import tracing

BROWSER = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/155.0 Safari/537.36"
)


def scope(path, query="", **headers):
    return {
        "type": "http",
        "method": "GET",
        "path": path,
        "query_string": query.encode(),
        "headers": [
            (name.replace("_", "-").encode(), value.encode())
            for name, value in headers.items()
        ],
    }


@pytest.mark.parametrize(
    "referer, expected",
    [
        ("https://ar.wikipedia.org/", "arwiki"),
        ("https://ar.wiktionary.org/", "arwiktionary"),
        ("https://wikitermbase.toolforge.org/?q=network", "toolforge"),
        ("http://localhost:5199/?q=network", "dev"),
        ("http://127.0.0.1:5001/", "dev"),
        ("http://localhost.example.org/", "other"),
        ("https://example.org/", "other"),
        ("", "none"),
    ],
)
def test_source_of_an_api_search_is_its_referer(referer, expected):
    assert tracing.source(scope(tracing.API_SEARCH, referer=referer)) == expected


def test_source_of_the_searches_of_assistants():
    assert tracing.source(scope("/mcp")) == "mcp"
    assert tracing.source(scope("/", "q=network")) == "plain"
    assert tracing.source(scope("/ui/search/raw", "q=network")) == "plain"


def test_source_of_the_gadget_tests_is_not_arwiki():
    headers = {
        "referer": "https://ar.wikipedia.org/",
        "user_agent": f"{BROWSER} {tracing.TEST_AGENT}",
    }
    assert tracing.source(scope(tracing.API_SEARCH, **headers)) == "test"


def test_the_gadget_tests_use_the_name_the_api_knows():
    matrix = Path(__file__).parents[2] / "gadget" / "tests" / "matrix.js"
    assert f"TEST_AGENT = '{tracing.TEST_AGENT}'" in matrix.read_text()


@pytest.mark.parametrize(
    "request_scope",
    [
        scope("/"),
        scope("/", "q=+"),
        # A browser: its search is the request it then sends to the API.
        scope("/", "q=network", sec_fetch_mode="navigate"),
        scope("/dictionaries", "q=network"),
        scope("/api/v1/stats"),
        {"type": "websocket", "path": "/mcp"},
        {},
    ],
)
def test_the_rest_is_not_traced(request_scope):
    assert tracing.source(request_scope) is None
    assert tracing.traces_sampler({"asgi_scope": request_scope}) == 0.0


@pytest.mark.parametrize(
    "agent, expected",
    [
        (BROWSER, "browser"),
        (
            "Mozilla/5.0 (KHTML, like Gecko; compatible; Claude-User/1.0; +a@b.org)",
            "Claude-User",
        ),
        (
            "Mozilla/5.0 (KHTML, like Gecko); compatible; ChatGPT-User/1.0; +https://b.org",
            "ChatGPT-User",
        ),
        ("claude-code/2.1.3 (cli)", "claude-code"),
        ("python-httpx/0.28.1", "python-httpx"),
        ("curl", "curl"),
        ("", "none"),
    ],
)
def test_client_is_the_program_without_its_version(agent, expected):
    assert tracing.client(agent) == expected


# Sentry is set up when app.py is imported, once per process, hence another one.
# It runs the settings of production, with a transport that sends nothing.
SCRIPT = """
import json, sys
import sentry_sdk
from sentry_sdk.transport import Transport

sent = []

class Capture(Transport):
    def capture_envelope(self, envelope):
        sent.extend(i.payload.json for i in envelope.items if i.type == "transaction")

init = sentry_sdk.init
sentry_sdk.init = lambda **options: init(**options, transport=Capture)

import app
from fastapi.testclient import TestClient
from test_mcp_server import INDEX, ROWS, call, rpc

app.domain_index = lambda: INDEX

class Rows(list):
    mappings = all = lambda self: self

# The words find the rows of "network", the stems those of "networkings".
def execute(query, params=None):
    found = query is app.SEARCH_WORDS and "network" in params["query"].split('"')
    found = found or query is app.SEARCH_STEMS
    return Rows(dict(r) for r in ROWS if found)

app.execute_with_retry = execute

with TestClient(app.app, base_url="https://wikitermbase.toolforge.org") as http:
    rpc(http, "tools/list")
    http.get("/mcp")
    http.get("/")
    call(http, "search_term", term="network")
    call(http, "list_domains")
    http.get("/?q=network")
    http.get("/api/v1/search/aggregated", params={"q": '"network"'})
    http.get("/api/v1/search/aggregated", params={"q": '"networkings"'})

print(json.dumps([[t["transaction"], t["tags"]] for t in sent]))
"""


def test_what_sentry_receives():
    tests = Path(__file__).parent
    done = subprocess.run(
        [sys.executable, "-c", SCRIPT],
        env={
            **os.environ,
            "PYTHONPATH": os.pathsep.join([str(tests.parent), str(tests)]),
            "TOOL_REPLICA_USER": "test",
            "TOOL_REPLICA_PASSWORD": "test",
        },
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    sent = json.loads(done.stdout.splitlines()[-1])
    # Neither the home page nor what an assistant asks before it searches.
    assert [
        (name, tags["referer.source"], tags["client"], tags.get("search.q"))
        for name, tags in sent
    ] == [
        ("/mcp", "mcp", "testclient", '"network"'),
        ("/mcp", "mcp", "testclient", None),
        ("/", "plain", "testclient", '"network"'),
        ("/api/v1/search/aggregated", "none", "testclient", '"network"'),
        ("/api/v1/search/aggregated", "none", "testclient", '"networkings"'),
    ]
    # Which level of the index answered; nothing for the list of domains.
    assert [tags.get("search.match") for _, tags in sent] == [
        *("words", None, "words", "words", "stems")
    ]
