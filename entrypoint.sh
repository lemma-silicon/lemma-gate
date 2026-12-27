#!/bin/sh
# GitHub Action entry point: run the gate, then publish the report and the outputs.
set -u
config="$1"
out="$2"
mode="${3:-}"

lemma-gate check --config "$config" --out "$out" ${mode:+--mode "$mode"}
code=$?

if [ -f "$out/attestation.json" ]; then
  # For the README, and for a later step that signs the record. Neither changes the result.
  lemma-gate badge --attestation "$out/attestation.json" --out "$out/badge.svg" >/dev/null || true
  lemma-gate export --attestation "$out/attestation.json" --config "$config" --format in-toto \
    --out-dir "$out" >/dev/null || true
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
    if [ -f "$out/PR_REVIEW_SUMMARY.md" ]; then
      cat "$out/PR_REVIEW_SUMMARY.md" >> "$GITHUB_STEP_SUMMARY"
    fi
    cat "$out/REPORT.md" >> "$GITHUB_STEP_SUMMARY"
  fi
  if [ -n "${GITHUB_OUTPUT:-}" ]; then
    python3.12 - "$out/attestation.json" >> "$GITHUB_OUTPUT" <<'PY'
import json, sys
data = json.load(open(sys.argv[1], encoding="utf-8"))
print(f"verdict={data['verdict']}")
print(f"disposition={data['disposition']}")
print(f"attestation-sha256={data['attestation_sha256']}")
PY
  fi
fi
exit "$code"
