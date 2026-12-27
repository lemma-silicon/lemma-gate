"""A one-entry buffer, small enough that a full gate run takes a few seconds."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from lemma_gate import report

RTL = """\
module slot (
    input  logic       clk,
    input  logic       rst_n,
    input  logic       in_valid,
    output logic       in_ready,
    input  logic [3:0] in_data,
    output logic       out_valid,
    input  logic       out_ready,
    output logic [3:0] out_data
);
  assign in_ready = !out_valid;
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) out_valid <= 1'b0;
    else if (in_valid && in_ready) out_valid <= 1'b1;
    else if (out_ready) out_valid <= 1'b0;
  end
  always_ff @(posedge clk) if (in_valid && in_ready) out_data <= in_data;
endmodule
"""

PORTS = ["clk", "rst_n", "in_valid", "in_ready", "in_data", "out_valid", "out_ready", "out_data"]
AT = "@(posedge clk) disable iff (!rst_n)"
GOOD = f"""
  a_hold: assert property ({AT} out_valid && !out_ready |=> out_valid && $stable(out_data));
  a_load: assert property ({AT} in_valid && in_ready |=> out_valid && out_data == $past(in_data));
  a_done: assert property ({AT} out_valid && out_ready |=> !out_valid);
  a_idle: assert property ({AT} !in_valid && !out_valid |=> !out_valid);
  a_ready: assert property ({AT} in_ready == !out_valid);
  a_reset: assert property (@(posedge clk) !rst_n |-> !out_valid);
  c_full: cover property ({AT} out_valid && !out_ready);
"""


def checker(body: str, name: str = "slot_sva", bind: bool = True) -> str:
    ports = ", ".join(f"input logic {'[3:0] ' if 'data' in p else ''}{p}" for p in PORTS)
    text = f"module {name} ({ports});\n{body}\nendmodule\n"
    links = ", ".join(f".{p}({p})" for p in PORTS)
    return text + (f"bind slot {name} u_{name} ({links});\n" if bind else "")


def lasting(record: Path) -> str:
    """The text of an attestation that has to be the same each time: all of it but the telemetry."""
    return report.text(report.without_telemetry(json.loads(record.read_text(encoding="utf-8"))))


@pytest.fixture
def certified_record() -> dict:
    """A real record of LVEF 2.0, see tests/data/README.md."""
    path = Path(__file__).parent / "data/lvef_2_0/axil_regs.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def project(tmp_path: Path):
    """Return a function that writes a project and gives the path of its lemma.yaml."""

    def make(
        body: str = GOOD, design: str = RTL, bind: bool = True, files: dict | None = None,
        **sections,
    ) -> Path:  # fmt: skip
        directory = tmp_path / "project"
        directory.mkdir(exist_ok=True)
        for name, text in (files or {}).items():
            (directory / name).write_text(text)
        (directory / "slot.sv").write_text(design)
        (directory / "slot_sva.sv").write_text(checker(body, bind=bind))
        config = {
            "version": 1,
            "top": "slot",
            "clock": "clk",
            "reset": {"signal": "rst_n", "active": "low"},
            "rtl": ["slot.sv"],
            "sva": ["slot_sva.sv"],
            "formal": {"depth": 6},
            "mutation": {"seed": 7, "tuning_threshold": 0.5, "held_out_threshold": 0.5},
        }
        for key, value in sections.items():
            old = config.get(key)
            merge = isinstance(old, dict) and isinstance(value, dict)
            config[key] = {**old, **value} if merge else value
        path = directory / "lemma.yaml"
        path.write_text(yaml.safe_dump(config))
        return path

    return make


def pytest_collection_modifyitems(items):
    """Without the tools, the EDA tests are skipped, and pytest reports each skip."""
    missing = [t for t in ("verilator", "yosys", "sby", "z3", "bitwuzla") if not shutil.which(t)]
    if missing:
        for item in items:
            if "eda" in item.keywords:
                item.add_marker(pytest.mark.skip(reason=f"not on PATH: {', '.join(missing)}"))
