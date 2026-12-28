"""One elaboration for all mutants, and a simulation that kills most of them before any proof.

Every mutant of the design goes into one text (schemata.py), and that text is elaborated once. An
input of the result, ``mutsel``, says which mutant it is: 0 is the design, and k is mutant k. The
table in ``simulation/mutsel.json`` gives the file, line, syntax node and rule of each k.

Three things follow from that one netlist.

1. **Triage.** For each k, numbering.py works out what the select changes. A mutant that changes
   nothing is equal to the design, and two that change the same are twins. Before, each mutant was
   elaborated by itself for this.
2. **Simulation.** The netlist with the lowered assertions becomes a Verilator model. Each mutant
   runs on the same stimulus as the design: random inputs that keep the assume properties, the
   traces that reached the covers, and later the witnesses of the proofs on other mutants. If an
   assertion fails, the mutant is KILLED_SIM, with the cycle, the assertion and the stimulus.
3. **Facts for the proofs.** If an output differs from the design in the simulation while every
   assume property holds, the mutant is not equivalent, and no proof has to find that out.

What the simulation does not kill goes to the formal engine, as if there had been no simulation.
It can only add kills, and each of them is a trace that anybody can run again.

The model and the formal engine read the same netlist, made by the same commands of Yosys: resets
become synchronous, there is one step for each cycle, and a checker looks at the values from just
before the clock edge. A bit that is x in the source is 0 here. The formal engine lets it take any
value, so a kill with 0 is a kill there too.

Three controls guard the result. The text with every select at 0 must be proven equal to the
design. The design itself must run through all of the stimulus without a failure, before and after
the mutants. And the formal engine must confirm a few of the kills on mutants that it elaborates by
itself. If one of them fails, nothing of the simulation is used.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from . import equivalence, formal, multiclock, ports, schemata
from .mutate import Mutant
from .numbering import MEMORIES, REGISTERS, Loop, Numbering
from .tools import OutOfMemory, ToolError, run

FOLDER = "simulation"
SMALL = 1_000_000  # mutants times cells that one process does in some seconds
LOOP = "loop"
ROUNDS = 12  # how often mutants are taken out that a tool refuses, before the rest goes alone
_ERROR = re.compile(r"^(?P<file>\S+?):(?P<line>\d+)(?::\d+)?: (?:fatal )?(?:error|ERROR): ", re.M)
_ADDRESS = re.compile(r'"addr": ?\d+|"\d+ ')


class Unbuilt(ToolError):
    """There is no meta-mutant of this design. The message says why."""


@dataclass
class Meta:
    """The text of every mutated file with its mutants, and the number of each mutant."""

    workspace: formal.Workspace
    files: dict[str, schemata.Text]
    numbers: dict[str, int]  # {mutant: mutsel}
    alone: list[Mutant]  # those that are elaborated by themselves
    refused: dict[str, str] = field(default_factory=dict)  # {mutant: why it is not in the text}
    design: dict = field(default_factory=dict)  # the flat netlist without the checkers

    @property
    def wires(self) -> dict[tuple[str, int], str]:
        return {place: m for text in self.files.values() for m, place in text.selects.items()}


def build(workspace: formal.Workspace, mutants: Iterable[Mutant], jobs: int) -> Meta:
    """Put the mutants into one text and elaborate it. A mutant that a tool refuses there is taken
    out, and is then elaborated alone."""
    config = workspace.config
    if config.frontend != "slang":
        raise Unbuilt("the front end is sv2v")
    mutants = list(mutants)
    sources = {config.name(p): p.read_text(encoding="utf-8") for p in config.mutated}
    made = {
        name: schemata.Schemata(text, [m for m in mutants if m.file == name], number)
        for number, (name, text) in enumerate(sources.items())
    }
    placed = {m.id for one in made.values() for m in one.placed}
    refused = {m.id: "no form for this edit" for m in mutants if m.id not in placed}
    for _ in range(ROUNDS):
        texts = {name: one.text(refused) for name, one in made.items()}
        for name, text in texts.items():
            workspace.write_text(f"{FOLDER}/src/{name}", text.source)
        design, said = _elaborated(workspace, texts)
        if design is not None:
            break
        blamed = {}
        for error in _ERROR.finditer(said):
            name = _name(error["file"], texts)
            owner = texts[name].owner(int(error["line"])) if name else None
            if owner:
                line = said[error.start() :].splitlines()[0]
                blamed[owner] = line.partition(": ")[2].strip()[:160]
        if not blamed:  # the message is about a line of the design
            files = {n for e in _ERROR.finditer(said) if (n := _name(e["file"], texts))}
            blamed = {
                m.id: "its file does not elaborate with all of the mutants" for m in mutants
                if m.file in files and m.id not in refused
            }  # fmt: skip
        if not blamed:
            raise Unbuilt(f"the text with all mutants does not elaborate: {said.strip()[-300:]}")
        refused |= blamed
    else:
        raise Unbuilt(f"the text with all mutants does not elaborate after {ROUNDS} tries")
    ordered = sorted((m for m in mutants if m.id not in refused),
                     key=lambda m: (m.file, m.start, m.end, m.id))  # fmt: skip
    numbers = {m.id: k for k, m in enumerate(ordered, 1)}
    return Meta(workspace, texts, numbers, [m for m in mutants if m.id in refused], refused, design)


def _name(path: str, texts: dict[str, schemata.Text]) -> str | None:
    name = path.removeprefix(f"../{FOLDER}/src/")
    return name if name != path and name in texts else None


def swapped(workspace: formal.Workspace, names: Iterable[str]) -> dict[str, str]:
    """{name of a source: its path from the folder ``src``} for the texts with the mutants."""
    return {name: f"../{FOLDER}/src/{name}" for name in names}


def _elaborated(
    workspace: formal.Workspace, texts: dict[str, schemata.Text]
) -> tuple[dict | None, str]:
    """(the flat netlist of the design with its mutants, "") or (None, what the tool said)."""
    config, paths = workspace.config, swapped(workspace, texts)
    files = [paths.get(name, name) for name in workspace.job_sources(sva=False)]
    arguments = ports.arguments(config)
    folder = workspace.path / "src"
    # slang alone takes a tenth of a second and names every error at once.
    code, said = run(["slang", "-q", "--lint-only", "--error-limit", "0", "--top", config.top,
                      *arguments, *files], folder, timeout=config.formal.timeout)  # fmt: skip
    if code != 0 and _ERROR.search(said):
        return None, said
    words = [*workspace.reader(circuit=True), "--top", config.top, *arguments, *files]
    target = workspace.path / FOLDER / "design.json"
    steps = [" ".join(words), *workspace.prep_steps(flatten=True),
             *(multiclock.netlist_steps() if config.multiclock else ["async2sync"]),
             "opt_clean", f"write_json ../{FOLDER}/design.json"]  # fmt: skip
    code, said = run(["yosys", "-q", "-p", "; ".join(steps)], folder,
                     timeout=config.formal.timeout)  # fmt: skip
    if code != 0:
        return None, said
    found = json.loads(target.read_text(encoding="utf-8"))["modules"][config.top]
    target.unlink()
    return found, ""


# --------------------------------------------------------------------- What a select changes


def select_bits(module: dict, meta: Meta) -> dict[str, list[int]]:
    """{mutant: the bits of its select}, one for each instance of its module."""
    wires = meta.wires
    found: dict[str, list[int]] = {}
    for name, net in module["netnames"].items():
        leaf = name.rsplit(".", 1)[-1]
        if leaf.startswith(schemata.SELECT):
            for index, bit in enumerate(net["bits"]):
                mutant = wires.get((leaf, index))
                if mutant and isinstance(bit, int):
                    found.setdefault(mutant, []).append(bit)
    return found


def marks(meta: Meta, jobs: int) -> dict[str, tuple[bool, str]]:
    """{mutant: (is its logic in the design, a hash of what it changes)} for each in the text.

    The hash is "" if the circuit stays the same, and equal for two mutants with the same circuit.
    It is ``LOOP`` if the mutant makes some logic depend on itself within a cycle.
    On a large design several processes share the work. Their answers do not depend on how many.
    """
    connect_holds(meta.design)
    _own_unknowns(meta.design)
    bits = select_bits(meta.design, meta)
    asked = [[m, bits.get(m, [])] for m in meta.numbers]
    folder = meta.workspace.path / FOLDER
    workers = min(jobs, 1 + len(asked) * len(meta.design["cells"]) // SMALL)
    if workers == 1:
        return _marked(meta.design, asked)
    source = folder / "marks.json"
    source.write_text(json.dumps({"module": meta.design, "asked": asked}), encoding="utf-8")

    def ask(k: int) -> dict:
        target = folder / f"marks_{k}.json"
        start = (f"import sys; sys.path.insert(0, {str(Path(__file__).parent.parent)!r}); "
                 "from lemma_gate.metamutant import worker; worker(*sys.argv[1:])")  # fmt: skip
        command = [sys.executable, "-c", start, str(source), str(target), str(k), str(workers)]
        code, said = run(command, folder, timeout=meta.workspace.config.formal.timeout)
        if code != 0:
            raise ToolError(f"the triage of the mutants stopped: {said.strip()[-300:]}")
        found = json.loads(target.read_text(encoding="utf-8"))
        target.unlink()
        return found

    try:
        with ThreadPoolExecutor(workers) as pool:
            parts = list(pool.map(ask, range(workers)))
    finally:
        source.unlink()
    return {m: tuple(found) for part in parts for m, found in part.items()}


def _marked(module: dict, asked: list, k: int = 0, workers: int = 1) -> dict:
    # Every process has to fix the selects of all mutants, and not only of its own.
    every = {b for _, bits in asked for b in bits}
    numbers = Numbering(module, dict.fromkeys(every, "0"))
    found = {}
    for mutant, bits in asked[k::workers]:
        used = any(numbers.readers.get(b) for b in bits)
        try:
            changed = numbers.change(dict.fromkeys(bits, "1"))
            found[mutant] = used, LOOP if numbers.has_loop(changed) else numbers.digest(changed)
        except Loop:
            found[mutant] = used, LOOP
        numbers.forget()
    return found


def worker(source: str, target: str, k: str, workers: str) -> None:
    """One process of ``marks``."""
    data = json.loads(Path(source).read_text(encoding="utf-8"))
    found = _marked(data["module"], data["asked"], int(k), int(workers))
    Path(target).write_text(json.dumps(found), encoding="utf-8")


def one_by_one(workspace: formal.Workspace, mutants: list[Mutant], jobs: int) -> dict[str, object]:
    """The same for mutants that are not in the text: None, () or a hash of the netlist.

    slang says in a fraction of a second whether a mutant elaborates and whether its tree differs
    from that of the design. Only what differs is given to Yosys. If slang cannot read the design,
    Yosys gets all of them.
    """
    if not mutants:
        return {}
    config = workspace.config
    sources = {config.name(p): p.read_text(encoding="utf-8") for p in config.mutated}
    golden_tree = _tree(workspace, "", "", "golden")
    golden: dict[str, str | None] = {}

    def look(mutant: Mutant) -> object:
        text = mutant.apply(sources[mutant.file])
        if golden_tree:
            tree = _tree(workspace, mutant.file, text, mutant.id)
            if tree is None:
                return None
            if tree == golden_tree:
                return ()
        found = workspace.netlist(mutant.file, text, mutant.id)
        return () if found == golden[mutant.file] else found

    for name in sorted({m.file for m in mutants}):
        golden[name] = workspace.netlist(name, sources[name], "golden")
    with ThreadPoolExecutor(jobs) as pool:
        return dict(zip([m.id for m in mutants], pool.map(look, mutants), strict=True))


def _tree(workspace: formal.Workspace, file: str, text: str, tag: str) -> str | None:
    """A hash of the syntax tree of slang, without the addresses in it. None if there is none."""
    config = workspace.config
    folder = workspace.path / FOLDER / "alone" / tag
    folder.mkdir(parents=True, exist_ok=True)
    changed, target = folder / "changed.sv", folder / "ast.json"
    changed.write_text(text, encoding="utf-8")
    # The sources as they were written. With sv2v the engines read another file.
    names = [config.name(p) for p in config.rtl]
    files = [str(changed) if n == file else n for n in names]
    command = ["slang", "-q", "--top", config.top, *ports.arguments(config), *files,
               "--ast-json", str(target)]  # fmt: skip
    code, _ = run(command, workspace.path / "src", timeout=config.formal.timeout)
    found = None
    if code == 0 and target.is_file():
        plain = _ADDRESS.sub('"', target.read_text(encoding="utf-8"))
        found = hashlib.sha256(plain.encode()).hexdigest()
    for path in (changed, target):
        path.unlink(missing_ok=True)
    folder.rmdir()
    return found


def _own_unknowns(module: dict) -> None:
    """An x in the netlist can have any value, and two of them can have two. So each gets a name of
    its own, and only the same x at the same place counts as equal."""
    free = 1 + max((b for c in module["cells"].values() for w in c["connections"].values()
                    for b in w if isinstance(b, int)), default=1)  # fmt: skip
    free = max(free, 1 + max((b for p in module["ports"].values() for b in p["bits"]
                              if isinstance(b, int)), default=1))  # fmt: skip
    for cell in module["cells"].values():
        for pin, bits in cell["connections"].items():
            if cell["port_directions"][pin] == "input" and not {"x", "z"}.isdisjoint(bits):
                cell["connections"][pin] = [
                    free + k if b in ("x", "z") else b for k, b in enumerate(bits)
                ]
                free += len(bits)


def state_bits(module: dict) -> dict[str, list[int]]:
    """{name: bits} of the registers and memories of a flat netlist, as the source names them.

    async2sync and clk2fflogic give a register a new, nameless output, and put multiplexers between
    it and the signal of the source. So from a nameless output the way goes on through them.
    """
    public: dict[int, str] = {}
    for name, net in sorted(module["netnames"].items()):
        if not net["hide_name"] and "lemma_" not in name:
            for bit in net["bits"]:
                if isinstance(bit, int):
                    public.setdefault(bit, name)
    through: dict[int, list[int]] = {}
    stored: list[int] = []
    for _, cell in sorted(module["cells"].items()):
        pins = cell["connections"]
        if cell["type"] == "$mux":
            for pin in ("A", "B"):
                for one, out in zip(pins[pin], pins["Y"], strict=True):
                    if isinstance(one, int) and isinstance(out, int):
                        through.setdefault(one, []).append(out)
        elif cell["type"] in REGISTERS or cell["type"] in MEMORIES:
            some = pins.get("Q" if cell["type"] in REGISTERS else "RD_DATA", [])
            stored += [b for b in some if isinstance(b, int)]
    found: dict[str, dict[int, None]] = {}
    for start in stored:
        now, seen = [start], {start}
        while now and not any(b in public for b in now):
            now = [n for b in now for n in through.get(b, []) if not (n in seen or seen.add(n))]
        for bit in now:
            if bit in public:
                found.setdefault(public[bit], {})[bit] = None
    return {name: list(bits) for name, bits in sorted(found.items())}


def connect_holds(module: dict) -> None:
    """Give each ``lemma_hold`` wire the register that it stands for.

    A register that an asynchronous reset does not touch keeps its value while the reset is active.
    In the text it is loaded with a wire of its own. After async2sync that wire goes through
    multiplexers to the output of the register, and there it meets what the register has stored.
    """
    holds = {
        bit for name, net in module["netnames"].items()
        if name.rsplit(".", 1)[-1].startswith(schemata.HOLD)
        for bit in net["bits"] if isinstance(bit, int)
    }  # fmt: skip
    if not holds:
        return
    stored = {b for c in module["cells"].values() if c["type"] in ("$dff", "$ff", "$_FF_")
              for b in c["connections"]["Q"]}  # fmt: skip
    through: dict[int, list[tuple[int, list]]] = {}
    for cell in module["cells"].values():
        if cell["type"] in ("$mux", "$pmux", "$_MUX_"):
            pins = cell["connections"]
            size = len(pins["Y"])
            for pin in ("A", "B"):
                for k, bit in enumerate(pins[pin]):
                    others = [pins["A"][k % size]] if pin == "B" else pins["B"][k::size]
                    if isinstance(bit, int) and isinstance(pins["Y"][k % size], int):
                        through.setdefault(bit, []).append((pins["Y"][k % size], others))
    meets: dict[int, int] = {}
    for hold in holds:
        waiting, seen = [hold], {hold}
        while waiting and hold not in meets:
            for following, others in through.get(waiting.pop(0), []):
                kept = next((o for o in others if o in stored), None)
                if kept is not None:
                    meets[hold] = kept
                    break
                if following not in seen:
                    seen.add(following)
                    waiting.append(following)
    for cell in module["cells"].values():
        for pin, bits in cell["connections"].items():
            if cell["port_directions"][pin] == "input" and not meets.keys().isdisjoint(
                b for b in bits if isinstance(b, int)
            ):
                cell["connections"][pin] = [meets.get(b, b) for b in bits]


# ------------------------------------------------------------------- The first control


def is_the_design(meta: Meta, prover: equivalence.Certifier) -> str:
    """How the text with every select at 0 is shown to be the design, or "" if it is not."""
    off = {}
    for name, text in meta.files.items():
        source = re.sub(rf"(\(\* keep \*\) wire \[\d+:0\] {schemata.SELECT}\w+);", r"\1 = '0;",
                        text.source)  # fmt: skip
        meta.workspace.write_text(f"{FOLDER}/off/{name}", source)
        off[name] = f"../{FOLDER}/off/{name}"
    try:
        return prover.text_is_design("mutsel_0", off)
    except OutOfMemory:
        raise
    except ToolError:
        return ""
