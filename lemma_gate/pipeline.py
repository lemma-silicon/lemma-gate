"""The gate: every check in order, one verdict, one attestation."""

from __future__ import annotations

import tempfile
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from fractions import Fraction
from pathlib import Path

from . import (
    answers,
    assurance,
    ast_mutate,
    dataflow,
    distance,
    engines,
    equivalence,
    export,
    formal,
    lint,
    liveness,
    multiclock,
    mutate,
    portability,
    ports,
    prepass,
    report,
    requirements,
    salt,
    scaling,
    shares,
    subsumption,
    suite,
    tools,
    verdicts,
    witness,
)  # fmt: skip
from .config import Config, ConfigError, Mutation, hold_out
from .lowering import UnsupportedSVA
from .meter import METER
from .thresholds import is_census, meets, shortfalls
from .verdicts import denominator  # noqa: F401

NOT_RUN = {"status": "NOT_RUN"}
_NO_LINT = {"command": "", "exit_code": None, "messages": []}


@dataclass(frozen=True)
class Bank:
    """The two mutant sets of one design, fixed before any assertion is graded."""

    tuning: list[mutate.Mutant]
    held_out: list[mutate.Mutant]
    stillborn: list[mutate.Mutant]
    inactive: list[mutate.Mutant]
    twins: list[mutate.Mutant]
    generated: int
    salted: bool  # the salt itself is not kept
    sampling: dict = field(default_factory=dict)  # with stratified sampling only
    coi: dict = field(default_factory=dict)  # with coi_targets only
    strict: dict = field(default_factory=dict)  # with strict_coverage_classes only
    population: dict = field(default_factory=dict)  # with the method "certified" only
    generator: dict = field(default_factory=dict)  # the same: what made the mutants
    # With sequential sampling only: both sets in the order in which they are graded. Nothing of
    # them was elaborated yet, and ``tuning`` and ``held_out`` are empty until it was.
    queues: dict[str, list[mutate.Mutant]] = field(default_factory=dict)

    def sizes(self) -> dict[str, dict[str, int]]:
        """{split: {fault class: number of mutants}}."""
        return {
            name: dict(sorted(Counter(m.fault_class for m in split).items()))
            for name, split in (("tuning", self.tuning), ("held_out", self.held_out))
        }

    @property
    def commitments(self) -> dict[str, str]:
        """With sequential sampling, how many will be graded is not known before. So the hash is
        that of the whole queue."""
        return {
            f"{name}_sha256": mutate.bank_sha256(self.queues.get(name, getattr(self, name)))
            for name in ("tuning", "held_out")
        }


def grade_nothing(prover: equivalence.Prover, mutants: list[mutate.Mutant], jobs: int) -> dict:
    """The score of a suite without assertions: no mutant is killed, and each gets a class."""
    rows = [{"id": m.id, "outcome": "survived", "killed_by": []} for m in mutants]
    return prover.classify({"mutants": rows}, mutants, jobs)


def generated(config: Config, folder: Path) -> tuple[list[mutate.Mutant], dict]:
    """(every mutant of the design, how they were made). ``folder`` holds the sources."""
    settings = config.mutation
    tree, traced, record = None, {}, {}
    if settings.certified:
        tree = ast_mutate.read(config, folder)
        record = {"engine": tree.engine, **({"reason": tree.reason} if tree.reason else {})}
        if settings.classified:
            traced, record["data_flow"] = dataflow.trace(config, folder, tree.instances)
    found = [
        mutant
        for path in config.mutated
        for mutant in mutate.generate(
            path.read_text(encoding="utf-8"),
            config.name(path),
            settings.fault_classes,
            config.multiclock,
            settings.certified,
            tree.edits.get(config.name(path), ()) if tree and not tree.reason else None,
            traced.get(config.name(path)),
        )
    ]
    return found, record


