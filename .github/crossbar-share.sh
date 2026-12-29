#!/bin/bash
# crossbar-share.sh SHARE: one share of the certified grade of the crossbar, see lemma_gate/shares.py.
# The answers of earlier shares are in answers/, and this one adds its own. It may be cut off by the
# time limit: the complete run at the end then does the rest.
#
# With ONLY_SEARCH=1 it stops when every fault has been checked against the assertions. That step on
# one machine is what older releases measured, so this is the figure to compare with theirs.
set -euo pipefail
mkdir -p answers
find answers -type f > known.txt # the shares that found these have uploaded them
while sleep 120; do
  echo "$(date -u +%H:%M) free: $(df -m . | awk 'END {print $4}') MB of disk," \
    "$(free -m | awk '/^Mem/ {print $7}') MB of memory;" \
    "$(find answers -name '*.tar.gz' | wc -l) answers"
done > machine.txt 2>&1 &
note=$!
trap 'kill $note ${stop:-} 2>/dev/null || true' EXIT
if [ -n "${ONLY_SEARCH:-}" ]; then
  # The share notes its measurements every minute, so the last note is complete after 90 seconds.
  (until grep -q " searched " log.txt 2>/dev/null; do sleep 5; done; sleep 90; docker stop share) &
  stop=$!
fi
code=0
docker run --rm --name share --memory 14g --memory-swap 17g -e PYTHONHASHSEED=0 \
  -v "$PWD:/repo:ro" -v "$PWD/answers:/answers" --entrypoint sh lemma-gate -c "
  cp -r /repo/benchmarks /work && cd /work
  timeout ${MINUTES:-320}m /opt/lemma-gate/bin/python replay_certified.py opentitan_xbar_main \
    --answers /answers --share $1 --jobs 3
  code=\$?
  chmod -R a+rwX /answers
  exit \$code" 2>&1 | tee log.txt || code=$?
if [ -n "${ONLY_SEARCH:-}" ] && grep -q " searched " log.txt; then
  python3 - benchmarks/opentitan_xbar_main/certified/attestation.json answers/machines/golden-*.json answers/machines/proofs-*.json <<'EOF' | tee -a log.txt
import json, sys
record, *parts = (json.load(open(path)) for path in sys.argv[1:])
faults = sum(record["stages"]["mutation"][half]["total"] for half in ("tuning", "held_out"))
spent = sum(part["grading_s"] for part in parts)  # the simulation on the first machine, and the search
print(f"measured  {faults} faults in {spent:.0f} s with {parts[0]['workers']} workers"
      f" ({', '.join(f'{p['step']} {p['grading_s']:.0f} s' for p in parts)}):"
      f" {60 * faults / spent:.1f} faults/min, peak {max(p['peak_rss_mb'] for p in parts):.1f} MB")
EOF
  code=0
fi
xargs -r rm -f < known.txt # not before the summary, which reads the first machine's notes
if [ $code = 124 ]; then
  echo "::warning::the share $1 did not finish; the complete run at the end does the rest"
  code=0
fi
exit $code
