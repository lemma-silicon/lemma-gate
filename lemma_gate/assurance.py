"""The audit of the assertions that pass: ``assurance: {enabled: true}`` in lemma.yaml.

A kill rate says what a suite misses. It does not say which of its assertions are worth their
place. An assertion can be proven, triggered and still ask for little. This stage asks four
questions about each proven assertion, and a solver answers each of them:

- **Clauses.** Does the property still hold if one of its clauses is taken away in the direction
  that makes it stronger? Then the clause is dead, and the stronger property is written into
  the record. See clauses.py. For each one, the record also says which of the surviving faults it
  would catch.
- **Assumptions.** Each ``assume`` is taken out once. What can be reached now, and could not
  before, was hidden by it. What fails now rests on it.
- **Reset.** Is the trigger ever true outside of reset?
- **Kills.** Which faults does the assertion notice? The first run stops at the first assertion
  that fails, so here every killed fault is run again until all assertions have an answer.
  One that notices none of them is named.

The result is ``assertion_assurance_record`` in the attestation. It changes the verdict only if
``assurance.fail_on`` names a kind of finding.
"""

from __future__ import annotations

from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

from . import clauses, engines, formal, lowering, ports, scaling
from .clauses import Variant
from .config import DEAD_CLAUSE, OVER_CONSTRAINT, ZERO_KILL, Config, Reset
from .mutate import Mutant
from .tools import SbyResult, ToolError, proven_outputs, run_sby
from .verdicts import EFFORT, ESCAPE, KILLS, REAL

SCHEMA = "lemma-gate/assertion-assurance/v1"
RECORD = "assertion_assurance_record"
DEAD, NEEDED, UNDECIDED = "DEAD", "NEEDED", "UNDECIDED"
LIVE, PROBE = "lemma_live_", "lemma_probe"
Graded = tuple[str, Mutant, str, int]  # split, mutant, class, cycles that show the kill
MOST_INPUT_BITS = 512  # of all inputs together, for which each bit is looked at
LIMITS = [
    "A dead clause is one without which an unbounded proof still succeeds. A clause that is needed "
    "has a counterexample.",
    "What can be reached, what rests on an assumption and what an assertion notices is checked up "
    "to formal.depth steps. A case that happens only later counts as one that does not happen.",
    "An assertion in an RTL file in which no fault is planted belongs to a library cell. It runs "
    "and can notice a fault, and it is not audited.",
    "An assertion without a kill notices none of the faults that were graded. Another fault may "
    "still break it.",
]


def audit(workspace: formal.Workspace, split_of: dict[str, Graded], jobs: int) -> dict:
    """The record. ``split_of`` is {mutant id: Graded}, empty if none was graded."""
    folder = workspace.path / "assurance"
    base = {name: _bare(workspace, text) for name, text in _texts(workspace).items()}
    resets = frozenset(r.signal for r in workspace.config.resets)
    found = [
        v for name, text in base.items() if name not in library(workspace)
        for v in clauses.variants(text, name, resets)
    ]  # fmt: skip
    # Without a trigger every clause looks dead. That the trigger is missing says it all.
    idle = _never_triggered(workspace)
    found = [v for v in found if v.assertion not in idle]
    usable = [v for v in found if _lowers(v)]
    chosen = clauses.choose(usable, workspace.config.assurance.max_clauses)
    asked = [v for v in chosen if not v.cover]

    verdicts, copy = _clauses(workspace, folder / "clauses", asked, jobs)
    reach = _Reach(workspace, folder, base, chosen, jobs)
    verdicts |= reach.cases()
    killed = {i: (m, deep) for i, (_, m, kind, deep) in split_of.items() if kind in KILLS}
    survived = {i: m for i, (_, m, kind, _) in split_of.items() if kind in (REAL, ESCAPE, EFFORT)}
    kills, complete = _kill_matrix(workspace, killed, jobs)
    dead = [v for v in asked if verdicts.get(v.name) == DEAD]
    catches = _would_catch(copy, dead, survived, jobs)
    assumptions = reach.assumptions()
    record = {
        "schema": SCHEMA,
        "depth": workspace.config.formal.depth,
        "assertions": _assertions(workspace, chosen, verdicts, reach, kills, split_of),
        "clauses": {
            "found": len(found),
            "checked": len(chosen),
            "not_checked": len(found) - len(chosen),
            "dead": [_shown(v, catches.get(v.name, [])) for v in chosen
                     if verdicts.get(v.name) == DEAD],
            "undecided": [_shown(v, []) for v in chosen if verdicts.get(v.name) == UNDECIDED],
        },
        "assumptions": assumptions,
        "environment": reach.environment(),
        "kill_matrix": {"faults": len(killed), "complete": complete},
        "limits": LIMITS,
    }  # fmt: skip
    record["findings"] = _findings(record, bool(split_of))
    record["status"] = _status(record, workspace.config)
    return record


