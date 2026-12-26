"""Scripts with which someone who has a commercial licence can check the generated SVA.

lemma-gate has not run these tools. What it does here is to read the RTL and ``bind_sva.sv`` with
two independent SystemVerilog front ends, slang in its strict IEEE 1800-2017 mode and Verilator.
Only if both accept them, the kit carries ``LABEL``.
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
from pathlib import Path

from .. import export
from ..config import Config
from ..tools import ToolError, run
from .evidence import Evidence, InteropError

LABEL = "ready for client-hosted verification; statically dual-parser verified"
NOT_CHECKED = "NOT dual-parser verified on this host, see MANIFEST.json"
SVA = "bind_sva.sv"
NEAR = 4  # directories between the kit and the inputs


def write(evidence: Evidence, folder: Path) -> list[Path]:
    config = evidence.config
    sva = _bind_sva(evidence)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / SVA).write_text(sva, encoding="utf-8")
    parsers = dual_parse(config, folder / SVA)
    both = all(p["status"] == "PASS" for p in parsers.values())
    status = LABEL if both else NOT_CHECKED
    root = _way(folder.resolve(), config.root)
    values = {
        "attestation": evidence.attestation["attestation_sha256"],
        "sva": hashlib.sha256(sva.encode()).hexdigest(),
        "root": root,
        "status": status,
    }
    files = {
        "vcs_check.sh": _shell(config, "vcs", _VCS, _vcs(config), values),
        "xcelium_check.sh": _shell(config, "xrun", _XRUN, _xcelium(config), values),
        "questa_formal.do": _tcl(export.questa(config, root), "questa_formal", values),
        "jasper_check.tcl": _tcl(export.jasper(config, root), "jaspergold", values),
        "README_VERIFY_60S.md": _readme(config, values, parsers),
    }
    hashes = {SVA: values["sva"]}
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
        hashes[name] = hashlib.sha256(text.encode()).hexdigest()
        if name.endswith(".sh"):
            (folder / name).chmod(0o755)
    manifest = {
        "schema": "lemma-gate/commercial-kit/v1",
        "design": config.top,
        "attestation_sha256": values["attestation"],
        "status": status,
        "commercial_tools_run_by_lemma_gate": [],
        "parsers": parsers,
        "files_sha256": hashes,
    }
    text = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    (folder / "MANIFEST.json").write_text(text, encoding="utf-8")
    return [folder / name for name in (*hashes, "MANIFEST.json")]


def _way(folder: Path, root: Path) -> str:
    """The path from the kit to the inputs, if they are close to each other.

    A long way would lead over the home directory and put its name into a file for others.
    """
    way = Path(os.path.relpath(root, folder))
    return way.as_posix() if way.parts.count("..") <= NEAR else "../rtl"


def _bind_sva(evidence: Evidence) -> str:
    """The hand-over file of the run. Its hash is in the attestation.

    ``lemma-gate mirror`` keeps the run in a folder of its own, below the attestation.
    """
    wanted = evidence.attestation["exports_sha256"].get(SVA)
    here = evidence.directory
    for folder in (here / "export", here, here / "run" / "export"):
        if (folder / SVA).is_file():
            text = (folder / SVA).read_text(encoding="utf-8")
            if hashlib.sha256(text.encode()).hexdigest() == wanted:
                return text
    raise InteropError(f"no {SVA} with the hash in the attestation is beside it")


# ------------------------------------------------------------------- Two front ends


def dual_parse(config: Config, sva: Path) -> dict[str, dict]:
    """{parser: result}. Both elaborate the RTL together with the checker, as it was written."""
    rtl = [config.name(p) for p in config.rtl]
    defines = [f"-D{k}={v}" if v else f"-D{k}" for k, v in sorted(config.defines.items())]
    folders = config.include_names
    include = [f"-I{folder}" for folder in folders]
    parameters = sorted(config.parameters.items())
    commands = {
        "slang": [
            "slang", "--lint-only", "--std", "1800-2017", "--top", config.top, *defines, *include,
            *(word for k, v in parameters for word in ("-G", f"{k}={v}")), *rtl,
        ],
        "verilator": [
            "verilator", "--lint-only", "--assert", "--quiet", "-Wno-fatal",
            "--top-module", config.top, *defines, *include,
            *(f"-G{k}={v}" for k, v in parameters), *rtl,
        ],
    }  # fmt: skip
    found = {}
    for name, command in commands.items():
        try:
            _, version = run([name, "--version"], config.root, timeout=60)
            code, output = run([*command, str(sva.resolve())], config.root, timeout=600)
        except ToolError as error:
            found[name] = {"status": "NOT_RUN", "reason": str(error)}
            continue
        errors = [line for line in output.splitlines() if "error" in line.lower()]
        found[name] = {
            "status": "PASS" if code == 0 else "FAIL",
            "version": version.strip().splitlines()[0],
            "command": shlex.join([*command, SVA]),
            "errors": [] if code == 0 else errors[:20],
        }
    return found


# ------------------------------------------------------------------------- Scripts

_VCS = "Synopsys VCS"
_XRUN = "Cadence Xcelium"


def _vcs(config: Config) -> list[str]:
    return [
        "vcs -full64 -sverilog -assert svaext -q -l compile.log -o simv",
        f"-top {config.top}",
        *(f"-pvalue+{config.top}.{k}={v}" for k, v in sorted(config.parameters.items())),
    ]


def _xcelium(config: Config) -> list[str]:
    return [
        "xrun -64bit -sv -elaborate -assert -l compile.log",
        f"-top {config.top}",
        *(f"-defparam {config.top}.{k}={v}" for k, v in sorted(config.parameters.items())),
    ]


def _shell(config: Config, program: str, tool: str, command: list[str], values: dict) -> str:
    folders = config.include_names
    words = [
        *command,
        *(f"+define+{k}{'=' + v if v else ''}" for k, v in sorted(config.defines.items())),
        *(f'+incdir+"$LEMMA_RTL_ROOT/{folder}"' for folder in folders),
        *(f'"$LEMMA_RTL_ROOT/{config.name(p)}"' for p in config.rtl),
        f'"$here/{SVA}"',
    ]
    call = " \\\n  ".join(words)
    version = "vcs -ID" if program == "vcs" else "xrun -version"
    return f"""#!/bin/sh
