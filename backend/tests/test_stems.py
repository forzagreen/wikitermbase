import io

import pytest
from app import (
    MATCH_AS_TYPED,
    MATCH_VARIANT,
    MAX_PHRASE_WORDS,
    NO_MATCH,
    SEARCH_FORMS,
    SEARCH_STEMS,
    SEARCH_WORDS,
    aggregate_terms,
    forms_query,
    query_match_rank,
    search_terms_mariadb,
    stems_query,
)
from sqlalchemy.exc import OperationalError, ProgrammingError
from stem_dump import add_stems, sql_value
from stems import (
    arabic_form,
    arabic_forms,
    form_fields,
    form_words,
    stem_arabic,
    stem_fields,
    stem_latin,
    stem_words,
)


@pytest.mark.parametrize(
    "words",
    [
        "مكتبة المكتبة مكتبات المكتبات مكتبه والمكتبة بالمكتبات للمكتبة",
        "مستشفى مستشفي المستشفى مستشفيات",
        "أنظمة انظمة الأنظمة للأنظمة",
        # «ال» is part of the word, and its hamza is often left out.
        "إلكتروني الكتروني الإلكتروني الالكتروني",
        "التهاب الالتهاب التهابات",
        # The singular of these plurals has no «ة».
        "محرك المحركات محركات",
        "بيانات البيانات للبيانات",
        "نبات النباتات",
        "إثبات الإثبات إثباتات",
        "لغة اللغة للغة اللغات للغات",
        "أداة أدوات الأدوات",
        "آلة الآلة آلات الآلات بالآلات",
        "آلية الآليات",
        "مستخدم المستخدمون للمستخدمين",
        "باحث الباحثين",
        # «و» is a letter of these words, with the article or without.
        "وزارة الوزارة وزارات",
        "وحدة الوحدات بالوحدة",
        "كالسيوم الكالسيوم بالكالسيوم",
        "دم الدم للدم",
    ],
)
def test_forms_of_an_arabic_word(words):
    assert len({arabic_form(word) for word in words.split()}) == 1


@pytest.mark.parametrize(
    "words",
    [
        "مكتبة مكتب مكتبي",
        "كتاب كتابة كتب",
        "نظام نظامي",
        # «عينات» are samples, several «عينة».
        "عينات عين",
        "تعليمات تعليم",
        "آلة آلي إلى إله",
        "بيانات بيان",
        "رياضيات رياضية رياضي",
        "آلية إليه",
        "على علي",
        # Letters of the word, not the ending of a plural.
        "كانتين كانت",
        "تأمين تأم",
        "هرمون هرم",
        "ميثيلين ميثيل",
        "دوران دور",
    ],
)
def test_other_arabic_words_keep_their_own_form(words):
    words = words.split()
    assert len({arabic_form(word) for word in words}) == len(words)


@pytest.mark.parametrize(
    "words",
    ["مكتبة مكتب المكتبات مكتبي", "كتاب الكتابة", "حاسوب الحاسوبية", "وزارة الوزارة"],
)
def test_related_arabic_words_share_a_stem(words):
    assert len({stem_arabic(word) for word in words.split()}) == 1


def test_stem_arabic_leaves_three_letters():
    assert stem_arabic("ماء") == "ماء"
    assert stem_arabic("وزن") == "وزن"
    assert stem_arabic("الدم") == stem_arabic("دم") == "دم"
    assert stem_arabic("لغة") == "لغه"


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
    "text, forms, stems",
    [
        ("الشَّبَكاتُ العَصَبِيَّة", "شبكه عصبيه", "شبك عصب"),
        ("l'Ordinateur", "ordinateur", "ordinateur"),
        ("Réseaux", "reseaux", "reseaux"),
        ("Skene’s glands", "skene glands", "skene gland"),
        # Pasted without a space between the two scripts.
        ("الكميةQuantum network", "كميه quantum network", "كمي quantum network"),
        # InnoDB would drop the words of one or two letters.
        ("pH", "ph_", "ph_"),
        ("", "", ""),
        ("<*>", "", ""),
    ],
)
def test_words_of_the_index(text, forms, stems):
    assert form_words(text) == forms.split()
    assert stem_words(text) == stems.split()


def test_fields_are_kept_apart():
    assert stem_fields(["مكتبة", "", "library"]) == "مكتب ___ librari"
    # Only Arabic is looked up in the forms.
    fields = ["مكتبات", "libraries", "", "مكتبة (library)"]
    assert form_fields(fields) == "مكتبه ___ مكتبه library"


def test_arabic_forms_of_a_text():
    assert arabic_forms("المكتبات الرقمية") == arabic_forms("مكتبة رقمية")
    assert arabic_forms("مكتبة رقمية") != arabic_forms("مكتب رقمي")