def with_dead_clause(workspace: formal.Workspace, file: str, jobs: int) -> tuple[set[str], int]:
    """(the assertions of one file that still hold if one of their clauses is taken away, the number
    of clauses for which that is not known)."""
    resets = frozenset(r.signal for r in workspace.config.resets)
    found = clauses.variants(_bare(workspace, workspace.sva[file]), file, resets)
    usable = [v for v in found if not v.cover and _lowers(v)]
    chosen = clauses.choose(usable, workspace.config.assurance.max_clauses)
    verdicts, _ = _clauses(workspace, workspace.path / "clauses", chosen, jobs)
    known = [v for v in chosen if verdicts.get(v.name) in (DEAD, NEEDED)]
    dead = {v.assertion for v in known if verdicts[v.name] == DEAD}
    return dead, len(usable) - len(known)


def library(workspace: formal.Workspace) -> set[str]:
    """The RTL files with assertions in which no fault is planted: cells that the design uses.

    Their assertions run and can notice a fault. They are not audited, because such a cell is
    written for any use, and here it only sees what this design gives it.
    """
    return set(workspace.inline) - {workspace.config.name(p) for p in workspace.config.mutated}


def _never_triggered(workspace: formal.Workspace) -> set[str]:
    known = workspace.config.formal.known_unreached
    return {n.removeprefix(lowering.TRIGGER_PREFIX) for n in known}


def _status(record: dict, config: Config) -> str:
    kinds = {f["kind"] for f in record["findings"]}
    if kinds & set(config.assurance.fail_on):
        return "FAIL"
    if kinds:
        return "REVIEW"
    open_ = record["clauses"]["undecided"] or not record["kill_matrix"]["complete"]
    return "INCOMPLETE" if open_ or not record["environment"]["checked"] else "PASS"


def _shown(variant: Variant, catches: list[str]) -> dict:
    return {
        "assertion": variant.assertion,
        "file": variant.file,
        "line": variant.line,
        "kind": variant.kind,
        "clause": variant.clause,
        "meaning": variant.meaning,
        "stronger": "" if variant.cover else variant.text,
        "would_catch": catches,
    }


def _lowers(variant: Variant) -> bool:
    """A few variants leave what the engine can read, for example an empty trigger."""
    kind = "cover" if variant.cover else "assert"
    try:
        lowering.lower(f"module m; x: {kind} property ({variant.text}); endmodule")
    except lowering.UnsupportedSVA:
        return False
    return True


# ---------------------------------------------------------------------------- Clauses


def _texts(workspace: formal.Workspace) -> dict[str, str]:
    """{file: text} of everything that holds assertions."""
    return workspace.sva | workspace.inline


def _bare(workspace: formal.Workspace, text: str, more: Iterable[str] = ()) -> str:
    """The text without what the run does not check: it may be more than the engine can read."""
    out = {*workspace.config.suite.set_aside, *workspace.not_built, *more}
    return lowering.without_statements(text, out)


def _copy(workspace: formal.Workspace, path: Path, edit: formal.Edit) -> formal.Workspace:
    """A workspace of its own with the same design and other assertions."""
    config = workspace.config
    suite = replace(config.suite, set_aside=())  # they are gone from the text already
    copy = formal.Workspace(replace(config, suite=suite), path, edit)
    for name, text in workspace.sva.items():
        if name not in copy.sva and name not in copy.inline:  # the proposal of an agent
            copy.add_sva(name, edit(name, text))
    return copy


