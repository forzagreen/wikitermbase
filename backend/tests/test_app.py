import pytest
from app import (
    MATCH_AS_TYPED,
    MATCH_VARIANT,
    MAX_QUERY_LENGTH,
    MAX_QUERY_VARIANTS,
    NO_MATCH,
    DomainIndex,
    aggregate_terms,
    app,
    arabic_memberships,
    arabterm_url,
    archive_page_url,
    count_groups_by_domain,
    expand_query,
    fetch_domain_index,
    filter_terms_by_domain,
    fulltext_query,
    group_domains,
    normalise_arabic,
    normalise_english,
    normalise_french,
    paginate_groups,
    publication_year,
    query_match_rank,
    query_matches_term,
    search_terms_mariadb,
    singular_candidates,
    spelling_candidates,
    split_translations,
    tag_terms,
)
from fastapi.testclient import TestClient
from sqlalchemy.exc import ProgrammingError

SEARCH_PATHS = ["/api/v1/search", "/api/v1/search/aggregated"]


@pytest.mark.parametrize(
    "input_text, expected_output",
    [
        ("الكَلِمَةُ", "كلمة"),
        ("  كــلــمــة  ", "كلمة"),
        ("كلمة (قوس)", "كلمة"),
        ("AB كلمة098 d", "AB كلمة d"),
        ("ملّاح Netscape", "ملاح Netscape"),
        ("إنتاجية", "انتاجية"),
    ],
)
def test_normalise_arabic(input_text, expected_output):
    assert normalise_arabic(input_text) == expected_output


@pytest.mark.parametrize(
    "input_text, expected_output",
    [
        ("  term  spaces  ", "term spaces"),
    ],
)
def test_normalise_english(input_text, expected_output):
    assert normalise_english(input_text) == expected_output


@pytest.mark.parametrize(
    "input_text, expected_output",
    [("ciel (m.)", "ciel"), ("ciel [m.]", "ciel"), ("  lune [f.]", "lune")],
)
def test_normalise_french(input_text, expected_output):
    assert normalise_french(input_text) == expected_output


INPUT_1 = [
    {
        "arabic": "أسد (ال...)",
        "english": "lion (the)",
        "french": "le lion",
        "dictionary_id": 1,
        "relevance": 1.0,
    },
    {
        "arabic": "أسد",
        "english": "lion",
        "french": "lion",
        "dictionary_id": 2,
        "relevance": 1.0,
    },
    {
        "arabic": "أسد (ال...)",
        "english": "leo",
        "french": "le lion",
        "dictionary_id": 1,
        "relevance": 1.0,
    },
    {  # المورد الحديث
        "english": "lion",
        "dictionary_id": 3,
        "relevance": 1.0,
    },
    {
        "arabic": "أسد النمل",
        "english": "ant-lion",
        "french": "fourmi-lion",
        "dictionary_id": 2,
        "relevance": 0.9,
    },
]

OUTPUT_1 = [
    {
        "arabic_normalised": "أسد (ال...)",
        "english_normalised": "lion (the)",
        "french_normalised": "le lion",
        "dictionary_ids": [1, 2],
        "total_relevance": 3.0,
        "occurences": INPUT_1[0:3],
    },
    {
        "english_normalised": "lion",
        "dictionary_ids": [3],
        "total_relevance": 1.0,
        "occurences": INPUT_1[3:4],
    },
    {
        "arabic_normalised": "أسد النمل",
        "english_normalised": "ant-lion",
        "french_normalised": "fourmi-lion",
        "dictionary_ids": [2],
        "total_relevance": 0.9,
        "occurences": INPUT_1[4:5],
    },
]

INPUT_2 = [
    {
        "arabic": "سحابة الكترونية",
        "dictionary_id": 669,
        "english": "electron cloud",
        "french": "nuage électronique",
        "relevance": 1.0,
    },
    {
        "arabic": "سحابة الكترونية",
        "dictionary_id": 670,
        "english": "electron cloud",
        "french": "nuage électronique",
        "relevance": 1.0,
    },
]
OUTPUT_2 = [
    {
        "arabic_normalised": "سحابة الكترونية",
        "dictionary_ids": [669, 670],
        "english_normalised": "electron cloud",
        "french_normalised": "nuage électronique",
        "occurences": INPUT_2,
        "total_relevance": 2.0,
    }
]

INPUT_3 = [
    {
        "arabic": "المدرسة",
        "english": "a",
        "french": "a",
        "dictionary_id": 1,
        "relevance": 3.0,
    },
    {
        "arabic": "المَدرسَة.  ",
        "english": "a",
        "french": "a",
        "dictionary_id": 2,
        "relevance": 2.0,
    },
    {
        "arabic": "كتاب",
        "english": "b",
        "french": "b",
        "dictionary_id": 3,
        "relevance": 1.0,
    },
]
OUTPUT_3 = [
    {
        "arabic_normalised": "المدرسة",
        "dictionary_ids": [1, 2],
        "english_normalised": "a",
        "french_normalised": "a",
        "occurences": INPUT_3[0:2],
        "total_relevance": 5.0,
    },
    {
        "arabic_normalised": "كتاب",
        "dictionary_ids": [3],
        "english_normalised": "b",
        "french_normalised": "b",
        "occurences": INPUT_3[2:3],
        "total_relevance": 1.0,
    },
]

INPUT_4 = [
    {
        "arabic": "إنتاجية",
        "english": "productivity",
        "french": "productivité",
        "dictionary_id": 1,
        "relevance": 3.0,
    },
    {
        "arabic": "انتاجية",
        "english": "productivity",
        "french": "productivité",
        "dictionary_id": 2,
        "relevance": 2.0,
    },
]
OUTPUT_4 = [
    {
        "arabic_normalised": "إنتاجية",
        "dictionary_ids": [1, 2],
        "english_normalised": "productivity",
        "french_normalised": "productivité",
        "occurences": INPUT_4,
        "total_relevance": 5.0,
    },
]


