"""Forms and stems of words, for the index of `term_stem`.

InnoDB's fulltext index knows words, not their forms: «المكتبة» does not find
«مكتبة», «افلام» does not find «أفلام» (the index keeps the hamzas), and
"overdamped" does not find "overdamping". The table `term_stem` (written by
stem_dump.py when the dump is imported) holds every term on two levels, and the
search looks the query up in them (see search_terms_mariadb in app.py):

- **forms**, for Arabic: the same word whatever its article, attached
  preposition, hamzas and regular plural. «بالمكتبات» is «مكتبة», «مكتب» is not.
- **stems**: what related words share, «مكتب» and «مكتبة» too. They find more and
  mix more up, hence only when nothing else finds anything.

The same functions have to read both sides, hence this module. Changing it, or
data/arabic_plurals.txt, changes the index: CI then imports the dump again.

Standard library only: stem_dump.py runs on the Toolforge bastion, outside the
project's environment.
"""

import re
import unicodedata
from functools import lru_cache
from pathlib import Path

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

# Words that would be another one once folded: «آلي», «علي», «آلية», «آلة».
_NOT_FOLDED = {
    "إلى": "الى",
    "الى": "الى",
    "إلي": "الى",
    "على": "على",
    "إليه": "إليه",
    "إله": "إله",
    "الإله": "إله",
}

# The article, alone or after an attached particle, and how many letters it has to
# leave. A particle without article («بمكتبة», «ومكتبة») stays: nothing tells it
# from a letter of the word («بيانات», «وزارة»).
_CLITICS = (("وال", 3), ("فال", 3), ("بال", 3), ("كال", 3), ("لل", 2), ("ال", 2))
# Words that only look as if they had one, once their hamza is folded: «آلية»,
# «آليات», «آلات», «والدين», «والديه», «بالغين».
_WITHOUT_CLITIC = frozenset(["اليه", "اليات", "الات", "والدين", "والديه", "بالغين"])
# What is left of «للغة», «للجنة»… without «لل»: their own ل is written once.
_AFTER_LAM = frozenset(
    "غه غات غوي غويه غويات جنه جان قطه قطات ون ونه سان حام فافه وحه وحات وائح ائحه"
    " اعب اعبين حظه حظات هجه هجات وغاريتم".split()
)

# The plurals in «ات» whose singular has no «ة» («محركات», «محرك»), as opposed to
# «مكتبات», «مكتبة». No rule tells them apart; see build_arabic_plurals.py.
_PLURALS_FILE = Path(__file__).parent / "data" / "arabic_plurals.txt"
_SINGULARS_WITHOUT_TA = frozenset(
    _PLURALS_FILE.read_text(encoding="utf-8").split() if _PLURALS_FILE.exists() else ()
)
_IRREGULAR_PLURALS = {
    "الات": "اله",
    "ادوات": "اداه",
    "قنوات": "قناه",
    "سنوات": "سنه",
}
# Of four letters, of which «نبات», «ثبات» and «فتات» are no plurals.
_SHORT_PLURALS = frozenset(
    "قوات لغات سمات صفات جهات فئات مرات ذرات كرات افات طيات مئات حبات لفات هزات ضمات"
    " صمات هبات صلات".split()
)
# Plurals that became a word of their own: «بيانات» is data and «بيان» a statement,
# and the sciences («رياضيات», «بصريات», «إلكترونيات») are not their adjectives.
_NOT_SINGULARISED = frozenset(
    "بيانات رياضيات بصريات لسانيات صوتيات سمعيات كترونيات اخلاقيات".split()
)
# The plural (and dual) in «ون» and «ين» of participles: «مستخدمون», «باحثين».
# Elsewhere the two letters mostly belong to the word: «تأمين», «هرمون», «ميثيلين».
_PARTICIPLES_RE = re.compile("(م[^ي]..+|.ا.[^ي])[وي]ن")
# canteen, canton, salmon, harpoon, kaolin, carmine, trowel
_NOT_PARTICIPLES = frozenset("كانتين كانتون سالمون هاربون كاولين كارمين مسطرين".split())

# What the stem loses after that, each once and in this order, as long as three
# letters are left. After Lucene's ArabicStemmer ("light10").
_ARABIC_SUFFIXES = ("ها", "ان", "ات", "ون", "ين", "يه", "ه", "ي")


def fold_arabic(text: str) -> str:
    """`text` with the letters that are written for one another made the same."""
    return text.translate(_LETTERS)


