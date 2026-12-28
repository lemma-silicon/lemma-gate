"""The silent scratchpad: many drafts go in, and only those that survive every check come out.

The model writes ``candidates`` drafts for each requirement of the plan, in two answers that ask for
different things:

    protocol   what always holds on the interface: handshakes, stability, order, reset, data
    corner     what goes wrong first: limits, two events at once, locks, errors, bad inputs

A draft is one labelled assertion with a tag ``// @req:<id>``. All of them pass the same loop:

    syntax         slang elaborates it, and Verilator reads it too
    port_only      it needs nothing but the ports
    sound          the design has an unbounded proof of it
    exercised      its trigger is reached
    clause_audit   no clause of it is dead, see clauses.py
    distance       it repeats no part of the RTL, see distance.py
    subsumption    the other drafts for the same requirement do not imply it

Nothing about the loop is shown to anybody while it runs: the model gets no trace and no reason, and
the log has one line. What is left is the proposal of the first round. The evidence keeps how many
drafts each check took out, and hashes of the texts.

The clause audit is strict. It also takes out a good property of the specification if the design is
stricter than it has to be: data that is stable in any case needs no "while the other side waits".
Later rounds have no such rule, so the model can write it again when a fault survives.

That a draft was dropped is itself a fact about the design. It is less than what the model hears in
any later round, where it sees traces of the ports.
"""

from __future__ import annotations

import hashlib
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from lemma_gate import assurance, distance, engines, formal, ports
from lemma_gate.agent_api import PROPOSAL, AgentSession
from lemma_gate.lowering import TRIGGER_PREFIX
from lemma_gate.requirements import tags

from . import sva

TRACKS = ("protocol", "corner")
CHECKS = ("syntax", "port_only", "sound", "exercised", "clause_audit", "distance", "subsumption")
STUB = "lemma_ports_only.sv"  # the ports of the design without its body, in the last check
MOST_PASSES = 12  # over one track until it can be read, and over all drafts until they hold
_LINE = re.compile(rf"{re.escape(PROPOSAL)}:(\d+)")
_PORTS = ("seen from the ports only", "reaches into", "instantiates", "does not attach",
          "port list")  # fmt: skip


@dataclass
class Result:
    text: str  # the checker with the surviving drafts, or "" if there is none
    record: dict = field(default_factory=dict)
    open: list[str] = field(default_factory=list)  # requirements without a surviving draft


