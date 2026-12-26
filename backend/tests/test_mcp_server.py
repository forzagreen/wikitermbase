import json

import mcp_server
import pytest
from app import DomainIndex, app, tag_terms
from fastapi.testclient import TestClient

INDEX = DomainIndex(
    domains=[
        {
            "id": 1,
            "name_tech": "computing",
            "name_arabic": "حوسبة",
            "name_english": "computing",
            "number_dictionaries": 5,
            "number_terms": 50,
        },
        {
            "id": 2,
            "name_tech": "medicine",
            "name_arabic": "طب",
            "name_english": None,
            "number_dictionaries": 1,
            "number_terms": 10,
        },
    ],
    by_dictionary={
        **{
            i: [{"name_tech": "computing", "name_arabic": "حوسبة"}] for i in range(1, 6)
        },
        6: [{"name_tech": "medicine", "name_arabic": "طب"}],
    },
)


def row(dictionary_id, arabic, english, **values):
    return {
        "id": dictionary_id * 100 + len(english),
        "dictionary_id": dictionary_id,
        "arabic": arabic,
        "english": english,
        "relevance": 1.0,
        "dictionary_name_arabic": f"معجم {dictionary_id}",
        "dictionary_wikidata_id": f"Q{dictionary_id}",
        "dictionary_dict_type": "terminology",
        "dictionary_tier": 2,
        **values,
    }


ROWS = [
    # The most reliable of شبكة, but not for the term searched.
    row(5, "شبكة", "mesh", dictionary_tier=1),
    row(1, "شبكة", "network", page=12, page_url="https://archive.org/x/page/n12"),
    row(1, "شبكة", "network", page=40),
    row(2, "الشبكة", "network", french="réseau"),
    row(3, "شبكة", "network", dictionary_dict_type="thesaurus", uri="https://e.org/3"),
    row(4, "شبكة", "network", dictionary_wikidata_id=None),
    row(7, "شبكة", "Network (NW)"),
    row(6, "شبكة عصبية", "neural network", page=7),
]


@pytest.fixture
def searches(monkeypatch):
    """Stands for the database; the list of the queries it was sent."""
    sent = []

    def search_terms(q, include_descriptions=True):
        sent.append((q, include_descriptions))
        rows = [dict(r) for r in ROWS] if "network" in q else []
        tag_terms(rows, INDEX)
        return rows

    monkeypatch.setattr("app.domain_index", lambda: INDEX)
    monkeypatch.setattr("app.search_terms_mariadb", search_terms)
    return sent


# One client for the module: the SDK's session manager runs once per process.
@pytest.fixture(scope="module")
def http():
    with TestClient(app, base_url="https://wikitermbase.toolforge.org") as client:
        yield client


def rpc(http, method, params=None, **headers):
    return http.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
        headers={"accept": "application/json, text/event-stream", **headers},
    )


def call(http, tool, **arguments):
    response = rpc(http, "tools/call", {"name": tool, "arguments": arguments})
    assert response.status_code == 200
    return response.json()["result"]


def test_lists_the_two_tools_read_only(http):
    tools = rpc(http, "tools/list").json()["result"]["tools"]
    assert [tool["name"] for tool in tools] == ["search_term", "list_domains"]
    assert all(tool["annotations"]["readOnlyHint"] for tool in tools)
    assert tools[0]["inputSchema"]["required"] == ["term"]
    # Without it the assistant pastes the citation in the middle of a sentence.
    assert "<ref>" in tools[0]["description"]


def test_answers_on_the_public_host_from_any_origin_without_a_session(http):
    response = rpc(http, "tools/list", origin="https://claude.ai")
    assert response.status_code == 200
    assert "mcp-session-id" not in response.headers


def test_the_guide_page_is_served(http):
    response = http.get("/ai")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")


def test_refuses_a_large_body(http):
    big = "x" * (mcp_server.MAX_BODY_SIZE + 1)
    assert rpc(http, "tools/list", {"x": big}).status_code == 413


