#!/bin/sh
# Is this lemma-gate appliance complete, unchanged and correct? It needs no network.
#
#   appliance/verify_appliance.sh ARCHIVE.tar.gz   the packed image of run_airgapped.sh, with its
#                                                  .sha256 beside it; it is loaded first
#   appliance/verify_appliance.sh                  the image lemma-gate:airgapped, already loaded
#   appliance/verify_appliance.sh --local          the tools on PATH, without a container
#
# The container gets no network, a read-only file system, no capabilities and your own user.
# selfcheck.py then compares every tool version and tool binary with APPLIANCE_MANIFEST.json, runs
# the gate on the reference example, and compares the digest of the result.
#
# With --local, macOS runs it in a sandbox without a network, and Linux in a network namespace of
# its own if the system lets a user make one. If not, the check says that the network is not off.
#
# Exit codes: 0 every check holds, 1 one does not, 2 the check did not run.
#
# LEMMA_GATE_IMAGE   name of the image; default lemma-gate:airgapped
# LEMMA_GATE_PYTHON  for --local: a Python with lemma-gate; default python3
set -eu
image=${LEMMA_GATE_IMAGE:-lemma-gate:airgapped}
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)

fail() { echo "verify_appliance.sh: $1" >&2; exit 2; }
sha256() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1
}

if [ "${1:-}" = "--local" ]; then
  python=${LEMMA_GATE_PYTHON:-python3}
  "$python" -c 'import lemma_gate' 2>/dev/null || fail "$python has no lemma-gate; set LEMMA_GATE_PYTHON"
  set -- "$here/selfcheck.py" --example "$here/../examples/axi_lite_handshake"
  if command -v sandbox-exec >/dev/null 2>&1; then
    exec sandbox-exec -p '(version 1)(allow default)(deny network*)' "$python" "$@"
  elif unshare --user --net true 2>/dev/null; then
    exec unshare --user --map-current-user --net "$python" "$@"
  fi
  exec "$python" "$@"
fi

[ $# -le 1 ] || fail "usage: verify_appliance.sh [ARCHIVE.tar.gz | --local]"
command -v docker >/dev/null 2>&1 || fail "docker is not on PATH; --local checks without it"
if [ $# -eq 1 ]; then
  [ -f "$1" ] && [ -f "$1.sha256" ] || fail "$1 and $1.sha256 must be there"
  [ "$(sha256 "$1")" = "$(cat "$1.sha256")" ] || fail "$1 does not have the hash in $1.sha256"
  echo "ok    archive    sha256 $(cat "$1.sha256")"
  docker load -i "$1" >&2
fi
docker image inspect "$image" >/dev/null 2>&1 || fail "there is no image $image; name the archive"
exec docker run --rm --network none --read-only --tmpfs /tmp:exec --cap-drop ALL \
  --security-opt no-new-privileges --user "$(id -u):$(id -g)" -e HOME=/tmp \
  --entrypoint /opt/lemma-gate/bin/python "$image" /opt/lemma-gate/appliance/selfcheck.py
