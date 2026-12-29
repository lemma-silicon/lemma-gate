"""Which requirement does which assertion check, and what is known about it?

An assertion names its requirements in a comment, on its own lines or right above it:

    // @req:LOCK-1
    a_sticky: assert property (@(posedge clk) locked |=> locked);  // @req:LOCK-2, LOCK-3

``requirements`` in lemma.yaml lists what there is. So a requirement that no assertion names is seen
too. The matrix says one of four things about each of them:

    PROVEN    every assertion with this tag has an unbounded proof and a trigger that is reached
    BOUNDED   they hold up to formal.depth, and one of them has no unbounded proof
    UNKNOWN   one of them fails, is never triggered or was not checked, or all of them are
              suspected copies of the RTL, see distance.py
    MISSING   no assertion has this tag

It is the weakest assertion that counts. A tag is a claim of its author: that an assertion says what
the requirement says is for a person to judge, and no tool here does.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from .config import REQUIREMENT_ID, Config
from .formal import Workspace
from .lexer import Token, match_forward, tokenize
from .lowering import TRIGGER_PREFIX

PROVEN, BOUNDED, UNKNOWN, MISSING = "PROVEN", "BOUNDED", "UNKNOWN", "MISSING"
STATUSES = (PROVEN, BOUNDED, UNKNOWN, MISSING)
RULE = "requirements.weakest_assertion"
_COMMENT = re.compile(r'"(?:\\.|[^"\\\n])*"|//[^\n]*|/\*.*?\*/', re.DOTALL)
_TAG = re.compile(rf"@req:\s*({REQUIREMENT_ID}(?:\s*,\s*{REQUIREMENT_ID})*)")


@dataclass(frozen=True)
class Tag:
    id: str
    file: str
    line: int
    assertion: str  # its name in the record, or "" if the tag stands at no assertion


@dataclass(frozen=True)
class _Place:
    name: str
    start: int  # of the label, or of the macro that makes the assertion
    end: int


def tags(text: str, file: str, names: Iterable[str], renamed: dict[str, str]) -> list[Tag]:
    """Every tag of a file. ``names`` are its assertions, and ``renamed`` is {name: the label that
    stands in the text} for those with a label that was there before."""
    comments = [m for m in _COMMENT.finditer(text) if m[0][0] == "/" and _TAG.search(m[0])]
    if not comments:
        return []
    tokens = tokenize(text)
    places = _places(tokens, names, renamed)
    found = []
    for comment in comments:
        owner = _owner(comment.start(), comment.end(), text, tokens, places)
        for tag in _TAG.finditer(comment[0]):
            at = comment.start() + tag.start()
            for name in re.split(r"\s*,\s*", tag[1]):
                found.append(Tag(name.rstrip("."), file, text.count("\n", 0, at) + 1, owner))
    return found


def _places(tokens: list[Token], names: Iterable[str], renamed: dict[str, str]) -> list[_Place]:
    """Where each assertion stands: ``name: assert ...;`` or ```ASSERT(name, ...)``."""
    waiting: dict[str, list[str]] = {}
    for name in names:  # those that share a label come in the order of the text
        waiting.setdefault(renamed.get(name, name), []).append(name)
    found = []
    for k, token in enumerate(tokens[:-1]):
        if token.kind != "ident" or not waiting.get(token.text):
            continue
        if tokens[k + 1].text == ":":
            last, depth = k + 1, 0
            while last + 1 < len(tokens) and (depth or tokens[last].text != ";"):
                last += 1
                depth += (tokens[last].text in ("(", "begin")) - (tokens[last].text in (")", "end"))
            start = token.start
        elif k > 1 and tokens[k - 1].text == "(" and tokens[k - 2].kind == "directive":
            last, start = match_forward(tokens, k - 1), tokens[k - 2].start
        else:
            continue
        found.append(_Place(waiting[token.text].pop(0), start, tokens[last].end))
    return found


def _owner(
    start: int, end: int, text: str, tokens: list[Token], places: list[_Place]
) -> str:  # fmt: skip
    """The assertion that a comment belongs to: the one it stands in or behind, else the next."""
    for place in places:
        line_end = text.find("\n", place.end)
        if place.start <= start <= (line_end if line_end >= 0 else len(text)):
            return place.name
    following = next((t.start for t in tokens if t.start >= end), -1)
    return next((p.name for p in places if p.start == following), "")


def matrix(
    workspace: Workspace, texts: dict[str, str], golden: dict, copies: dict
) -> dict | None:  # fmt: skip
    """The requirement traceability matrix, or None if nothing names a requirement."""
    config, found = workspace.config, []
    known: dict[str, tuple[str, int]] = {}
    for file, lowered in workspace.lowered.items():
        names = [n for n in (*lowered.assertions, *lowered.live) if n not in workspace.not_built]
        again = {r.name: r.label for r in workspace.renames if r.file == file}
        known |= {n: (file, lowered.lines[n]) for n in names}
        if file in texts:
            found += tags(texts[file], file, names, again)
    if not config.requirements and not found:
        return None
    status = {name: _status(name, golden) for name in known}
    suspects = set(copies.get("not_graded", ()))
    wanted = _wanted(config, found)
    rows = [_row(entry, found, known, status, suspects) for entry in wanted]
    counts = {name: sum(r["status"] == name for r in rows) for name in STATUSES}
    listed = {entry["id"] for entry in wanted}
    return {
        "declared": bool(config.requirements),
        "requirements": rows,
        "counts": counts,
        "coverage": {"proven": counts[PROVEN], "of": len(rows)},
        "tags_without_requirement": [
            {"id": t.id, "file": t.file, "line": t.line} for t in found if t.id not in listed
        ],
        "tags_without_assertion": [
            {"id": t.id, "file": t.file, "line": t.line} for t in found if not t.assertion
        ],
        "untagged_assertions": sorted(set(known) - {t.assertion for t in found}),
    }


def _wanted(config: Config, found: list[Tag]) -> list[dict]:
    """The requirements of lemma.yaml, or those that the tags name if it lists none."""
    if config.requirements:
        file = config.name(config.path)
        return [{"id": r.id, "text": r.text, "file": file, "line": r.line, "ast_kind": "YamlNode"}
                for r in config.requirements]  # fmt: skip
    first: dict[str, Tag] = {}
    for tag in found:
        first.setdefault(tag.id, tag)
    return [{"id": t.id, "text": "", "file": t.file, "line": t.line, "ast_kind": "Comment"}
            for t in sorted(first.values(), key=lambda t: t.id)]  # fmt: skip


def _status(name: str, golden: dict) -> tuple[str, str]:
    """(status, why it is not more) of one assertion."""
    soundness, vacuity = golden["soundness"], golden["non_vacuity"]
    if any(f["assertion"] == name for f in soundness.get("failures", [])):
        return UNKNOWN, "it fails"
    if soundness["status"] == "NOT_RUN" or soundness.get("bmc") != "PASS":
        return UNKNOWN, "it was not checked to the end"
    if name not in soundness["assertions"]:
        return UNKNOWN, "it was not elaborated"
    if vacuity.get("covers", {}).get(TRIGGER_PREFIX + name) is False:
        return UNKNOWN, "its trigger is never reached"
    if name in soundness["unproven"]:
        return BOUNDED, "it has no unbounded proof"
    if soundness["prove"] != "PASS":
        return BOUNDED, "the proof of the suite did not succeed"
    return PROVEN, ""


def _row(
    entry: dict, found: list[Tag], known: dict[str, tuple[str, int]],
    status: dict[str, tuple[str, str]], suspects: set[str],
) -> dict:  # fmt: skip
    mine: dict[str, Tag] = {}
    for tag in found:
        if tag.id == entry["id"] and tag.assertion:
            mine.setdefault(tag.assertion, tag)
    counted = [name for name in mine if name not in suspects]
    worst = max((status[n][0] for n in counted), key=STATUSES.index, default=UNKNOWN)
    if not mine:
        worst, why = MISSING, "no assertion has this tag"
    elif not counted:
        why = f"only suspected copies of the RTL have this tag: {', '.join(sorted(mine))}"
    else:
        weak = [f"{n}: {status[n][1]}" for n in counted if status[n][0] == worst]
        why = "every assertion with this tag is proven" if worst == PROVEN else "; ".join(weak)
    return {
        **entry, "rule_id": RULE, "status": worst, "because": why,
        "assertions": [
            {
                "name": name, "file": known[name][0], "line": known[name][1],
                "ast_kind": "ConcurrentAssertion", "rule_id": f"@req:{entry['id']}",
                "status": status[name][0], "rtl_copy_suspect": name in suspects,
                "tag": {"file": tag.file, "line": tag.line, "ast_kind": "Comment"},
            }
            for name, tag in mine.items()
        ],
    }  # fmt: skip