def test_search_term(http, searches):
    result = call(http, "search_term", term="network")
    data = result["structuredContent"]
    assert searches == [('"network"', False)]
    assert data["number_results"] == 2
    assert data["domains"] == {"computing": 1, "medicine": 1}
    assert data["more_url"] == "https://wikitermbase.toolforge.org/?q=network"

    first, second = data["results"]
    assert first["arabic"] == "شبكة"
    assert first["french"] == "réseau"
    assert first["suggested"] and first["exact"]
    # Dictionary 5 has شبكة for "mesh" only: neither counted nor quoted.
    # Dictionary 7 adds an abbreviation to the term: counted.
    assert first["number_dictionaries"] == 5
    assert [s["dictionary"] for s in first["sources"]] == ["معجم 1", "معجم 2", "معجم 7"]
    assert first["sources"][0]["url"] == "https://archive.org/x/page/n12"

    assert second["arabic"] == "شبكة عصبية"
    assert not second["suggested"] and not second["exact"]
    assert second["number_dictionaries"] == 1


def test_a_result_has_no_null_and_the_same_text_as_its_structured_form(http, searches):
    result = call(http, "search_term", term="network")
    text = result["content"][0]["text"]
    assert "null" not in text
    assert json.loads(text) == result["structuredContent"]


def test_search_term_in_a_domain(http, searches):
    result = call(http, "search_term", term="network", domain="medicine")
    data = result["structuredContent"]
    assert [r["arabic"] for r in data["results"]] == ["شبكة عصبية"]
    # The other domains are still offered.
    assert data["domains"] == {"computing": 1, "medicine": 1}
    assert data["more_url"].endswith("?q=network&domain=medicine")


def test_search_term_limit(http, searches):
    data = call(http, "search_term", term="network", limit=1)["structuredContent"]
    assert len(data["results"]) == 1
    assert data["number_results"] == 2


def test_search_term_without_results(http, searches):
    data = call(http, "search_term", term="qwerty")["structuredContent"]
    assert data["number_results"] == 0
    assert data["results"] == []


def test_a_quote_in_the_term_does_not_end_the_phrase(http, searches):
    call(http, "search_term", term=' "neural"  network ')
    assert searches == [('"neural network"', False)]


@pytest.mark.parametrize(
    "arguments, message",
    [
        ({"term": "network", "domain": "astrology"}, "Unknown domain: 'astrology'"),
        ({"term": '""'}, "The term is empty."),
        ({"term": ""}, "term"),
        ({"term": "x" * 201}, "term"),
        ({"term": "network", "limit": 21}, "limit"),
    ],
)
def test_mistakes_are_explained_to_the_model(http, searches, arguments, message):
    result = call(http, "search_term", **arguments)
    assert result["isError"]
    assert message in result["content"][0]["text"]
    assert searches == []


def test_a_crash_keeps_its_text_on_the_server(http, searches, monkeypatch):
    def broken(*_args):
        raise RuntimeError("password=secret")

    monkeypatch.setattr("app.search_terms_mariadb", broken)
    result = call(http, "search_term", term="network")
    assert result["isError"]
    assert "secret" not in json.dumps(result)


def test_list_domains(http, searches):
    data = call(http, "list_domains")["structuredContent"]
    assert data["domains"] == [
        {
            "domain": "computing",
            "arabic": "حوسبة",
            "english": "computing",
            "number_dictionaries": 5,
        },
        {"domain": "medicine", "arabic": "طب", "number_dictionaries": 1},
    ]


@pytest.mark.parametrize(
    "occurrence, expected",
    [
        (row(1, "أ", "a", page=3), "{{استشهاد بويكي بيانات|Q1|ص=3}}"),
        (row(1, "أ", "a"), "{{استشهاد بويكي بيانات|Q1|ص={{بلص}}}}"),
        (
            row(1, "أ", "a", dictionary_dict_type="thesaurus"),
            "{{استشهاد بويكي بيانات|Q1}}",
        ),
        (row(1, "أ", "a", dictionary_wikidata_id=None), None),
    ],
)
def test_citation(occurrence, expected):
    assert mcp_server.citation(occurrence) == expected