def build_bank(workspace: formal.Workspace, jobs: int) -> Bank:
    config = workspace.config
    everything, generator = generated(config, workspace.path / "src")
    if drawn := config.mutation.holdout_families_drawn:
        secret, m = salt.read(), config.mutation
        if not secret:
            raise salt.SaltError(f"'mutation.holdout_families_drawn' needs {salt.SALT_VARIABLE}")
        families = mutate.draw_families(everything, m.seed, secret, drawn, m.holdout_families)
        config = workspace.config = hold_out(config, {*m.holdout_families, *families})
    settings = config.mutation
    population, coi = everything, {}
    if settings.coi_targets:
        found = scaling.cone(config, workspace.path / "src")
        sources = {config.name(p): p.read_text(encoding="utf-8") for p in config.mutated}
        population = scaling.prune(everything, found, sources)
        coi = found.record(len(everything), len(population))
    look = None
    if settings.certified:
        workspace.prepass = prepass.PrePass(workspace, jobs)
        workspace.prepass.prepare(population)
        look = workspace.prepass.marks
    if settings.sequential:
        return replace(_queued_bank(settings, everything, population, coi), generator=generator)
    # Every mutant of a class with strict coverage is taken. The limits are for the others.
    classes = settings.strict_coverage_classes
    every, rest = _by_coverage(population, classes)
    if settings.stratified:
        # The order is public. What is secret is which of these mutants are held out.
        ordered = scaling.stratified_order(rest, settings.seed, "")
        size = scaling.sample_size(settings.max_mutants_per_split, settings.held_out_fraction)
        parts = formal.draw(workspace, ordered, size, jobs, every, look)
    else:
        drawn = mutate.select(rest, settings.seed, settings.max_mutants or len(rest))
        parts = formal.triage(workspace, [*every, *drawn], jobs, look)
    secret = salt.read()
    # Both groups are split on their own, so that each limit holds for each split.
    halves = [
        mutate.partition(
            group, settings.seed, settings.held_out_fraction, secret, settings.holdout_families
        )
        for group in _by_coverage(parts[0], classes)
    ]
    tuning, held_out = (mutate.by_position([*a, *b]) for a, b in zip(*halves, strict=True))
    sampling, strict = {}, {}
    if settings.stratified:
        drawn = tuple(_by_coverage(part, classes)[1] for part in parts)
        sampling = scaling.describe_sample(rest, drawn)
    if classes:
        strict = scaling.describe_strict(everything, population, parts, classes)
    known = {}
    if settings.certified:
        known = scaling.describe_population(
            len(everything), population, parts, classes, settings.sampling
        )
    return Bank(
        tuning, held_out, *parts[1:], len(everything), bool(secret), sampling, coi, strict, known,
        generator,
    )  # fmt: skip


def _queued_bank(
    settings: Mutation, everything: list[mutate.Mutant], population: list[mutate.Mutant], coi: dict
) -> Bank:
    """Both sets for sequential sampling: every mutant, each set in the order of its hash. That
    order is a random one, so every beginning of a queue is a simple random sample."""
    secret = salt.read()
    halves = mutate.partition(population, settings.seed, settings.held_out_fraction, secret)
    queues = {
        name: sorted(half, key=lambda m: mutate.rank(m, settings.seed, secret))
        for name, half in zip(("tuning", "held_out"), halves, strict=True)
    }
    return Bank([], [], [], [], [], len(everything), bool(secret), coi=coi, queues=queues)


def _by_coverage(
    mutants: list[mutate.Mutant], strict: tuple[str, ...]
) -> tuple[list[mutate.Mutant], list[mutate.Mutant]]:
    """(mutants of the classes that are covered in full, all others), each in the same order."""
    return (
        [m for m in mutants if m.fault_class in strict],
        [m for m in mutants if m.fault_class not in strict],
    )