# Compile and elaborate {config.top} with the generated checker in {tool}.
# Generated by lemma-gate. Status: {values["status"]}.
# lemma-gate has NOT run {tool}. Check the options against the version that you have.
#
#   ./{"vcs" if program == "vcs" else "xcelium"}_check.sh          exit code 0: {tool} accepts it
#
# LEMMA_RTL_ROOT  where the RTL is; default: {values["root"]} from here
# LEMMA_WORK      where to work; default: a new directory below the current one
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
LEMMA_RTL_ROOT=${{LEMMA_RTL_ROOT:-$here/{values["root"]}}}
[ -d "$LEMMA_RTL_ROOT" ] || {{ echo "set LEMMA_RTL_ROOT to the RTL" >&2; exit 2; }}
LEMMA_RTL_ROOT=$(CDPATH= cd -- "$LEMMA_RTL_ROOT" && pwd)
work=${{LEMMA_WORK:-$PWD/lemma_{program}_check}}
command -v {program} >/dev/null 2>&1 || {{ echo "{program} is not on PATH" >&2; exit 2; }}

if command -v sha256sum >/dev/null 2>&1; then
  found=$(sha256sum "$here/{SVA}" | cut -d' ' -f1)
else
  found=$(shasum -a 256 "$here/{SVA}" | cut -d' ' -f1)
fi
if [ "$found" != "{values["sva"]}" ]; then
  echo "{SVA} is not the file that lemma-gate wrote" >&2
  exit 2
fi

