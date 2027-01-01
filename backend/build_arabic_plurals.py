"""Write backend/data/arabic_plurals.txt: the singulars without «ة» of the plurals
in «ات», one per line («محرك», of «محركات»). Every other plural in «ات» is read as
that of a word in «ة» («مكتبات», «مكتبة»); see arabic_form() in stems.py.

    uv run python backend/build_arabic_plurals.py

The dump decides: a plural goes with whichever of the two words it has more often,
except for the words below, read one by one. Run it again when many dictionaries
have been added. A new list is a new index: CI imports the dump again.
"""

import gzip
import re
from collections import Counter
from pathlib import Path

from stems import _MARKS_RE, _PLURALS_FILE, fold_arabic, without_clitics

DUMP = Path(__file__).parent.parent / "db" / "arabterm.sql.gz"
MIN_OCCURRENCES = 5
_ARABIC_WORD_RE = re.compile("[\u0621-\u064a]+")

# More frequent than the word in «ة», but not the singular of the plural:
# «مكتبات» are not several «مكتب», nor «تعليمات» several «تعليم».
NOT_THE_SINGULAR = frozenset(
    "مكتب تعليم شعير معلم ممثل مفرد مقال حامل ناقل قاذف ماسح مشاهد مقاطع زجاج بلاط"
    " سداد قسيم عظيم توصيل تركيب تشكيل احصائي امه".split()
)
# The singular, although the word in «ة» is frequent too (see is_singular).
THE_SINGULAR = frozenset("طلب جين خام".split())


def is_singular(word: str, count: int, count_with_ta: int) -> bool:
    if word in NOT_THE_SINGULAR:
        return False
    if word in THE_SINGULAR:
        return True
    # A word of three letters rarely has this plural, its noun in «ة» does:
    # «عينات» are several «عينة», although «عين» is the more frequent word.
    return count > count_with_ta and (len(word) > 3 or count_with_ta < 10)


def singulars_without_ta(words: Counter) -> list[str]:
    found = []
    for plural, occurrences in words.items():
        if not plural.endswith("ات") or len(plural) < 5:
            continue
        # «وعلامات»: another word with a particle.
        if plural[0] in "وفبكل" and words[plural[1:]] > occurrences:
            continue
        word = plural[:-2]
        if occurrences >= MIN_OCCURRENCES and is_singular(
            word, words[word], words[word + "ه"]
        ):
            found.append(word)
    return sorted(found)


if __name__ == "__main__":
    with gzip.open(DUMP, "rt", encoding="utf-8") as dump:
        text = fold_arabic(_MARKS_RE.sub("", dump.read()))
    counts = Counter()
    for form, number in Counter(_ARABIC_WORD_RE.findall(text)).items():
        counts[without_clitics(form)] += number
    singulars = singulars_without_ta(counts)
    _PLURALS_FILE.write_text("\n".join(singulars) + "\n", encoding="utf-8")
    print(f"{len(singulars)} words written to {_PLURALS_FILE}")