def _clauses(
    workspace: formal.Workspace, path: Path, asked: list[Variant], jobs: int
) -> tuple[dict[str, str], formal.Workspace]:
    """({variant: verdict}, the workspace in which the variants stand)."""

    def edit(name: str, text: str) -> str:
        return clauses.with_variants(_bare(workspace, text), name, asked)

    copy = _copy(workspace, path, edit)
    open_ = {v.name for v in asked}
    if not open_:
        return {}, copy
    settings, limit = workspace.config.formal, workspace.config.assurance.timeout
    engine, ask = settings.prove_engine, run_sby
    if workspace.config.mutation.certified:
        engine, ask = engines.budgeted(engine, workspace.config.effort), engines.run
    verdicts: dict[str, str] = {}

    def prove(job: str, some: Iterable[str], seconds: int) -> None:
        some = set(some)
        copy.write_job(job, "prove", engine, extra=formal.only(some),
                       timeout=seconds, traces=False)  # fmt: skip
        result = ask(job, copy.path)
        proven = some if result.status == "PASS" else proven_outputs(copy.path / job) & some
        verdicts.update(dict.fromkeys(proven, DEAD))
        # A run about one property that fails has seen it fail, also if there is no trace.
        false = some if result.status == "FAIL" and len(some) == 1 else _failed(result) & some
        verdicts.update(dict.fromkeys(false, NEEDED))

    copy.write_job("bounded", "bmc", formal.keep_going(settings.bmc_engine),
                   extra=formal.only(open_), timeout=limit, traces=False)  # fmt: skip
    verdicts.update(dict.fromkeys(_failed(run_sby("bounded", copy.path)) & open_, NEEDED))
    left = open_ - set(verdicts)
    if left:
        prove("unbounded", left, limit)
    left = sorted(open_ - set(verdicts))
    with ThreadPoolExecutor(jobs) as pool:
        each = formal.first_limit(limit)
        list(pool.map(lambda k: prove(f"alone_{k}", [left[k]], each), range(len(left))))
    verdicts.update({name: UNDECIDED for name in open_ - set(verdicts)})
    return verdicts, copy


def _failed(result: SbyResult) -> set[str]:
    return {f.assertion for f in result.failures}


def _would_catch(
    copy: formal.Workspace, dead: list[Variant], survived: dict[str, Mutant], jobs: int
) -> dict[str, list[str]]:
    """{variant: the surviving faults that this stronger property notices}."""
    names = {v.name for v in dead}
    if not names or not survived:
        return {}
    config = copy.config

    def one(mutant: Mutant) -> set[str]:
        copy.stage_mutant(mutant)
        job = f"mutants/{mutant.id}"
        copy.write_job(job, "bmc", formal.keep_going(config.formal.bmc_engine), mutant,
                       extra=formal.only(names), traces=False)  # fmt: skip
        return _failed(run_sby(job, copy.path)) & names

    with ThreadPoolExecutor(jobs) as pool:
        found = dict(zip(survived, pool.map(one, survived.values()), strict=True))
    return {name: sorted(i for i, kills in found.items() if name in kills) for name in names}


# ------------------------------------------------------------------------------ Kills


def _kill_matrix(
    workspace: formal.Workspace, killed: dict[str, tuple[Mutant, int]], jobs: int
) -> tuple[dict[str, set[str]], bool]:
    """({mutant: every assertion that it breaks}, whether all runs came to an end). A kill that
    needs more than formal.depth cycles is searched as deep as it was found."""
    engine = formal.keep_going(workspace.config.formal.bmc_engine)
    every = "--keep-going" in engine
    extra = formal.SLICE if workspace.config.mutation.cone_slicing else []

    def one(graded: tuple[Mutant, int]) -> tuple[set[str], bool]:
        mutant, deep = graded
        job = f"matrix/{mutant.id}"
        workspace.stage_mutant(mutant)
        depth = deep if deep > workspace.config.formal.depth else 0
        workspace.write_job(job, "bmc", engine, mutant, extra, traces=False, depth=depth)
        result = run_sby(job, workspace.path)
        workspace.drop_models(job)
        broken = _failed(result) & workspace.expected_assertions
        return broken, result.status == "FAIL" and every

    with ThreadPoolExecutor(jobs) as pool:
        found = dict(zip(killed, pool.map(one, killed.values()), strict=True))
    return {i: names for i, (names, _) in found.items()}, all(done for _, done in found.values())


