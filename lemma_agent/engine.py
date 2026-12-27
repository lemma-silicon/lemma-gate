"""Plan, write, refine, seal, replay.

The model only writes text. Every judgement is made by lemma-gate. During
refinement the model sees traces of the ports, dead covers, and how each surviving
tuning mutant differs from the design at the ports. The held-out mutants are graded
once, after the last round, and the result is not sent back.

A run has one model. If it cannot answer, or if memory runs out, the run stops with
its state in checkpoint.json and goes on later with the same model.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from lemma_gate import pipeline, report, requirements, verdicts
from lemma_gate.agent_api import PROPOSAL, AgentSession
from lemma_gate.config import Config, load
from lemma_gate.lowering import TRIGGER_PREFIX
from lemma_gate.report import WITNESSES
from lemma_gate.salt import SALT_VARIABLE, guard
from lemma_gate.witness import LeakGuard

from . import checkpoint, context, plan, preregistration, prompts, scratchpad, sva
from .providers import Provider, ProviderError, ProviderUnavailable, sha

MAX_ROUNDS = 4
MAX_PRUNING = 12
PLAN_CORRECTIONS = 2
# Characters of traces in one prompt about a large design: for the violations, and for the mutants.
LARGE_FEEDBACK = 120_000
RESULTS = ("attestation.json", "REPORT.md", WITNESSES)
KINDS = (
    ("not_port_only", ("seen from the ports only", "reaches into", "instantiates",
                       "does not attach", "port list")),
    ("unsupported_sva", ("open-source engine", "no explicit clock", "not supported")),
    ("forbidden", ("is not allowed in a proposal",)),
    ("not_portable", ("only in Yosys", "Yosys extension", "clocking event")),
)  # fmt: skip


class AgentError(RuntimeError):
    """The loop ended without a suite that can be sealed."""


class Interrupted(RuntimeError):
    """The model or the memory was not there. The run can go on from its checkpoint."""


@dataclass
class Record:
    """What happened, for evidence.json."""

    rejections: list[dict] = field(default_factory=list)
    rounds: list[dict] = field(default_factory=list)
    registered: dict[str, str] | None = None

    def finish(self, turn: int, feedback: dict, written: str, kept: str) -> dict:
        """One row of the progression. ``kept`` is what the tools left of ``written``."""
        kinds = [r["kind"] for r in self.rejections if r["round"] == turn]
        score, left = feedback["tuning"], sva.kinds(kept) if feedback["tuning"] else {}
        self.rounds.append({
            "round": turn,
            "properties": len(left),
            "properties_written": len(sva.labels(written)),
            "assertions_proven": sum(kind == "assert" for kind in left.values()),
            "covers_reached": sum(kind == "cover" for kind in left.values()),
            "rejected": {kind: kinds.count(kind) for kind in sorted(set(kinds))},
            "tuning": score,
        })  # fmt: skip
        return self.rounds[-1]

    def reject(self, turn: int, kind: str, name: str, detail: str) -> None:
        self.rejections.append({"round": turn, "kind": kind, "property": name, "detail": detail})

    def counts(self) -> dict[str, int]:
        kinds = [r["kind"] for r in self.rejections]
        return {kind: kinds.count(kind) for kind in sorted(set(kinds))}


def stage_inputs(config: Config, target: Path) -> Path:
    """Copy the config and its inputs to ``target`` and return the new config path.

    The copy is outside any git checkout, so an attestation of it depends on the
    content of the files only.
    """
    for path in (config.path, *config.inputs):
        copy = target / config.name(path)
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, copy)
    return target / config.name(config.path)


def run(
    config: Config,
    specs: list[Path],
    interfaces: list[Path],
    provider: Provider,
    out: Path,
    jobs: int,
    rounds: int = MAX_ROUNDS,
    allow_public_split: bool = False,
    progress: Callable[[str], None] = lambda _: None,
    registered: Path | None = None,
    resume: bool = False,
    candidates: int = 0,
) -> dict:
    """``registered`` is a committed PREREGISTRATION.json that must describe this run.
    ``candidates`` drafts for each requirement go through the scratchpad before round 1. 0: the
    model writes the checker of round 1 itself, as in the releases before 1.0."""
    if candidates and not config.mutation.certified:
        raise AgentError("the scratchpad needs 'mutation.method: certified'")
    if not 1 <= rounds <= MAX_ROUNDS:
        raise AgentError(f"rounds must be from 1 to {MAX_ROUNDS}")
    if not os.environ.get(SALT_VARIABLE) and not allow_public_split:
        raise AgentError(f"set {SALT_VARIABLE} to a random secret, so that the split is hidden")
    if not config.port_only_sva:
        raise AgentError("the config must set port_only_sva: true")
    if out.exists() and any(out.iterdir()) and not resume:
        raise AgentError(f"{out} is not empty; go on with --resume or name a new directory")
    started = time.monotonic()
    shown = context.build(config, specs, interfaces)
    guard(shown.text, "the model")
    identity = {
        "provider": provider.name,
        "model": provider.model,
        "rounds": rounds,
        "config_sha256": sha(config.path.read_text(encoding="utf-8")),
        "context_sha256": sha(shown.text),
        "preregistration_sha256": sha(registered.read_text("utf-8")) if registered else None,
        **({"candidates": candidates} if candidates else {}),
    }
    path = out / checkpoint.NAME
    if resume:
        saved = checkpoint.Checkpoint.resume(path, identity)
        progress(f"resumed      {len(saved.data['rounds'])} rounds are done")
    else:
        saved = checkpoint.Checkpoint(path, identity)
    (out / "transcript").mkdir(parents=True, exist_ok=True)
    saved.save()  # so that a crash at any later time can be resumed
    try:
        return _run(
            config, specs, interfaces, provider, out, jobs, rounds, progress, registered,
            saved, shown, started, candidates,
        )  # fmt: skip
    except (ProviderUnavailable, MemoryError) as error:
        reason = f"{type(error).__name__}: {error}"
        saved.interrupted(reason)
        saved.save()
        raise Interrupted(f"{reason}. {path} is saved; run again with --resume") from error
    except ProviderError as error:  # an answer that cannot be used; it is not in the checkpoint
        saved.interrupted(f"{type(error).__name__}: {error}")
        saved.save()
        raise


def _run(
    config: Config,
    specs: list[Path],
    interfaces: list[Path],
    provider: Provider,
    out: Path,
    jobs: int,
    rounds: int,
    progress: Callable[[str], None],
    registered: Path | None,
    saved: checkpoint.Checkpoint,
    shown: context.Context,
    started: float,
    candidates: int = 0,
) -> dict:
    state, leaks = saved.data, LeakGuard(config)
    provider.restore([(t["prompt"], t["answer"]) for t in state["turns"]])
    asked = 0

    def ask(prompt: str, quoted: str = "") -> str:
        """The answer to a prompt: from the checkpoint if it is there, else from the model.
        ``quoted`` is a part of the prompt that the model wrote. Its lines can equal lines of the
        RTL, and that is no leak. A line that is in none of its answers is checked all the same."""
        nonlocal asked
        turns, number = state["turns"], asked
        asked += 1
        if number < len(turns):
            if turns[number]["prompt"] != prompt:
                raise AgentError(f"prompt {number} is not the one in {saved.path}")
            return turns[number]["answer"]
        guard(prompt, "the model")
        if number:  # The first prompt holds the specification, see context.build.
            public = " ".join([shown.text, *(t["answer"] for t in turns)])
            own = {line.strip() for t in turns for line in t["answer"].splitlines()}
            rest = "\n".join(x for x in quoted.splitlines() if x.strip() not in own)
            ours = prompt.replace(quoted, rest) if quoted else prompt
            leaks.text(ours, set(re.findall(r"[A-Za-z_]\w*", public)))
        answer = provider.send(prompt)
        turns.append({"prompt": prompt, "answer": answer, "receipt": dict(provider.receipt)})
        saved.save()
        base = out / "transcript" / f"{number:02d}"
        base.with_suffix(".prompt.md").write_text(prompt, encoding="utf-8")
        base.with_suffix(".response.md").write_text(answer, encoding="utf-8")
        progress(f"answer {number:02d}    model {provider.receipt.get('model', provider.model)}, "
                 f"prompt sha256 {sha(prompt)}")  # fmt: skip
        return answer

    with tempfile.TemporaryDirectory(prefix="lemma-agent-") as scratch:
        method = config.mutation.method
        staged = load(stage_inputs(config, Path(scratch) / "bundle"), method)
        session = AgentSession(staged, Path(scratch) / "session", jobs)
        if state["commitments"] not in (None, session.commitments):
            raise AgentError("the mutants are not those of the interrupted run; check the salt")
        state["commitments"] = session.commitments
        record = Record()
        if registered:
            current = preregistration.contract(config, specs, interfaces, session.commitments, "")
            record.registered = preregistration.check(registered, current)
            progress(f"registered   {registered.name} in commit {record.registered['commit']}")

        # Round 0. The suite is still empty, or it holds the given assertions only.
        session.recall(state["verdicts"])
        if state["baseline"] is None:
            state["baseline"] = session.baseline()
            state["verdicts"] = session.verdicts
            saved.save()
        if state["baseline"]:
            progress(f"round 0      tuning {_percent(state['baseline'])}, no assertions")

        # Stage 1. Only the specification and the ports.
        agreed = _plan(ask, shown, config, bool(candidates))
        _write(out / "verif_plan.json", agreed)
        progress(f"plan         {len(agreed['obligations'])} obligations")

        # Stages 2 and 3.
        best: tuple[int, str] | None = None
        prompt, quoted = prompts.WRITE.format(top=config.top) + _rules(config), ""
        pad = _scratchpad(ask, session, agreed, config, candidates, jobs, saved, progress)
        for turn in range(1, rounds + 1):
            if state["final"] is not None and turn > len(state["rounds"]):
                break
            drafted = turn == 1 and pad["text"]
            written = drafted or sva.extract(ask(prompt, quoted))
            quoted = ""
            if turn > len(state["rounds"]):
                before = len(record.rejections)
                feedback, text = _round(session, written, turn, record)
                state["rounds"].append({
                    "feedback": feedback, "text": text,
                    "rejections": record.rejections[before:],
                })  # fmt: skip
                state["verdicts"] = session.verdicts
                saved.save()
            else:
                done = state["rounds"][turn - 1]
                feedback, text = done["feedback"], done["text"]
                record.rejections += done["rejections"]
            row = record.finish(turn, feedback, written, text)
            _write(out / f"round_{turn}.json", feedback)
            score = feedback["tuning"]
            progress(f"round {turn}      tuning {_percent(score)}, {row['assertions_proven']} "
                     f"assertions, rejected {row['rejected']}")  # fmt: skip
            if score and (best is None or score["killed"] >= best[0]):
                best = (score["killed"], text)
            if (
                score
                and score["met"]
                and score["killed"] + score["proven_equivalent"] == score["total"]
            ):
                break
            limit = LARGE_FEEDBACK if config.mutation.cone_slicing else 0
            prompt = prompts.REVISE.format(
                round=turn, rounds=rounds, large=prompts.LARGE if limit else "",
                feedback=json.dumps(for_prompt(feedback, limit), indent=None if limit else 1),
            )  # fmt: skip
            if drafted:
                quoted = text.strip()
                prompt += prompts.SURVIVORS.format(
                    checker=quoted,
                    open=prompts.OPEN.format(names=", ".join(pad["open"])) if pad["open"] else "",
                )
        if best is None:
            raise AgentError("no round gave a sound and non-vacuous suite; nothing was sealed")

        # Stage 4. One grade, then a replay from the bundle alone. The suite is fixed first, so
        # an interruption cannot give it another round.
        final = state["final"] = best[1]
        saved.save()
        session.handle({"method": "propose_sva", "params": {"sva": final}})
        grade = session.handle({"method": "seal_held_out_grade", "params": {}})
        progress(f"sealed       {grade['verdict']}, held-out {_percent(grade['held_out'])}")
        sealed, bundle = Path(scratch) / "session" / "sealed", out / "bundle"
        for folder in (bundle, out / "export"):
            shutil.rmtree(folder, ignore_errors=True)  # of an interrupted run
        shutil.copytree(Path(scratch) / "bundle", bundle)
        (bundle / PROPOSAL).write_text(final, encoding="utf-8")
        shutil.copytree(sealed / "export", out / "export")
        for name in RESULTS:
            shutil.copyfile(sealed / name, out / name)
        config_name = config.name(config.path)
    replayed = _replay_elsewhere(bundle, config_name, out / "attestation.json", jobs, method)
    progress(f"replay       {'identical' if replayed['identical'] else 'DIFFERENT'}")

    evidence = {
        "schema": "lemma-agent/evidence/v2",
        "provider": {
            "name": provider.name, "model": provider.model, "allow_model_fallback": False,
        },
        "preregistration": record.registered,
        "lemma_gate_source_sha256": preregistration.source_sha256(),
        "blind_context_sha256": shown.sources,
        "config": config_name,
        "commitments": state["commitments"],
        "turns": [
            {**t["receipt"], "prompt_sha256": sha(t["prompt"]), "response_sha256": sha(t["answer"])}
            for t in state["turns"]
        ],
        "interruptions": state["interruptions"],
        "baseline": state["baseline"],
        "rounds": record.rounds,
        "rejected_by_lemma_gate": {"counts": record.counts(), "list": record.rejections},
        "plan_trace": plan.trace(agreed, sva.labels(final), _by_requirement(final)),
        **({"scratchpad": pad["record"]} if candidates else {}),
        "suite_sha256": sha(final),
        "grade": grade,
        "replay": replayed,
        "wall_seconds": round(time.monotonic() - started),
    }  # fmt: skip
    _write(out / "evidence.json", evidence)
    return evidence


def _rules(config: Config) -> str:
    """How an assertion has to be written."""
    return prompts.RULES.format(
        top=config.top, clock=config.clock, depth=config.formal.depth,
        given=prompts.WRITE_GIVEN if config.sva else "",
    )  # fmt: skip


def _scratchpad(
    ask: Callable[[str], str], session: AgentSession, agreed: dict, config: Config,
    candidates: int, jobs: int, saved: checkpoint.Checkpoint, progress: Callable[[str], None],
) -> dict:  # fmt: skip
    """{"text", "record", "open"}: what is left of the drafts, see scratchpad.py. The text is empty
    if there is no scratchpad or if nothing is left. Then the model writes round 1 itself."""
    if not candidates:
        return {"text": "", "record": {}, "open": []}
    wanted, answers = [item["id"] for item in agreed["obligations"]], {}
    for track in scratchpad.TRACKS:
        answers[track] = sva.extract(ask(prompts.DRAFT.format(
            track=prompts.TRACK[track], top=config.top, module=f"lg_{track}_checker",
            count=candidates // len(scratchpad.TRACKS), requirements=", ".join(wanted),
            example=wanted[0], prefix=f"a_{track}_", rules=_rules(config),
        )))  # fmt: skip
    if saved.data.get("scratchpad") is None:
        found = scratchpad.Scratchpad(session, wanted, jobs).distil(answers)
        record = {"candidates_per_requirement": candidates, **found.record}
        saved.data["scratchpad"] = {"text": found.text, "record": record, "open": found.open}
        saved.data["verdicts"] = session.verdicts
        saved.save()
    pad = saved.data["scratchpad"]
    drafts = sum(pad["record"]["drafts"].values())
    progress(f"scratchpad   {drafts} drafts, {pad['record']['survived']} left")
    return pad


def _by_requirement(text: str) -> dict[str, set[str]]:
    """{requirement: the assertions of a proposal that name it in a tag}."""
    found: dict[str, set[str]] = {}
    for tag in requirements.tags(text, PROPOSAL, sorted(sva.labels(text)), {}):
        if tag.assertion:
            found.setdefault(tag.id, set()).add(tag.assertion)
    return found


def _plan(
    ask: Callable[[str], str], shown: context.Context, config: Config, tagged: bool = False
) -> dict:
    """The plan. If it does not have the agreed form, the model may correct it."""
    wanted = [r.id for r in config.requirements]
    given = _given(config)
    if wanted:
        rows = "\n".join(f"  - {r.id}: {r.text}".rstrip(": ") for r in config.requirements)
        given += prompts.PLAN_WANTED.format(rows=rows)
    answer = ask(prompts.PLAN.format(
        context=shown.text, top=config.top, categories=", ".join(plan.CATEGORIES),
        required=", ".join(sorted(plan.REQUIRED)),
        given=given,
    ))  # fmt: skip
    for _ in range(PLAN_CORRECTIONS):
        try:
            return plan.parse(answer, wanted, tagged)
        except plan.PlanError as error:
            answer = ask(prompts.PLAN_AGAIN.format(problem=error))
    return plan.parse(answer, wanted, tagged)


def _given(config: Config) -> str:
    """What the plan has to know about the SVA files of the config."""
    if context.base_suite(config):
        return prompts.PLAN_GIVEN
    return prompts.PLAN_EMPTY + (prompts.PLAN_ENVIRONMENT if config.sva else "")


def for_prompt(feedback: dict, limit: int = 0) -> dict:
    """The feedback in fewer words: one text for each signal, and no port twice.

    A large design has hundreds of port fields. With ``limit``, those that never change take
    less room, and what is longer than that many characters is counted and not shown.
    """

    def signals(shown: dict[str, list[str]]) -> dict[str, str]:
        ports = {re.split(r"[.\[]", name)[0] for name in shown}
        # A checker has its own copy of each port that it is bound to: "u_checker.port".
        copies = {name for name in shown if "." in name and name.split(".", 1)[1] in ports}
        return {name: " ".join(shown[name]) for name in shown if name not in copies}

    unsound = [{**f, "signals": signals(f["signals"])} for f in feedback["unsound"]]
    found = {**feedback, "unsound": unsound}
    if limit:
        found["unsound"] = [{**f, "signals": _shorter(f["signals"])} for f in unsound]
        shown = [
            {
                **w,
                "inputs": _shorter(w["inputs"]),
                "golden_outputs": _shorter(w["golden_outputs"], set(w["mutant_outputs"])),
            }
            for w in feedback["surviving_mutants"]
        ]
        for key, items in (("unsound", found["unsound"]), ("surviving_mutants", shown)):
            found[key] = _fitting(items, limit)
        left_out = len(unsound) - len(found["unsound"])
        if left_out:
            found["unsound_without_trace"] = [
                f["assertion"] for f in unsound if f["assertion"] not in
                {k["assertion"] for k in found["unsound"]}
            ]  # fmt: skip
        found["mutants_without_witness"] += len(shown) - len(found["surviving_mutants"])
    return {key: value for key, value in found.items() if value}


def _shorter(table: dict[str, str], keep: Iterable[str] = ()) -> dict[str, str]:
    """The same values in fewer words, see prompts.LARGE. Those in ``keep`` are never left out."""
    shorter = {}
    for name, text in table.items():
        values = set(text.split())
        if len(values) == 1:
            if name not in keep and set(*values) == {"0"}:
                continue
            text = "=" + values.pop()
        shorter[name] = text
    return shorter


def _fitting(items: list[dict], limit: int) -> list[dict]:
    """As many items as fit into ``limit`` characters, in their order. Short ones go first."""
    size = {id(item): len(json.dumps(item)) for item in items}
    kept, total = set(), 0
    for item in sorted(items, key=lambda i: size[id(i)]):
        total += size[id(item)]
        if total > limit:
            break
        kept.add(id(item))
    return [item for item in items if id(item) in kept]


def _percent(score: dict | None) -> str:
    if not score:
        return "not graded"
    best = verdicts.bases(score)[0]
    return (f"{score['killed']}/{score['total']}, raw {score['raw_kill_rate']:.1%}, "
            f"{best} {score[f'{best}_kill_rate']:.1%}")  # fmt: skip


def _round(session: AgentSession, text: str, turn: int, record: Record) -> tuple[dict, str]:
    """Judge one proposal. Remove what the tools reject, then grade the rest."""
    feedback: dict = {"rejected_text": [], "unsound": [], "unproven": [], "vacuous": [],
                      "reasons": [], "tuning": None, "surviving_mutants": [],
                      "mutants_without_witness": 0}  # fmt: skip
    if not text:
        feedback["rejected_text"] = ["the answer has no ```systemverilog block"]
        record.reject(turn, "no_sva", "", feedback["rejected_text"][0])
        return feedback, text
    for _ in range(MAX_PRUNING):
        answer = session.handle({"method": "propose_sva", "params": {"sva": text}})
        if not answer["accepted"]:
            feedback["rejected_text"] = answer["problems"]
            for problem in answer["problems"]:
                record.reject(turn, classify(problem), "", problem)
            return feedback, text
        result = session.handle({"method": "evaluate_tuning", "params": {}})
        detail = session.handle({"method": "counterexample_feedback", "params": {}})
        feedback["reasons"] = detail["reasons"]
        if result["sound"] and result["non_vacuous"]:
            feedback["tuning"] = result["tuning"]
            for key in ("surviving_mutants", "mutants_without_witness"):
                feedback[key] = detail[key]
            return feedback, text
        own = sva.labels(text)
        unsound = {f["assertion"] for f in detail["failed_assertions"]} & own
        dead = _unreachable(detail["reasons"]) & own - unsound
        for failure in detail["failed_assertions"]:
            if failure["assertion"] in unsound:
                feedback["unsound"].append(failure)
                record.reject(turn, "unsound", failure["assertion"],
                              f"counterexample at step {failure['step']}")  # fmt: skip
        for name in sorted(dead):
            feedback["vacuous"].append(name)
            record.reject(turn, "vacuous", name, "it can never be reached")
        hard = set(detail["unproven"]) & own - unsound - dead
        for name in sorted(hard):
            feedback["unproven"].append(name)
            record.reject(turn, "unproven", name, "no unbounded proof in the time limit")
        if not unsound | dead | hard:
            for reason in detail["reasons"]:  # for example a timeout of the covers
                record.reject(turn, "not_judged", "", reason)
            return feedback, text
        text = sva.remove(text, unsound | dead | hard)
    feedback["reasons"].append(f"more than {MAX_PRUNING} passes were needed to remove properties")
    return feedback, text


def _unreachable(reasons: list[str]) -> set[str]:
    names = set()
    for reason in reasons:
        if match := re.match(r"unreachable: (.*)", reason):
            names |= {n.removeprefix(TRIGGER_PREFIX) for n in match[1].split(", ")}
    return names


def classify(problem: str) -> str:
    for kind, marks in KINDS:
        if any(mark in problem for mark in marks):
            return kind
    return "does_not_compile"


def _replay_elsewhere(
    bundle: Path, config_name: str, expected: Path, jobs: int, method: str
) -> dict:  # fmt: skip
    """Run the bundle in another process and another directory, and compare the bytes."""
    with tempfile.TemporaryDirectory(prefix="lemma-replay-") as scratch:
        command = [sys.executable, "-m", "lemma_agent", "replay", "--bundle", str(bundle.resolve()),
                   "--config", config_name, "--out", scratch, "--jobs", str(jobs),
                   "--method", method]  # fmt: skip
        done = subprocess.run(command, capture_output=True, text=True, check=False)
        found = Path(scratch) / "attestation.json"
        if not found.is_file():
            raise AgentError(f"the replay did not finish: {done.stderr.strip()[-500:]}")
        # Telemetry is measured, so it is never the same twice. It is in no digest either.
        first, second = (
            report.text(report.without_telemetry(json.loads(path.read_text(encoding="utf-8"))))
            for path in (expected, found)
        )
    return {
        "identical": first == second,
        "file_sha256": sha(first),
        "replayed_file_sha256": sha(second),
    }


def replay(bundle: Path, config_name: str, out: Path, jobs: int, method: str | None = None) -> dict:
    """Run the full gate on a sealed bundle, from a fresh copy in a new directory. A bundle that a
    release before 1.0 sealed needs the ``method`` "bounded", which its config cannot name."""
    with tempfile.TemporaryDirectory(prefix="lemma-bundle-") as scratch:
        copy = Path(scratch) / "bundle"
        shutil.copytree(bundle, copy)
        proposal = (copy / PROPOSAL).read_text(encoding="utf-8")
        config = load(copy / config_name, method)
        attestation = pipeline.run_check(config, Path(scratch) / "out", jobs, {PROPOSAL: proposal})
        out.mkdir(parents=True, exist_ok=True)
        for name in RESULTS:
            shutil.copyfile(Path(scratch) / "out" / name, out / name)
    return attestation


def _write(path: Path, data: dict) -> None:
    checkpoint.write_atomically(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