@pytest.mark.parametrize(
    "input_list, output_list",
    [
        (INPUT_1, OUTPUT_1),
        (INPUT_2, OUTPUT_2),
        (INPUT_3, OUTPUT_3),
        (INPUT_4, OUTPUT_4),
    ],
)
def test_aggregate_terms(input_list, output_list):
    returned_list = aggregate_terms(input_list)
    assert returned_list == output_list


def test_aggregate_terms_orders_occurences_by_dict_type_then_tier():
    # dictionary_id order below is deliberately scrambled relative to the
    # expected output, so a passing test proves sorting actually happened.
    thesaurus_tier1 = {
        "arabic": "شجرة",
        "english": "tree",
        "dictionary_id": 1,
        "dictionary_dict_type": "thesaurus",
        "dictionary_tier": 1,
        "relevance": 1.0,
    }
    language_tier2 = {
        "arabic": "شجرة",
        "english": "tree",
        "dictionary_id": 2,
        "dictionary_dict_type": "language",
        "dictionary_tier": 2,
        "relevance": 1.0,
    }
    terminology_tier3 = {
        "arabic": "شجرة",
        "english": "tree",
        "dictionary_id": 3,
        "dictionary_dict_type": "terminology",
        "dictionary_tier": 3,
        "relevance": 1.0,
    }
    terminology_tier1 = {
        "arabic": "شجرة",
        "english": "tree",
        "dictionary_id": 4,
        "dictionary_dict_type": "terminology",
        "dictionary_tier": 1,
        "relevance": 1.0,
    }
    unclassified = {
        "arabic": "شجرة",
        "english": "tree",
        "dictionary_id": 5,
        "relevance": 1.0,
    }

    groups = aggregate_terms(
        [
            thesaurus_tier1,
            language_tier2,
            terminology_tier3,
            terminology_tier1,
            unclassified,
        ]
    )

    assert [o["dictionary_id"] for o in groups[0]["occurences"]] == [4, 3, 2, 1, 5]


@pytest.mark.parametrize(
    "input_text, expected_output",
    [
        ("تلسكوب، مِقْراب", ["تلسكوب", "مِقْراب"]),
        ("مُشترِك، مستهلِك، مستعمِل", ["مُشترِك", "مستهلِك", "مستعمِل"]),
        ("مِقراب؛ راصدة", ["مِقراب", "راصدة"]),
        ("landslide; landslip", ["landslide", "landslip"]),
        ("ordinateur; calculatrice", ["ordinateur", "calculatrice"]),
        ("container/dumpster", ["container", "dumpster"]),
        ("  a  ;  b  /c", ["a", "b", "c"]),
        ("مقراب", ["مقراب"]),
        # A plain ',' is NOT a separator: this dataset also uses it for
        # headword inversion ("profile, hydraulic") and gender/POS
        # annotations ("vitesse commerciale, f"), so splitting on it would
        # fabricate bogus translations.
        ("profile, hydraulic", ["profile, hydraulic"]),
        # A separator inside a <qualifier> does not start a new translation,
        # and an unbalanced bracket does not hide the separators after it.
        ("تشغيل, <لنقاط، لجهاز>؛ عمل", ["تشغيل, <لنقاط، لجهاز>", "عمل"]),
        ("منظمة >; اتحاد>", ["منظمة >", "اتحاد>"]),
    ],
)
def test_split_translations(input_text, expected_output):
    assert split_translations(input_text) == expected_output


def test_arabterm_url():
    assert (
        arabterm_url("ksaa_music")
        == "https://forzagreen.github.io/arabterm/ksaa_music/"
    )
    assert arabterm_url(None) is None
    assert arabterm_url("") is None


@pytest.mark.parametrize(
    "archive_org_url, page_offset, page, expected",
    [
        # Printed page 5 of a scan with 120 pages of front matter: file page
        # 125, which archive.org numbers n124.
        (
            "https://archive.org/details/Ara1989ENFRAR",
            120,
            5,
            "https://archive.org/details/Ara1989ENFRAR/page/n124/mode/1up",
        ),
        # A negative offset: the scan lacks the first printed pages.
        (
            "https://archive.org/details/DAM2015ENAR",
            -3,
            7,
            "https://archive.org/details/DAM2015ENAR/page/n3/mode/1up",
        ),
        # One volume (file) of a multi-volume item.
        (
            "https://archive.org/details/DBS1982ENAR/1-%20vol",
            44,
            1,
            "https://archive.org/details/DBS1982ENAR/1-%20vol/page/n44/mode/1up",
        ),
        # A page before the start of the file: the scan itself.
        (
            "https://archive.org/details/X",
            -3,
            1,
            "https://archive.org/details/X",
        ),
        ("https://archive.org/details/X", None, 5, None),
        (None, 0, 5, None),
        ("https://archive.org/details/X", 0, None, None),
    ],
)
def test_archive_page_url(archive_org_url, page_offset, page, expected):
    assert archive_page_url(archive_org_url, page_offset, page) == expected


@pytest.mark.parametrize(
    "name_arabic, expected",
    [
        ("معجم الحراريات والأفران الصناعية (الأهرام، 1981)", 1981),
        ("المعجم الموحد لمصطلحات التعدين (2026)", 2026),
        ("معجم مصطلحات العلم والتكنولوجيا (ج.1، 1982)", 1982),
        # No date, and a number that is not one.
        ("معجم مصطلحات العلم والتكنولوجيا (ج.1)", None),
        ("موسوعة الكهرباء (IEC 60050)", None),
        # A year in the title is not the year of the dictionary.
        ("مصطلحات رؤية 2030 (وزارة الاقتصاد)", None),
        ("مصطلحات رؤية 2030 (وزارة الاقتصاد، 2018)", 2018),
        ("", None),
        (None, None),
    ],
)
def test_publication_year(name_arabic, expected):
    assert publication_year(name_arabic) == expected


class FakeResult:
    def __init__(self, rows):
        self.rows = rows

    def mappings(self):
        return self

    def all(self):
        return self.rows


