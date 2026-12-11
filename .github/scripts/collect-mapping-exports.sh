#!/usr/bin/env bash
set -euo pipefail

out=${1:?pass the export directory}
tags=$(jq -r '.codemeta_tags[]' src/codemeta_drift/curated.json)
mkdir -- "$out"
for tag in $tags; do
  cp -- "examples/mapping-$tag.json" "$out/"
done
cd -- "$out"
sha256sum mapping-*.json >SHA256SUMS
