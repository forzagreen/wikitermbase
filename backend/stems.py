"""Stems of Arabic and Latin-script words, for the index of word forms.

InnoDB's fulltext index knows words, not their forms: «المكتبة» does not find
«مكتبة», «افلام» does not find «أفلام» (the index keeps the hamzas), and
"overdamped" does not find "overdamping". The table `term_stem` holds the stems
of every term (written by stem_dump.py when the dump is imported) and the search
looks the stems of the query up in it (see search_terms_mariadb in app.py).

The same function has to stem both sides, hence this module. Changing it changes
the index: CI imports the dump again when this file changes.

Standard library only: stem_dump.py runs on the Toolforge bastion, outside the
project's environment.
"""

import re
import unicodedata
from functools import lru_cache

# InnoDB drops the words of fewer letters (innodb_ft_min_token_size, not ours to
# change on ToolsDB). Shorter stems are padded with "_", a letter to InnoDB.
MIN_TOKEN_SIZE = 3
# Between two fields of a term, so that no phrase runs from one into the other.
FIELD_BREAK = "_" * MIN_TOKEN_SIZE

# Harakat, superscript alif, Quranic marks, tatweel and invisible direction marks.
_MARKS_RE = re.compile(
    "[\u0610-\u061a\u064b-\u065f\u0670\u0640\u200b-\u200f\u202a-\u202e\u2066-\u2069]"
)
# French elision (l'ordinateur) and the English possessive (Skene's).
_ELISION_RE = re.compile(r"\b(?:[cdjlmnst]|qu)['’](?=\w)|['’]s\b", re.IGNORECASE)
_ARABIC_LETTERS = "\u0621-\u064a\u0671-\u06d3"
_ARABIC_RE = re.compile(f"[{_ARABIC_LETTERS}]")
# A word ends where the script changes: «الشبكات الكميةQuantum network», as pasted.
_WORD_RE = re.compile(rf"[{_ARABIC_LETTERS}]+|[^\W_{_ARABIC_LETTERS}]+")

# Letters that are written for one another: hamza seats on alif, ة/ه, ى/ي, and the
# Persian kaf and ya.
_LETTERS = str.maketrans("أإآٱىةکی", "اااايهكي")

# After Lucene's ArabicStemmer ("light10"): one prefix, then each suffix once, in
# this order, as long as two letters are left.
_ARABIC_PREFIXES = ("وال", "بال", "كال", "فال", "ال", "لل")
_ARABIC_SUFFIXES = ("ها", "ان", "ات", "ون", "ين", "يه", "ه", "ي")
# «آلة», «آلات» and «آلي» begin with the letters of the article once their hamza
# is folded, and nothing would be left of them. «إلى» is the same word as «آلي»,
# and is not to be found when looking for a machine.
_ARABIC_EXCEPTIONS = {"اله": "اله", "الات": "اله", "الي": "الي"}


def fold_arabic(text: str) -> str:
    """`text` with the letters that are written for one another made the same."""
    return text.translate(_LETTERS)


def stem_arabic(word: str) -> str:
    """Light stem of an Arabic word without diacritics: no clitics, no ending."""
    word = fold_arabic(word)
    if word in _ARABIC_EXCEPTIONS:
        return _ARABIC_EXCEPTIONS[word]
    for prefix in _ARABIC_PREFIXES:
        if word.startswith(prefix) and len(word) >= len(prefix) + 2:
            word = word[len(prefix) :]
            break
    else:
        if word.startswith("و") and len(word) >= 4:
            word = word[1:]
    if word in _ARABIC_EXCEPTIONS:
        return _ARABIC_EXCEPTIONS[word]
    # An «ال» that belongs to the word goes too: without its hamza «إلكتروني»
    # loses it as if it were the article, and «الإلكتروني» has to follow.
    if word.startswith("ال") and len(word) >= 5:
        word = word[2:]
    for suffix in _ARABIC_SUFFIXES:
        if word.endswith(suffix) and len(word) >= len(suffix) + 2:
            word = word[: -len(suffix)]
    return word


def arabic_inflection_key(text: str) -> str:
    """What is left of Arabic words without «ال» and the regular plural and dual:
    the same for «مكتبة», «المكتبات» and «مكتبه», not for «كتاب» and «كتابة»,
    which share a stem but are two terms."""
    words = []
    for word in _WORD_RE.findall(fold_arabic(_MARKS_RE.sub("", text))):
        if word.startswith("ال") and len(word) >= 4 and word != "الات":
            word = word[2:]
        word = _ARABIC_EXCEPTIONS.get(word, word)
        if word.endswith("ات") and len(word) >= 5:
            word = word[:-2] + "ه"
        elif word.endswith(("ون", "ين", "ان")) and len(word) >= 5:
            word = word[:-2]
        words.append(word)
    return " ".join(words)


# --- Porter's stemmer (M. F. Porter, 1980, "An algorithm for suffix stripping") ---


def _consonants(word: str) -> str:
    """`word` as a string of "c" and "v"; y is a vowel after a consonant."""
    kinds = ""
    for i, letter in enumerate(word):
        vowel = letter in "aeiou" or (letter == "y" and i > 0 and kinds[-1] == "c")
        kinds += "v" if vowel else "c"
    return kinds


def _measure(stem: str) -> int:
    """Porter's m: how many times a consonant follows a vowel."""
    return _consonants(stem).count("vc")


