"""A copy of the design that is easier to prove: every register also has a history register.

A checker on the ports often learns one cycle late what the design did. For example, whether
a write was accepted shows in the response. Its model of a register then holds what the
register held one cycle before. An invariant between the two needs that old value, and the
design does not store it, so an unbounded proof can run forever.

The copy stores it. For each register Q there are two new registers that take the value of Q
in every clock cycle, with the reset of Q. Signal correspondence (``scorr`` in ABC) then finds
that the model and the history register are equal.

Why a proof on the copy holds for the design:

- the new registers drive only one new assertion, which says that both hold the same value.
  Nothing of the design or of a checker reads them;
- "reset is active in the first cycle" becomes a gate in the reset line. That is the same
  restriction as the assumption that lemma-gate makes anyway.
"""

from __future__ import annotations

from .config import Config

GUARD = "lemma_history_equal"
_RESET_PINS = {"ARST": ("ARST_POLARITY", "ARST_VALUE"), "ALOAD": ("ALOAD_POLARITY",)}
_KINDS = ("$dff", "$dffe", "$adff", "$adffe", "$aldff", "$aldffe")


def without_generated_names(module: dict) -> dict:
    """Rename what Yosys named itself, such as $auto$opt_expr.cc:617$1234.

    The JSON does not say how far Yosys has counted. The next process counts from the start,
    and would fail on a name that is already there.
    """
    for kind in ("cells", "netnames"):
        module[kind] = {
            f"$lemma${kind}${k}" if name.startswith("$") else name: item
            for k, (name, item) in enumerate(module[kind].items())
        }
    return module


def add(module: dict, config: Config) -> dict:
    """Return the Yosys JSON of a flat module with the history registers."""
    module = without_generated_names(module)
    netlist = _Netlist(module)
    if config.reset:
        _reset_in_first_cycle(netlist, config)
    differ = []
    for name, cell in list(module["cells"].items()):
        # Only a register with a reset has a known first value, so only that one can match.
        if cell["type"] not in _KINDS or name.startswith("lemma_") or not _reset_pin(cell):
            continue
        first, second = (_history(netlist, cell) for _ in range(2))
        differ += netlist.gate("$ne", 1, A=first, B=second)
    if differ:
        same = netlist.gate("$logic_not", 1, A=differ)
        netlist.cell("$assert", GUARD, {}, A=same, EN=["1"])
    return module


def _reset_pin(cell: dict) -> str:
    return next((pin for pin in _RESET_PINS if pin in cell["connections"]), "")


def _history(netlist: _Netlist, cell: dict) -> list:
    pin = _reset_pin(cell)
    kept = ("CLK_POLARITY", "WIDTH", *_RESET_PINS[pin])
    wires = {"CLK": cell["connections"]["CLK"], pin: cell["connections"][pin]}
    if pin == "ALOAD":
        wires["AD"] = cell["connections"]["AD"]
    output = netlist.wire(len(cell["connections"]["Q"]))
    netlist.cell(
        {"ARST": "$adff", "ALOAD": "$aldff"}[pin], "",
        {key: cell["parameters"][key] for key in kept},
        **wires, D=cell["connections"]["Q"], Q=output,
    )  # fmt: skip
    return output


def _reset_in_first_cycle(netlist: _Netlist, config: Config) -> None:
    """Between the reset port and the design: active in the first cycle, then the port."""
    assert config.reset is not None
    module, name = netlist.module, config.reset.signal
    inner = module["ports"][name]["bits"]
    outer = netlist.wire(1)
    module["ports"][name]["bits"] = outer
    module["netnames"][name]["bits"] = outer
    module["netnames"]["lemma_reset"] = {"hide_name": 0, "bits": inner, "attributes": {}}
    started = netlist.wire(1, init="0")
    clock = module["ports"][config.clock]["bits"]
    netlist.cell("$dff", "", {"CLK_POLARITY": _bits(1), "WIDTH": _bits(1)},
                 CLK=clock, D=["1"], Q=started)  # fmt: skip
    if config.reset.active == "low":
        netlist.gate("$and", 1, inner, A=outer, B=started)
    else:
        waiting = netlist.gate("$logic_not", 1, A=started)
        netlist.gate("$or", 1, inner, A=outer, B=waiting)


class _Netlist:
    """New wires and cells for one module of Yosys JSON."""

    def __init__(self, module: dict):
        self.module, self._count = module, 0
        groups = [net["bits"] for net in module["netnames"].values()]
        groups += [port["bits"] for port in module["ports"].values()]
        groups += [b for c in module["cells"].values() for b in c["connections"].values()]
        self._next = max((b for g in groups for b in g if isinstance(b, int)), default=1) + 1

    def wire(self, width: int, **attributes: str) -> list:
        bits = list(range(self._next, self._next + width))
        self._next += width
        self.module["netnames"][f"lemma_wire_{bits[0]}"] = {
            "hide_name": 0, "bits": bits, "attributes": attributes,
        }  # fmt: skip
        return bits

    def cell(self, kind: str, name: str, parameters: dict, **wires: list) -> None:
        self._count += 1
        self.module["cells"][name or f"lemma_cell_{self._count}"] = {
            "hide_name": 0,
            "type": kind,
            "parameters": parameters,
            "attributes": {},
            "port_directions": {p: "output" if p in "QY" else "input" for p in wires},
            "connections": wires,
        }

    def gate(self, kind: str, width: int, output: list | None = None, **inputs: list) -> list:
        output = output or self.wire(width)
        parameters = {"Y_WIDTH": _bits(width)}
        for pin, bits in inputs.items():
            parameters |= {f"{pin}_SIGNED": _bits(0), f"{pin}_WIDTH": _bits(len(bits))}
        self.cell(kind, "", parameters, **inputs, Y=output)
        return output


def _bits(value: int) -> str:
    return format(value, "032b")
