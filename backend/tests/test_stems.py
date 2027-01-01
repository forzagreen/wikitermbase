import io

import pytest
from app import (
    MATCH_AS_TYPED,
    MATCH_VARIANT,
    MAX_PHRASE_WORDS,
    NO_MATCH,
    SEARCH_STEMS,
    SEARCH_WORDS,
    aggregate_terms,
    query_match_rank,
    search_terms_mariadb,
    stems_query,
)
from sqlalchemy.exc import ProgrammingError
from stem_dump import add_stems, sql_value
from stems import (
    arabic_inflection_key,
    stem_arabic,
    stem_fields,
    stem_latin,
    stem_words,
)


@pytest.mark.parametrize(
    "words",
    [
        ["مكتبة", "المكتبة", "مكتبات", "المكتبات", "مكتبه", "والمكتبة"],
        ["مستشفى", "مستشفي", "المستشفى"],
        ["أنظمة", "انظمة", "الأنظمة"],
        # «ال» is part of the word, and its hamza is often left out.
        ["إلكتروني", "الكتروني", "الإلكترونية", "الالكتروني"],
        ["التهاب", "الالتهاب", "التهابات"],
        ["آلة", "الآلة", "آلات", "الآلات"],
    ],
)
def test_forms_of_an_arabic_word_share_a_stem(words):
    assert len({stem_arabic(word) for word in words}) == 1


def test_stem_arabic_leaves_two_letters():
    assert stem_arabic("ماء") == "ماء"
    assert stem_arabic("الم") == "الم"
    assert stem_arabic("وزن") == "وزن"
    assert stem_arabic("الدم") == stem_arabic("دم") == "دم"
    assert stem_arabic("إلى") != stem_arabic("آلة")


# From the vocabulary Porter published with the algorithm.
@pytest.mark.parametrize(
    "word, stem",
    [
        ("caresses", "caress"),
        ("ponies", "poni"),
        ("agreed", "agre"),
        ("plastered", "plaster"),
        ("motoring", "motor"),
        ("hopping", "hop"),
        ("falling", "fall"),
        ("filing", "file"),
        ("happy", "happi"),
        ("sky", "sky"),
        ("relational", "relat"),
        ("digitizer", "digit"),
        ("electrical", "electr"),
        ("adjustment", "adjust"),
        ("adoption", "adopt"),
        ("controlling", "control"),
        ("overdamped", "overdamp"),
        ("ph", "ph"),
    ],
)
def test_stem_latin(word, stem):
    assert stem_latin(word) == stem


@pytest.mark.parametrize(
    "text, expected",
    [
        ("الشَّبَكاتُ العَصَبِيَّة", ["شبك", "عصب"]),
        ("l'Ordinateur", ["ordinateur"]),
        ("Réseaux", ["reseaux"]),
        ("Skene’s glands", ["skene", "gland"]),
        # Pasted without a space between the two scripts.
        ("الشبكات الكميةQuantum network", ["شبك", "كم_", "quantum", "network"]),
        # InnoDB would drop the words of one or two letters.
        ("pH", ["ph_"]),
        ("", []),
        ("<*>", []),
    ],
)
def test_stem_words(text, expected):
    assert stem_words(text) == expected


def test_stem_fields_keeps_fields_apart():
    assert stem_fields(["مكتبة", "", "library"]) == "مكتب ___ librari"


@pytest.mark.parametrize(
    "a, b, same",
    [
        ("مكتبات", "مكتبة", True),
        ("المكتبه", "مكتبة", True),
        ("المهندسون", "مهندس", True),
        ("الآلات", "آلة", True),
        ("الشبكات العصبية", "شبكة عصبية", True),
        # The same stem, but other terms.
        ("كتاب", "كتابة", False),
        ("نظام", "نظامي", False),
    ],
)
def test_arabic_inflection_key(a, b, same):
    assert (arabic_inflection_key(a) == arabic_inflection_key(b)) is same


@pytest.mark.parametrize(
    "query, expected",
    [
        ('"المكتبات"', '"مكتب"'),
        # The variants of expand_query are stemmed too.
        (
            '"colour centres"',
            '"colour centr" "colour center" "color centr" "color center"',
        ),
        # Unquoted: a bag of words, without those that say nothing.
        ("نظرية في الطاقة", "نظر طاق"),
        # Words that InnoDB drops for being short.
        ('"دم"', '"دم_"'),
        ("دم", '"دم_"'),
        ('"pH"', '"ph_"'),
        # Nothing but words that are everywhere.
        ('"في"', ""),
        ('"على"', ""),
        ('"of"', ""),
        ('"1"', ""),
        # A query with its own phrase operators, or without a word.
        ('"foo" "bar"', ""),
        ('"<>"', ""),
        ("", ""),
    ],
)
def test_stems_query(query, expected):
    assert stems_query(query) == expected


def test_stems_query_stays_under_the_phrase_limit():
    # 256 characters that change script at every letter.
    assert stems_query('"' + "aب" * 127 + '"') == ""
    assert MAX_PHRASE_WORDS == 128


def _db_row(id, arabic, english, relevance=1.0):
    return {
        "id": id,
        "arabic": arabic,
        "english": english,
        "dictionary_id": id,
        "relevance": relevance,
    }


