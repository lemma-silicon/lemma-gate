#!/bin/bash
# crossbar-share.sh SHARE: one share of the certified grade of the crossbar, see lemma_gate/shares.py.
# The answers of earlier shares are in answers/, and this one adds its own. It may be cut off by the
# time limit: the complete run at the end then does the rest.
set -euo pipefail
mkdir -p answers
find answers -type f > known.txt # the shares that found these have uploaded them
while sleep 120; do
  echo "$(date -u +%H:%M) free: $(df -m . | awk 'END {print $4}') MB of disk," \
    "$(free -m | awk '/^Mem/ {print $7}') MB of memory;" \
    "$(find answers -name '*.tar.gz' | wc -l) answers"
done > machine.txt 2>&1 &
trap "kill $!" EXIT
code=0
docker run --rm --memory 14g --memory-swap 17g -e LEMMA_GATE_HELD_OUT_SALT -e PYTHONHASHSEED=0 \
  -v "$PWD:/repo:ro" -v "$PWD/answers:/answers" --entrypoint sh lemma-gate -c "
  cp -r /repo/benchmarks /work && cd /work
  timeout ${MINUTES:-320}m /opt/lemma-gate/bin/python replay_certified.py opentitan_xbar_main \
    --answers /answers --share $1 --jobs 3
  code=\$?
  chmod -R a+rwX /answers
  exit \$code" 2>&1 | tee log.txt || code=$?
xargs -r rm -f < known.txt
if [ $code = 124 ]; then
  echo "::warning::the share $1 did not finish; the complete run at the end does the rest"
  code=0
fi
exit $code