mkdir -p "$work"
cd "$work"
version=$({version} 2>&1 | grep -v '^ *$' | head -n 1 | tr -d '"\\\\' || true)
status=0
{call} || status=$?

result=FAIL
[ "$status" -eq 0 ] && result=PASS
cat > lemma_receipt_{program}.json <<RECEIPT
{{
  "schema": "lemma-gate/receipt/v1",
  "tool": "{tool}",
  "tool_version": "$version",
  "step": "compile and elaborate",
  "result": "$result",
  "exit_code": $status,
  "design": "{config.top}",
  "bind_sva_sha256": "$found",
  "attestation_sha256": "{values["attestation"]}",
  "date_utc": "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
}}
RECEIPT
echo "$result  $work/lemma_receipt_{program}.json"
exit "$status"
"""


def _tcl(script: str, tool: str, values: dict) -> str:
    """The start script of export.py, with a receipt at its end."""
    # Not the Tcl command "clock": JasperGold has a command of its own with that name.
    now = "[exec date -u +%Y-%m-%dT%H:%M:%SZ]"
    receipt = f"""
# The receipt says that the script ran to its end. The verdict of each property is in the report
# of the tool: read it there.
set receipt [open lemma_receipt_{tool}.json w]
puts $receipt "{{"
puts $receipt "  \\"schema\\": \\"lemma-gate/receipt/v1\\","
puts $receipt "  \\"tool\\": \\"{tool}\\","
puts $receipt "  \\"step\\": \\"script completed\\","
puts $receipt "  \\"bind_sva_sha256\\": \\"{values["sva"]}\\","
puts $receipt "  \\"attestation_sha256\\": \\"{values["attestation"]}\\","
puts $receipt "  \\"date_utc\\": \\"{now}\\""
puts $receipt "}}"
close $receipt
"""
    return f"# Status: {values['status']}.\n" + script.rstrip() + "\n" + receipt


def _readme(config: Config, values: dict, parsers: dict[str, dict]) -> str:
    rows = "\n".join(
        f"| {name} | {p.get('version', '-')} | {p['status']} |" for name, p in parsers.items()
    )
    return f"""# Check the SVA for `{config.top}` in your own tools

**Status: {values["status"]}.**

Lemma Silicon has not run VCS, Xcelium, Questa Formal or JasperGold on these files. This kit lets
you do it on your own machine, with your own licence. Nothing leaves your network.

What was checked before you got it: two independent open-source front ends read the RTL together
with `{SVA}`, exactly as it is here.

| Front end | Version | Result |
| --- | --- | --- |
{rows}

## Run it

```sh
export LEMMA_RTL_ROOT=/path/to/rtl      # if the RTL is not in {values["root"]}
./vcs_check.sh                          # Synopsys VCS: compile and elaborate
./xcelium_check.sh                      # Cadence Xcelium: compile and elaborate
qverify -c -do "do questa_formal.do; exit"   # Siemens Questa Formal: prove
jg -batch jasper_check.tcl              # Cadence JasperGold: prove
```

The two shell scripts only compile and elaborate. For a block this small that is meant to take
about a minute. We could not measure it. The formal tools also start their proofs, which take
as long as they take.

## Read the receipt

Each script writes `lemma_receipt_<tool>.json` with the version of the tool, the result, the
SHA-256 of `{SVA}` and that of the attestation. The two hashes tie it to one run:

- `{SVA}`: `{values["sva"]}`
- attestation: `{values["attestation"]}`

If a tool rejects something, send us the receipt and the message, without your RTL. That is a
portability bug in lemma-gate.

## What a PASS means

- **VCS, Xcelium:** the checker compiles and binds to your RTL. No property was proven.
- **Questa Formal, JasperGold:** the script ran to its end. The status of each property is in the
  report of the tool.
- lemma-gate assumes that the reset is active in the first cycle. The formal scripts set up
  the same reset with the commands of the tool.
"""
