#!/bin/sh
# GitHub Action entry point: run the gate, then publish the report and the outputs.
set -u
config="$1"
out="$2"

lemma-gate check --config "$config" --out "$out"
code=$?

if [ -f "$out/attestation.json" ]; then
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
    cat "$out/REPORT.md" >> "$GITHUB_STEP_SUMMARY"
  fi
  if [ -n "${GITHUB_OUTPUT:-}" ]; then
    python3.12 - "$out/attestation.json" >> "$GITHUB_OUTPUT" <<'PY'
import json, sys
data = json.load(open(sys.argv[1], encoding="utf-8"))
print(f"verdict={data['verdict']}")
print(f"attestation-sha256={data['attestation_sha256']}")
PY
  fi
fi
exit "$code"
