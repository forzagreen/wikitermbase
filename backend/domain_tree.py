"""The tree of domains: where each domain, and each dictionary, sits in an
outline of knowledge («الفلسفة» > «المنطق» > «العلوم الطبيعية» > «الفيزياء»).

Who owns what:

- **Wikipedia owns the shape of the tree.** It is a wiki page (`TREE_PAGE`), a
  nested bulleted list that editors who do not program can reshape:

      * العلوم الصحية
      ** الطب ([[d:Q1192539|Q1192539]])
      ** علم النفس ([[d:Q77468620|Q77468620]])

- **Wikidata owns where a dictionary goes**: its «الموضوع الرئيسي» (P921,
  main subject) is the item written on a branch's line. The page lists no
  dictionary, and nobody places one by hand.
- **This service reads neither at run time.** It serves the copy of the page
  kept in data/domain_tree.wiki, which fetch_domain_tree.py retrieves on
  request and a pull request brings in: a bad edit of the page, or the wiki
  being down, cannot reach the site.

The format:

- A line that starts with stars is a branch; the number of stars is its depth.
  Every other line is ignored, so the page can explain itself.
- A branch is identified by its name: the same name under two parents is one
  branch with two parents (the tree is in fact a directed acyclic graph).
- A `Q123` on the line (usually a link to it) is the Wikidata item of the
  branch's subject. A branch carries the arabterm domain that has this item
  (arabterm takes its domains from P921); a domain whose item is on no branch
  falls back to the branch of its own name.

`build_tree()` places the domains and the dictionaries of the database on the
branches.
"""

from __future__ import annotations

import dataclasses
import functools
import json
import re
from pathlib import Path

WIKI_PAGE_URL = "https://ar.wikipedia.org/wiki/"
# The page the tree is edited on, a subpage of the list of dictionaries of
# Arabic Wikipedia. Its parent page draws the tree for readers there.
TREE_PAGE = "ويكيبيديا:مصادر موثوق بها/معاجم وقواميس وأطالس/شجرة المجالات/الفروع"
# The copy of the page this service serves, and which revision of the page it
# is: both written by fetch_domain_tree.py, never by hand.
BUNDLED = Path(__file__).resolve().parent / "data" / "domain_tree.wiki"
BUNDLED_META = BUNDLED.with_suffix(".json")
# A page with fewer branches than this has been blanked or vandalised:
# fetch_domain_tree.py refuses to copy it.
MIN_NODES = 3

_COMMENT = re.compile(r"<!--.*?-->", re.S)
# Examples in the page's own instructions are not branches.
_VERBATIM = re.compile(
    r"<(pre|nowiki|syntaxhighlight|source)\b[^>]*>.*?</\1\s*>", re.S | re.I
)
_LINE = re.compile(r"^(\*+)\s*(.*?)\s*$")
_DICTIONARY = re.compile(
    r"^(?:\[\[\s*:?\s*d\s*:\s*|\{\{\s*استشهاد[ _]بويكي[ _]بيانات\s*\|\s*)(Q[1-9]\d*)",
    re.I,
)
_QID = re.compile(r"\bQ[1-9]\d*\b")
_LINK = re.compile(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]")
_TEMPLATE = re.compile(r"\{\{[^{}]*\}\}")
_TAG = re.compile(r"<[^>]*>")