@pytest.mark.parametrize(
    "query, forms, stems",
    [
        ('"المكتبات"', '"مكتبه"', '"مكتب"'),
        # The variants of expand_query are looked up too.
        (
            '"colour centres"',
            '"colour centres" "colour centre" "colour centers" "colour center"'
            ' "color centres" "color centre" "color centers" "color center"',
            '"colour centr" "colour center" "color centr" "color center"',
        ),
        # Unquoted: a bag of words, without those that say nothing.
        ("نظرية في الطاقة", "نظريه طاقه", "نظر طاق"),
        # Words that InnoDB drops for being short.
        ('"دم"', '"دم_"', '"دم_"'),
        ("دم", '"دم_"', '"دم_"'),
        ('"pH"', '"ph_"', '"ph_"'),
        # Nothing but words that are everywhere.
        ('"في"', "", ""),
        ('"على"', "", ""),
        ('"إلى"', "", ""),
        ('"of"', "", ""),
        ('"it\'s"', "", ""),
        ('"1"', "", ""),
        # «آلي» is not «إلى».
        ('"آلي"', '"الي"', '"الي"'),
        # A query with its own phrase operators, or without a word.
        ('"foo" "bar"', "", ""),
        ('"<>"', "", ""),
        ("", "", ""),
    ],
)
def test_queries_of_the_index(query, forms, stems):
    assert stems_query(query) == stems
    assert forms_query(query) == forms


def test_queries_of_the_index_stay_under_the_phrase_limit():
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
    """Answers the three searches, and remembers which were made."""

    def __init__(self, words, forms, stems):
        self.rows = {SEARCH_WORDS: words, SEARCH_FORMS: forms, SEARCH_STEMS: stems}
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


@pytest.fixture
def search(monkeypatch):
    """The ids a query finds, the searches it took and its `search.match`."""

    def run(query, words=(), forms=(), stems=()):
        tags = {}
        database = FakeDatabase(words, forms, stems)
        monkeypatch.setattr("app.execute_with_retry", database)
        monkeypatch.setattr("app.sentry_sdk.set_tag", tags.__setitem__)
        ids = [term["id"] for term in search_terms_mariadb(query)]
        return ids, database.asked, tags["search.match"]

    return run


def test_arabic_query_adds_the_forms_to_the_words(search):
    found = {
        "words": [_db_row(1, "المكتبة", "library")],
        "forms": [_db_row(2, "مكتبة", "library")],
        "stems": [_db_row(3, "مكتب", "desk")],
    }
    asked = [SEARCH_WORDS, SEARCH_FORMS]
    assert search('"المكتبة"', **found) == ([1, 2], asked, "words+forms")
    assert search("المكتبة", **found) == ([1, 2], asked, "words+forms")
    assert search('"المكتبة"', words=found["words"]) == ([1], asked, "words")
    assert search('"المكتبة"', forms=found["forms"]) == ([2], asked, "forms")


def test_stems_are_the_last_resort(search):
    desk = [_db_row(3, "مكتب", "desk")]
    asked = [SEARCH_WORDS, SEARCH_FORMS, SEARCH_STEMS]
    assert search('"مكتبي"', stems=desk) == ([3], asked, "stems")
    assert search('"مكتبي"') == ([], asked, "none")

    # English and French: the words, then the stems.
    university = [_db_row(1, "جامعة", "university")]
    universe = [_db_row(2, "كون", "universe")]
    asked = [SEARCH_WORDS, SEARCH_STEMS]
    assert search('"university"', university, stems=universe)[:2] == ([1], asked[:1])
    assert search('"universities"', stems=universe) == ([2], asked, "stems")
    # Several words without quotes too: they find each of the words.
    assert search("المكتبة العامة", university)[:2] == ([1], asked[:1])
    assert search("المكتبة العامة", stems=desk) == ([3], asked, "stems")


def test_search_without_the_index(search):
    missing = ProgrammingError("SELECT", {}, Exception(1146, "No such table"))
    row = [_db_row(1, "مكتبة", "library")]
    assert search('"مكتبة"', row, missing, missing)[::2] == ([1], "words")
    assert search('"overdamped"', [], missing, missing)[::2] == ([], "none")


def test_other_errors_of_the_index_are_not_hidden(search):
    lost = OperationalError("SELECT", {}, Exception(2013, "Lost connection"))
    with pytest.raises(OperationalError):
        search('"مكتبة"', [], lost, [])


def test_query_match_rank_of_arabic_forms():
    def rank(arabic, query):
        return query_match_rank({"arabic": arabic}, query)

    assert rank("مكتبة", "المكتبة") == MATCH_AS_TYPED
    # Letters written for one another.
    assert rank("مكتبة", "مكتبه") == MATCH_AS_TYPED
    assert rank("مستشفى", "مستشفي") == MATCH_AS_TYPED
    assert rank("مكتبة", "مكتبات") == MATCH_VARIANT
    assert rank("كتابة", "كتاب") == NO_MATCH


def test_words_as_typed_rank_above_other_words():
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
    assert "(7,'مكتبه','مكتب ___ it_ a__ librari ___ a__ b__')\n" in added
    assert "(8,'','eau ___ eau')\n" in added
    # Swapped in once it is full and indexed.
    assert (
        added.index("INSERT INTO `term_stem_new`")
        < added.index("(`forms`)")
        < added.index("(`stems`)")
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