def test_search_terms_links_pages_to_the_scan(monkeypatch):
    common = {"relevance": 1.0, "created_at": None, "updated_at": None}
    rows = [
        {
            "id": 1,
            "english": "telescope",
            "page": 5,
            "dictionary_name_arabic": "المعجم الموحد لمصطلحات الفيزياء (1989)",
            "dictionary_archive_org_url": "https://archive.org/details/Ara1989ENFRAR",
            "dictionary_page_offset": 120,
            **common,
        },
        # A paper dictionary without a scan.
        {
            "id": 2,
            "english": "telescope",
            "page": 12,
            "dictionary_archive_org_url": None,
            "dictionary_page_offset": None,
            **common,
        },
    ]
    monkeypatch.setattr(
        "app.execute_with_retry", lambda query, params=None: FakeResult(rows)
    )
    first, second = search_terms_mariadb('"telescope"')
    assert first["page_url"] == (
        "https://archive.org/details/Ara1989ENFRAR/page/n124/mode/1up"
    )
    assert "page_url" not in second
    assert first["dictionary_publication_year"] == 1989
    assert "dictionary_publication_year" not in second
    # Only page_url reaches the response, not what it was built from.
    for term in (first, second):
        assert "dictionary_archive_org_url" not in term
        assert "dictionary_page_offset" not in term


SCAN_PAGE = "https://archive.org/details/KHT2018ENAR/page/n855/mode/1up"
PDF = "https://arabacademy-sy.org/uploads/academy_publication/books/quality-dic.pdf"


@pytest.mark.parametrize(
    "row, expected",
    [
        # No offset fits the whole scan: each term has its own link.
        ({"page": 814, "uri": SCAN_PAGE}, SCAN_PAGE),
        # It is exact, so it wins over the dictionary's offset.
        (
            {
                "page": 814,
                "uri": SCAN_PAGE,
                "dictionary_archive_org_url": "https://archive.org/details/KHT2018ENAR",
                "dictionary_page_offset": 26,
            },
            SCAN_PAGE,
        ),
        # A page of the PDF on the publisher's site.
        ({"page": 4, "uri": f"{PDF}#page=4"}, f"{PDF}#page=4"),
        # The PDF without the page.
        ({"page": 4, "uri": PDF}, None),
        # No printed page to put the link on.
        ({"page": None, "uri": SCAN_PAGE}, None),
        # A term's entry on a website, or a scan without the page.
        ({"page": 5, "uri": "https://siwar.ksaa.gov.sa/e/000206eb"}, None),
        ({"page": 5, "uri": "https://archive.org/details/KHT2018ENAR"}, None),
        ({"page": 5, "uri": None}, None),
    ],
)
def test_search_terms_links_pages_with_the_term_uri(monkeypatch, row, expected):
    rows = [{"id": 1, "english": "telescope", "relevance": 1.0, **row}]
    monkeypatch.setattr(
        "app.execute_with_retry", lambda query, params=None: FakeResult(rows)
    )
    (term,) = search_terms_mariadb('"telescope"')
    assert term.get("page_url") == expected
    assert term.get("uri") == row["uri"]


def test_query_matches_term_exact_arabic_part():
    term = {"arabic": "تلسكوب، مِقْراب", "english": "telescope"}
    assert query_matches_term(term, "مقراب") is True
    assert query_matches_term(term, "تلسكوب") is True
    assert query_matches_term(term, "مرصد") is False


def test_query_matches_term_exact_translation_part_case_insensitive():
    term = {
        "arabic": "انزلاق التربة",
        "english": "landslide; landslip",
        "french": "éboulement",
    }
    assert query_matches_term(term, "Landslide") is True
    assert query_matches_term(term, "landslip") is True
    assert query_matches_term(term, "landing") is False
    # A plural query matches through its singular variant (see expand_query).
    assert query_matches_term(term, "landslides") is True


def test_query_matches_term_strips_quoted_query():
    # The frontend and gadget both send q=`"${term}"` (literal quotes).
    term = {"english": "telescope"}
    assert query_matches_term(term, '"telescope"') is True


def test_query_matches_term_not_fooled_by_compound_phrase():
    term = {"english": "reflecting telescope"}
    assert query_matches_term(term, "telescope") is False


def test_query_matches_term_empty_query():
    assert query_matches_term({"english": "telescope"}, "") is False


# --- Query expansion ---------------------------------------------------------


@pytest.mark.parametrize(
    "token, expected",
    [
        # Regular -s, and -es only after a sibilant or -o (never "telescop").
        ("telescopes", ["telescope"]),
        ("boxes", ["boxe", "box", "boxis"]),
        ("volcanoes", ["volcanoe", "volcano"]),
        ("phases", ["phase", "phas", "phasis"]),
        ("lenses", ["lense", "lens"]),
        # Both readings of an ambiguous suffix; the database picks.
        ("axes", ["axe", "ax", "axis"]),
        ("analyses", ["analyse", "analys", "analysis"]),
        ("categories", ["category"]),
        ("formulae", ["formula"]),
        ("radii", ["radius"]),
        # Table entries: no "devix", no "valf".
        ("matrices", ["matrix"]),
        ("indices", ["index"]),
        ("devices", ["device"]),
        ("valves", ["valve"]),
        ("leaves", ["leaf"]),
        ("criteria", ["criterion"]),
        ("data", ["datum"]),
        # French: -s and -x plurals, -aux -> -au / -al.
        ("données", ["donnée"]),
        ("réseaux", ["réseau", "réseal"]),
        ("chevaux", ["chevau", "cheval"]),
        ("jeux", ["jeu"]),
        # Not plurals.
        ("boundary", []),
        ("physics", []),
        ("analysis", []),
        ("virus", []),
        ("glass", []),
        ("bus", []),
        ("gas", []),
    ],
)
def test_singular_candidates(token, expected):
    assert singular_candidates(token) == expected


