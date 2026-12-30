#!/bin/sh
# The offline life of the appliance, on a machine without a network: install, first report,
# viewing, upgrade from the previous release, and rollback to it. It writes a dated record.
#
#   appliance/test_offline_lifecycle.sh ARCHIVE.tar.gz NEW_DIRECTORY   the packed image, with its
#                                                 .sha256 beside it; it is loaded from the file
#   appliance/test_offline_lifecycle.sh --image NEW_DIRECTORY   the image is loaded already
#   appliance/test_offline_lifecycle.sh --local NEW_DIRECTORY   the tools on PATH, no container
#
# Run it in a checkout of lemma-gate that has the tag of the previous release. The container gets
# no network, a read-only file system, no capabilities and your own user, and no image is pulled.
# NEW_DIRECTORY gets every file of the run and OFFLINE_VALIDATION_RECORD.md.
#
# If Chrome is on this host, it opens the pages from the disk, behind a proxy that does not exist.
#
# Exit codes: 0 every check holds, 1 one does not, 2 the test did not run.
#
# LEMMA_GATE_IMAGE     name of the image; default lemma-gate:airgapped
# LEMMA_GATE_PREVIOUS  git tag of the previous release; default v1.1.0;
#                      v1.0.1 and v0.9.0 work too
# LEMMA_GATE_PYTHON    for --local: a Python with lemma-gate; default python3
# LEMMA_GATE_RUN_URL   an address for the record, for example that of the CI job
set -eu
image=${LEMMA_GATE_IMAGE:-lemma-gate:airgapped}
previous=${LEMMA_GATE_PREVIOUS:-v1.1.0}
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)

fail() { echo "test_offline_lifecycle.sh: $1" >&2; exit 2; }
sha256() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1
}

[ $# -eq 2 ] || fail "usage: test_offline_lifecycle.sh ARCHIVE.tar.gz | --image | --local NEW_DIRECTORY"
[ ! -e "$2" ] || fail "$2 exists; name a new directory"
git -C "$here" rev-parse -q --verify "$previous^{commit}" >/dev/null || fail "this checkout has no tag $previous"
mkdir -p "$2/previous_release"
out=$(CDPATH= cd -- "$2" && pwd)
git -C "$here/.." archive "$previous" lemma_gate | tar -xf - -C "$out/previous_release"

archive=""
if [ "$1" = "--local" ]; then
  python=${LEMMA_GATE_PYTHON:-python3}
  "$python" -c 'import lemma_gate' 2>/dev/null || fail "$python has no lemma-gate; set LEMMA_GATE_PYTHON"
  where="the tools on PATH, without a container"
  if command -v sandbox-exec >/dev/null 2>&1; then
    inside() { sandbox-exec -p '(version 1)(allow default)(deny network*)' "$python" "$here/lifecycle.py" "$@"; }
  else
    inside() { "$python" "$here/lifecycle.py" "$@"; }
  fi
  files=$out
  set -- --example "$here/../examples/axi_lite_handshake"
else
  command -v docker >/dev/null 2>&1 || fail "docker is not on PATH; --local tests without it"
  if [ "$1" != "--image" ]; then
    [ -f "$1" ] && [ -f "$1.sha256" ] || fail "$1 and $1.sha256 must be there"
    archive=$(sha256 "$1")
    [ "$archive" = "$(cat "$1.sha256")" ] || fail "$1 does not have the hash in $1.sha256"
    docker load -i "$1" >&2
  fi
  docker image inspect "$image" >/dev/null 2>&1 || fail "there is no image $image; name the archive"
  where="container of $image, $(docker image inspect -f '{{.Id}}' "$image" | cut -c1-19), --network none --read-only --cap-drop ALL --pull never"
  inside() {
    docker run --rm --pull never --network none --read-only --tmpfs /tmp:exec --cap-drop ALL \
      --security-opt no-new-privileges --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$out:/out" \
      --entrypoint /opt/lemma-gate/bin/python "$image" /opt/lemma-gate/appliance/lifecycle.py "$@"
  }
  files=/out
  set --
fi

status=0
inside run --previous "$files/previous_release" --out "$files" "$@" || status=$?
[ -f "$out/results.json" ] || fail "the checks did not run"

# A browser that can reach nothing. The page that has a script marks itself when it has run.
chrome=""
for name in google-chrome chromium "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"; do
  if command -v "$name" >/dev/null 2>&1; then chrome=$name; break; fi
done
if [ -n "$chrome" ]; then
  scratch=$(mktemp -d)
  dom=$scratch/page.txt
  list=""
  for page in report.html executive.html portfolio_report.html; do
    "$chrome" --headless=new --disable-gpu --no-sandbox --no-first-run --disable-background-networking \
      --disable-component-update --proxy-server=http://127.0.0.1:9 --user-data-dir="$scratch/profile" \
      --virtual-time-budget=2000 --dump-dom "file://$out/$page" > "$dom" 2>/dev/null || true
    ok=false
    drawings=$(grep -o '<svg' "$dom" | wc -l | tr -d ' ')
    grep -q '</html>' "$dom" && ok=true
    seen="rendered, drawings: $drawings"
    if [ "$page" = report.html ]; then
      if grep -q '<html[^>]*class="js"' "$dom"; then seen="$seen, and its own script ran"; else ok=false; fi
      [ "$drawings" -gt 0 ] || ok=false
    fi
    list="$list${list:+,}{\"page\": \"$page\", \"ok\": $ok, \"seen\": \"$seen\"}"
  done
  echo "[$list]" > "$out/browser.json"
  rm -rf "${scratch:?}"
fi

inside record --out "$files" --record "$files/OFFLINE_VALIDATION_RECORD.md" \
  --date "$(date -u +%Y-%m-%d)" --host "$(uname -s) $(uname -m)" --image "$where" \
  --archive "$archive" --source "${LEMMA_GATE_RUN_URL:-}" || status=1
exit "$status"
