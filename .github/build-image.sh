#!/bin/sh
# Build the image. The registry, the Ubuntu mirrors and the server with the tools do not always
# answer, so a build that fails is repeated. A real error in the Dockerfile fails each time.
set -u
for wait in 20 60 180 0; do
  docker build -t "${1:-lemma-gate}" . && exit 0
  echo "the build failed; the next one starts in $wait s" >&2
  sleep "$wait"
done
exit 1
