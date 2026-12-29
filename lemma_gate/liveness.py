"""``s_eventually`` on a finite design: a question about loops, asked as one about single cycles.

``a |-> s_eventually b`` fails only on a trace without an end, on which some attempt waits for ever.
A design has finitely many states. So if there is such a trace, there is one that goes to some
state, and comes back to it without having done in between what it owes: a lasso. This is the
reduction of Biere, Artho and Schuppan ("Liveness Checking as Safety Checking", FMICS 2002):

    - an input chooses one cycle, and a second set of registers stores the state of that cycle;
    - a flag remembers whether, since then, nothing was owed in some cycle;
    - the property fails if the state is the stored one again and that flag is still 0.

Each of these is a register next to the design, and the last line is an ordinary assertion. If PDR
or k-induction proves it, no lasso exists at any length, so the property holds on every infinite
trace. If it fails, the trace is the lasso itself. The bounded search looks at one cycle after the
other, so the lasso that it finds is as short as any.

An assumption with ``s_eventually`` is a fairness assumption. A lasso then counts only if what it
promises comes at least once in the loop. Without one, an environment that never answers is a legal
environment, and the lasso shows it.

Only registers and assumptions that the property can see are copied. A loop of these is enough,
because nothing else can reach them.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from . import engines, formal
from .history import Netlist, without_generated_names
from .lowering import FAIR_PREFIX, LIVE_PREFIX
from .mutate import Mutant
from .tools import ToolError, leaf, run, run_sby
from .trace import read_trace

SEARCH_DEPTH = 24  # cycles of the search for a short lasso, before the proof
_REGISTERS = ("$_DFF_P_", "$_DFF_N_", "$_FF_")
_FREE = ("$anyseq", "$anyconst", "$allconst", "$allseq")


@dataclass(frozen=True)
class Lasso:
    """A counterexample: ``stem`` cycles, and then ``loop`` cycles that repeat for ever."""

    stem: int
    loop: int
    rows: list[dict[str, str]] = field(default_factory=list)  # {port: bits} of each cycle

    def record(self) -> dict:
        return {"stem": self.stem, "loop": self.loop}


@dataclass(frozen=True)
class Found:
    status: str  # as engines.Answer has it
    lasso: Lasso | None = None
    message: str = ""


def check(workspace: formal.Workspace, label: str, mutant: Mutant | None = None) -> Found:
    """Does this property hold on every infinite trace of the design, or of a mutant?"""
    job = f"liveness/{mutant.id if mutant else 'golden'}_{label}"
    try:
        module = reduced(_netlist(workspace, job, mutant), label, workspace.fair)
    except ToolError as error:
        return Found("ERROR", message=str(error))
    workspace.write_text(f"{job}.json", json.dumps({"modules": {"lemma_live": module}}))
    config = workspace.config

    def write(own: str, engine: str, depth: int, mode: str = "prove") -> None:
        limit = (config.mutation if mutant else config.formal).timeout
        options = [f"mode {mode}", f"timeout {limit}", *([f"depth {depth}"] if depth else [])]
        script = ["read_json lemma_live.json", "prep -top lemma_live"]
        sections = {"options": options, "engines": [engine], "script": script,
                    "files": [f"lemma_live.json {job}.json"]}  # fmt: skip
        workspace.write_sections(own, sections)

    def search(depth: int) -> Lasso | None:
        write(f"{job}_search", "smtbmc bitwuzla", depth, "bmc")
        done = run_sby(f"{job}_search", workspace.path)
        return _lasso(workspace, f"{job}_search") if done.status == "FAIL" else None

    if lasso := search(max(SEARCH_DEPTH, config.formal.depth)):
        return Found("FAIL", lasso)
    answer = engines.prove(job, workspace.path, config.effort, write)
    if answer.status != "FAIL":
        message = answer.result.message if answer.result else ""
        return Found(answer.status, message=message)
    # PDR can find a longer one first. There is none in the depth above, and one of this length.
    longest = 1 + (answer.step or 0)
    return Found("FAIL", search(longest) or _lasso(workspace, answer.job))


def add(golden: dict, workspace: formal.Workspace, jobs: int) -> dict:
    """The result of ``formal.check_golden``, with the liveness properties of the suite in it.

    They are asked only if every other assertion holds: a design that breaks one has to change."""
    sound = golden["soundness"]
    if not workspace.live or sound["status"] != "PASS":
        return golden
    record = _verdicts(workspace, jobs)
    lines = {n: (f, k) for f, item in workspace.lowered.items() for n, k in item.lines.items()}
    failures, unproven = [], []
    for name, found in record["properties"].items():
        if found["status"] == "FAIL":
            lasso = found.get("lasso") or {"stem": 0, "loop": 0}
            place = ":".join(map(str, lines[name]))
            failures.append({"mode": "liveness", "assertion": name, "location": place,
                             "step": lasso["stem"] + lasso["loop"]})  # fmt: skip
        elif found["status"] != "PASS":
            unproven.append(name)
    why = _reasons(record)
    sound = {
        **sound, "status": "FAIL" if why else "PASS", "reasons": [*sound["reasons"], *why],
        "assertions": sorted([*sound["assertions"], *record["properties"]]),
        "unproven": sorted([*sound["unproven"], *unproven]),
        "failures": [*sound["failures"], *failures], "liveness": record,
    }  # fmt: skip
    return {**golden, "soundness": sound}


def _verdicts(workspace: formal.Workspace, jobs: int) -> dict:
    labels = sorted(workspace.live)
    with ThreadPoolExecutor(jobs) as pool:
        found = dict(zip(labels, pool.map(lambda n: check(workspace, n), labels), strict=True))
    return {
        "method": "liveness to safety (Biere, Artho and Schuppan, 2002): a copy of the state and "
                  "an unbounded proof that no loop leaves an attempt waiting",
        "fairness": sorted(workspace.fair),
        "properties": {
            name: {"status": f.status, **({"lasso": f.lasso.record()} if f.lasso else {})}
            for name, f in found.items()
        },
    }  # fmt: skip


def _reasons(record: dict) -> list[str]:
    """Why a design does not pass, in words."""
    out = []
    for name, found in record["properties"].items():
        if found["status"] == "FAIL":
            lasso = found.get("lasso") or {}
            out.append(f"liveness: {name} waits for ever, in a loop of {lasso.get('loop', '?')} "
                       f"cycles after {lasso.get('stem', '?')}")  # fmt: skip
        elif found["status"] != "PASS":
            out.append(f"liveness: no proof of {name}: {found['status']}")
    return out


def on_mutant(workspace: formal.Workspace, mutant: Mutant) -> tuple[str, str, Lasso | None]:
    """(status, property, lasso) of the first property that a mutant breaks. PASS: it breaks none,
    and that is proven. It is asked only if no other assertion sees the fault."""
    worst = "PASS"
    for label in sorted(workspace.live):
        found = check(workspace, label, mutant)
        if found.status == "FAIL":
            return "FAIL", label, found.lasso
        if found.status != "PASS" and worst != "TIMEOUT":
            worst = found.status
    return worst, "", None


# ------------------------------------------------------------------------ The netlist


def _netlist(workspace: formal.Workspace, job: str, mutant: Mutant | None) -> dict:
    """The flat design with the marks of its liveness properties, in single bits."""
    if mutant:
        workspace.stage_mutant(mutant)
    steps = [
        "flatten", "async2sync", "chformal -lower", "chformal -assert -remove",
        "chformal -assume -early", "chformal -cover -early", "memory_map", "opt_clean",
        "techmap t:$shiftx", "setundef -anyseq", "dffunmap", "simplemap t:$dff t:$ff",
        "opt_clean",
    ]  # fmt: skip
    folder = workspace.stage_sources(job, mutant)
    script = [*workspace.script(), *steps, "write_json netlist.json"]
    code, said = run(["yosys", "-q", "-p", "; ".join(script)], folder,
                     timeout=workspace.config.formal.timeout)  # fmt: skip
    if code != 0:
        raise ToolError(f"no netlist for the liveness of {job}: {said.strip()[-300:]}")
    found = json.loads((folder / "netlist.json").read_text(encoding="utf-8"))
    workspace.drop_sources(job)
    return found["modules"][workspace.config.top]


def reduced(module: dict, label: str, fair: Iterable[str] = ()) -> dict:
    """The module in which one assertion says that no lasso breaks the property."""
    module = without_generated_names(module)
    cells = module["cells"]
    marks = {leaf(n).split("$")[-1]: c for n, c in cells.items() if c["type"] == "$cover"}
    asked = [f"{LIVE_PREFIX}{label}", *(f"{FAIR_PREFIX}{name}" for name in sorted(fair))]
    if missing := [name for name in asked if name not in marks]:
        raise ToolError(f"not elaborated (is the checker bound?): {', '.join(missing)}")
    seeds = [marks[name]["connections"] for name in asked]
    _cut_down(module, {b for pins in seeds for pin in ("A", "EN") for b in pins[pin]})
    netlist = Netlist(module)
    state = []
    for cell in cells.values():
        if cell["type"] in _REGISTERS:  # one step is one cycle, whatever the clock is called
            cell["type"] = "$_FF_"
            for part in ("connections", "port_directions"):
                cell[part].pop("C", None)
            state += cell["connections"]["Q"]

    def named(name: str, width: int = 1, start: str = "") -> list:
        bits = netlist.wire(width)
        module["netnames"][name] = {
            "hide_name": 0, "bits": bits, "attributes": {"init": start} if start else {},
        }  # fmt: skip
        return bits

    choose = named("lemma_save")
    module["ports"]["lemma_save"] = {"direction": "input", "bits": choose}
    saved = named("lemma_saved", 1, "0")
    fresh = netlist.gate("$logic_not", 1, A=saved)
    saving = netlist.gate("$and", 1, named("lemma_saving"), A=choose, B=fresh)
    inside = netlist.gate("$or", 1, A=saving, B=saved)
    netlist.cell("$ff", "", {"WIDTH": format(1, "032b")}, D=inside, Q=saved)
    same = ["1"]
    if state:
        copy, following = named("lemma_copy", len(state)), netlist.wire(len(state))
        netlist.cell("$mux", "", {"WIDTH": format(len(state), "032b")},
                     A=copy, B=state, S=saving, Y=following)  # fmt: skip
        netlist.cell("$ff", "", {"WIDTH": format(len(state), "032b")}, D=following, Q=copy)
        same = netlist.gate("$eq", 1, A=state, B=copy)
    closed = netlist.gate("$and", 1, named("lemma_closed"), A=saved, B=same)
    flags = []
    for number, pins in enumerate(seeds):
        # Nothing is owed in this cycle. The mark counts only where it is switched on.
        met = netlist.gate("$and", 1, A=pins["A"], B=pins["EN"])
        flag = named(f"lemma_met_{number}", 1, "0")
        before = netlist.gate("$and", 1, A=flag, B=saved)
        now = netlist.gate("$and", 1, A=netlist.gate("$or", 1, A=met, B=before), B=inside)
        netlist.cell("$ff", "", {"WIDTH": format(1, "032b")}, D=now, Q=flag)
        flags.append(flag[0])
    stuck = netlist.gate("$logic_not", 1, A=[flags[0]])
    lasso = [closed[0], stuck[0], *flags[1:]]
    holds = netlist.gate("$logic_not", 1, A=netlist.gate("$reduce_and", 1, A=lasso))
    netlist.cell("$assert", f"lemma_no_lasso_{label}", {}, A=holds, EN=["1"])
    module["attributes"] = {"top": "1"}
    return module


def _cut_down(module: dict, seeds: set) -> None:
    """Leave the logic that the marks can see, and each assumption that shares some of it."""
    cells, ports = module["cells"], module["ports"]
    driver, reads = {}, {}
    for name, cell in cells.items():
        reads[name] = set()
        for pin, bits in cell["connections"].items():
            bits = [b for b in bits if isinstance(b, int)]
            if cell["port_directions"][pin] == "output":
                driver.update(dict.fromkeys(bits, name))
            elif not (pin == "C" and cell["type"] in _REGISTERS):
                reads[name].update(bits)

    def behind(some: set) -> tuple[set, set]:
        """(cells, bits) from which these bits come, also through registers."""
        found, bits, waiting = set(), set(), [b for b in some if isinstance(b, int)]
        while waiting:
            bit = waiting.pop()
            if bit in bits:
                continue
            bits.add(bit)
            name = driver.get(bit)
            if name is not None and name not in found:
                found.add(name)
                waiting += reads[name]
        return found, bits

    kept, bits = behind(seeds)
    left = {n: behind(reads[n]) for n, c in cells.items() if c["type"] == "$assume"}
    while near := [n for n, (_, own) in left.items() if not own.isdisjoint(bits)]:
        for name in near:
            own, more = left.pop(name)
            kept |= own | {name}
            bits |= more
    for name in [n for n in cells if n not in kept]:
        del cells[name]
    keeps = ("dff", "DFF", "latch", "LATCH", "$sr", "$mem", "init")
    kinds = {c["type"] for c in cells.values()} - {*_REGISTERS, *_FREE}
    unknown = {kind for kind in kinds if any(word in kind for word in keeps)}
    if unknown:
        raise ToolError(f"liveness cannot copy the state of {', '.join(sorted(unknown))}")
    for name in [n for n, p in ports.items() if p["direction"] != "input"]:
        del ports[name]  # a trace shows it by its net


def _lasso(workspace: formal.Workspace, job: str) -> Lasso | None:
    """The lasso in the trace of a job."""
    path = next(iter(sorted((workspace.path / job).glob("engine_*/trace*.vcd"))), None)
    if path is None:
        return None
    trace = read_trace(path)
    names = trace.top_signals()
    rows = [{n: trace.value(row, code) for n, code in names.items()} for row in trace.rows]
    first = next((k for k, r in enumerate(rows) if r.get("lemma_saving") == "1"), None)
    last = next((k for k, r in enumerate(rows) if r.get("lemma_closed") == "1"), None)
    if first is None or last is None:
        return None
    shown = [{n: v for n, v in r.items() if not n.startswith("lemma_")} for r in rows[:last]]
    return Lasso(first, last - first, shown)
