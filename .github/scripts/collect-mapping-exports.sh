#!/usr/bin/env bash
set -euo pipefail

out=${1:?pass the export directory}
tags=$(jq -r '.codemeta_tags[]' src/codemeta_drift/curated.json)
mkdir -- "$out"
for tag in $tags; do
  cp -- "examples/mapping-$tag.json" "$out/"
done
# The write profiles, and the schemas a consumer validates the files against.
cp -- examples/datacite-xml-write-4.7.json examples/bibliography-write-1.json "$out/"
cp -- src/codemeta_drift/{mapping.schema,mapping-vectors,datacite-xml-write.schema,bibliography-write.schema}.json "$out/"
cd -- "$out"
sha256sum -- *.json >SHA256SUMS