def run_check(
    config: Config,
    out: Path,
    jobs: int,
    extra_sva: dict[str, str] | None = None,
    progress: Callable[[str], None] = lambda _: None,
    keep_stopped: bool = False,
    share: shares.Share | None = None,
) -> dict:
    """Run the full gate, write attestation.json and REPORT.md, return the attestation.

    ``extra_sva`` holds properties that are not in the config, for example an
    agent's proposal. They are checked and hashed like the configured files.

    With ``keep_stopped``, a run that the memory of the machine or an unsupported property ends
    leaves a record too. Its verdict is NOT_ISSUED. Without it, the error goes to the caller.

    With ``share``, it finds the answers of one share of the work and returns nothing: a complete
    run writes the record later, see shares.py.
    """
    extra_sva = extra_sva or {}
    versions = tools.versions(
        (config.formal.bmc_engine, config.formal.prove_engine, config.formal.cover_engine)
    )
    if config.frontend == "verilog":
        versions["sv2v"] = tools.version("sv2v")
    salt.read()  # an unusable salt stops the run before any work is done
    scaling.check_targets(config)
    METER.start()
    source = report.describe_source(config, extra_sva)
    try:
        workspace = formal.Workspace(config, out)
        written = tuple(workspace.add_proposal(name, text) for name, text in extra_sva.items())
    except UnsupportedSVA as error:
        if not keep_stopped:
            raise
        progress(f"unsupported  {error}")
        return _write_unread(config, out, source, versions, tuple(extra_sva), str(error))

    stage0 = _stage0(workspace, versions, progress) if config.mutation.certified else None
    if config.mutation.certified and engines.has_ric3(config.effort):
        versions["rIC3"] = tools.version("rIC3")
    sva = {config.name(p): p.read_text(encoding="utf-8") for p in config.sva} | extra_sva
    findings = portability.check(workspace.sva)
    portable = {
        "status": "FAIL" if any(f.severity == "error" for f in findings) else "PASS",
        "findings": [f.as_dict() for f in findings],
    }
    progress(f"portability  {portable['status']}")

    stages: dict = {}
    if config.port_only_sva:
        stages["port_only"] = ports.check(config, sva, workspace.path)
        progress(f"port-only    {stages['port_only']['status']}")

    check_inline(workspace)
    linted = lint.check(config, written, workspace.prepared())
    progress(f"lint         {linted['status']}")

    golden = {"soundness": NOT_RUN, "non_vacuity": NOT_RUN}
    mutation: dict = dict(NOT_RUN)
    shown: dict = {"widths": {}, "witnesses": []}
    graded: dict[str, assurance.Graded] = {}
    assured = {"status": "NOT_RUN"} if config.assurance.enabled else None
    stage, stopped, copies = "soundness", None, None
    try:
        if linted["rtl_with_sva"]["exit_code"] == 0:
            golden = liveness.add(formal.check_golden(workspace, jobs), workspace, jobs)
        progress(f"soundness    {golden['soundness']['status']}")
        progress(f"non-vacuity  {golden['non_vacuity']['status']}")
        if config.mutation.certified:
            stopped = _golden_fuse(golden)
        stage = "mutation"
        ready = [*golden.values(), *stages.values()]
        if config.mutation.certified and golden["soundness"]["status"] == "PASS":
            copies = distance.check(workspace)
            if suspects := copies["not_graded"]:
                progress(f"RTL copies   suspected, so not graded: {', '.join(suspects)}")
        if share:
            if all(part["status"] == "PASS" for part in ready):
                bank = build_bank(workspace, jobs)
                halves = (bank.tuning, bank.held_out)
                shares.work(share, workspace, equivalence.prover(workspace), halves, jobs, progress)
            return {}
        if all(part["status"] == "PASS" for part in ready):
            mutation, shown, graded = _grade(workspace, jobs, progress)
            stopped = _fuse(mutation)
        stage = "assurance"
        if assured:
            # It reads the triggers itself, so an assertion that is never triggered does not
            # stop it.
            if golden["soundness"]["status"] == "PASS":
                assured = assurance.audit(workspace, graded, jobs)
            progress(f"assurance    {assured['status']}")
    except tools.OutOfMemory as error:
        if not keep_stopped or share:
            raise
        stopped = {"kind": "memory_limit", "stage": stage, "detail": str(error)}
        progress(f"stopped      {error}")
    config = workspace.config

    stages = {"lint": linted, "portability": portable, **stages, **golden, "mutation": mutation}
    read_suite = suite.describe(workspace) if config.suite.used else None
    exports = export.write(workspace.path / "export", config, sva)
    traced = None
    if config.mutation.certified:
        written = {config.name(p): p.read_text(encoding="utf-8") for p in config.rtl} | sva
        traced = requirements.matrix(workspace, written, golden, copies or {})
        if traced:
            seen = traced["coverage"]
            progress(f"requirements {seen['proven']} of {seen['of']} proven")
    scale, telemetry = None, None
    certified = config.mutation.certified and config.frontend == "slang"
    read = linted["rtl_with_sva"]["exit_code"] == 0  # a design with a syntax error has no size
    if (config.mutation.scaled or (certified and read)) and not stopped:
        scale = scaling.describe(config, workspace.path / "src")
        if answers.STORE:
            METER.absorb(answers.STORE.machines())
        telemetry = METER.summary(jobs)
    attestation = report.build(
        config, source, versions, stages, exports, scale, telemetry, assured, read_suite,
        tuple(extra_sva), stopped, stage0, copies, traced,
    )  # fmt: skip
    report.write(workspace.path, attestation)
    report.write_witnesses(workspace.path, config, attestation, shown)
    return attestation


