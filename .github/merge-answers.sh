#!/bin/bash
# merge-answers.sh: put what the shares of this run have found from parts/ into answers/, one file
# after the other. Several shares can answer the same question. The download unpacks artifacts at the
# same time, so in one folder two of them could write one file at once and damage it.
set -euo pipefail
mkdir -p parts answers/machines
find parts -type f -name '*.tar.gz' -exec cp {} answers/ \;
find parts -type f -path '*/machines/*.json' -exec cp {} answers/machines/ \;
rm -rf parts
echo "$(find answers -name '*.tar.gz' | wc -l) answers of $(find answers/machines -name '*.json' | wc -l) machines"