@pytest.mark.parametrize(
    "token, expected",
    [
        ("colour", ["color"]),
        ("color", ["colour"]),
        # One candidate per applicable rule (-our and -meter here).
        ("colourimeter", ["colorimeter", "colourimetre"]),
        ("centre", ["center"]),
        ("center", ["centre"]),
        ("kilometres", ["kilometers"]),
        ("fibre", ["fiber"]),
        ("oxidised", ["oxidized"]),
        ("oxidized", ["oxidised"]),
        ("organisation", ["organization"]),
        ("analyse", ["analyze"]),
        ("analyze", ["analyse"]),
        ("haemoglobin", ["hemoglobin"]),
        ("hemoglobin", ["haemoglobin"]),
        ("anaemia", ["anemia"]),
        ("oesophagus", ["esophagus"]),
        ("esophagus", ["oesophagus"]),
        ("oestrogen", ["estrogen"]),  # not "ooestrogen"
        ("estrogen", ["oestrogen"]),
        ("paediatric", ["pediatric"]),
        ("modelling", ["modeling"]),
        ("modeling", ["modelling"]),
        ("labelled", ["labeled"]),
        ("catalogue", ["catalog"]),
        ("catalog", ["catalogue"]),
        ("programme", ["program"]),
        ("program", ["programme"]),
        ("defence", ["defense"]),
        ("license", ["licence"]),
        ("aluminium", ["aluminum"]),
        ("sulphur", ["sulfur"]),
        ("sulfate", ["sulphate"]),
        ("grey", ["gray"]),
        ("tyre", ["tire"]),
        ("disc", ["disk"]),
        # Suffixes that look British/American but are not.
        ("vector", []),
        ("science", []),
        ("analogy", []),
        ("entire", []),
        ("discount", []),
        ("sampling", []),
        ("boundary", []),
    ],
)
def test_spelling_candidates(token, expected):
    assert spelling_candidates(token) == expected


@pytest.mark.parametrize(
    "query, expected",
    [
        # The query as typed comes first, bare of its quotes.
        ('"telescopes"', ("telescopes", "telescope")),
        ("Telescopes", ("Telescopes", "telescope")),
        ("telescope", ("telescope",)),
        ('"boundary conditions"', ("boundary conditions", "boundary condition")),
        # Every combination, fewest changed tokens first.
        (
            "colour centre",
            ("colour centre", "colour center", "color centre", "color center"),
        ),
        ("e-mails", ("e-mails", "emails", "e-mail", "email")),
        ("3D printers", ("3D printers", "3d printer")),
        # Untouched: Arabic, a query with its own phrase operators, empty.
        ("مكتبات", ("مكتبات",)),
        ('"مكتبات"', ("مكتبات",)),
        ('"foo" "bar"', ('foo" "bar',)),
        ("", ("",)),
        ('""', ("",)),
    ],
)
def test_expand_query(query, expected):
    assert expand_query(query) == expected


def test_expand_query_is_capped_and_keeps_single_changes_first():
    variants = expand_query("the boundary conditions of the colour centres")
    assert len(variants) == MAX_QUERY_VARIANTS
    assert variants[0] == "the boundary conditions of the colour centres"
    # Every one-token change makes the cut before any two-token change.
    assert "the boundary condition of the colour centres" in variants
    assert "the boundary conditions of the color centres" in variants
    assert "the boundary conditions of the colour centre" in variants


@pytest.mark.parametrize(
    "query, expected",
    [
        # A quoted query stays a phrase search: every variant is a phrase.
        ('"telescopes"', '"telescopes" "telescope"'),
        (
            '"colour centre"',
            '"colour centre" "colour center" "color centre" "color center"',
        ),
        # An unquoted query is already an OR of tokens; the variants' tokens
        # join the bag, without duplicates.
        ("telescopes", "telescopes telescope"),
        ("data systems", "data systems system datum"),
        # Nothing to add: sent exactly as received, quoting included.
        ('"telescope"', '"telescope"'),
        ("telescope", "telescope"),
        ('"مكتبات"', '"مكتبات"'),
        ('"foo" "bar"', '"foo" "bar"'),
        ("", ""),
    ],
)
def test_fulltext_query(query, expected):
    assert fulltext_query(query) == expected


def test_query_match_rank_as_typed_above_variant():
    assert (
        query_match_rank({"english": "boundary conditions"}, '"boundary conditions"')
        == MATCH_AS_TYPED
    )
    assert (
        query_match_rank({"english": "boundary condition"}, '"boundary conditions"')
        == MATCH_VARIANT
    )
    assert (
        query_match_rank(
            {"english": "Neumann boundary condition"}, '"boundary conditions"'
        )
        == NO_MATCH
    )
    # Both directions of a spelling pair, on any part of a packed field.
    assert query_match_rank({"english": "color; hue"}, "colour") == MATCH_VARIANT
    assert query_match_rank({"english": "colour"}, "color") == MATCH_VARIANT
    # French goes through the same variants.
    assert query_match_rank({"french": "réseau (m.)"}, "réseaux") == MATCH_VARIANT
    # The plural of an Arabic term is a variant of it (see test_stems.py).
    assert query_match_rank({"arabic": "مكتبة"}, "مكتبة") == MATCH_AS_TYPED
    assert query_match_rank({"arabic": "مكتبة"}, "مكتبات") == MATCH_VARIANT


def test_aggregate_terms_ranks_query_as_typed_above_its_variant():
    plural_entry = _row("شروط حدية", "boundary conditions", 1, tier=5)
    singular_a = _row("شرط حدي", "boundary condition", 2, tier=5)
    singular_b = _row("شرط حدي", "boundary condition", 3, tier=5)
    related = _row("شرط نويمان الحدي", "Neumann boundary condition", 4, tier=5)

    groups = aggregate_terms(
        [related, singular_a, singular_b, plural_entry], '"boundary conditions"'
    )

    # The as-typed match outranks the variant match despite fewer dictionaries,
    # and the variant match outranks the merely related phrase.
    assert [g["arabic_normalised"] for g in groups] == [
        "شروط حدية",
        "شرط حدي",
        "شرط نويمان الحدي",
    ]


def test_suggested_counts_dictionaries_translating_a_variant():
    # "telescopes": nobody lists the plural, but a tier-1 dictionary gives
    # "telescope", which is what the user is after.
    rows = [
        _row("مقراب", "telescope", 1, tier=1),
        _row("مرصد", "observatory", 2, tier=1),
    ]

    groups = aggregate_terms(rows, '"telescopes"')

    assert _suggested(groups) == ["مقراب"]