def _stage0(
    workspace: formal.Workspace, versions: dict[str, str], progress: Callable[[str], None]
) -> dict:
    """What the design is after elaboration, for the record. A reset whose level in lemma.yaml is
    the wrong one would let every proof start in a state that the design never starts in."""
    seen = workspace.switch
    if seen is None:
        progress(f"stage 0      not elaborated by slang: {workspace.no_switch}")
        return {"source": "none", "reason": workspace.no_switch}
    versions["slang"] = tools.version("slang")
    if wrong := seen.against((r.signal, r.active) for r in workspace.config.resets):
        raise ConfigError("; ".join(wrong))
    clocks = ", ".join(dict.fromkeys(c["signal"] for c in seen.clocks)) or "no clock"
    progress(f"stage 0      {len(seen.ports)} ports, {len(seen.parameters)} parameters, {clocks}")
    return seen.record()


def _golden_fuse(golden: dict) -> dict | None:
    """The same for the checks of the design: the wall clock stopped one, so nothing is known."""
    for stage, found in golden.items():
        if names := found.get("stopped_by_wall_clock"):
            detail = f"the wall clock stopped the proof of {', '.join(names)}"
            return {"kind": "time_limit", "stage": stage, "detail": detail}
        for reason in found.get("reasons", []):
            if not found.get("failures") and reason.split()[1:2] == ["TIMEOUT"]:
                return {"kind": "time_limit", "stage": stage, "detail": reason}
    return None


def _fuse(mutation: dict) -> dict | None:
    """The wall clock stopped a check that the result rests on. The same run on a faster machine
    can end in another way, so this one gives no verdict. What the clock did not stop stays in the
    record."""
    if not mutation.get("method"):
        return None  # "bounded" has no fuse: a check without a result counts as a gap there
    rows = [r for name in ("tuning", "held_out") for r in mutation[name]["mutants"]]
    for kind, words in (
        ("tool_error", "ended in a tool error"),
        ("time_limit", "were stopped by the wall clock, not by an effort budget"),
    ):
        if count := sum(r.get("stopped_by") == kind for r in rows):
            detail = f"{count} of {len(rows)} fault checks {words}"
            said = next((r["error"] for r in rows if r.get("error")), "")
            detail += f". The first one says: {said}" if said and kind == "tool_error" else ""
            return {"kind": kind, "stage": "mutation", "detail": detail}
    return None


def _write_unread(
    config: Config, out: Path, source: dict, versions: dict, extra_sva: tuple[str, ...], detail: str
) -> dict:
    """The record of a run that ended at a property which the engine cannot check."""
    stages = {
        "lint": {**NOT_RUN, "waived": [], "rtl_strict": _NO_LINT, "rtl_with_sva": _NO_LINT},
        "portability": {**NOT_RUN, "findings": []},
        "soundness": NOT_RUN, "non_vacuity": NOT_RUN, "mutation": NOT_RUN,
    }  # fmt: skip
    stopped = {"kind": "unsupported", "stage": "suite", "detail": detail}
    attestation = report.build(
        config, source, versions, stages, {}, extra_sva=extra_sva, stopped=stopped
    )
    report.write(out, attestation)
    report.write_witnesses(out, config, attestation, {"widths": {}, "witnesses": []})
    return attestation


def replayed(
    config: Config, out: Path, jobs: int, first: dict, progress: Callable[[str], None]
) -> dict:
    """Run the gate again in a new directory, and write into the record whether it agrees."""
    if first.get("stopped"):
        return first
    progress("\nreplay       the same run again, in a new directory")
    with tempfile.TemporaryDirectory(prefix="lemma-replay-") as scratch:
        again = run_check(config, Path(scratch) / "out", jobs, None, progress, keep_stopped=True)
    attestation = report.with_replay(first, config, (), again)
    progress(f"replay       {attestation['dimensions']['reproducibility_status']}")
    report.write(out, attestation)
    shown = out / report.WITNESSES
    if shown.is_file():  # it names the attestation that it belongs to
        text = shown.read_text(encoding="utf-8").replace(
            first[report.DIGEST], attestation[report.DIGEST]
        )
        shown.write_text(text, encoding="utf-8")
    return attestation


