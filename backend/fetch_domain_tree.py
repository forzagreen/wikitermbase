"""Retrieve the tree of domains from its wiki page into this repository.

The site does not read the page at run time (see domain_tree.py): it serves
the copy in backend/data/domain_tree.wiki. This script refreshes that copy,
by hand, when the maintainer decides to; the change then goes through a pull
request like any other.

    uv run python backend/fetch_domain_tree.py            # retrieve and write
    uv run python backend/fetch_domain_tree.py --dry-run  # only show the changes

It refuses a page that has no tree (blanked, vandalised), prints what the page
says that cannot be used, and what changes against the copy: branches added,
removed, moved, and Wikidata items that changed. With the site reachable it
also says which of the site's domains and dictionaries the new tree leaves on
no branch. Exit status: 0 written or unchanged, 1 refused.
"""

import argparse
import json
import os
import sys

import httpx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from domain_tree import (  # noqa: E402
    BUNDLED,
    BUNDLED_META,
    MIN_NODES,
    TREE_PAGE,
    Outline,
    build_tree,
    parse_outline,
)

WIKI_API = "https://ar.wikipedia.org/w/api.php"
SITE_API = "https://wikitermbase.toolforge.org/api/v1"
USER_AGENT = "wikitermbase/1.0 (https://wikitermbase.toolforge.org; https://github.com/forzagreen/wikitermbase)"
TIMEOUT = 30


def fetch_page(title: str = TREE_PAGE) -> dict | None:
    """The page's current text, as {"text", "revision", "timestamp"}; None
    when the page does not exist."""
    response = httpx.get(
        WIKI_API,
        params={
            "action": "query",
            "prop": "revisions",
            "rvprop": "content|ids|timestamp",
            "rvslots": "main",
            "titles": title,
            "format": "json",
            "formatversion": "2",
        },
        headers={"User-Agent": USER_AGENT},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    page = response.json()["query"]["pages"][0]
    if page.get("missing") or not page.get("revisions"):
        return None
    revision = page["revisions"][0]
    return {
        "text": revision["slots"]["main"]["content"],
        "revision": revision.get("revid"),
        "timestamp": revision.get("timestamp"),
    }


def changes(old: Outline, new: Outline) -> list[str]:
    """What an editor of the page changed, one line per branch."""
    before = {node.key: node for node in old.nodes}
    after = {node.key: node for node in new.nodes}

    def names(keys, nodes):
        return "، ".join(f"«{nodes[k].label}»" for k in keys) or "the top"

    lines = []
    for key, node in after.items():
        if key not in before:
            lines.append(f"+ «{node.label}» under {names(node.parents, after)}")
    for key, node in before.items():
        if key not in after:
            lines.append(f"- «{node.label}»")
    for key, node in after.items():
        previous = before.get(key)
        if previous is None:
            continue
        if previous.parents != node.parents:
            lines.append(
                f"~ «{node.label}»: from {names(previous.parents, before)}"
                f" to {names(node.parents, after)}"
            )
        if previous.qids != node.qids:
            lines.append(
                f"~ «{node.label}»: items {' '.join(previous.qids) or 'none'}"
                f" -> {' '.join(node.qids) or 'none'}"
            )
        if previous.label != node.label:
            lines.append(f"~ «{previous.label}» is now written «{node.label}»")
    return lines


def site_report(outline: Outline) -> list[str]:
    """What the new tree leaves on no branch, with the live site's data."""
    headers = {"User-Agent": USER_AGENT}
    domains = httpx.get(f"{SITE_API}/domains", headers=headers, timeout=TIMEOUT)
    dictionaries = httpx.get(f"{SITE_API}/dicts", headers=headers, timeout=TIMEOUT)
    domains.raise_for_status()
    dictionaries.raise_for_status()
    domains = domains.json()["domains"]
    tree = build_tree(
        outline,
        domains,
        [
            {"id": d["id"], "domains": [tag["name_tech"] for tag in d["domains"]]}
            for d in dictionaries.json()["dictionaries"]
        ],
    )
    names = {d["name_tech"]: d["name_arabic"] for d in domains}
    lines = [
        f"domain on no branch: «{names[slug]}» ({slug})"
        for slug in tree["unplaced_domains"]
    ]
    if tree["unplaced_dictionaries"]:
        lines.append(
            f"{len(tree['unplaced_dictionaries'])} dictionaries of the site are on no branch"
        )
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--dry-run", action="store_true", help="show the changes, write nothing"
    )
    args = parser.parse_args()

    page = fetch_page()
    if page is None:
        print(f"Refused: the page «{TREE_PAGE}» does not exist.")
        return 1
    outline = parse_outline(page["text"])
    if len(outline.nodes) < MIN_NODES:
        print(
            f"Refused: revision {page['revision']} has {len(outline.nodes)} branches."
            " The page was probably blanked; the copy is left as it is."
        )
        return 1

    old_text = BUNDLED.read_text(encoding="utf-8") if BUNDLED.exists() else ""
    text = page["text"].rstrip("\n") + "\n"
    print(
        f"«{TREE_PAGE}», revision {page['revision']} of {page['timestamp']}:"
        f" {len(outline.nodes)} branches,"
        f" {sum(bool(node.qids) for node in outline.nodes)} with a Wikidata item."
    )
    for warning in outline.warnings:
        print(f"  warning: {warning}")
    difference = changes(parse_outline(old_text), outline)
    for line in difference:
        print(f"  {line}")
    if not difference:
        print(
            "  The tree is unchanged."
            if text != old_text
            else "  Nothing changed since the last retrieval."
        )
    try:
        for line in site_report(outline):
            print(f"  {line}")
    except (httpx.HTTPError, KeyError, ValueError) as error:
        print(f"  (the site could not be asked what stays unplaced: {error})")

    if args.dry_run:
        print("Dry run: nothing written.")
        return 0
    if text == old_text and BUNDLED_META.exists():
        print("The copy is already this revision: nothing written.")
        return 0
    BUNDLED.write_text(text, encoding="utf-8")
    BUNDLED_META.write_text(
        json.dumps(
            {
                "title": TREE_PAGE,
                "revision": page["revision"],
                "timestamp": page["timestamp"],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Written: {BUNDLED.name}, {BUNDLED_META.name}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