def test_aggregate_terms_packed_row_joins_each_variants_group_separately():
    # id=140327-like row: a plain, single-spelling entry.
    plain_telescope = {
        "arabic": "مقراب",
        "english": "telescope",
        "dictionary_id": 1,
        "relevance": 1.0,
    }
    # id=504832-like: packs two synonymous Arabic spellings in one field.
    # "مِقراب" should join the group above; "راصدة" has no other entry
    # anywhere, but still gets its own (single-occurrence) group rather
    # than being folded into "مقراب"'s.
    packed = {
        "arabic": "مِقراب؛ راصدة",
        "english": "telescope",
        "dictionary_id": 2,
        "relevance": 1.0,
    }
    groups = aggregate_terms([plain_telescope, packed])
    groups_by_key = {g["arabic_normalised"]: g for g in groups}

    assert set(groups_by_key) == {"مقراب", "راصدة"}

    miqrab_group = groups_by_key["مقراب"]
    assert miqrab_group["dictionary_ids"] == [1, 2]
    assert {o["dictionary_id"] for o in miqrab_group["occurences"]} == {1, 2}

    rasida_group = groups_by_key["راصدة"]
    assert rasida_group["dictionary_ids"] == [2]
    # The virtual occurrence still shows the full, original citation.
    assert rasida_group["occurences"][0]["arabic"] == "مِقراب؛ راصدة"


def _electropedia_term(arabic):
    return {
        "arabic": arabic,
        "english": "modification",
        "dictionary_id": 785,
        "dictionary_name_tech": "electropedia",
        "relevance": 1.0,
    }


@pytest.mark.parametrize(
    "arabic, expected",
    [
        ("تعديل, <لبند>", ["تعديل"]),
        ("تقادم <لرنان كهروإجهادى>", ["تقادم"]),
        ("رابط خاص<الأجواء المتفجرة>", ["رابط خاص"]),
        # Part of speech before the qualifier, and text after it.
        ("يحمى, فعل <مهمات>", ["يحمى"]),
        ("رابط, <في البرمجة> إسم", ["رابط"]),
        ("تهيئة, <مرتبط بخلايا >الوقود", ["تهيئة"]),
        # Packed synonyms keep their own qualifiers.
        ("خطأ دائم, <لبند>؛ خطأ مستمر, <لبند>", ["خطأ دائم", "خطأ مستمر"]),
        ("تشغيل, <لنقاط، لجهاز>", ["تشغيل"]),
        # The form in the database before arabterm removed the stray '،':
        # the qualifier must not become a group of its own.
        ("تعديل،, <لبند>", ["تعديل"]),
    ],
)
def test_arabic_memberships_ignores_qualifiers(arabic, expected):
    pairs = arabic_memberships(_electropedia_term(arabic))
    assert [raw_part for _variant, raw_part in pairs] == expected


def test_arabic_memberships_keeps_brackets_of_other_dictionaries():
    # Here <...> wraps a proper name that is part of the term (Abbe number).
    term = {"arabic": "عدد <آبي>", "dictionary_name_tech": "other_dictionary"}
    assert arabic_memberships(term) == [("عدد ابي", "عدد <آبي>")]


def test_aggregate_terms_groups_a_qualified_term_with_the_plain_one():
    plain = {
        "arabic": "تعديل",
        "english": "modification",
        "dictionary_id": 1,
        "relevance": 1.0,
    }
    qualified = _electropedia_term("تعديل, <لبند>")
    groups = aggregate_terms([qualified, plain], "تعديل")

    assert len(groups) == 1
    assert groups[0]["arabic_normalised"] == "تعديل"
    assert groups[0]["dictionary_ids"] == [1, 785]
    # The entry still shows its qualifier.
    assert "تعديل, <لبند>" in {o["arabic"] for o in groups[0]["occurences"]}


def test_query_matches_a_term_with_a_qualifier():
    assert query_matches_term(_electropedia_term("تعديل, <لبند>"), "تعديل")


def test_aggregate_terms_does_not_transitively_merge_unrelated_groups():
    # A row bundling two variants must NOT fuse those two variants' groups
    # into one -- each variant's group stays independent.
    hub = {
        "arabic": "أ؛ ب",
        "english": "hub",
        "dictionary_id": 1,
        "relevance": 1.0,
    }
    only_a = {
        "arabic": "أ",
        "english": "only a",
        "dictionary_id": 2,
        "relevance": 1.0,
    }
    only_b = {
        "arabic": "ب",
        "english": "only b",
        "dictionary_id": 3,
        "relevance": 1.0,
    }
    groups = aggregate_terms([hub, only_a, only_b])
    groups_by_key = {g["arabic_normalised"]: g for g in groups}

    assert set(groups_by_key) == {"أ", "ب"}
    assert {o["dictionary_id"] for o in groups_by_key["أ"]["occurences"]} == {1, 2}
    assert {o["dictionary_id"] for o in groups_by_key["ب"]["occurences"]} == {1, 3}


def test_aggregate_terms_bubbles_exact_match_to_top():
    # id=134457-like: a single-dictionary exact match for "telescope".
    exact_match = {
        "arabic": "مرقب",
        "english": "telescope",
        "dictionary_id": 1,
        "relevance": 10.0,
    }
    # A compound phrase spread across two dictionaries -- more supporting
    # dictionaries than the exact match, but not itself an exact match.
    compound_a = {
        "arabic": "مقراب عاكس",
        "english": "reflecting telescope",
        "dictionary_id": 2,
        "relevance": 10.0,
    }
    compound_b = {
        "arabic": "مقراب عاكس",
        "english": "reflecting telescope",
        "dictionary_id": 3,
        "relevance": 10.0,
    }

    groups = aggregate_terms([exact_match, compound_a, compound_b], "telescope")

    assert groups[0]["arabic_normalised"] == "مرقب"
    assert groups[1]["arabic_normalised"] == "مقراب عاكس"