def without_clitics(word: str) -> str:
    """A folded word without its article and the particle before it.

    Repeated until nothing is left to strip: an «ال» that belongs to the word goes
    too, since «إلكتروني» without its hamza loses it as if it were the article, and
    «الإلكتروني» has to follow.
    """
    while word not in _WITHOUT_CLITIC:
        for clitic, letters_left in _CLITICS:
            if word.startswith(clitic) and len(word) >= len(clitic) + letters_left:
                word = word[len(clitic) :]
                if clitic == "لل" and word in _AFTER_LAM:
                    word = "ل" + word
                break
        else:
            break
    return word


def arabic_form(word: str) -> str:
    """What the forms of an Arabic word without diacritics have in common: the
    word without article and attached preposition, in the singular. Not always a
    word that exists («الكترونية» gives «كترونيه»), but the same for all of them."""
    if word in _NOT_FOLDED:
        return _NOT_FOLDED[word]
    word = without_clitics(fold_arabic(word))
    if _PARTICIPLES_RE.fullmatch(word) and word not in _NOT_PARTICIPLES:
        return word[:-2]
    while word.endswith("ات") and word not in _NOT_SINGULARISED:
        if word in _IRREGULAR_PLURALS:
            return _IRREGULAR_PLURALS[word]
        if len(word) < 5 and word not in _SHORT_PLURALS:
            break
        word = word[:-2]
        # Once more for «إثباتات», of «إثبات», which looks like a plural itself.
        if word not in _SINGULARS_WITHOUT_TA and not word.endswith("ات"):
            return word + "ه"
    return word


def arabic_forms(text: str) -> str:
    """The forms of the words of `text`: the same for «مكتبة رقمية» and «المكتبات
    الرقمية», not for «كتاب» and «كتابة», which share a stem but are two terms."""
    return " ".join(
        arabic_form(word) for word in _WORD_RE.findall(_MARKS_RE.sub("", text))
    )


def stem_arabic(word: str) -> str:
    """Light stem of an Arabic word without diacritics: its form, without «و» and
    without ending."""
    word = arabic_form(word)
    if word.startswith("و") and len(word) >= 4:
        word = word[1:]
    for suffix in _ARABIC_SUFFIXES:
        if word.endswith(suffix) and len(word) >= len(suffix) + 3:
            word = word[: -len(suffix)]
    return word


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
def _form_word(word: str) -> str:
    """A word in Latin script only loses its capitals and accents."""
    if _ARABIC_RE.search(word):
        form = arabic_form(word)
    else:
        form = _without_accents(word.lower())
    return form.ljust(MIN_TOKEN_SIZE, "_")


@lru_cache(maxsize=300_000)
def _stem_word(word: str) -> str:
    if _ARABIC_RE.search(word):
        stem = stem_arabic(word)
    else:
        stem = stem_latin(_without_accents(word.lower()))
    return stem.ljust(MIN_TOKEN_SIZE, "_")


def _words(text: str) -> list[str]:
    text = _MARKS_RE.sub("", unicodedata.normalize("NFC", text))
    return _WORD_RE.findall(_ELISION_RE.sub(" ", text))


def form_words(text: str) -> list[str]:
    """The forms of the words of `text`, in order, none shorter than
    MIN_TOKEN_SIZE."""
    return [_form_word(word) for word in _words(text)]


def stem_words(text: str) -> list[str]:
    """The stems of the words of `text`, likewise."""
    return [_stem_word(word) for word in _words(text)]


# Words that say nothing alone, each in thousands of terms.
_FUNCTION_WORDS = frozenset(
    as_indexed(_MARKS_RE.sub("", word))
    for as_indexed in (_form_word, _stem_word)
    for word in (
        "في من أو على إلى إليه عن ما مع أن لا كل أي هذا هذه هو هي به له ذو التي الذي"
        " de du la le un en et of or to in on an as at be by is it"
    ).split()
)


def says_something(words: list[str]) -> bool:
    """False for a query made of function words, single letters and digits, which
    would find a good part of the terms. Takes forms or stems."""
    return any(
        word not in _FUNCTION_WORDS and len(word.rstrip("_")) > 1 for word in words
    )


def _join_fields(fields: list[list[str]]) -> str:
    return f" {FIELD_BREAK} ".join(" ".join(words) for words in fields)


def form_fields(fields: list[str]) -> str:
    """The `forms` of a term in `term_stem`: those of its fields with Arabic, the
    only queries that are looked up there."""
    return _join_fields([form_words(f) for f in fields if f and _ARABIC_RE.search(f)])


def stem_fields(fields: list[str]) -> str:
    """The `stems` of a term in `term_stem`: those of all its fields."""
    return _join_fields([stem_words(field) for field in fields if field])
