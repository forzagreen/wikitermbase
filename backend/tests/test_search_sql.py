"""The searches on a real MariaDB: the tables of the dump, a few rows, and the
index that stem_dump.py adds. CI runs them on the version of ToolsDB. Locally:

    docker run -d --rm --name wtb-test -p 33079:3306 -e MARIADB_ROOT_PASSWORD=test mariadb:10.11
    TEST_DATABASE_URL=mysql+pymysql://root:test@127.0.0.1:33079 make test
"""

import gzip
import io
import os
import uuid
from pathlib import Path

import app
import pymysql
import pytest
from fastapi.testclient import TestClient
from pymysql.constants import CLIENT
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import scoped_session, sessionmaker
from stem_dump import add_stems

DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
if not DATABASE_URL and not os.environ.get("GITHUB_ACTIONS"):
    pytest.skip("needs TEST_DATABASE_URL", allow_module_level=True)

DUMP = Path(__file__).parents[2] / "db" / "arabterm.sql.gz"

DICTIONARIES = range(1, 9)
ROWS = {
    "dictionary": "(id, name_tech, name_arabic, tier) VALUES\n"
    + ",\n".join(f"({i},'dict_{i}','معجم {i}',2)" for i in DICTIONARIES),
    "domain": "(id, name_tech, name_arabic) VALUES\n"
    "(1,'computing','حوسبة'),\n(2,'medicine','طب')",
    "dictionary_domain": "VALUES\n(1,1),\n(2,2)",
}
# id: arabic, english, description, dictionary
TERMS = {
    1: ("مَكْتَبَة", "library", None, 1),
    2: ("المكتبات العامة", "public libraries", None, 2),
    3: ("الإعارة بالمكتبة", "library loan", None, 1),
    4: ("مكتب", "desk", None, 1),
    5: ("أنظمة التشغيل", "operating systems", None, 1),
    6: ("محرك", "engine", None, 1),
    7: ("محركات البحث", "search engines", None, 1),
    8: ("تخميد زائد", "overdamping", None, 1),
    9: ("فصيلة الدم", "blood type", None, 2),
    10: ("الأس الهيدروجيني", "pH", None, 2),
    11: ("كون", "universe", None, 1),
    12: ("جامعة", "university", None, 1),
    13: ("تعلُّم الآلة", "machine learning", None, 1),
    14: ("رف", "shelf", "لوح في المكتبة", 1),
    15: ("الأمر لـ'إلى'", "it's a \\ test", None, 1),
    # In more dictionaries than any other form of «مكتبة».
    **{20 + i: ("مكتبات", "libraries", None, i) for i in range(3, 9)},
}


def _literal(value: str | None) -> str:
    return (
        "NULL" if value is None else "'" + pymysql.converters.escape_string(value) + "'"
    )


def small_dump() -> str:
    """The dump in the repository, with its tables and settings, but our rows."""
    sql = []
    with gzip.open(DUMP, "rt", encoding="utf-8") as lines:
        for line in lines:
            if line.startswith("INSERT INTO `term` "):
                break
            if line.startswith("INSERT INTO `"):
                table = line.split("`")[1]
                sql.append(f"INSERT INTO `{table}` {ROWS[table]};\n")
            elif not line.startswith("("):
                sql.append(line)
    rows = [
        f"({id},{_literal(arabic)},{_literal(english)},NULL,{_literal(description)},"
        f"{dictionary},NULL,NULL)"
        for id, (arabic, english, description, dictionary) in TERMS.items()
    ]
    sql += ["INSERT INTO `term` VALUES\n", ",\n".join(rows), ";\n"]
    sql.append("UNLOCK TABLES;\ncommit;\n")
    return "".join(sql)


@pytest.fixture(scope="module")
def run_sql():
    """Runs SQL as the `mariadb` client would, in a database of its own."""
    assert DATABASE_URL, "CI has to give the tests a database"
    url = make_url(DATABASE_URL)
    name = f"wikitermbase_test_{uuid.uuid4().hex[:8]}"
    connection = pymysql.connect(
        host=url.host,
        port=url.port,
        user=url.username,
        password=url.password or "",
        charset="utf8mb4",
        client_flag=CLIENT.MULTI_STATEMENTS,
    )

    def run(sql: str) -> list[tuple]:
        with connection.cursor() as cursor:
            cursor.execute(sql)
            rows = list(cursor.fetchall())
            while cursor.nextset():
                rows += cursor.fetchall()
        connection.commit()
        return rows

    run(f"CREATE DATABASE {name}; USE {name}")
    run.database = name
    try:
        yield run
    finally:
        connection.rollback()
        run(f"DROP DATABASE {name}")
        connection.close()


