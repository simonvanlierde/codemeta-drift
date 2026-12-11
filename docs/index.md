---
description: "Start here: check CodeMeta's files, use the reviewed mapping in a tool, or look up a crosswalk cell."
---

# Documentation

codemeta-drift checks where CodeMeta's mappings for citation and package formats work as written.
It is independent of the CodeMeta project. Start with the path that matches what you want to do.

## Check CodeMeta's files

You need Git and [uv](https://docs.astral.sh/uv/). Install the command, clone CodeMeta, then check
its working tree and its 4.0 release:

```sh
uv tool install codemeta-drift
git clone https://github.com/codemeta/codemeta
codemeta-drift codemeta
codemeta-drift codemeta --ref 4.0
```

Each output line names the check, file, term and problem, and the command exits 1 when the files
disagree. The [checks reference](checks.md) explains each code. [Findings](findings.md) lists what
earlier snapshots had.

## Use the mapping in a tool

The reviewed mapping says where each CodeMeta term sits in each format. Download the newest
release's mapping for CodeMeta 4.0, check it against the release's checksums, and read one row:

```sh
base=https://github.com/simonvanlierde/codemeta-drift/releases/latest/download
curl -fsSLO "$base/mapping-4.0.json" && curl -fsSLO "$base/SHA256SUMS"
grep ' mapping-4.0.json$' SHA256SUMS | sha256sum -c -
jq -r '.rows[] | select(.format == "cff-1.2.0" and .term == "author") | .path' mapping-4.0.json
```

The last line prints `authors[]`. To pin a version, follow [Pin the export](mapping-export.md#pin-the-export).
[The file](mapping-export.md#the-file) holds the contract, [Read each format's paths](reading-formats.md)
covers formats that are not JSON or YAML trees, and the [test vectors](mapping-export.md#test-vectors)
check your resolver. The [write profiles](write-profiles.md) say where a writer puts a term in
DataCite XML, BibTeX and RIS.

## Look up a crosswalk cell

Open the [coverage page](https://simonvanlierde.com/codemeta-drift/). Its release selector applies to
all three views:

- **Lookup** searches CodeMeta's property table and crosswalk CSVs by property, published field or
  reviewed path. Select a row to see its source line and the review; a single match opens directly.
  A row's link keeps the release, CSV, type and property, as for
  [DataCite `author` at 4.0](https://simonvanlierde.com/codemeta-drift/?tag=4.0#reference/crosswalks%2FDataCite.csv/schema%3ACreativeWork/author).
  **CSV**, beside the format picker, opens the whole file.
- **Compare** shows the reviewed paths of two formats side by side. **Compare options** also lists
  terms with no path in either.
- **Matrix** shows the status of every reviewed cell.

**Upstream changes**, in the footer, compares CodeMeta's main branch with the newest release.
The [coverage notes](coverage.md) say what the counts cover and where the review reads CodeMeta
more narrowly. For example, the `identifier` column means the software's DOI.