def held_out_commitment(config: Config, jobs: int) -> dict:
    """The hash and the size of the held-out set, before any assertion is graded."""
    scaling.check_targets(config)
    with tempfile.TemporaryDirectory(prefix="lemma-holdout-") as scratch:
        bank = build_bank(formal.Workspace(config, Path(scratch) / "work"), jobs)
    secret = salt.read()
    return {
        "held_out_sha256": bank.commitments["held_out_sha256"],
        "faults": len(bank.held_out),
        "salted": bank.salted,
        "salt_sha256": salt.commitment(secret) if secret else "",
    }


def check_inline(workspace: formal.Workspace) -> None:
    """The RTL that is graded with its assertions must be the same circuit as the RTL as it is.

    To switch the assertions on can switch on other code too. Equal netlists settle it, and
    otherwise an unbounded proof has to.
    """
    prover = equivalence.Prover(workspace)
    for file, source in workspace.changed_by_assertions().items():
        if not prover.same(file, source):
            raise ConfigError(
                f"'suite.inline': with its assertions switched on, {file} is not proven to be the "
                "same circuit"
            )


def _grade(
    workspace: formal.Workspace, jobs: int, progress: Callable[[str], None]
) -> tuple[dict, dict, dict[str, assurance.Graded]]:
    """The stage ``mutation``, a witness for each survivor that a checker could kill, and the
    mutants with their class.
    """
    bank = build_bank(workspace, jobs)
    settings = workspace.config.mutation  # with the families that the salt has drawn
    prover = equivalence.prover(workspace)
    scores: dict[str, dict] = {}
    if bank.queues:
        bank, scores = _grade_queues(prover, workspace, bank, jobs, progress)
    result: dict = {
        "seed": settings.seed,
        "salted": bank.salted,
        "generated": bank.generated,
        "drawn": sum(
            map(len, (bank.tuning, bank.held_out, bank.stillborn, bank.inactive, bank.twins))
        ),
        "stillborn": [m.id for m in bank.stillborn],
        "inactive": [m.id for m in bank.inactive],
        "commitments": bank.commitments,
        "threshold_basis": settings.threshold_basis,
        "equivalence": describe_equivalence(workspace.config),
    }
    if settings.classified:
        result["fault_classes"] = list(settings.fault_classes)
        result["duplicates"] = [m.id for m in bank.twins]
    if bank.coi:
        result["coi"] = bank.coi
    if bank.sampling:
        result["sampling"] = bank.sampling
    if bank.strict:
        result["strict_coverage"] = bank.strict
    if settings.strict_ci_gate:
        result["strict_ci_gate"] = True
    if settings.certified:
        result["method"] = settings.method
        if families := settings.holdout_families:
            result["holdout_families"] = {
                "classes": list(families),
                "drawn_by_the_salt": settings.holdout_families_drawn,
            }
        if secret := salt.read():
            result["commitments"] = {**bank.commitments, "salt_sha256": salt.commitment(secret)}
        result["effort"] = engines.describe(workspace.config.effort)
        result["population"] = bank.population
        result["generator"] = bank.generator
        if rules := workspace.config.output_qualifiers:
            result["output_qualifiers"] = {r.output: r.when for r in rules}
    reasons, witnesses, seen = [], [], {}
    layout = witness.Layout(workspace.config, workspace.path)
    parts = (
        ("tuning", bank.tuning, settings.tuning_threshold),
        ("held_out", bank.held_out, settings.held_out_threshold),
    )
    for name, mutants, _ in parts:
        if name not in scores:
            scores[name] = grade_split(prover, workspace, mutants, jobs)
    if settings.certified:
        result["simulation"] = workspace.prepass.record()
        for (name, mutants, _), other in zip(parts, ("held_out", "tuning"), strict=True):
            found = scaling.bounds(bank.population, scores[name], [scores[other]])
            scores[name]["lower_bounds"] = found
            before = scores["tuning"]["mutants"] if name == "held_out" else None
            shown_by = workspace.prepass.shown(mutants, before)
            scores[name]["minimal_set"] = subsumption.score(scores[name]["mutants"], shown_by)
        workspace.prepass.finish()
        METER.early(workspace.prepass.seconds)
        if observed := workspace.prepass.observed:
            result["state_and_output_coverage"] = observed
    for name, mutants, threshold in parts:
        graded = scores[name]
        graded["threshold"] = threshold
        if settings.stratified:
            apart = scaling.split_by_coverage(graded, settings.strict_coverage_classes)
            graded["sampled_size"] = apart["sampled"]["total"]
            if not settings.certified:  # that method has exact ones, in "lower_bounds"
                graded["confidence_intervals"] = scaling.intervals(apart["sampled"])
            if bank.strict:
                graded |= apart
        reasons += shortfalls(name, graded, settings, threshold, is_census(bank.sampling))
        result[name] = graded
        by_id = {m.id: m for m in mutants}
        seen |= {
            r["id"]: (name, by_id[r["id"]], r["class"], r.get("kill_depth") or 0)
            for r in graded["mutants"]
        }
        for row in graded["mutants"]:
            path = prover.trace(by_id[row["id"]]) if verdicts.real(row) else None
            config = workspace.config
            clocks = config.clocks if config.multiclock else ()
            shown = witness.extract(path, layout, config.clock, clocks=clocks) if path else None
            if shown:
                witnesses.append({"id": row["id"], "split": name, **shown})
        progress(_line(name, graded))
    return {"status": "FAIL" if reasons else "PASS", "reasons": reasons, **result}, {
        "widths": layout.widths, "witnesses": witnesses,
    }, seen  # fmt: skip


