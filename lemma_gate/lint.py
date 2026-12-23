"""Strict lint and elaboration with Verilator."""

from __future__ import annotations

import os
import re
from pathlib import Path

from .config import Config
from .tools import run

_MESSAGE = re.compile(
    r"^%(?P<severity>Warning|Error)(?:-(?P<rule>\w+))?: "
    r"(?:(?P<file>[^\s:]+):(?P<line>\d+):(?:(?P<column>\d+):)? )?(?P<text>.*)$",
    re.MULTILINE,
)


def check(config: Config, extra_sva: tuple[Path, ...] = ()) -> dict:
    """Lint the RTL with every warning on, then elaborate it with the SVA attached.

    The second run takes the SVA as the user wrote it. So a second, independent
    front end also reads the properties before they are lowered for Yosys.
    """
    base = config.path.parent
    names = {p: os.path.relpath(p, base) for p in config.inputs}
    common = ["verilator", "--lint-only", "--quiet", "--top-module", config.top]
    common += [f"-D{k}={v}" if v else f"-D{k}" for k, v in sorted(config.defines.items())]
    common += [f"-G{k}={v}" for k, v in sorted(config.parameters.items())]
    common += [f"-I{d}" for d in sorted({os.path.dirname(names[h]) or "." for h in config.headers})]
    rtl = [names[p] for p in config.rtl]
    # The place of the output directory must not change the attestation.
    extra = {os.path.relpath(p, base): f"<output directory>/proposal/{p.name}" for p in extra_sva}
    sva = [names[p] for p in config.sva] + list(extra)

    waivers = [f"-Wno-{rule}" for rule in config.lint.waive]
    strict = _run([*common, "-Wall", *waivers, *rtl], base)
    attached = _run([*common, "--assert", "-Wno-fatal", *rtl, *sva], base, extra)
    passed = strict["exit_code"] == 0 and not strict["messages"] and attached["exit_code"] == 0
    return {
        "status": "PASS" if passed else "FAIL",
        "waived": list(config.lint.waive),
        "rtl_strict": strict,
        "rtl_with_sva": attached,
    }


def _run(command: list[str], cwd: Path, shown_as: dict[str, str] | None = None) -> dict:
    code, output = run(command, cwd, timeout=600)
    messages = parse(output)
    for path, name in (shown_as or {}).items():
        command = [name if word == path else word for word in command]
        messages = [
            {k: v.replace(path, name) if isinstance(v, str) else v for k, v in m.items()}
            for m in messages
        ]
    return {"command": " ".join(command), "exit_code": code, "messages": messages}


def parse(output: str) -> list[dict]:
    messages = []
    for match in _MESSAGE.finditer(output):
        if match["text"].startswith("Exiting due to"):
            continue
        messages.append(
            {
                "severity": match["severity"].lower(),
                "rule": match["rule"] or "",
                "file": match["file"] or "",
                "line": int(match["line"] or 0),
                "message": match["text"],
            }
        )
    return messages