def _has_vowel(stem: str) -> bool:
    return "v" in _consonants(stem)


def _ends_double_consonant(word: str) -> bool:
    return len(word) > 1 and word[-1] == word[-2] and _consonants(word)[-1] == "c"


def _ends_cvc(word: str) -> bool:
    return _consonants(word)[-3:] == "cvc" and word[-1] not in "wxy"


_STEP_2 = (
    ("ational", "ate"),
    ("tional", "tion"),
    ("enci", "ence"),
    ("anci", "ance"),
    ("izer", "ize"),
    ("logi", "log"),
    ("bli", "ble"),
    ("alli", "al"),
    ("entli", "ent"),
    ("eli", "e"),
    ("ousli", "ous"),
    ("ization", "ize"),
    ("ation", "ate"),
    ("ator", "ate"),
    ("alism", "al"),
    ("iveness", "ive"),
    ("fulness", "ful"),
    ("ousness", "ous"),
    ("aliti", "al"),
    ("iviti", "ive"),
    ("biliti", "ble"),
)
_STEP_3 = (
    ("icate", "ic"),
    ("ative", ""),
    ("alize", "al"),
    ("iciti", "ic"),
    ("ical", "ic"),
    ("ful", ""),
    ("ness", ""),
)
_STEP_4 = (
    *("al", "ance", "ence", "er", "ic", "able", "ible", "ant", "ement", "ment"),
    *("ent", "ion", "ou", "ism", "ate", "iti", "ous", "ive", "ize"),
)


def _replace_suffix(word: str, rules: tuple[tuple[str, str], ...]) -> str:
    """The first rule whose suffix ends the word decides, whether it applies
    (something with a measure is left) or not."""
    for suffix, replacement in rules:
        if word.endswith(suffix):
            stem = word[: -len(suffix)]
            return stem + replacement if _measure(stem) > 0 else word
    return word


def stem_latin(word: str) -> str:
    """Porter's stem of a lowercase word without accents."""
    if len(word) < 3 or not word.isascii() or not word.isalpha():
        return word

    # 1a: plurals
    if word.endswith(("sses", "ies")):
        word = word[:-2]
    elif word.endswith("s") and not word.endswith("ss"):
        word = word[:-1]

    # 1b: -eed, -ed, -ing
    if word.endswith("eed"):
        if _measure(word[:-3]) > 0:
            word = word[:-1]
    else:
        for suffix in ("ed", "ing"):
            if word.endswith(suffix) and _has_vowel(word[: -len(suffix)]):
                word = word[: -len(suffix)]
                if word.endswith(("at", "bl", "iz")):
                    word += "e"
                elif _ends_double_consonant(word) and word[-1] not in "lsz":
                    word = word[:-1]
                elif _measure(word) == 1 and _ends_cvc(word):
                    word += "e"
                break

    # 1c: y to i after a vowel in the stem
    if word.endswith("y") and _has_vowel(word[:-1]):
        word = word[:-1] + "i"

    word = _replace_suffix(word, _STEP_2)
    word = _replace_suffix(word, _STEP_3)

    # 4: the longest suffix that ends the word
    for suffix in sorted(_STEP_4, key=len, reverse=True):
        if word.endswith(suffix):
            stem = word[: -len(suffix)]
            if _measure(stem) > 1 and (suffix != "ion" or stem.endswith(("s", "t"))):
                word = stem
            break

    # 5: final e, double l
    if word.endswith("e"):
        stem = word[:-1]
        measure = _measure(stem)
        if measure > 1 or (measure == 1 and not _ends_cvc(stem)):
            word = stem
    if word.endswith("ll") and _measure(word[:-1]) > 1:
        word = word[:-1]
    return word


# -----------------------------------------------------------------------------


def _without_accents(word: str) -> str:
    if word.isascii():
        return word
    decomposed = unicodedata.normalize("NFKD", word)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


@lru_cache(maxsize=300_000)
def _stem_word(word: str) -> str:
    if _ARABIC_RE.search(word):
        stem = stem_arabic(word)
    else:
        stem = stem_latin(_without_accents(word.lower()))
    return stem.ljust(MIN_TOKEN_SIZE, "_")


def stem_words(text: str) -> list[str]:
    """The stems of the words of `text`, in order, none shorter than
    MIN_TOKEN_SIZE."""
    text = _MARKS_RE.sub("", unicodedata.normalize("NFC", text))
    return [_stem_word(word) for word in _WORD_RE.findall(_ELISION_RE.sub(" ", text))]


# Words that say nothing alone, each in thousands of terms.
_FUNCTION_STEMS = frozenset(
    _stem_word(_MARKS_RE.sub("", word))
    for word in (
        "في من أو على إلى عن ما مع أن لا كل أي هذا هذه هو هي به له ذو التي الذي"
        " de du la le un en et of or to in on"
    ).split()
)


def says_something(stems: list[str]) -> bool:
    """False for a query made of function words, single letters and digits, which
    would find a good part of the terms."""
    return any(
        stem not in _FUNCTION_STEMS and len(stem.rstrip("_")) > 1 for stem in stems
    )


def stem_fields(fields: list[str]) -> str:
    """What `term_stem` holds for a term: the stems of its fields."""
    return f" {FIELD_BREAK} ".join(
        " ".join(stem_words(field)) for field in fields if field
    )