def _assertions(
    workspace: formal.Workspace,
    chosen: list[Variant],
    verdicts: dict[str, str],
    reach: _Reach,
    kills: dict[str, set[str]],
    split_of: dict[str, Graded],
) -> list[dict]:
    rows = []
    for file, lowered in workspace.lowered.items():
        for name in lowered.assertions:
            if name in workspace.not_built:
                continue
            mine = [i for i, names in kills.items() if name in names]
            own = [v for v in chosen if (v.file, v.assertion) == (file, name)]
            row = {
                "name": name,
                "file": file,
                "line": lowered.lines[name],
                "clauses_checked": len(own),
                "clauses_dead": sum(verdicts.get(v.name) == DEAD for v in own),
                "trigger": reach.trigger(name),
            }
            if split_of:
                row["kills"] = {
                    split: sorted(i for i in mine if split_of[i][0] == split)
                    for split in ("tuning", "held_out")
                }
                row["only_killer_of"] = sorted(i for i in mine if kills[i] == {name})
                if file not in library(workspace):
                    row["zero_kill"] = not mine
            if file in library(workspace):
                row["library"] = True
            rows.append(row)
    return rows


# ---------------------------------------------------------------- What can be reached


class _Reach:
    """Which triggers, cases and input values can happen, with and without each assumption."""

    def __init__(
        self,
        workspace: formal.Workspace,
        folder: Path,
        base: dict[str, str],
        chosen: list[Variant],
        jobs: int,
    ):
        self._workspace, self._folder, self._jobs = workspace, folder, jobs
        self._config = workspace.config
        self._cases = {v.name: v for v in chosen if v.cover}
        self._live = self._live_covers(base)
        self._names = [
            (file, name, lowered.lines[name])
            for file, lowered in workspace.lowered.items()
            for name in lowered.assumptions
        ]
        self._probe, self._inputs, self.left_out = "", {}, []
        if self._names:
            self._probe, self._inputs, self.left_out = _probe(self._config, workspace.path / "src")
        self._reached = self._covers("reach", ())
        self._hidden = {n for n, reached in (self._reached or {}).items() if not reached}

    # ------------------------------------------------------------------- The question

    def _covers(self, job: str, without: Iterable[str], names: Iterable[str] = ()) -> dict | None:
        """{cover: reached} without these assumptions, or None if the job did not end."""
        copy = self._staged(job, without)
        copy.write_job("cover", "cover", self._config.formal.cover_engine,
                       extra=formal.only_covers(names) if names else (),
                       timeout=self._config.assurance.timeout, traces=False)  # fmt: skip
        result = run_sby("cover", copy.path)
        return result.covers if result.status in ("PASS", "FAIL") else None

    def _staged(self, job: str, without: Iterable[str]) -> formal.Workspace:
        without = set(without)

        def edit(name: str, text: str) -> str:
            text = clauses.with_variants(
                _bare(self._workspace, text, without), name, list(self._cases.values())
            )
            return self._with_live(text)

        copy = _copy(self._workspace, self._folder / job, edit)
        if self._probe:
            (copy.path / "src" / f"{PROBE}.sv").write_text(self._probe, encoding="utf-8")
            copy.environment.append(f"{PROBE}.sv")
        return copy

    def _live_covers(self, base: dict[str, str]) -> dict[str, tuple[str, int, str]]:
        """{assertion: (file, line, cover)} for each trigger that may be true in reset only.

        If the disable condition names a reset, the cover of the trigger answers this already. If
        the trigger names one, the assertion is about reset, and this is what it is for.
        """
        resets = {r.signal for r in self._config.resets}
        active = " || ".join(_active(self._config.top, r) for r in self._config.resets)
        found = {}
        for file, text in base.items():
            for item in lowering.parsed(text, file)[1]:
                arrow = next(
                    (k for k, t in enumerate(item.content) if t.text in ("|->", "|=>")), None
                )
                left = item.content[:arrow] if arrow is not None else []
                named = {t.text for t in (*item.off, *left)} & resets
                if item.directive != "assert" or arrow is None or named or not resets:
                    continue
                words = " ".join(t.text for t in item.content[:arrow])
                off = " ".join(t.text for t in item.off)
                iff = f"({off}) || {active}" if off else active
                cover = (f" {LIVE}{item.label}: cover property (@({item.clock}) "
                         f"disable iff ({iff}) {words});")  # fmt: skip
                if _reads(cover):
                    found[item.label] = (file, item.line, cover)
        return found

    def _with_live(self, text: str) -> str:
        if not self._live:
            return text
        text, statements = lowering.parsed(text)
        out, copied = [], 0
        for item in statements:
            if item.directive == "assert" and item.label in self._live:
                out += [text[copied : item.stop], self._live[item.label][2]]
                copied = item.stop
        return "".join([*out, text[copied:]])

    # -------------------------------------------------------------------- The answers

    def cases(self) -> dict[str, str]:
        """{variant: verdict} of each case of a trigger."""
        if self._reached is None:
            return dict.fromkeys(self._cases, UNDECIDED)
        return {n: DEAD if n in self._hidden else NEEDED for n in self._cases}

    def trigger(self, name: str) -> str:
        """Where the trigger of an assertion was seen."""
        trigger = lowering.TRIGGER_PREFIX + name
        if trigger not in self._workspace.triggers:
            return "always"  # no implication: the property is checked in every cycle
        if self._reached is None:
            return "unknown"
        if trigger in self._hidden:
            return "never"
        return "in reset only" if LIVE + name in self._hidden else "reached"

    def assumptions(self) -> list[dict]:
        """What each assumption hides, and which assertions rest on it."""
        if not self._names or self._reached is None:
            return []
        names = [name for _, name, _ in self._names]

        def one(name: str) -> tuple[set[str], list[str] | None]:
            freed: set[str] = set()
            if self._hidden:
                covers = self._covers(f"without_{name}", [name], self._hidden) or {}
                freed = {n for n, reached in covers.items() if reached}
            copy = self._staged(f"resting_{name}", [name])
            expected = self._workspace.expected_assertions
            copy.write_job(
                "bounded", "bmc", formal.keep_going(self._config.formal.bmc_engine),
                extra=formal.only(expected), timeout=self._config.assurance.timeout, traces=False,
            )  # fmt: skip
            result = run_sby("bounded", copy.path)
            ended = result.status in ("PASS", "FAIL")
            return freed, sorted(_failed(result) & expected) if ended else None

        with ThreadPoolExecutor(self._jobs) as pool:
            answers = list(pool.map(one, names))
        rows = []
        for (file, name, line), (freed, resting) in zip(self._names, answers, strict=True):
            rows.append({"name": name, "file": file, "line": line, "needed_by": resting,
                         **self._sorted(freed)})  # fmt: skip
        self._together = self._hidden_by_several(names, answers)
        return rows

    def _hidden_by_several(self, names: list[str], answers: list[tuple]) -> dict:
        """What only comes into reach if more than one assumption is taken out."""
        alone = set().union(*(freed for freed, _ in answers))
        left = self._hidden - alone
        if not left or len(names) < 2:
            return self._sorted(set())
        covers = self._covers("without_any", names, left) or {}
        return self._sorted({n for n, reached in covers.items() if reached})

    def _sorted(self, freed: set[str]) -> dict:
        """The names of covers as a reader knows them, and the values of inputs."""
        triggers, cases = [], []
        for name in sorted(freed):
            if name.startswith(lowering.TRIGGER_PREFIX):
                triggers.append(f"trigger of {name.removeprefix(lowering.TRIGGER_PREFIX)}")
            elif name in self._cases:
                variant = self._cases[name]
                cases.append(f"case {variant.clause} of {variant.assertion}")
            elif not name.startswith((LIVE, "lemma_in_")):
                triggers.append(f"cover {name}")
        return {"hides": [*triggers, *cases], "fixes_inputs": self._values(freed)}

    def _values(self, covers: set[str]) -> dict[str, str]:
        """{input: "bits 31:4 are always 0"} for the covers of input values in the set."""
        shown: dict[str, list[str]] = {}
        for name, (port, bit, value) in self._inputs.items():
            if name in covers:
                shown.setdefault(port, []).append(f"{bit}:{value}")
        return {port: _in_words(parts) for port, parts in sorted(shown.items())}

    def environment(self) -> dict:
        """What holds with all assumptions in place."""
        checked = self._reached is not None
        several = getattr(self, "_together", {"hides": [], "fixes_inputs": {}})
        return {
            "checked": checked,
            "hidden_by_several_assumptions": several,
            "inputs_not_looked_at": self.left_out,
        }