def _line(name: str, graded: dict) -> str:
    text = f"{name.replace('_', '-'):<12} {graded['killed']}/{graded['total']} killed, "
    raw = f"raw {graded['raw_kill_rate']:.2%}"
    if not verdicts.is_certified(graded):
        return text + (f"{graded['proven_equivalent']} proven equivalent, {raw}, "
                       f"effective {graded['effective_kill_rate']:.2%}")  # fmt: skip
    low = graded["lower_bounds"]["certified"]
    shown = "" if low["method"] == scaling.NO_ERROR else f" (95 % lower bound {low['low']:.2%})"
    return text + (
        f"certified {graded['certified_kill_rate']:.2%}{shown}, {raw}; "
        f"{graded['proven_equivalent_design']} equivalent to the design, "
        f"{graded['assumption_masked']} masked by assumptions, "
        f"{graded['protocol_equivalent']} excused by the protocol"
    )


def _grade_queues(
    prover: equivalence.Prover,
    workspace: formal.Workspace,
    bank: Bank,
    jobs: int,
    progress: Callable[[str], None],
) -> tuple[Bank, dict[str, dict]]:
    """Grade both queues in batches, and stop each one when its result is clear.

    A confidence sequence holds at all times together, so looking after every batch costs nothing.
    The size of a batch is a setting and does not depend on ``jobs``, so a run stops at the same
    mutant on every machine.
    """
    settings = workspace.config.mutation
    limits = {"tuning": settings.tuning_threshold, "held_out": settings.held_out_threshold}
    passed: list[list[mutate.Mutant]] = [[], [], []]
    taken: dict[str, list[mutate.Mutant]] = {}
    rows: dict[str, list[dict]] = {}
    scores: dict[str, dict] = {}
    ends: dict[str, dict] = {}
    everything = [m for queue in bank.queues.values() for m in queue]
    place = dict.fromkeys(bank.queues, 0)

    def population() -> dict:
        valid = [m for some in taken.values() for m in some]
        return scaling.describe_population(
            bank.generated, everything, (valid, *passed), (), settings.sampling
        )

    early = workspace.prepass
    draw = formal.Drawing(workspace, jobs, early.marks if early else None)
    for name, queue in bank.queues.items():
        taken[name], rows[name] = [], []
        most = settings.max_mutants_per_split or len(queue)
        why = "every mutant of this split was graded"
        while place[name] < len(queue):
            wanted = min(settings.sequential_batch, most - len(taken[name]))
            if wanted < 1:
                why = "max_mutants_per_split was reached before the result was clear"
                break
            batch, used = draw.take(queue[place[name] :], wanted, passed)
            place[name] += used
            taken[name] += batch
            graded = grade_split(prover, workspace, batch, jobs)
            rows[name] += graded["mutants"]
            score = {**verdicts.summarize(rows[name], True), "mutants": rows[name],
                     "equivalence_controls": graded["equivalence_controls"]}  # fmt: skip
            others = [s for n, s in scores.items() if n != name]
            clear = _clear(population(), score, others, settings, limits[name])
            scores[name] = score
            progress(f"{name.replace('_', '-'):<12} {len(taken[name])} graded"
                     f"{', ' + clear if clear else ''}")  # fmt: skip
            if clear:
                why = clear
                break
        ends[name] = {"queued": len(queue), "examined": place[name], "graded": len(taken[name]),
                      "stopped_because": why}  # fmt: skip
        scores.setdefault(name, {**verdicts.summarize([], True), "mutants": [],
                                 "equivalence_controls": {}})  # fmt: skip
    known = {**population(), "sequential": {"batch": settings.sequential_batch, **ends}}
    done = replace(
        bank, tuning=taken["tuning"], held_out=taken["held_out"], stillborn=passed[0],
        inactive=passed[1], twins=passed[2], population=known,
    )  # fmt: skip
    return done, scores