class Scratchpad:
    def __init__(self, session: AgentSession, wanted: list[str], jobs: int):
        self._session, self._wanted, self._jobs = session, wanted, jobs
        self._workspace = session.workspace
        self._dropped = dict.fromkeys(CHECKS, 0)
        # Questions without an answer. Their drafts stay, and the evidence says how many there are.
        self._not_decided = {"clauses": 0, "implications": 0}

    def distil(self, answers: dict[str, str]) -> Result:
        """``answers`` is {track: the checker that the model wrote for it}."""
        written = {track: _assertions(text) for track, text in answers.items()}
        owners = {
            name: requirement
            for text in answers.values()
            for name, requirement in _tagged(text).items()
        }
        self._count = sum(map(len, written.values()))
        texts, taken = [], set()
        for text in answers.values():
            text = sva.remove(text, sva.labels(text) & taken)  # a label can be used once
            text = self._readable(text)
            taken |= sva.labels(text)
            texts.append(text)
        text = self._together([t for t in texts if _assertions(t)])
        for check in (self._holding, self._audited, self._own_words, self._needed):
            if not _assertions(text):
                break
            text = check(text, owners)
        left = _assertions(text)
        text = text if left else ""
        rows = []
        for name in self._wanted:
            mine = {a for some in written.values() for a in some if owners.get(a) == name}
            rows.append({"id": name, "drafts": len(mine), "survived": len(mine & left)})
        stages, count = [], self._count
        for name in CHECKS:
            stages.append({"check": name, "drafts": count, "dropped": self._dropped[name]})
            count -= self._dropped[name]
        record = {
            "drafts": {track: len(names) for track, names in written.items()},
            "survived": len(left), "checks": stages, "requirements": rows,
            "not_decided": self._not_decided,
            "drafts_sha256": {track: _sha(t) for track, t in answers.items()},
            "survivors_sha256": _sha(text),
        }  # fmt: skip
        return Result(text, record, [r["id"] for r in rows if not r["survived"]])

    def _drop(self, text: str, names: set[str], check: str) -> str:
        self._dropped[check] += len(names & _assertions(text))
        return sva.remove(text, names)

    # -------------------------------------------------------------------- One answer

    def _readable(self, text: str) -> str:
        """The answer without the drafts that a front end rejects, or that look inside the design.
        A problem outside of every draft is one of the whole checker, and takes all of them."""
        for _ in range(MOST_PASSES):
            if not _assertions(text):
                return ""
            answer = self._session.propose_sva(text)
            problems = answer["problems"]
            if not problems:
                return text
            where = _spans(text)
            for check in ("port_only", "syntax"):
                bad = set()
                for problem in problems:
                    if (check == "port_only") != any(mark in problem for mark in _PORTS):
                        continue
                    lines = [int(n) for n in _LINE.findall(problem)]
                    hit = {name for name, (first, last) in where.items()
                           if any(first <= n <= last for n in lines)}  # fmt: skip
                    bad |= hit or set(where)
                text = self._drop(text, bad, check)
        self._drop(text, _assertions(text), "syntax")
        return ""

    def _together(self, texts: list[str]) -> str:
        """Both answers in one file. If they do not fit together, for example because they use one
        name for two modules, the first one stays."""
        text = "\n".join(texts)
        if len(texts) < 2 or self._session.propose_sva(text)["accepted"]:
            return text
        self._drop(texts[1], _assertions(texts[1]), "syntax")
        return texts[0]

    # -------------------------------------------------------------------- All drafts

    def _holding(self, text: str, _: dict[str, str]) -> str:
        """The drafts that are proven and triggered."""
        for _ in range(MOST_PASSES):
            if not _assertions(text) or not self._session.propose_sva(text)["accepted"]:
                break
            golden = self._session.prove_proposal()
            soundness, vacuity = golden["soundness"], golden["non_vacuity"]
            if soundness["status"] == vacuity["status"] == "PASS":
                return text
            own = sva.labels(text)
            failed = {f["assertion"] for f in soundness["failures"] + self._workspace.refuted}
            wrong = (failed | set(soundness["unproven"])) & own
            dead = {n.removeprefix(TRIGGER_PREFIX) for n, seen in vacuity["covers"].items()
                    if not seen} & own - wrong  # fmt: skip
            if not wrong | dead:
                if soundness["status"] == "PASS" and not vacuity["covers"]:
                    return text  # nothing has a trigger, so there is nothing to reach
                break
            text = self._drop(self._drop(text, wrong, "sound"), dead, "exercised")
        self._drop(text, _assertions(text), "sound")
        return ""

    def _audited(self, text: str, _: dict[str, str]) -> str:
        """A draft that would hold without one of its clauses asks for less than it could."""
        dead, self._not_decided["clauses"] = assurance.with_dead_clause(
            self._workspace, PROPOSAL, self._jobs
        )
        return self._drop(text, dead, "clause_audit")

    def _own_words(self, text: str, _: dict[str, str]) -> str:
        copies = set(distance.check(self._workspace)["not_graded"])
        return self._drop(text, copies, "distance")

    def _needed(self, text: str, owners: dict[str, str]) -> str:
        """The drafts that say something which the others for the same requirement leave open.

        This is asked with outputs that can do anything, so that the design has no part in it: on
        the design every one of them holds. The later one of two equal drafts goes.
        """
        groups: dict[str, list[str]] = {}
        for name in sorted(_assertions(text), key=lambda n: _spans(text)[n]):
            if name in owners:
                groups.setdefault(owners[name], []).append(name)
        self._session.propose_sva(text)
        stub = ports.write_stub(self._workspace.config, self._workspace.path)

        def implied(item: tuple[int, list[str]]) -> set[str]:
            number, names = item
            kept = list(names)
            for name in reversed(names):
                others = [n for n in kept if n != name]
                if others and self._follows(f"implied/{number}_{name}", stub, others, name):
                    kept = others
            return set(names) - set(kept)

        with ThreadPoolExecutor(self._jobs) as pool:
            found = pool.map(implied, enumerate(groups.values()))
            return self._drop(text, set().union(*found), "subsumption")

    def _follows(self, job: str, stub: str, given: list[str], name: str) -> bool:
        """Is this draft proven from the others, whatever the outputs do?"""
        workspace, config = self._workspace, self._workspace.config
        words = [*workspace.reader(), "--top", config.top, *ports.arguments(config)]
        sources = [*ports.packages(config), STUB, PROPOSAL, *workspace.environment]
        script = [
            *" ".join([*words, *sources]).split("; "), f"hierarchy -top {config.top}",
            # Free outputs come first. Otherwise "prep" takes an output without a driver for a
            # value that nobody cares about, and folds whole assertions away.
            "proc -noopt", "setundef -undriven -anyseq", f"prep -top {config.top}",
            *formal.only([*given, name]),
            f"chformal -assert2assume */t:$check {formal.select([name])} %d",
            "techmap t:$shiftx", "setundef -anyseq",
        ]  # fmt: skip
        headers = [config.name(p) for p in config.headers]
        files = {n: f"src/{n}" for n in [*sources, *headers]} | {STUB: f"src/{stub}"}
        workspace.write_sections(job, {
            "options": ["mode prove", f"timeout {config.assurance.timeout}"],
            "engines": [engines.budgeted("abc pdr", config.effort)],
            "script": script,
            "files": [f"{name} {path}" for name, path in files.items()],
        })  # fmt: skip
        status = engines.run(job, workspace.path).status
        self._not_decided["implications"] += status not in ("PASS", "FAIL")
        return status == "PASS"


def _assertions(text: str) -> set[str]:
    return {name for name, kind in sva.kinds(text).items() if kind == "assert"}


def _spans(text: str) -> dict[str, tuple[int, int]]:
    """{assertion: (first line, last line)}."""
    return {
        name: (text.count("\n", 0, start) + 1, text.count("\n", 0, end) + 1)
        for name, (start, end) in sva.statements(text).items()
        if name in _assertions(text)
    }


def _tagged(text: str) -> dict[str, str]:
    """{assertion: the first requirement that it names}."""
    try:
        found = tags(text, PROPOSAL, sorted(_assertions(text)), {})
    except ValueError:  # it cannot be read, and the first check says so
        return {}
    owners: dict[str, str] = {}
    for tag in found:
        if tag.assertion:
            owners.setdefault(tag.assertion, tag.id)
    return owners


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()
