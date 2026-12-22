import domain_tree
import fetch_domain_tree
import pytest
from app import DomainIndex, app
from domain_tree import Source, build_tree, node_key, parse_outline
from fastapi.testclient import TestClient

PAGE = """
مقدمة لا تبدأ بنجمة، يتجاهلها الموقع.
<pre>
* مثال في المقدمة
</pre>
<!-- * تعليق -->
== الشجرة ==
* الفلسفة
** '''المنطق'''
*** [[علوم طبيعية|العلوم الطبيعية]]
**** الفيزياء ([[d:Q76430006|Q76430006]])
***** الفلك (Q1)
**** العلوم الصحية
***** الطب
****** الطب البيطري
*** الهندسة التطبيقية ([[d:Q3|Q3]]، [[d:Q4|Q4]])
**** الزراعة ([[d:Q7|Q7]])
*** علم الأحياء
**** النبات
***** الزراعة
"""

DOMAINS = [
    {"name_tech": "physics", "name_arabic": "فيزياء", "wikidata_id": "Q76430006"},
    {"name_tech": "astronomy", "name_arabic": "علم الفلك", "wikidata_id": "Q1"},
    {"name_tech": "medicine", "name_arabic": "طب", "wikidata_id": "Q2"},
    {"name_tech": "engineering", "name_arabic": "هندسة", "wikidata_id": "Q3"},
    {"name_tech": "computing", "name_arabic": "حوسبة", "wikidata_id": "Q4"},
    {"name_tech": "biology", "name_arabic": "علم الأحياء", "wikidata_id": "Q5"},
    {"name_tech": "science", "name_arabic": "علوم أساسية", "wikidata_id": "Q6"},
    {"name_tech": "agriculture", "name_arabic": "فلاحة", "wikidata_id": "Q7"},
]

DICTIONARIES = [
    {"id": 1, "domains": ["physics"]},
    {"id": 2, "domains": ["physics", "astronomy"]},
    {"id": 3, "domains": ["medicine", "biology"]},
    {"id": 4, "domains": ["medicine"]},
    {"id": 5, "domains": ["medicine"]},
    {"id": 6, "domains": ["agriculture"]},
    {"id": 7, "domains": ["computing"]},
    {"id": 8, "domains": ["science"]},
    {"id": 9, "domains": []},
]


@pytest.mark.parametrize(
    "label, key",
    [
        ("العلوم الطبيعية", "علوم طبيعية"),
        ("عُلوم طبيعيّة", "علوم طبيعية"),
        ("الأديان", "اديان"),
        # The article goes before the hamza does.
        ("الإلكترونيات", "الكترونيات"),
        ("إلكترونيات", "الكترونيات"),
        ("Computing", "computing"),
    ],
)
def test_node_key(label, key):
    assert node_key(label) == key


def _by_id(tree):
    return {node["id"]: node for node in tree["nodes"]}


def test_parse_outline_reads_the_branches_and_ignores_the_rest():
    outline = parse_outline(PAGE)
    assert outline.warnings == []
    labels = [node.label for node in outline.nodes]
    # Markup is dropped; the introduction, the example and the comment are
    # not branches; «الزراعة» written twice is one branch.
    assert labels == [
        "الفلسفة",
        "المنطق",
        "العلوم الطبيعية",
        "الفيزياء",
        "الفلك",
        "العلوم الصحية",
        "الطب",
        "الطب البيطري",
        "الهندسة التطبيقية",
        "الزراعة",
        "علم الأحياء",
        "النبات",
    ]
    nodes = {node.key: node for node in outline.nodes}
    assert nodes["فلسفة"].parents == []
    assert nodes["علوم طبيعية"].parents == ["منطق"]
    # The item of a branch: linked or bare, one or several, never in the name.
    assert nodes["فيزياء"].qids == ["Q76430006"]
    assert nodes["فلك"].qids == ["Q1"]
    assert nodes["هندسة تطبيقية"].qids == ["Q3", "Q4"]
    assert nodes["طب"].qids == []
    # Two parents, the first one first; the item is written once.
    assert nodes["زراعة"].parents == ["هندسة تطبيقية", "نبات"]
    assert nodes["زراعة"].qids == ["Q7"]


