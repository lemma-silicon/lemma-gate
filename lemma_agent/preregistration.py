"""PREREGISTRATION.json: the rules of a run, fixed before the model is asked anything.

``contract`` computes what the file must say from the config, the inputs, the mutants and
the installed lemma-gate. ``check`` compares the file with it, and asks git whether the
file is committed as it is. Then nobody can choose a threshold, a model or a split of the
mutants after seeing a result without a second commit that shows it.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import lemma_agent
import lemma_gate
from lemma_agent import context
from lemma_gate import salt
from lemma_gate.config import Config

SCHEMA = "lemma-agent/preregistration/v1"
RULES = (
    "The first run that ends under this file is the result, PASS or FAIL.",
    "One model writes every assertion. There is no fallback to another model.",
    "After the first prompt, no person changes a setting, a threshold, a prompt or an assertion.",
    "lemma-gate removes a property that it rejects, and records it. Nobody else edits the suite.",
    "The model sees the listed documents, the port list, and traces of the ports. It never sees "
    "a line, a line number or an internal name of the RTL.",
    "The held-out mutants are graded once, after the last round. The model does not see the grade.",
)


class PreregistrationError(RuntimeError):
    """The run is not the one that was registered."""


def source_sha256() -> str:
    """One hash of all Python files of lemma-gate and lemma-agent."""
    digest = hashlib.sha256()
    for package in (lemma_gate, lemma_agent):
        folder = Path(str(package.__file__)).parent
        for path in sorted(folder.rglob("*.py")):
            name = path.relative_to(folder).as_posix()
            digest.update(f"{package.__name__}/{name}\0".encode())
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def contract(
    config: Config, specs: list[Path], interfaces: list[Path], commitments: dict, design: str
) -> dict:
    """``commitments`` are the sizes and the hashes of both splits of the mutants."""
    if config.agent is None:
        raise PreregistrationError("the config needs a section 'agent' that names the model")
    secret = salt.read()
    if not secret:
        raise PreregistrationError(f"set {salt.SALT_VARIABLE}, so that the split is hidden")
    mutation = config.mutation
    base = context.base_suite(config)
    environment = [config.name(p) for p in config.sva if config.name(p) not in base]
    scale = {}
    if mutation.scaled:
        commitments = dict(commitments)
        scale = {
            "design_scale": commitments.pop("design_scale"),
            "scaling": {
                "coi_targets": list(mutation.coi_targets),
                "sampling": mutation.sampling,
                "max_mutants_per_split": mutation.max_mutants_per_split,
                "cone_slicing": mutation.cone_slicing,
            },
        }
    return {
        "schema": SCHEMA,
        "design": design,
        "top": config.top,
        "agent": config.agent.record(mutation.certified),
        "witness_mode": config.witness_mode,
        "port_only_sva": config.port_only_sva,
        "base_suite": list(base) or "EMPTY (0 assertions)",
        **({"environment_without_assertions": environment} if environment else {}),
        **scale,
        "threshold_basis": mutation.threshold_basis,
        "tuning_threshold": mutation.tuning_threshold,
        "held_out_threshold": mutation.held_out_threshold,
        "mutants": {
            "seed": mutation.seed,
            **({"fault_classes": list(mutation.fault_classes)} if mutation.classified else {}),
            **commitments,
        },
        "salt_sha256": hashlib.sha256(secret.encode()).hexdigest(),
        "config_sha256": _sha(config.path),
        "inputs_sha256": {config.name(p): _sha(p) for p in config.inputs},
        "shown_to_the_model_sha256": context.build(config, specs, interfaces).sources,
        "lemma_gate": {"version": lemma_gate.__version__, "source_sha256": source_sha256()},
        "rules": list(RULES),
    }


def check(path: Path, current: dict) -> dict[str, str]:
    """Return {"sha256", "commit"} of the file, or raise if it does not describe this run."""
    registered = json.loads(path.read_text(encoding="utf-8"))
    current = {**current, "design": registered.get("design")}
    changed = sorted(k for k in registered | current if registered.get(k) != current.get(k))
    if changed:
        raise PreregistrationError(f"{path.name} does not describe this run: {', '.join(changed)}")
    folder = path.resolve().parent
    if _git(folder, "status", "--porcelain", "--", path.name):
        raise PreregistrationError(f"{path.name} is not committed as it is")
    commit = _git(folder, "log", "-1", "--format=%H", "--", path.name)
    if not commit:
        raise PreregistrationError(f"{path.name} is not committed")
    return {"sha256": _sha(path), "commit": commit}


def _git(folder: Path, *words: str) -> str:
    try:
        done = subprocess.run(
            ["git", *words], cwd=folder, env=salt.tool_environment(),
            capture_output=True, text=True, check=False,
        )  # fmt: skip
    except FileNotFoundError as error:
        raise PreregistrationError("git is not on PATH") from error
    if done.returncode != 0:
        raise PreregistrationError(f"git {words[0]}: {done.stderr.strip()[:200]}")
    return done.stdout.strip()


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
