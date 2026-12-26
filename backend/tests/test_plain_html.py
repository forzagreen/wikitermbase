"""What the site answers to a client that does not run JavaScript."""

import re
from urllib.robotparser import RobotFileParser

import plain_html
import pytest
from app import INDEX_HTML, DomainIndex, app, tag_terms
from fastapi.testclient import TestClient

INDEX = DomainIndex(
    domains=[
        {"id": 1, "name_tech": "computing", "name_arabic": "حوسبة"},
        {"id": 2, "name_tech": "medicine", "name_arabic": "طب"},
    ],
    by_dictionary={
        1: [{"name_tech": "computing", "name_arabic": "حوسبة"}],
        2: [{"name_tech": "medicine", "name_arabic": "طب"}],
    },
)
ROWS = [
    {
        "id": 1,
        "dictionary_id": 1,
        "arabic": "شبكة",
        "english": "network",
        "french": "réseau",
        "page": 12,
        "page_url": "https://archive.org/details/x/page/n12/mode/1up",
        "relevance": 2.0,
        "dictionary_name_arabic": "معجم الحوسبة",
        "dictionary_dict_type": "terminology",
        "dictionary_tier": 1,
    },
    {
        "id": 2,
        "dictionary_id": 2,
        "arabic": "شبكة <b>عصبية</b>",
        "english": "neural network",
        "uri": "javascript:alert(1)",
        "relevance": 1.0,
        "dictionary_name_arabic": "معجم الطب",
        "dictionary_dict_type": "terminology",
        "dictionary_tier": 1,
    },
]
DICTIONARY = {
    "id": 1,
    "name_arabic": "معجم الحوسبة",
    "name_english": "Computing & networks",
    "arabterm_url": "https://forzagreen.github.io/arabterm/computing/",
    "nbr_entries": 321,
    "domains": INDEX.by_dictionary[1],
}
BROWSER = {"sec-fetch-mode": "navigate"}
PAGES = ["/", "/ui/search/raw", "/dictionaries", "/tools", "/ai"]

# No `with`: the lifespan is for /mcp, and runs once per process (test_mcp_server).
http = TestClient(app, base_url="https://wikitermbase.toolforge.org")


@pytest.fixture(autouse=True)
def queries(monkeypatch):
    """Stands for the database; the list of what it was asked."""
    sent = []

    def search_terms(q, include_descriptions=True):
        sent.append(q)
        rows = [dict(row) for row in ROWS] if "network" in q else []
        tag_terms(rows, INDEX)
        return rows

    def list_dicts():
        sent.append("dictionaries")
        return {"number": 1, "dictionaries": [DICTIONARY]}

    monkeypatch.setattr("app.domain_index", lambda: INDEX)
    monkeypatch.setattr("app.search_terms_mariadb", search_terms)
    monkeypatch.setattr("app.list_dicts", list_dicts)
    return sent


def words(html):
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def test_the_built_page_has_the_place_to_fill():
    with open(INDEX_HTML, encoding="utf-8") as shell:
        html = shell.read()
    assert html.count(plain_html.ROOT) == 1
    # What keeps the text out of the visitors' sight until React replaces it.
    assert ".js #plain { display: none; }" in html
    assert "classList.add('js')" in html


@pytest.mark.parametrize("path", PAGES)
def test_every_page_has_text_and_the_application(path):
    response = http.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert plain_html.TITLES[path] in response.text
    assert "https://wikitermbase.toolforge.org/mcp" in response.text
    assert 'href="/llms.txt"' in response.text
    assert '<script type="module"' in response.text


@pytest.mark.parametrize("path", ["/", "/ui/search/raw"])
def test_search_results_are_in_the_page(queries, path):
    response = http.get(path, params={"q": ' "network" '})
    assert queries == ['"network"']
    page = words(response.text)
    assert "شبكة — network — réseau (الترجمة المقترحة)" in page
    assert "معجم الحوسبة ، ص. 12" in page
    assert 'href="https://archive.org/details/x/page/n12/mode/1up"' in response.text
    # The same search within one domain, as links to follow.
    assert "/?q=network&amp;domain=medicine" in response.text


