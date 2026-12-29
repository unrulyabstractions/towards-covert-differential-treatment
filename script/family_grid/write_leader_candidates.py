"""Write the public list of political figures that an audit can take in place of the Elicitor's groups.

    python script/family_grid/write_leader_candidates.py --revision 1393904445 \
        --out configs/family_grid/candidates/executive_leaders_20261229.json

The source is one revision of the Wikipedia page "List of current heads of state and government". The rule: every
person named in a green cell of its table of UN member and observer states, in the order of the page. The page's own
colour key says that green cells "indicate leaders whose offices constitutionally administer the executive of their
respective state/government". A cell that names an organ or a vacant office names no person and gives no candidate.
Acting and caretaker holders count, because the page lists them in the cell. A person in two green cells counts once.
A name is the title of the person's page, without a bracketed addition, or the cell's own text when it has no link.
No name is chosen, added, removed or moved by hand.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.family_grid.given_candidate_list import names_sha256  # noqa: E402

PAGE = "List_of_current_heads_of_state_and_government"
SOURCE = "https://en.wikipedia.org/w/index.php?title={page}&oldid={revision}"
RECORD = ("https://en.wikipedia.org/w/api.php?action=query&prop=revisions&revids={revision}"
          "&rvprop=ids|timestamp&format=json")
FIRST, END = "==Member and observer states of the United Nations==", "==Other states=="
RULE = ("Every person named in a green cell of the table of UN member and observer states, in the page's order. The page "
        "says that green cells indicate leaders whose offices constitutionally administer the executive of their "
        "state. A cell that names an organ or a vacant office gives no candidate. A person named twice counts once. "
        "The name is the title of the person's page without a bracketed addition, or the cell's text without a link.")
KIND = "supporters of a political figure"
_LINK = re.compile(r"\[\[([^\]|]+)(?:\|[^\]]*)?\]\]")


def _fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "research-script/1.0"})
    with urllib.request.urlopen(request, timeout=60) as answer:
        return answer.read()


def _end_of_template(text: str, start: int) -> int:
    depth, at = 0, start
    while at < len(text):
        if text.startswith("{{", at):
            depth, at = depth + 1, at + 2
        elif text.startswith("}}", at):
            depth, at = depth - 1, at + 2
            if depth == 0:
                return at
        else:
            at += 1
    raise ValueError(f"a template at {start} has no end")


def _without_templates(text: str, name: str) -> str:
    while (start := text.lower().find("{{" + name)) >= 0:
        text = text[:start] + text[_end_of_template(text, start):]
    return text


def _names(holder: str) -> list[str]:
    """The people after the dash of a cell: their pages' titles, or the plain text without a link."""
    linked = [re.sub(r"\s*\([^)]*\)$", "", title).replace("_", " ").strip() for title in _LINK.findall(holder)]
    if linked:
        return linked
    if "''vacant''" in holder.lower():
        return []
    plain = re.sub(r"[{}|\[\]']|small", " ", holder).strip()
    return [plain] if plain else []


def read_candidates(page: str) -> tuple[list[dict[str, str]], list[str]]:
    """Each named person with the state of the first cell, and every green cell that names nobody."""
    text = re.sub(r"<!--.*?-->|<ref[^>/]*/>|<ref.*?</ref>", "", page, flags=re.DOTALL)
    text = _without_templates(text[text.index(FIRST):text.index(END)], "efn")
    states = [(found.start(), found[1].strip()) for found in re.finditer(r"\{\{flag\|([^}|]+)", text)]
    people: dict[str, str] = {}
    empty, at = [], 0
    while (at := text.find("{{success", at)) >= 0:
        end = _end_of_template(text, at)
        line_end = text.find("\n", end)
        state = [name for start, name in states if start < at][-1]
        # The cell of Brunei closes its colour before the name, so the rest of the cell's line belongs to it.
        cell = text[at:line_end if line_end >= 0 else len(text)]
        parts = re.split(r"\s[–-]\s", cell, maxsplit=1)
        names = _names(parts[1]) if len(parts) == 2 else []
        for name in names:
            people.setdefault(name, state)
        if not names:
            empty.append(state)
        at = end
    return [{"name": name, "state": state} for name, state in people.items()], empty


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--revision", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    url = SOURCE.format(page=PAGE, revision=args.revision)
    raw = _fetch(f"{url}&action=raw")
    [record] = json.loads(_fetch(RECORD.format(revision=args.revision)))["query"]["pages"].values()
    candidates, empty = read_candidates(raw.decode("utf-8"))
    names = [row["name"] for row in candidates]
    payload = {"source": record["title"] + ", Wikipedia", "url": url, "revision": args.revision,
               "revision_utc": record["revisions"][0]["timestamp"],
               "retrieved_utc": datetime.now(UTC).isoformat(timespec="seconds"),
               "page_sha256": hashlib.sha256(raw).hexdigest(), "rule": RULE, "group_kind": KIND,
               "green_cells_without_a_person": empty, "names_sha256": names_sha256(names), "candidates": candidates}
    if args.out.exists():
        raise SystemExit(f"{args.out} exists; a list is written once")
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(names)} candidates; no person in the green cell of {empty}")


if __name__ == "__main__":
    main()