class FakeDatabase:
    """Answers the two searches, and remembers which were made."""

    def __init__(self, words, stems):
        self.rows = {SEARCH_WORDS: words, SEARCH_STEMS: stems}
        self.asked = []

    def __call__(self, query, params=None):
        self.asked.append(query)
        rows = self.rows[query]
        if isinstance(rows, Exception):
            raise rows
        self.answer = rows
        return self

    def mappings(self):
        return self

    def all(self):
        return self.answer


def _search(monkeypatch, query, words, stems):
    database = FakeDatabase(words, stems)
    monkeypatch.setattr("app.execute_with_retry", database)
    return [term["id"] for term in search_terms_mariadb(query)], database.asked


def test_arabic_query_adds_the_stems_to_the_words(monkeypatch):
    with_al = _db_row(1, "المكتبة", "library")
    bare = _db_row(2, "مكتبة", "library")
    assert _search(monkeypatch, '"المكتبة"', [with_al], [bare])[0] == [1, 2]
    assert _search(monkeypatch, "المكتبة", [with_al], [bare])[0] == [1, 2]
    # Several words without quotes are broad enough, unless they find nothing.
    assert _search(monkeypatch, "المكتبة العامة", [with_al], [bare])[0] == [1]
    assert _search(monkeypatch, "المكتبة العامة", [], [bare])[0] == [2]


def test_latin_query_asks_for_the_stems_only_when_it_finds_nothing(monkeypatch):
    university = _db_row(1, "جامعة", "university")
    universe = _db_row(2, "كون", "universe")
    ids, asked = _search(monkeypatch, '"university"', [university], [universe])
    assert ids == [1]
    assert asked == [SEARCH_WORDS]

    overdamping = _db_row(3, "تخميد زائد", "overdamping")
    ids, _ = _search(monkeypatch, '"overdamped"', [], [overdamping])
    assert ids == [3]


def test_search_without_the_index_of_stems(monkeypatch):
    missing = ProgrammingError("SELECT", {}, Exception("no such table: term_stem"))
    row = _db_row(1, "مكتبة", "library")
    assert _search(monkeypatch, '"مكتبة"', [row], missing)[0] == [1]
    assert _search(monkeypatch, '"overdamped"', [], missing)[0] == []


def test_query_match_rank_of_arabic_forms():
    def rank(arabic, query):
        return query_match_rank({"arabic": arabic}, query)

    assert rank("مكتبة", "المكتبة") == MATCH_AS_TYPED
    # Letters written for one another.
    assert rank("مكتبة", "مكتبه") == MATCH_AS_TYPED
    assert rank("مستشفى", "مستشفي") == MATCH_AS_TYPED
    assert rank("مكتبة", "مكتبات") == MATCH_VARIANT
    assert rank("كتابة", "كتاب") == NO_MATCH


def test_words_as_typed_rank_above_stems():
    def row(id, arabic, english):
        return {**_db_row(id, arabic, english), "dictionary_tier": 5}

    # «مكتب» shares the stem of «مكتبة» and is in more dictionaries.
    desks = [row(i, "مكتب", "desk") for i in range(1, 7)]
    digital = row(7, "مكتبة رقمية", "digital library")
    library = row(8, "مكتبة", "library")
    groups = aggregate_terms([*desks, digital, library], '"مكتبة"')
    assert [g["arabic_normalised"] for g in groups] == ["مكتبة", "مكتبة رقمية", "مكتب"]
    # Nor does a stem win the badge of the suggested translation.
    assert not any(g.get("suggested") for g in groups)


DUMP = """\
/*!40101 SET NAMES utf8mb4 */;
INSERT INTO `dictionary` VALUES
(1,'معجم','x','y','z',NULL);
DROP TABLE IF EXISTS `term`;
INSERT INTO `term` VALUES
(7,'مَكْتَبَات','it\\'s a library',NULL,'a\\nb',1,NULL,NULL),
(8,NULL,'L''eau','eau',NULL,1,12,'https://example.org');
UNLOCK TABLES;
"""


def test_add_stems_appends_the_table():
    target = io.StringIO()
    assert add_stems(io.StringIO(DUMP), target) == 2
    sql = target.getvalue()
    assert sql.startswith(DUMP)
    added = sql[len(DUMP) :]
    assert "(7,'مكتب ___ it_ a__ librari ___ a__ b__')\n" in added
    assert "(8,'eau ___ eau')\n" in added
    # Swapped in once it is full and indexed.
    assert (
        added.index("INSERT INTO `term_stem_new`")
        < added.index("ADD FULLTEXT")
        < added.index("RENAME TABLE")
    )


def test_add_stems_refuses_a_dump_it_cannot_read():
    with pytest.raises(ValueError, match="Unreadable row"):
        add_stems(io.StringIO("INSERT INTO `term` VALUES\n(7,oops);\n"), io.StringIO())
    with pytest.raises(ValueError, match="No row"):
        add_stems(io.StringIO("SELECT 1;\n"), io.StringIO())


def test_sql_value():
    assert sql_value("NULL") == ""
    assert sql_value(r"'it\'s ''quoted'' \\ and\nbroken'") == (
        "it's 'quoted' \\ and\nbroken"
    )