@pytest.fixture(scope="module")
def imported(run_sql):
    """Imported twice: a refresh finds the tables of the one before."""
    sql = io.StringIO()
    assert add_stems(io.StringIO(small_dump()), sql) == len(TERMS)
    run_sql(sql.getvalue())
    run_sql(sql.getvalue())
    return run_sql


@pytest.fixture
def client(imported, monkeypatch):
    engine = create_engine(make_url(DATABASE_URL).set(database=imported.database))
    monkeypatch.setattr(app, "Session", scoped_session(sessionmaker(bind=engine)))
    yield TestClient(app.app)
    engine.dispose()


@pytest.fixture
def found(client, monkeypatch):
    """The ids of the terms a query finds, and its `search.match`."""
    tags = {}
    monkeypatch.setattr(app.sentry_sdk, "set_tag", tags.__setitem__)

    def search(query):
        response = client.get("/api/v1/search", params={"q": query})
        assert response.status_code == 200
        ids = [term["id"] for term in response.json()["results"]]
        assert len(ids) == len(set(ids))
        return set(ids), tags["search.match"]

    return search


LIBRARIES = {1, 2, 3, 14, *range(23, 29)}


@pytest.mark.parametrize(
    "query, ids, match",
    [
        # With the article or without, with a preposition, in the plural; not
        # «مكتب», although the two share a stem.
        ('"مكتبة"', LIBRARIES, "words+forms"),
        ('"المكتبة"', LIBRARIES, "words+forms"),
        ("المكتبات", LIBRARIES, "words+forms"),
        ('"مكتب"', {4}, "words"),
        ('"مكتبة عامة"', {2}, "forms"),
        ('"انظمة التشغيل"', {5}, "forms"),
        ('"محرك"', {6, 7}, "words+forms"),
        ('"تعلم الالة"', {13}, "forms"),
        # Words that InnoDB drops for being short.
        ('"دم"', {9}, "forms"),
        ('"pH"', {10}, "stems"),
        # Related words, when there is nothing else.
        ('"مكتبي"', LIBRARIES | {4}, "stems"),
        ('"overdamped"', {8}, "stems"),
        ('"university"', {12}, "words"),
        ('"غير موجود"', set(), "none"),
        # Nothing but a function word.
        ('"لـ"', set(), "none"),
        ('"test"', {15}, "words"),
    ],
)
def test_search(found, query, ids, match):
    assert found(query) == (ids, match)


def test_order_and_domains(client):
    def search(**params):
        response = client.get("/api/v1/search/aggregated", params=params)
        assert response.status_code == 200
        return response.json()

    result = search(q='"مكتبة"')
    groups = [app.normalise_arabic(g["arabic_normalised"]) for g in result["groups"]]
    # As typed, then in the plural, then within a longer term, then the term that
    # only has it in its description.
    assert groups[:2] == ["مكتبة", "مكتبات"]
    assert set(groups[2:]) == {"مكتبات عامة", "اعارة بالمكتبة", "رف"}

    for domain in result["domains"]:
        filtered = search(q='"مكتبة"', domain=domain["name_tech"])
        assert filtered["number_groups"] == domain["number_groups"]


def test_the_import_leaves_one_table(imported):
    tables = [name for (name,) in imported("SHOW TABLES LIKE 'term%'")]
    assert tables == ["term", "term_stem"]
    assert imported("SELECT COUNT(*) FROM term_stem") == [(len(TERMS),)]


@pytest.mark.parametrize(
    "remove, restore, stems_left",
    [
        ("RENAME TABLE term_stem TO hidden", "RENAME TABLE hidden TO term_stem", False),
        (
            "ALTER TABLE term_stem RENAME COLUMN forms TO hidden",
            "ALTER TABLE term_stem RENAME COLUMN hidden TO forms",
            True,
        ),
        (
            "ALTER TABLE term_stem DROP KEY idx_term_stem_forms",
            "ALTER TABLE term_stem ADD FULLTEXT KEY idx_term_stem_forms (forms)",
            True,
        ),
    ],
)
def test_search_without_the_index(imported, found, remove, restore, stems_left):
    imported(remove)
    try:
        assert found('"مكتبة"') == ({1}, "words")
        assert found('"library"') == ({1, 3}, "words")
        assert found('"overdamped"') == (
            ({8}, "stems") if stems_left else (set(), "none")
        )
    finally:
        imported(restore)
    assert found('"مكتبة"') == (LIBRARIES, "words+forms")
