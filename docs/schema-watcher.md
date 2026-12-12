---
description: "Compare downloaded format schemas with the mapping, draft review issues, and check that citesync's mapping pin is current."
---

# Preview schema changes and mapping pin updates

`watch` compares two downloaded schema directories and prints issue drafts as a
[JSON report](checks.md#read-json-output). It sends no requests and opens no issues.

```sh
codemeta-drift watch ../codemeta --tag 4.0 \
  --before previous-schemas --after new-schemas \
  --citesync-source ../citesync/src/citesync/MAPPING_SOURCE \
  --latest v0.12.0 --existing issue-titles.json
```

Only seven of the export's formats have a schema check, from six schema files. Each directory needs those files, named in
[`SCHEMA_FILES`](https://github.com/simonvanlierde/codemeta-drift/blob/main/src/codemeta_drift/conformance.py): CFF, pyproject, package.json,
Cargo and composer, plus the [verified Zenodo structural subset](https://github.com/simonvanlierde/codemeta-drift/blob/main/schemas/zenodo.json). `cff-preferred` rows are checked against the CFF file's `reference` definition. Both snapshots must come from the same sources. The command reads the reviewed
mapping from the selected CodeMeta tag, then checks its paths against the new schemas.
It lists broken mapped paths and new declared properties that have no row. New tables under pyproject's `tool`
need no row: they configure tools and hold no metadata. A new CFF `reference` field is listed under `references[]`
and `cff-preferred`, not a third time under `preferred-citation`. Local refs (including numeric array indices),
combined schemas and array item properties are followed; recursive schemas stop at the
first repeated node. Tuple arrays use both draft-07 `items` and modern `prefixItems`.
Mapped array containers and filter keys count as covered fields. Pattern properties and
external refs give no finite list of field names, so the preview does not enumerate them.

`issue-titles.json` is a JSON list of titles from both destination repositories, including
closed issues, or `-` for standard input. Supply `[]` for the first preview. Each draft has `repo`, `title` and `body`.
Schema findings get a stable fingerprint in the title. A second preview with the same
findings and existing titles emits no duplicate, and a closed title suppresses a draft too.

The pin check reads the `tag` line in citesync's `MAPPING_SOURCE`. It drafts a citesync
issue when that tag is older than `--latest`. Equal and newer pins get
no issue. Release tags must use `vMAJOR.MINOR.PATCH` or `MAJOR.MINOR.PATCH`. citesync writes the
`git describe` label, such as `v0.11.0-11-g90ad62e`, when it vendors an unreleased commit. That label counts
as its base release, so it is behind only a later release. The hash check below needs a `commit` line with a
describe label, since GitHub can't read files at the label; the version check does not. Other refs and prereleases are errors: their release order is unknown.

The poll also compares each `sha256` line of `MAPPING_SOURCE` with the hash of that file as
published in codemeta-drift at the pinned commit, read from the optional `commit` line, or else at the tag. A mismatch drafts a citesync issue titled
"Update mapping pin hash for <file> at <tag>" that names the file. A malformed line drafts
"Malformed MAPPING_SOURCE line in citesync: <line>", and a pinned file that the tag does not contain drafts
"Pinned <file> is not in codemeta-drift <tag>". A file over 1 MB, which the contents API sends without content,
drafts "Pinned <file> could not be checked at <tag>". The poll's `--root` option names a codemeta-drift checkout
(default `.`).

The poll runs five sections on their own: schemas, pin version, pin hashes, Zenodo importer and CodeMeta tags.
Each request is retried once after a server error, network error (a dropped connection included) or timeout.
When a section still fails, for example on a server error or a pin that is not a release, it becomes a codemeta-drift
draft titled "Schema watcher could not run" plus the section name, with the error as its body. The other sections'
drafts are kept. The poll writes every draft to `--out` and prints each could-not-run draft to standard error. It
never publishes them: it exits 1, and the weekly run's failure issue reports the red run.

The weekly [schema watcher workflow](https://github.com/simonvanlierde/codemeta-drift/blob/main/.github/workflows/schema-watch.yml) polls the
existing public schema sources, the latest CFF and Composer releases, CodeMeta's tags, the latest stable
codemeta-drift release and citesync's pin. When publishing is set up, it opens the drafts as issues.
[Development](development.md#schema-watcher-workflow) covers running the poll locally and
publishing.

Only the latest numeric CodeMeta tag gets a missing-export draft. The six bundled schema files (five upstream
copies and the Zenodo subset) stay the baseline until refreshed, and draft fingerprints suppress repeat reports against it.

Zenodo has no complete public JSON Schema, so the watcher uses [verified structural path coverage](zenodo-schema.md).
A change to the importer source produces a review draft; it does not modify the subset or the mapping.

The [offline change-and-recovery example](schema-recovery.md) induces a rename, deduplicates its review
and applies a synthetic approval. It changes no real pin.