# id=575262-like: a valid Arabic/French pair whose English value is missing.
# Such rows used to raise KeyError and turn the whole search into a 500.
@pytest.mark.parametrize(
    "missing_english",
    [
        {},  # NULL in the database: the key is dropped from the row
        {"english": ""},
        {"english": "   "},
    ],
)
def test_aggregate_terms_ignores_rows_without_english(missing_english):
    without_english = {
        "arabic": "أجراس الكاريون",
        "french": "carillon",
        "dictionary_id": 822,
        "relevance": 5.0,
        **missing_english,
    }
    # Same Arabic term, so the bad row would join this group if it were kept.
    sibling = {
        "arabic": "أجراس الكاريون",
        "english": "carillon",
        "french": "carillon",
        "dictionary_id": 1,
        "relevance": 5.0,
    }

    groups = aggregate_terms([without_english, sibling], "carillon")

    assert len(groups) == 1
    assert groups[0]["english_normalised"] == "carillon"
    assert groups[0]["occurences"] == [sibling]
    assert groups[0]["dictionary_ids"] == [1]

    assert aggregate_terms([without_english], "carillon") == []


def _row(arabic, english, dictionary_id, tier=None, **extra):
    row = {
        "arabic": arabic,
        "english": english,
        "dictionary_id": dictionary_id,
        "relevance": 10.0,
        **extra,
    }
    if tier is not None:
        row["dictionary_tier"] = tier
    return row


def _suggested(groups):
    return [g["arabic_normalised"] for g in groups if g.get("suggested")]


def test_suggested_ignores_groups_that_do_not_translate_the_query():
    # The "Netscape" search: the only entry translating the query comes from a
    # lone tier-5 web glossary, while a tier-1 dictionary lists a related
    # phrase twice. The old rule (most occurrences) badged the latter.
    rows = [
        _row("نيتسكيب", "Netscape", 798, tier=5),
        _row("واجهة برمجة تطبيقات مخدم Netscape", "NSAPI", 786, tier=1),
        _row(
            "واجهة برمجة تطبيقات مخدِّم Netscape",
            "Netscape Server Application Programming Interface",
            786,
            tier=1,
        ),
    ]

    groups = aggregate_terms(rows, '"Netscape"')

    assert _suggested(groups) == []
    assert groups[0]["arabic_normalised"] == "نيتسكيب"


def test_suggested_counts_each_dictionary_once_and_weighs_by_tier():
    rows = [
        # Two tier-3 dictionaries agree: 3 + 3 votes.
        _row("مقراب", "telescope", 1, tier=3),
        _row("مِقراب", "Telescope", 2, tier=3),
        # One tier-5 dictionary repeating itself still votes once: 1 vote.
        _row("تلسكوب", "telescope", 3, tier=5),
        _row("تلسكوب", "telescope", 3, tier=5),
        _row("تلسكوب", "telescope", 3, tier=5),
    ]

    groups = aggregate_terms(rows, "telescope")

    assert _suggested(groups) == ["مقراب"]
    assert groups[0]["arabic_normalised"] == "مقراب"


def test_suggested_accepts_a_single_tier_1_dictionary():
    rows = [
        _row("بُرَيْمِج Java", "Java applet", 786, tier=1),
        _row("تطبيق جافا", "java applet", 798, tier=5),
    ]

    assert _suggested(aggregate_terms(rows, "Java applet")) == ["بُرَيْمِج Java"]


def test_suggested_is_withheld_when_contested():
    # "bank": two senses, equally well attested.
    rows = [
        _row("مصرف", "bank", 1, tier=1),
        _row("مصرف", "bank", 2, tier=3),
        _row("ضفة", "bank", 3, tier=1),
        _row("ضفة", "bank", 4, tier=3),
    ]

    assert _suggested(aggregate_terms(rows, "bank")) == []


def test_suggested_ranks_first_even_with_fewer_dictionaries():
    rows = [
        # Three dictionaries, but only one gives "software" itself.
        _row("برمجيات", "software", 1, tier=5),
        _row("برمجيات", "computer software", 2, tier=5),
        _row("برمجيات", "software package", 3, tier=5),
        # Two dictionaries, both translating the query.
        _row("برمجية", "software", 4, tier=1),
        _row("برمجية", "software", 5, tier=3),
    ]

    groups = aggregate_terms(rows, "software")

    assert _suggested(groups) == ["برمجية"]
    assert groups[0]["arabic_normalised"] == "برمجية"


def test_suggested_for_arabic_query_is_the_group_of_that_term():
    # The packed row matches "مقراب" exactly, but must not turn its other
    # part (تلسكوب) into the suggested translation of "مقراب".
    rows = [
        _row("تلسكوب، مقراب", "telescope", 1, tier=1),
        _row("تلسكوب", "telescope", 2, tier=1),
        _row("مقراب", "telescope", 3, tier=3),
    ]

    assert _suggested(aggregate_terms(rows, "مقراب")) == ["مقراب"]


def test_suggested_needs_an_arabic_term():
    rows = [
        {"english": "atom", "dictionary_id": 1, "dictionary_tier": 1, "relevance": 1.0}
    ]

    groups = aggregate_terms(rows, "atom")

    assert len(groups) == 1
    assert _suggested(groups) == []


@pytest.mark.parametrize(
    "offset, limit, expected",
    [
        (0, None, [0, 1, 2, 3, 4]),  # no limit: everything (backward compatible)
        (2, None, [2, 3, 4]),
        (0, 2, [0, 1]),
        (2, 2, [2, 3]),
        (4, 2, [4]),  # last, partial window
        (5, 2, []),  # offset == total
        (9, 2, []),  # offset past the end
    ],
)
def test_paginate_groups(offset, limit, expected):
    groups = [{"n": n} for n in range(5)]
    assert paginate_groups(groups, offset, limit) == [{"n": n} for n in expected]


def test_paginate_groups_windows_cover_every_group_once():
    groups = [{"n": n} for n in range(7)]
    limit = 3
    pages = [
        paginate_groups(groups, offset, limit)
        for offset in range(0, len(groups), limit)
    ]
    assert [g for page in pages for g in page] == groups