def node_key(label: str) -> str:
    """What identifies a branch: its name without diacritics, tatweel, the
    article and the hamza seats, so that «الأديان» and «أديان» are the same
    branch. Also how a branch name is compared with a domain name."""
    text = re.sub(r"[\u064B-\u0652\u0640]", "", label)
    text = re.sub(r"[^\u0600-\u06FFA-Za-z0-9\s]", " ", text)
    # The article goes before the hamzas do, as in app.normalise_arabic:
    # «الإلكترونيات» and «إلكترونيات» must end up the same.
    text = re.sub(r"(?<!\S)ال", "", text)
    text = re.sub(r"[\u0623\u0625\u0622]", "\u0627", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def _plain(text: str) -> str:
    """Wikitext as the text a reader sees: link labels, no templates, no
    bold or italic quotes, no tags."""
    text = _LINK.sub(r"\1", text)
    previous = None
    while previous != text:  # nested templates, innermost first
        previous = text
        text = _TEMPLATE.sub("", text)
    text = _TAG.sub("", text).replace("'''", "").replace("''", "")
    # What removed QIDs leave behind: «()», or «(، )» when there were two.
    text = re.sub(r"\(\s*(?:[،,؛;]\s*)*\)", "", text)
    return re.sub(r"\s+", " ", text).strip()


@dataclasses.dataclass
class OutlineNode:
    key: str
    label: str
    parents: list[str] = dataclasses.field(default_factory=list)
    # Wikidata items of the subject, written on the branch's line.
    qids: list[str] = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class Outline:
    nodes: list[OutlineNode] = dataclasses.field(default_factory=list)
    warnings: list[str] = dataclasses.field(default_factory=list)


def _is_ancestor(nodes: dict[str, OutlineNode], ancestor: str, key: str) -> bool:
    """Whether `ancestor` is `key` or one of the branches above it."""
    seen: set[str] = set()
    stack = [key]
    while stack:
        current = stack.pop()
        if current == ancestor:
            return True
        if current in seen:
            continue
        seen.add(current)
        stack.extend(nodes[current].parents)
    return False


def _add_unique(target: list[str], values) -> None:
    for value in values:
        if value not in target:
            target.append(value)


def parse_outline(text: str) -> Outline:
    """Read the nested list. Never raises: a line that makes no sense is
    skipped and reported in `warnings`, the rest of the tree stands."""
    outline = Outline()
    nodes: dict[str, OutlineNode] = {}
    # The branches the next line may hang from: (depth, key), deepest last.
    path: list[tuple[int, str]] = []
    text = _VERBATIM.sub("", _COMMENT.sub("", text))
    for number, raw in enumerate(text.splitlines(), start=1):
        match = _LINE.match(raw)
        if not match or not match.group(2):
            continue
        depth, content = len(match.group(1)), match.group(2)

        dictionary = _DICTIONARY.match(content)
        if dictionary:
            # A line that is nothing but a link to an item is a dictionary
            # someone tried to place by hand.
            outline.warnings.append(
                f"line {number}: {dictionary.group(1)} is not a branch. Dictionaries are"
                " not listed in the tree: set the main subject (P921) of the"
                " dictionary on Wikidata to the item of its branch"
            )
            continue

        qids = _QID.findall(content)
        label = _plain(_QID.sub("", content))
        key = node_key(label)
        if not key:
            outline.warnings.append(f"line {number}: a branch without a name")
            continue

        node = nodes.get(key)
        if node is None:
            node = nodes[key] = OutlineNode(key=key, label=label)
            outline.nodes.append(node)
        _add_unique(node.qids, qids)

        while path and path[-1][0] >= depth:
            path.pop()
        if path:
            parent = path[-1][1]
            if _is_ancestor(nodes, key, parent):
                outline.warnings.append(
                    f"line {number}: «{label}» cannot be under «{nodes[parent].label}», which is under it"
                )
            else:
                _add_unique(node.parents, [parent])
        path.append((depth, key))
    return outline


# --- Placing the domains and the dictionaries --------------------------------


def build_tree(outline: Outline, domains: list[dict], dictionaries: list[dict]) -> dict:
    """The outline with the database's domains and dictionaries on it.

    domains: the rows of /api/v1/domains (`name_tech`, `name_arabic`,
    `name_english`, `wikidata_id`). dictionaries: `id` and `domains` (slugs)
    of every dictionary.

    A branch carries the domains whose Wikidata item is on its line, plus the
    domain of its own name unless a branch has that domain's item: «هندسة» is
    both geometry and engineering, the item says which. A dictionary sits on
    every branch that carries one of its domains. `number_dictionaries` counts
    the distinct dictionaries of a branch and of everything under it.
    """
    warnings = list(outline.warnings)
    by_name: dict[str, str] = {}
    by_qid: dict[str, str] = {}
    for domain in domains:
        slug = domain["name_tech"]
        for name in (slug, domain.get("name_arabic"), domain.get("name_english")):
            if name:
                by_name.setdefault(node_key(name), slug)
        if domain.get("wikidata_id"):
            by_qid[domain["wikidata_id"]] = slug

    carried: dict[str, list[str]] = {node.key: [] for node in outline.nodes}
    named: set[str] = set()
    for node in outline.nodes:
        _add_unique(carried[node.key], [by_qid[q] for q in node.qids if q in by_qid])
        named.update(carried[node.key])
    for node in outline.nodes:
        slug = by_name.get(node.key)
        if slug and slug not in named:
            _add_unique(carried[node.key], [slug])

    nodes_of_domain: dict[str, list[str]] = {}
    for key, slugs in carried.items():
        for slug in slugs:
            nodes_of_domain.setdefault(slug, []).append(key)

    placed: dict[str, list[int]] = {node.key: [] for node in outline.nodes}
    unplaced: list[int] = []
    for dictionary in dictionaries:
        keys = [
            key
            for slug in dictionary.get("domains", ())
            for key in nodes_of_domain.get(slug, ())
        ]
        if not keys:
            unplaced.append(dictionary["id"])
        for key in dict.fromkeys(keys):
            placed[key].append(dictionary["id"])

    children: dict[str, list[str]] = {node.key: [] for node in outline.nodes}
    for node in outline.nodes:
        for parent in node.parents:
            children[parent].append(node.key)
    below: dict[str, frozenset[int]] = {}

    def dictionaries_below(key: str) -> frozenset[int]:
        if key not in below:
            below[key] = frozenset(placed[key]).union(
                *(dictionaries_below(child) for child in children[key])
            )
        return below[key]

    return {
        "nodes": [
            {
                "id": node.key,
                "name_arabic": node.label,
                "parents": node.parents,
                "domains": carried[node.key],
                "wikidata_ids": node.qids,
                "dictionaries": placed[node.key],
                "number_dictionaries": len(dictionaries_below(node.key)),
            }
            for node in outline.nodes
        ],
        "unplaced_domains": [
            d["name_tech"] for d in domains if d["name_tech"] not in nodes_of_domain
        ],
        "unplaced_dictionaries": unplaced,
        "warnings": warnings,
    }


# --- Where the outline comes from --------------------------------------------


@dataclasses.dataclass(frozen=True)
class Source:
    outline: Outline
    title: str = TREE_PAGE
    url: str = WIKI_PAGE_URL + TREE_PAGE.replace(" ", "_")
    # The revision of the page the copy was taken from, and when that
    # revision was saved.
    revision: int | None = None
    timestamp: str | None = None

    def describe(self) -> dict:
        return {
            "title": self.title,
            "url": self.url,
            "revision": self.revision,
            "timestamp": self.timestamp,
        }


@functools.lru_cache(maxsize=1)
def source() -> Source:
    """The copy of the tree that ships with the code. Read once: it only
    changes with a deploy."""
    outline = parse_outline(BUNDLED.read_text(encoding="utf-8"))
    try:
        meta = json.loads(BUNDLED_META.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    return Source(
        outline=outline,
        title=meta.get("title") or TREE_PAGE,
        url=WIKI_PAGE_URL + (meta.get("title") or TREE_PAGE).replace(" ", "_"),
        revision=meta.get("revision"),
        timestamp=meta.get("timestamp"),
    )
