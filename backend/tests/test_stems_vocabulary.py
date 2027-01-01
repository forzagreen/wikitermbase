"""The rules of stems.py on every word of the dump, a few hundred thousand."""

import gzip
import re
import sqlite3
from pathlib import Path

import pytest
from stems import (
    _AFTER_LAM,
    _MARKS_RE,
    _NOT_FOLDED,
    _WITHOUT_CLITIC,
    arabic_form,
    fold_arabic,
    stem_latin,
)

DUMP = Path(__file__).parents[2] / "db" / "arabterm.sql.gz"


@pytest.fixture(scope="module")
def dump() -> str:
    with gzip.open(DUMP, "rt", encoding="utf-8") as lines:
        return lines.read()


def sqlite_stems(words: list[str]) -> dict[str, str]:
    """The stems of Porter's algorithm as SQLite implements it."""
    database = sqlite3.connect(":memory:")
    database.execute("CREATE VIRTUAL TABLE t USING fts5(w, tokenize='porter ascii')")
    database.execute("CREATE VIRTUAL TABLE v USING fts5vocab(t, instance)")
    database.executemany("INSERT INTO t(rowid, w) VALUES (?, ?)", enumerate(words))
    return {
        words[doc]: stem for stem, doc in database.execute("SELECT term, doc FROM v")
    }


def test_latin_stems_are_those_of_sqlite(dump):
    # Shorter words: SQLite leaves "ies" and "eed" alone, Porter does not say.
    words = sorted(set(re.findall(r"[a-z]{4,60}", dump.lower())))
    assert len(words) > 200_000
    expected = sqlite_stems(words)
    assert len(expected) == len(words)
    different = {
        w: (stem_latin(w), s) for w, s in expected.items() if stem_latin(w) != s
    }
    assert different == {}


def test_arabic_forms_do_not_depend_on_the_article(dump):
    words = set(re.findall("[\u0621-\u064a]{3,}", _MARKS_RE.sub("", dump)))
    assert len(words) > 200_000
    different = {
        clitic + word: (arabic_form(word), arabic_form(clitic + word))
        for word in words - _NOT_FOLDED.keys()
        for clitic in ("ال", "وال", "بال", "لل")
        if arabic_form(word) != arabic_form(clitic + word)
    }
    # The words that are exceptions on purpose: «والدين» is not «و» and «الدين»,
    # «للجنة» is «ل» and «اللجنة».
    assert all(
        fold_arabic(word) in _WITHOUT_CLITIC
        or (word.startswith("لل") and fold_arabic(word[2:]) in _AFTER_LAM)
        for word in different
    ), different