@pytest.fixture(scope="module")
def client():
    # Validation runs before the endpoint, so these tests never touch the DB.
    return TestClient(app)


@pytest.mark.parametrize("path", SEARCH_PATHS)
def test_search_rejects_over_long_query(client, path):
    # An article pasted into the search box used to reach InnoDB, which
    # rejects phrases over 128 words with a 500.
    response = client.get(path, params={"q": '"' + "a" * MAX_QUERY_LENGTH + '"'})
    assert response.status_code == 422
    (error,) = response.json()["detail"]
    assert error["loc"] == ["query", "q"]
    assert "at most" in error["msg"]


@pytest.mark.parametrize("path", SEARCH_PATHS)
def test_search_documents_query_length_limit(client, path):
    parameters = client.get("/openapi.json").json()["paths"][path]["get"]["parameters"]
    (q,) = [p for p in parameters if p["name"] == "q"]
    assert q["schema"]["maxLength"] == MAX_QUERY_LENGTH


# --- Domains -----------------------------------------------------------------

MATHS = {"name_tech": "mathematics", "name_arabic": "رياضيات"}
ASTRONOMY = {"name_tech": "astronomy", "name_arabic": "علم الفلك"}
MEDICINE = {"name_tech": "medicine", "name_arabic": "طب"}


def _domain(tag, id_, number_dictionaries):
    return {
        "id": id_,
        **tag,
        "name_english": tag["name_tech"].capitalize(),
        "name_french": None,
        "wikidata_id": f"Q{id_}",
        "number_dictionaries": number_dictionaries,
        "number_terms": 100 * number_dictionaries,
    }


# Dictionary 1 is about mathematics and astronomy, 2 about mathematics,
# 3 about medicine; dictionary 4 has no domain.
DOMAIN_INDEX = DomainIndex(
    domains=[_domain(MATHS, 9, 2), _domain(MEDICINE, 2, 1), _domain(ASTRONOMY, 25, 1)],
    by_dictionary={1: [MATHS, ASTRONOMY], 2: [MATHS], 3: [MEDICINE]},
)


def _domain_terms():
    """Rows as search_terms_mariadb returns them, before tagging."""
    rows = [
        # (id, dictionary_id, arabic, english)
        (1, 1, "مدار", "orbit"),
        (2, 2, "مدار", "orbit"),
        (3, 3, "مدار؛ حَجاج", "orbit"),  # packed: also the group "حجاج"
        (4, 3, "حجاج", "orbit"),
        (5, 4, "فلك", "orbit"),  # a dictionary without a domain
        (6, 3, None, "orbit"),  # no Arabic: a group of its own
        (7, 3, "مدار", " "),  # no English: ignored by the aggregation
    ]
    terms = []
    for term_id, dictionary_id, arabic, english in rows:
        term = {
            "id": term_id,
            "dictionary_id": dictionary_id,
            "dictionary_name_arabic": f"معجم {dictionary_id}",
            "english": english,
            "relevance": 1.0,
        }
        if arabic is not None:
            term["arabic"] = arabic
        terms.append(term)
    return terms


def test_tag_terms_adds_the_domains_of_the_dictionary():
    terms = _domain_terms()
    tag_terms(terms, DOMAIN_INDEX)
    assert terms[0]["dictionary_domains"] == [MATHS, ASTRONOMY]
    assert terms[2]["dictionary_domains"] == [MEDICINE]
    # A dictionary without a domain: no key, rather than an empty list.
    assert "dictionary_domains" not in terms[4]


def test_tag_terms_without_domain_tables_changes_nothing():
    terms = _domain_terms()
    tag_terms(terms, DomainIndex())
    assert all("dictionary_domains" not in term for term in terms)


@pytest.mark.parametrize(
    "selected, expected_ids",
    [
        ([], [1, 2, 3, 4, 5, 6, 7]),
        (["astronomy"], [1]),
        (["mathematics"], [1, 2]),
        # Several domains: a dictionary of any of them qualifies.
        (["astronomy", "medicine"], [1, 3, 4, 6, 7]),
    ],
)
def test_filter_terms_by_domain(selected, expected_ids):
    terms = _domain_terms()
    tag_terms(terms, DOMAIN_INDEX)
    kept = filter_terms_by_domain(terms, selected)
    assert [term["id"] for term in kept] == expected_ids


def test_count_groups_by_domain_is_what_filtering_would_return():
    """The count of a domain is the number of groups a search within that
    domain returns, whatever the rows look like (packed, no Arabic, no
    English, untagged)."""
    terms = _domain_terms()
    tag_terms(terms, DOMAIN_INDEX)
    counts = count_groups_by_domain(terms)
    assert counts == {"mathematics": 1, "astronomy": 1, "medicine": 3}
    for slug in DOMAIN_INDEX.names:
        groups = aggregate_terms(filter_terms_by_domain(terms, [slug]), '"orbit"')
        assert counts[slug] == len(groups), slug


def test_group_domains_puts_the_domain_of_most_dictionaries_first():
    terms = _domain_terms()
    tag_terms(terms, DOMAIN_INDEX)
    # Dictionaries 1 and 2 are about mathematics, 1 alone about astronomy.
    assert group_domains(terms[:2]) == [MATHS, ASTRONOMY]
    # Two entries of dictionary 3 do not outvote the two dictionaries.
    assert group_domains(terms[:4]) == [MATHS, ASTRONOMY, MEDICINE]
    assert group_domains([terms[4]]) == []


class FakeRows(FakeResult):
    """FakeResult for code that iterates over the mappings."""

    def __iter__(self):
        return iter(self.rows)