def _active(top: str, reset: Reset) -> str:
    return f"{'!' * (reset.active == 'low')}{top}.{reset.signal}"


def _reads(cover: str) -> bool:
    try:
        lowering.lower(f"module m;{cover} endmodule")
    except lowering.UnsupportedSVA:
        return False
    return True


def _in_words(parts: list[str]) -> str:
    """["31:1", "30:1", "3:0", "t:"] -> "bits 31:30 are never 1; bit 3 is never 0"."""
    said = []
    for value in "10":
        bits = sorted((int(p.split(":")[0]) for p in parts if p.endswith(f":{value}")),
                      reverse=True)  # fmt: skip
        ranges: list[list[int]] = []
        for bit in bits:
            if ranges and ranges[-1][1] == bit + 1:
                ranges[-1][1] = bit
            else:
                ranges.append([bit, bit])
        if ranges:
            words = ", ".join(f"{a}:{b}" if a != b else f"{a}" for a, b in ranges)
            many = len(bits) > 1
            said.append(f"bit{'s' * many} {words} {'are' if many else 'is'} never {value}")
    return "; ".join(said)


def _probe(config: Config, source: Path) -> tuple[str, dict[str, tuple[str, int, int]], list[str]]:
    """(module, {cover: (input, bit, value)}, inputs that are left out)

    The module is bound to the design and asks for each value of each input bit out of reset.
    Assumptions that contradict each other are no question here: BMC stops at them.
    """
    from . import onboard  # it needs formal.py, which needs this package

    skipped = {*config.clocks, *(r.signal for r in config.resets)}
    try:
        netlist = scaling.ports_of(config, source)
        listed = onboard.port_list(onboard.read(ports.top_source(config)), config.top)[2]
    except (ToolError, onboard.OnboardError):
        return "", {}, []
    flat = {p.name for p in listed if not p.unpacked}
    asked: dict[str, tuple[str, int, int]] = {}
    head, body, links, left_out, budget = [], [], [], [], MOST_INPUT_BITS
    for number, (name, port) in enumerate(netlist.items()):
        width = len(port["bits"])
        if port["direction"] != "input" or name in skipped:
            continue
        if name not in flat or width > budget:
            left_out.append(name)
            continue
        budget -= width
        head.append(f"input logic [{width - 1}:0] p{number}")
        links.append(f".p{number}({name})")
        for bit in range(width):
            for value in (0, 1):
                for turn, clock in enumerate(config.clocks):
                    cover = f"lemma_in_{number}_{bit}_{value}_{turn}"
                    asked[cover] = (name, bit, value)
                    body.append(f"  {cover}: cover property (@(posedge {clock}) running && "
                                f"p{number}[{bit}] == 1'b{value});")  # fmt: skip
    names = [*config.clocks, *(r.signal for r in config.resets)]
    active = " || ".join(f"{'!' * (r.active == 'low')}{r.signal}" for r in config.resets)
    head = [f"input logic {n}" for n in names] + head
    text = f"""// Generated by lemma-gate for the audit of the assumptions.
module {PROBE} (
  {("," + chr(10) + "  ").join(head)}
);
  logic running;
  assign running = !({active or "1'b0"});
{chr(10).join(body)}
endmodule
bind {config.top} {PROBE} u_{PROBE} (
  {", ".join([*(f".{n}({n})" for n in names), *links])});
"""
    return text, asked, left_out