def test_domains_narrow_the_search_and_unknown_ones_are_ignored():
    params = {"q": "network", "domain": ["computing", "nothing"]}
    page = words(http.get("/", params=params).text)
    assert "في مجال: حوسبة" in page
    assert "réseau" in page
    assert "neural network" not in page


def test_no_result():
    assert "لم نعثر على أي نتائج" in http.get("/", params={"q": "zzz"}).text


def test_a_browser_does_not_wait_for_the_database(queries):
    page = http.get("/", params={"q": "network"}, headers=BROWSER)
    dictionaries = http.get("/dictionaries", headers=BROWSER)
    assert queries == []
    # Caches must not give one client the page of the other.
    assert page.headers["vary"] == "Sec-Fetch-Mode"
    assert page.headers["cache-control"] == "no-cache"
    # A browser without JavaScript gets the data one link away.
    assert "/?q=network&amp;plain=1" in page.text
    assert "/dictionaries?plain=1" in dictionaries.text
    params = {"q": "network", "plain": "1"}
    assert "réseau" in http.get("/", params=params, headers=BROWSER).text


def test_dictionaries_are_in_the_page():
    page = words(http.get("/dictionaries").text)
    assert "معجم الحوسبة — Computing &amp; networks — حوسبة — عدد المداخل: 321" in page


def test_nothing_from_outside_is_taken_for_html():
    params = {"q": 'network"><script>alert(1)</script>', "domain": "<i>"}
    for headers in ({}, BROWSER):
        html = http.get("/", params=params, headers=headers).text
        assert "alert(1)" in html
        assert "<script>alert" not in html
        assert "<i>" not in html
    html = http.get("/", params={"q": "network"}).text
    assert "<b>عصبية" not in html
    assert "javascript:" not in html


@pytest.mark.parametrize("path", ["/?q=network", "/dictionaries"])
def test_the_page_survives_the_database(monkeypatch, path):
    def fail(*args, **kwargs):
        raise RuntimeError("database down")

    monkeypatch.setattr("app.search_terms_mariadb", fail)
    monkeypatch.setattr("app.list_dicts", fail)
    response = http.get(path)
    assert response.status_code == 200
    assert "plain=1" in response.text
    assert '<script type="module"' in response.text


@pytest.mark.parametrize("query", ["plain=x", "domain=", "q=", "q=%22%22", "q=%ff"])
def test_odd_parameters_still_give_a_page(query):
    assert http.get(f"/?{query}").status_code == 200


def test_a_pasted_text_is_cut(queries):
    http.get("/", params={"q": "network " * 100})
    assert len(queries[0]) <= 202  # MAX_TERM_LENGTH and the two quotes


@pytest.mark.parametrize("name", ["robots.txt", "llms.txt"])
def test_text_files_are_served(name):
    response = http.get(f"/{name}")
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/plain; charset=utf-8"
    assert response.headers["cache-control"] == "max-age=3600"


@pytest.mark.parametrize("path", ["/robots.txt", "/llms.txt", "/", "/openapi.json"])
def test_bots_are_told_where_to_download_everything(path):
    content = http.get(path).text
    assert plain_html.DATASET_URL in content
    assert plain_html.DATABASE_URL in content


def test_robots_opens_the_search_to_assistants_only():
    robots = RobotFileParser()
    robots.parse(http.get("/robots.txt").text.splitlines())
    site = "https://wikitermbase.toolforge.org"
    search = f"{site}/api/v1/search/aggregated?q=network"
    for agent in ("Claude-User", "ChatGPT-User", "Perplexity-User", "MistralAI-User"):
        assert robots.can_fetch(agent, search)
        assert robots.can_fetch(agent, f"{site}/?q=network")
    for agent in ("Googlebot", "ClaudeBot", "GPTBot", "anything"):
        assert not robots.can_fetch(agent, search)
        for path in ("/", "/dictionaries", "/ai", "/llms.txt"):
            assert robots.can_fetch(agent, site + path)
    # RobotFileParser may not know wildcards: the rule for /?q= is read as text.
    assert "Disallow: /*?\n" in http.get("/robots.txt").text
