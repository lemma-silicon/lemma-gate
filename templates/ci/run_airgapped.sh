#!/bin/sh
# lemma-gate on a machine without a network.
#
#   On a machine with a network, in a checkout of lemma-gate:
#     templates/ci/run_airgapped.sh pack lemma-gate-0.9.0.tar.gz
#   Carry the .tar.gz, its .sha256 and this script over. Then, in your project:
#     run_airgapped.sh run lemma-gate-0.9.0.tar.gz path/to/lemma.yaml lemma-air
#
# "run" checks the hash, loads the image, and starts it with no network, a read-only file system,
# no capabilities, and your own user. The project is mounted read-only. Only the last argument, a
# new directory, is written: attestation.json, REPORT.md, report.html, SARIF, JUnit, UCIS and the
# kit. The exit code is that of the gate: 0 PASS, 1 FAIL, 2 the gate could not run.
#
# LEMMA_GATE_WORKERS  solvers at once, one for each 4 GB of memory; default 2
# LEMMA_GATE_IMAGE    name of the image; default lemma-gate:airgapped
# LEMMA_GATE_MODE     observe, advisory or enforce, see docs/CI_FORMATS.md; default: the verdict
set -eu
image=${LEMMA_GATE_IMAGE:-lemma-gate:airgapped}

fail() { echo "run_airgapped.sh: $1" >&2; exit 2; }
sha256() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1
}
command -v docker >/dev/null 2>&1 || fail "docker is not on PATH"

case "${1:-}" in
pack)
  [ $# -eq 2 ] || fail "usage: pack ARCHIVE.tar.gz"
  source=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
  [ -f "$source/Dockerfile" ] || fail "run this in a checkout of lemma-gate"
  docker image inspect "$image" >/dev/null 2>&1 || docker build -t "$image" "$source"
  docker save -o "$2.tar" "$image"
  gzip -c "$2.tar" > "$2"
  rm "$2.tar"
  sha256 "$2" > "$2.sha256"
  echo "$2  sha256 $(cat "$2.sha256")"
  ;;
run)
  [ $# -eq 4 ] || fail "usage: run ARCHIVE.tar.gz path/to/lemma.yaml NEW_DIRECTORY"
  [ -f "$2" ] && [ -f "$2.sha256" ] || fail "$2 and $2.sha256 must be there"
  [ "$(sha256 "$2")" = "$(cat "$2.sha256")" ] || fail "$2 does not have the hash in $2.sha256"
  [ -f "$3" ] || fail "there is no $3 below the current directory"
  case "$3" in /* | ../*) fail "name the config relative to the root of the project" ;; esac
  [ ! -e "$4" ] || fail "$4 exists; name a new directory"
  mkdir -p "$4"
  out=$(CDPATH= cd -- "$4" && pwd)
  docker load -i "$2" >&2
  status=0
  # shellcheck disable=SC2016 # the variables are those of the container
  docker run --rm --network none --read-only --tmpfs /tmp:exec --cap-drop ALL \
    --security-opt no-new-privileges --user "$(id -u):$(id -g)" \
    -e HOME=/tmp -e GIT_CONFIG_COUNT=1 -e GIT_CONFIG_KEY_0=safe.directory -e GIT_CONFIG_VALUE_0='*' \
    -v "$PWD:/project:ro" -v "$out:/out" -w /project --entrypoint sh "$image" -c '
      set -eu
      code=0
      lemma-gate check --config "$1" --out /out/run --max-workers "$2" ${3:+--mode "$3"} || code=$?
      case "$code" in 0|1|3) ;; *) exit "$code" ;; esac
      lemma-gate report --attestation /out/run/attestation.json --out /out/report.html
      lemma-gate export --attestation /out/run/attestation.json --config "$1" --out-dir /out
      cp /out/run/attestation.json /out/run/REPORT.md /out/
      exit "$code"' sh "$3" "${LEMMA_GATE_WORKERS:-2}" "${LEMMA_GATE_MODE:-}" || status=$?
  echo "exit code $status, results in $4"
  exit "$status"
  ;;
*) fail "usage: pack ARCHIVE.tar.gz | run ARCHIVE.tar.gz CONFIG NEW_DIRECTORY" ;;
esac
