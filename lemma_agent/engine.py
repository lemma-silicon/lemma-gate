"""Plan, write, refine, seal, replay.

The model only writes text. Every judgement is made by lemma-gate. During
refinement the model sees traces, dead covers and surviving tuning mutants. The
held-out mutants are graded once, after the last round, and the result is not
sent back.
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
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from lemma_gate import pipeline
from lemma_gate.agent_api import PROPOSAL, AgentSession
from lemma_gate.config import Config, load
from lemma_gate.lowering import TRIGGER_PREFIX
from lemma_gate.salt import SALT_VARIABLE, guard

from . import context, plan, prompts, sva
from .providers import Provider, sha

MAX_ROUNDS = 4
MAX_PRUNING = 12
KINDS = (
    ("not_port_only", ("seen from the ports only", "reaches into", "instantiates",
                       "does not attach", "port list")),
    ("unsupported_sva", ("open-source engine", "no explicit clock", "not supported")),
    ("forbidden", ("is not allowed in a proposal",)),
    ("not_portable", ("only in Yosys", "Yosys extension", "clocking event")),
)  # fmt: skip


class AgentError(RuntimeError):
    """The loop ended without a suite that can be sealed."""


@dataclass
class Record:
    """What happened, for evidence.json."""

    rejections: list[dict] = field(default_factory=list)
    rounds: list[dict] = field(default_factory=list)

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
) -> dict:
    if not 1 <= rounds <= MAX_ROUNDS:
        raise AgentError(f"rounds must be from 1 to {MAX_ROUNDS}")
    if not os.environ.get(SALT_VARIABLE) and not allow_public_split:
        raise AgentError(f"set {SALT_VARIABLE} to a random secret, so that the split is hidden")
    if not config.port_only_sva:
        raise AgentError("the config must set port_only_sva: true")
    if out.exists() and any(out.iterdir()):
        raise AgentError(f"{out} is not empty")
    started = time.monotonic()
    (out / "transcript").mkdir(parents=True, exist_ok=True)
    turns: list[dict] = []

    def ask(prompt: str) -> str:
        guard(prompt, "the model")
        answer = provider.send(prompt)
        base = out / "transcript" / f"{len(turns):02d}"
        base.with_suffix(".prompt.md").write_text(prompt, encoding="utf-8")
        base.with_suffix(".response.md").write_text(answer, encoding="utf-8")
        turns.append({"prompt_sha256": sha(prompt), "response_sha256": sha(answer)})
        return answer

    # Stage 1. Only the specification and the ports.
    shown = context.build(config, specs, interfaces)
    answer = ask(prompts.PLAN.format(
        context=shown.text, top=config.top, categories=", ".join(plan.CATEGORIES),
        required=", ".join(sorted(plan.REQUIRED)),
    ))  # fmt: skip
    agreed = plan.parse(answer)
    _write(out / "verif_plan.json", agreed)
    progress(f"plan         {len(agreed['obligations'])} obligations")

    with tempfile.TemporaryDirectory(prefix="lemma-agent-") as scratch:
        staged = load(stage_inputs(config, Path(scratch) / "bundle"))
        session = AgentSession(staged, Path(scratch) / "session", jobs)
        record = Record()

        # Stages 2 and 3.
        best: tuple[int, str] | None = None
        prompt = prompts.WRITE.format(top=config.top, clock=config.clock)
        for turn in range(1, rounds + 1):
            text = sva.extract(ask(prompt))
            feedback, text = _round(session, text, turn, record)
            score = feedback["tuning"]
            record.rounds.append({"round": turn, "tuning": score, "properties": len(
                sva.labels(text))})  # fmt: skip
            _write(out / f"round_{turn}.json", feedback)
            shown_score = f"{score['killed']}/{score['total']}" if score else "not graded"
            progress(f"round {turn}      tuning {shown_score}, rejected {record.counts()}")
            if score and (best is None or score["killed"] >= best[0]):
                best = (score["killed"], text)
            if score and not feedback["surviving_mutants"]:
                break
            prompt = prompts.REVISE.format(
                round=turn, rounds=rounds, feedback=json.dumps(feedback, indent=1)
            )
        if best is None:
            raise AgentError("no round gave a sound and non-vacuous suite; nothing was sealed")

        # Stage 4. One grade, then a replay from the bundle alone.
        final = best[1]
        session.handle({"method": "propose_sva", "params": {"sva": final}})
        grade = session.handle({"method": "seal_held_out_grade", "params": {}})
        progress(f"sealed       {grade['verdict']}, held-out {grade['held_out']}")
        sealed = Path(scratch) / "session" / "sealed"
        bundle = out / "bundle"
        shutil.copytree(Path(scratch) / "bundle", bundle)
        (bundle / PROPOSAL).write_text(final, encoding="utf-8")
        shutil.copytree(sealed / "export", out / "export")
        for name in ("attestation.json", "REPORT.md"):
            shutil.copyfile(sealed / name, out / name)
        config_name = config.name(config.path)
    replayed = _replay_elsewhere(bundle, config_name, out / "attestation.json", jobs)
    progress(f"replay       {'identical' if replayed['identical'] else 'DIFFERENT'}")

    evidence = {
        "schema": "lemma-agent/evidence/v1",
        "provider": {"name": provider.name, "model": provider.model},
        "blind_context_sha256": shown.sources,
        "config": config_name,
        "turns": turns,
        "rounds": record.rounds,
        "rejected_by_lemma_gate": {"counts": record.counts(), "list": record.rejections},
        "plan_trace": plan.trace(agreed, sva.labels(final)),
        "grade": grade,
        "replay": replayed,
        "wall_seconds": round(time.monotonic() - started),
    }
    _write(out / "evidence.json", evidence)
    return evidence


def _round(session: AgentSession, text: str, turn: int, record: Record) -> tuple[dict, str]:
    """Judge one proposal. Remove what the tools reject, then grade the rest."""
    feedback: dict = {"rejected_text": [], "unsound": [], "unproven": [], "vacuous": [],
                      "reasons": [], "tuning": None, "surviving_mutants": []}  # fmt: skip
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
            feedback["surviving_mutants"] = detail["surviving_mutants"]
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
            return feedback, text  # for example a timeout of the covers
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


def _replay_elsewhere(bundle: Path, config_name: str, expected: Path, jobs: int) -> dict:
    """Run the bundle in another process and another directory, and compare the bytes."""
    with tempfile.TemporaryDirectory(prefix="lemma-replay-") as scratch:
        command = [sys.executable, "-m", "lemma_agent", "replay", "--bundle", str(bundle.resolve()),
                   "--config", config_name, "--out", scratch, "--jobs", str(jobs)]  # fmt: skip
        done = subprocess.run(command, capture_output=True, text=True, check=False)
        found = Path(scratch) / "attestation.json"
        if not found.is_file():
            raise AgentError(f"the replay did not finish: {done.stderr.strip()[-500:]}")
        first, second = expected.read_bytes(), found.read_bytes()
    return {
        "identical": first == second,
        "file_sha256": sha(first.decode()),
        "replayed_file_sha256": sha(second.decode()),
    }


def replay(bundle: Path, config_name: str, out: Path, jobs: int) -> dict:
    """Run the full gate on a sealed bundle, from a fresh copy in a new directory."""
    with tempfile.TemporaryDirectory(prefix="lemma-bundle-") as scratch:
        copy = Path(scratch) / "bundle"
        shutil.copytree(bundle, copy)
        proposal = (copy / PROPOSAL).read_text(encoding="utf-8")
        config = load(copy / config_name)
        attestation = pipeline.run_check(config, Path(scratch) / "out", jobs, {PROPOSAL: proposal})
        out.mkdir(parents=True, exist_ok=True)
        for name in ("attestation.json", "REPORT.md"):
            shutil.copyfile(Path(scratch) / "out" / name, out / name)
    return attestation


def _write(path: Path, data: dict) -> None:
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    path.write_text(guard(text, path.name), encoding="utf-8")