def test_parse_outline_survives_a_page_that_makes_no_sense():
    outline = parse_outline(
        "* [[d:Q1|معجم بلا فرع]]\n"
        "* أ\n"
        "**** ب\n"  # a skipped level hangs from the nearest branch above
        "***** أ\n"  # a branch under itself
        "** \n"
        "** {{قالب}}\n"
    )
    nodes = {node.key: node for node in outline.nodes}
    assert list(nodes) == ["ا", "ب"]
    assert nodes["ب"].parents == ["ا"]
    assert nodes["ا"].parents == []
    assert len(outline.warnings) == 3
    # Dictionaries are placed on Wikidata, not listed in the page.
    assert "Q1" in outline.warnings[0] and "P921" in outline.warnings[0]
    assert "«أ»" in outline.warnings[1]


@pytest.mark.parametrize(
    "line", ["** [[d:Q30|معجم الطب البيطري]]", "** {{استشهاد بويكي بيانات|Q31}}"]
)
def test_parse_outline_refuses_a_dictionary_placed_by_hand(line):
    outline = parse_outline("* الطب\n" + line + "\n")
    assert [node.label for node in outline.nodes] == ["الطب"]
    assert len(outline.warnings) == 1


def test_build_tree_places_the_domains_and_the_dictionaries():
    tree = build_tree(parse_outline(PAGE), DOMAINS, DICTIONARIES)
    nodes = _by_id(tree)
    assert tree["warnings"] == []

    # By the Wikidata item on the branch's line: the name does not matter
    # («الفلك» / «علم الفلك», «الزراعة» / «فلاحة»).
    assert nodes["فيزياء"]["domains"] == ["physics"]
    assert nodes["فلك"]["domains"] == ["astronomy"]
    assert nodes["هندسة تطبيقية"]["domains"] == ["engineering", "computing"]
    assert nodes["زراعة"]["domains"] == ["agriculture"]
    # A domain whose item is on no branch: the branch of its own name.
    assert nodes["طب"]["domains"] == ["medicine"]
    assert nodes["علم احياء"]["domains"] == ["biology"]
    assert nodes["علوم طبيعية"]["domains"] == []

    # A dictionary sits on the branch of each of its domains.
    assert nodes["فيزياء"]["dictionaries"] == [1, 2]
    assert nodes["فلك"]["dictionaries"] == [2]
    assert nodes["طب"]["dictionaries"] == [3, 4, 5]
    assert nodes["علم احياء"]["dictionaries"] == [3]
    assert nodes["طب بيطري"]["dictionaries"] == []
    assert nodes["زراعة"]["dictionaries"] == [6]
    assert nodes["هندسة تطبيقية"]["dictionaries"] == [7]

    # Counts are of distinct dictionaries, through both parents.
    assert nodes["فيزياء"]["number_dictionaries"] == 2
    assert nodes["علوم صحية"]["number_dictionaries"] == 3
    assert nodes["علوم طبيعية"]["number_dictionaries"] == 5
    assert nodes["هندسة تطبيقية"]["number_dictionaries"] == 2
    assert nodes["علم احياء"]["number_dictionaries"] == 2
    assert nodes["فلسفة"]["number_dictionaries"] == 7

    assert tree["unplaced_domains"] == ["science"]
    assert tree["unplaced_dictionaries"] == [8, 9]


def test_build_tree_a_domain_with_an_item_is_not_also_matched_by_name():
    # «هندسة» is Arabic for both geometry and engineering: the branch that
    # has the domain's item has it, the branch that merely shares its name
    # has not.
    outline = parse_outline("* الهندسة التطبيقية (Q3)\n* الرياضيات\n** الهندسة\n")
    nodes = _by_id(build_tree(outline, DOMAINS, DICTIONARIES))
    assert nodes["هندسة تطبيقية"]["domains"] == ["engineering"]
    assert nodes["هندسة"]["domains"] == []


def test_the_copy_of_the_tree_is_sound():
    source = domain_tree.source()
    assert source.outline.warnings == []
    assert len(source.outline.nodes) > 50
    roots = [node for node in source.outline.nodes if not node.parents]
    assert [node.label for node in roots] == ["الفلسفة"]
    # Which revision of the page it is: written by fetch_domain_tree.py.
    assert source.revision
    assert source.url.startswith("https://ar.wikipedia.org/wiki/")


def test_nothing_reads_the_wiki_at_run_time():
    # The page is retrieved by fetch_domain_tree.py, on request: a bad edit
    # or an outage of the wiki must not reach the site.
    assert not hasattr(domain_tree, "httpx")
    assert domain_tree.source() is domain_tree.source()