def test_fetch_domain_index(monkeypatch):
    domains = [
        {
            "id": 2,
            **MEDICINE,
            "name_english": "Medicine",
            "name_french": "Médecine",
            "wikidata_id": "Q1192539",
        },
        {
            "id": 9,
            **MATHS,
            "name_english": "Mathematics",
            "name_french": "Mathématiques",
            "wikidata_id": "Q66785817",
        },
    ]
    links = [
        {"dictionary_id": 1, "domain_id": 9, "nbr_entries": 40},
        {"dictionary_id": 2, "domain_id": 9, "nbr_entries": 60},
        {"dictionary_id": 3, "domain_id": 2, "nbr_entries": None},
        {"dictionary_id": 3, "domain_id": 9, "nbr_entries": None},
    ]
    monkeypatch.setattr(
        "app.execute_with_retry",
        lambda query, params=None: FakeRows(
            links if "dictionary_domain" in str(query) else domains
        ),
    )
    index = fetch_domain_index()
    # The most used domain first.
    assert [d["name_tech"] for d in index.domains] == ["mathematics", "medicine"]
    assert index.domains[0]["number_dictionaries"] == 3
    assert index.domains[0]["number_terms"] == 100
    assert index.domains[0]["wikidata_id"] == "Q66785817"
    assert index.by_dictionary == {1: [MATHS], 2: [MATHS], 3: [MEDICINE, MATHS]}
    assert index.names == {"mathematics": "رياضيات", "medicine": "طب"}


def test_fetch_domain_index_without_the_tables(monkeypatch):
    # A database imported from a dump that predates the domains.
    def no_such_table(query, params=None):
        raise ProgrammingError(str(query), params, Exception("1146, no such table"))

    monkeypatch.setattr("app.execute_with_retry", no_such_table)
    assert fetch_domain_index() == DomainIndex()


@pytest.fixture
def domain_client(monkeypatch):
    """The API over _domain_terms() and DOMAIN_INDEX, without a database."""
    monkeypatch.setattr("app.domain_index", lambda: DOMAIN_INDEX)
    monkeypatch.setattr(
        "app.search_terms_mariadb", lambda q, include_descriptions=True: _domain_terms()
    )
    return TestClient(app)


def test_search_aggregated_tags_groups_and_counts_domains(domain_client):
    data = domain_client.get(
        "/api/v1/search/aggregated", params={"q": '"orbit"'}
    ).json()
    assert data["number_groups"] == 4
    assert data["domains"] == [
        {**MEDICINE, "number_groups": 3},
        {**MATHS, "number_groups": 1},
        {**ASTRONOMY, "number_groups": 1},
    ]
    orbit = next(g for g in data["groups"] if g.get("arabic_normalised") == "مدار")
    assert orbit["domains"] == [MATHS, ASTRONOMY, MEDICINE]
    assert orbit["occurences"][0]["dictionary_domains"] == [MATHS, ASTRONOMY]
    # The group of the dictionary without a domain carries none.
    untagged = next(g for g in data["groups"] if g.get("arabic_normalised") == "فلك")
    assert "domains" not in untagged


def test_search_aggregated_filters_by_domain_before_grouping(domain_client):
    data = domain_client.get(
        "/api/v1/search/aggregated",
        params={"q": '"orbit"', "domain": ["mathematics"]},
    ).json()
    assert data["number_groups"] == 1
    (group,) = data["groups"]
    # Only the two mathematics dictionaries are left in the group.
    assert group["dictionary_ids"] == [1, 2]
    assert group["domains"] == [MATHS, ASTRONOMY]
    # The other domains are still offered, with their unfiltered counts.
    assert {**MEDICINE, "number_groups": 3} in data["domains"]


def test_search_aggregated_accepts_several_domains(domain_client):
    data = domain_client.get(
        "/api/v1/search/aggregated",
        params={"q": '"orbit"', "domain": ["astronomy", "medicine"]},
    ).json()
    orbit = next(g for g in data["groups"] if g.get("arabic_normalised") == "مدار")
    assert orbit["dictionary_ids"] == [1, 3]
    assert data["number_groups"] == 3


def test_search_filters_and_counts_results_by_domain(domain_client):
    data = domain_client.get(
        "/api/v1/search", params={"q": '"orbit"', "domain": "medicine"}
    ).json()
    assert [r["id"] for r in data["results"]] == [3, 4, 6, 7]
    assert data["number_results"] == 4
    assert data["domains"] == [
        {**MEDICINE, "number_results": 4},
        {**MATHS, "number_results": 2},
        {**ASTRONOMY, "number_results": 1},
    ]


@pytest.mark.parametrize("path", SEARCH_PATHS)
def test_search_rejects_unknown_domain(domain_client, path):
    response = domain_client.get(path, params={"q": '"orbit"', "domain": "alchemy"})
    assert response.status_code == 422
    assert "alchemy" in response.json()["detail"]


@pytest.mark.parametrize("path", SEARCH_PATHS)
def test_search_without_domain_tables(monkeypatch, path):
    # Search must keep working, untagged, on a database without the tables.
    monkeypatch.setattr("app.domain_index", lambda: DomainIndex())
    monkeypatch.setattr(
        "app.search_terms_mariadb", lambda q, include_descriptions=True: _domain_terms()
    )
    data = TestClient(app).get(path, params={"q": '"orbit"'}).json()
    assert data["domains"] == []
    rows = data.get("results") or [o for g in data["groups"] for o in g["occurences"]]
    assert rows and all("dictionary_domains" not in row for row in rows)


def test_list_domains(domain_client):
    data = domain_client.get("/api/v1/domains").json()
    assert data["number"] == 3
    assert data["domains"][0] == {
        **MATHS,
        "name_english": "Mathematics",
        "name_french": None,
        "wikidata_id": "Q9",
        "number_dictionaries": 2,
        "number_terms": 200,
    }


def test_web_manifest_and_its_icons_are_served(client):
    response = client.get("/manifest.webmanifest")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/manifest+json")

    manifest = response.json()
    assert manifest["display"] == "standalone"
    sizes = {icon["sizes"] for icon in manifest["icons"]}
    assert {"192x192", "512x512"} <= sizes  # Chrome's install criteria
    for icon in manifest["icons"]:
        served = client.get(icon["src"])
        assert served.status_code == 200
        assert served.headers["content-type"] == "image/png"

    assert client.get("/icons/apple-touch-icon.png").status_code == 200


def test_favicon_is_served(client):
    response = client.get("/favicon.ico")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/x-icon"
    assert client.get("/icons/favicon-32.png").status_code == 200