def _clear(
    population: dict, score: dict, others: list[dict], settings: Mutation, threshold: float
) -> str:
    """Why the result of a split cannot change any more, or "" if it still can."""
    if population["census"]:
        return ""
    bound = scaling.bounds(population, score, others)[settings.threshold_basis]
    if not bound["counted"]:
        return ""
    least = Fraction(str(threshold))
    if Fraction(str(bound["low"])) >= least and meets(
        bound["killed"], bound["counted"], threshold
    ):  # fmt: skip
        return f"the lower bound, {bound['low']:.2%}, meets the threshold"
    size = bound["population"]
    most = scaling.sequence_bounds(bound["killed"], bound["counted"], size, scaling.EACH)[1]
    high = Fraction(most + 1, size)
    if high < least:
        return f"the upper bound, {float(high):.2%}, is below the threshold"
    return ""


def grade_split(
    prover: equivalence.Prover, workspace: formal.Workspace, mutants: list[mutate.Mutant], jobs: int
) -> dict:
    """Grade one set of mutants, then classify the survivors if the config asks for it."""
    began = time.monotonic()
    settings = workspace.config.mutation
    known: dict[str, dict] = {}
    if workspace.prepass and isinstance(prover, equivalence.Certifier):
        known = workspace.prepass.before_formal(prover, mutants)
    graded = formal.grade(workspace, [m for m in mutants if m.id not in known], jobs)
    known |= {r["id"]: r for r in graded["mutants"]}
    graded = {**graded, "mutants": [known[m.id] for m in mutants]}
    METER.graded(len(mutants), time.monotonic() - began)
    if settings.equivalence:
        return prover.classify(graded, mutants, jobs)
    rows = [
        {"class": equivalence.KILLED if m["outcome"] == "killed" else equivalence.UNDECIDED, **m}
        for m in graded["mutants"]
    ]
    score = equivalence.summarize(rows, settings.certified)
    return {**score, "equivalence_controls": {}, "mutants": rows}


def describe_equivalence(config: Config) -> dict:
    if not config.mutation.equivalence:
        return {"method": "not run", "assumptions": []}
    if config.mutation.certified:
        seen = "coi_targets" if config.mutation.coi_targets else "all outputs"
        method = equivalence.CERTIFIED_METHOD.format(outputs=seen)
        if config.mutation.local_state:
            method += equivalence.LOCAL_METHOD
        return {
            "method": method + (multiclock.METHOD if config.multiclock else ""),
            "fuse_s": config.mutation.equivalence_timeout,
            "assumptions": equivalence.CERTIFIED_ASSUMPTIONS,
        }
    method = equivalence.METHOD
    if config.mutation.cone_slicing:
        seen = "coi_targets" if config.mutation.coi_targets else "all outputs"
        method = equivalence.STEP_METHOD.format(outputs=seen)
    elif config.mutation.coi_targets:
        method = method.replace("all outputs", "coi_targets")
    method = method.format(engine=config.mutation.equivalence_engine)
    if config.multiclock:
        method += "." + multiclock.METHOD
    return {
        "method": method,
        "timeout": config.mutation.equivalence_timeout,
        "assumptions": equivalence.assumptions(config),
    }
