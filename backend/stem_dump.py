"""Add the table `term_stem` to a SQL dump of arabterm, on its way to MariaDB:

    gunzip -c db/arabterm.sql.gz | python3 backend/stem_dump.py | mariadb ...

The dump goes through unchanged, followed by the SQL of the table: the forms and
the stems of every term (see stems.py), each with its fulltext index. They are
computed here and not committed in the dump, which would grow by as much at every
refresh.

The new table is filled under another name and takes the place of the old one in
one statement, so that the search never finds it missing or half full.

Standard library only: CI runs this on the Toolforge bastion.
"""

import re
import sys
import tempfile
from collections.abc import Iterable, Iterator
from typing import TextIO

from stems import form_fields, stem_fields

ROWS_PER_INSERT = 2000

_VALUE = r"('(?:[^'\\]|\\.|'')*'|NULL)"
# A row of `term`, one per line: id, arabic, english, french, description, ...
_ROW_RE = re.compile(rf"\((\d+),{_VALUE},{_VALUE},{_VALUE},{_VALUE},")
_ESCAPE_RE = re.compile(r"\\(.)|''", re.DOTALL)
_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "0": "\0", "Z": "\x1a"}

_HEADER = """
--
-- Forms and stems of the terms, added by backend/stem_dump.py
--
SET NAMES utf8mb4;
DROP TABLE IF EXISTS `term_stem_new`, `term_stem_old`;
CREATE TABLE `term_stem_new` (
  `term_id` int(11) NOT NULL,
  `forms` text NOT NULL,
  `stems` text NOT NULL,
  PRIMARY KEY (`term_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_520_ci;
"""
# InnoDB builds one fulltext index at a time.
_FOOTER = """
ALTER TABLE `term_stem_new` ADD FULLTEXT KEY `idx_term_stem_forms` (`forms`);
ALTER TABLE `term_stem_new` ADD FULLTEXT KEY `idx_term_stem_stems` (`stems`);
CREATE TABLE IF NOT EXISTS `term_stem` LIKE `term_stem_new`;
RENAME TABLE `term_stem` TO `term_stem_old`, `term_stem_new` TO `term_stem`;
DROP TABLE `term_stem_old`;
"""


def sql_value(literal: str) -> str:
    """The text of a SQL string literal, "" for NULL."""
    if literal == "NULL":
        return ""
    return _ESCAPE_RE.sub(
        lambda m: _ESCAPES.get(m[1], m[1]) if m[1] else "'", literal[1:-1]
    )


def term_lines(lines: Iterable[str]) -> Iterator[tuple[bool, str]]:
    """Each line of the dump, with whether it is a row of `term`."""
    in_terms = False
    for line in lines:
        if line.startswith("INSERT INTO `"):
            in_terms = line.startswith("INSERT INTO `term` ")
            yield False, line
            continue
        in_terms = in_terms and line.startswith("(")
        yield in_terms, line


def stem_row(line: str) -> str:
    """The row of `term_stem` for a row of `term`.

    Raises ValueError on a row it cannot read: a term missing from the index
    would go unnoticed.
    """
    match = _ROW_RE.match(line)
    if not match:
        raise ValueError(f"Unreadable row of `term`: {line[:200]}")
    fields = [sql_value(match[i]) for i in range(2, 6)]
    # Letters, digits and "_" only: nothing to escape.
    return f"({match[1]},'{form_fields(fields)}','{stem_fields(fields)}')"


def add_stems(source: Iterable[str], target: TextIO) -> int:
    """Copy the dump to `target` and add `term_stem`; the number of its rows.

    They are computed once the whole dump has gone through: it locks `term`
    while it fills it, and the searches wait.
    """
    count = 0
    with tempfile.TemporaryFile("w+", encoding="utf-8", newline="\n") as terms:
        for is_term, line in term_lines(source):
            target.write(line)
            if is_term:
                terms.write(line)
        target.flush()
        terms.seek(0)
        for line in terms:
            if count == 0:
                target.write(_HEADER)
            if count % ROWS_PER_INSERT == 0:
                target.write(";\n" if count else "")
                target.write("INSERT INTO `term_stem_new` VALUES\n")
            else:
                target.write(",")
            target.write(stem_row(line) + "\n")
            count += 1
    if not count:
        raise ValueError("No row of `term` in the dump")
    target.write(";\n")
    target.write(_FOOTER)
    return count


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8", newline="\n")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    number = add_stems(sys.stdin, sys.stdout)
    print(f"[stems] {number} terms", file=sys.stderr)