def test_fetch_changes_says_what_the_editors_changed():
    old = parse_outline("* أ\n** ب (Q1)\n** ج\n* د\n")
    new = parse_outline("* أ\n** ب (Q2)\n* د\n** ج\n** هـ\n")
    assert fetch_domain_tree.changes(old, new) == [
        "+ «هـ» under «د»",
        "~ «ب»: items Q1 -> Q2",
        "~ «ج»: from «أ» to «د»",
    ]
    assert fetch_domain_tree.changes(old, old) == []


def _run_fetch(monkeypatch, tmp_path, page, argv=()):
    copy = tmp_path / "domain_tree.wiki"
    copy.write_text("* أ\n** ب\n** ج\n", encoding="utf-8")
    monkeypatch.setattr(fetch_domain_tree, "BUNDLED", copy)
    monkeypatch.setattr(
        fetch_domain_tree, "BUNDLED_META", tmp_path / "domain_tree.json"
    )
    monkeypatch.setattr(fetch_domain_tree, "fetch_page", lambda: page)
    monkeypatch.setattr(fetch_domain_tree, "site_report", lambda outline: [])
    monkeypatch.setattr("sys.argv", ["fetch_domain_tree.py", *argv])
    return fetch_domain_tree.main(), copy, tmp_path / "domain_tree.json"


def test_fetch_writes_the_page_and_its_revision(monkeypatch, tmp_path):
    page = {"text": PAGE, "revision": 42, "timestamp": "2026-12-22T10:00:00Z"}
    status, copy, meta = _run_fetch(monkeypatch, tmp_path, page)
    assert status == 0
    assert copy.read_text(encoding="utf-8") == PAGE.rstrip("\n") + "\n"
    assert '"revision": 42' in meta.read_text(encoding="utf-8")


def test_fetch_dry_run_writes_nothing(monkeypatch, tmp_path):
    page = {"text": PAGE, "revision": 42, "timestamp": "2026-12-22T10:00:00Z"}
    status, copy, meta = _run_fetch(monkeypatch, tmp_path, page, ["--dry-run"])
    assert status == 0
    assert copy.read_text(encoding="utf-8") == "* أ\n** ب\n** ج\n"
    assert not meta.exists()


@pytest.mark.parametrize(
    "page", [None, {"text": "صفحة أُفرغت", "revision": 1, "timestamp": ""}]
)
def test_fetch_refuses_a_page_without_a_tree(monkeypatch, tmp_path, page):
    # No page, or a blanked one: the copy stays as it is.
    status, copy, meta = _run_fetch(monkeypatch, tmp_path, page)
    assert status == 1
    assert copy.read_text(encoding="utf-8") == "* أ\n** ب\n** ج\n"
    assert not meta.exists()


class FakeRows:
    def __init__(self, rows):
        self.rows = rows

    def mappings(self):
        return self

    def all(self):
        return self.rows


def test_domain_tree_endpoint(monkeypatch):
    medicine = {"name_tech": "medicine", "name_arabic": "طب"}
    index = DomainIndex(
        domains=[{**d, "number_dictionaries": 0, "number_terms": 0} for d in DOMAINS],
        by_dictionary={4: [medicine], 5: [medicine]},
    )
    monkeypatch.setattr("app.domain_index", lambda: index)
    monkeypatch.setattr(
        "app.execute_with_retry",
        lambda query, params=None: FakeRows(
            [
                {"id": 5},
                {"id": 4},
                {"id": 9},
            ]
        ),
    )
    monkeypatch.setattr(
        "app.domain_tree.source",
        lambda: Source(
            outline=parse_outline(PAGE),
            title="صفحة",
            url="https://ar.wikipedia.org/wiki/صفحة",
            revision=42,
            timestamp="2026-12-22T10:00:00Z",
        ),
    )
    response = TestClient(app).get("/api/v1/domains/tree")
    assert response.status_code == 200
    data = response.json()
    assert data["source"] == {
        "title": "صفحة",
        "url": "https://ar.wikipedia.org/wiki/صفحة",
        "revision": 42,
        "timestamp": "2026-12-22T10:00:00Z",
    }
    assert data["number"] == 12 == len(data["nodes"])
    nodes = _by_id(data)
    assert nodes["طب"] == {
        "id": "طب",
        "name_arabic": "الطب",
        "parents": ["علوم صحية"],
        "domains": ["medicine"],
        "wikidata_ids": [],
        "dictionaries": [5, 4],
        "number_dictionaries": 2,
    }
    assert nodes["فيزياء"]["wikidata_ids"] == ["Q76430006"]
    assert data["unplaced_dictionaries"] == [9]
    assert "science" in data["unplaced_domains"]
    assert data["warnings"] == []