# --------------------------------------------------------------------------- Findings


def _findings(record: dict, graded: bool) -> list[dict]:
    """What a person should look at, most telling first."""
    found = []

    def add(kind: str, name: str, file: str, line: int, text: str) -> None:
        found.append({"kind": kind, "name": name, "file": file, "line": line, "text": text})

    count = record["kill_matrix"]["faults"]
    for row in record["assertions"]:
        if row.get("library"):
            continue
        if graded and row["zero_kill"]:
            add(ZERO_KILL, row["name"], row["file"], row["line"],
                f"notices none of the {count} faults that the suite kills")  # fmt: skip
        if row["trigger"] == "never":
            add("never_triggered", row["name"], row["file"], row["line"],
                f"its trigger is not reached in {record['depth']} steps, so nothing shows that it "
                "can fail")  # fmt: skip
        if row["trigger"] == "in reset only":
            add("reset_only", row["name"], row["file"], row["line"],
                "its trigger is true in reset only, so it says nothing about later")  # fmt: skip
    for row in record["clauses"]["dead"]:
        more = len(row["would_catch"])
        extra = f"; the stronger property would catch {more} of the survivors" if more else ""
        add(DEAD_CLAUSE, row["assertion"], row["file"], row["line"], row["meaning"] + extra)
    for row in record["assumptions"]:
        said = [f"{port}: {words}" for port, words in row["fixes_inputs"].items()]
        if row["hides"]:
            said.insert(0, f"makes unreachable: {', '.join(row['hides'])}")
        if said:
            add(OVER_CONSTRAINT, row["name"], row["file"], row["line"], "; ".join(said))
    return found
