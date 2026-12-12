# Changelog

All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this
project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Upgrade

- Spell options in full: abbreviations such as `--js` are now usage errors (exit 2).
- Mapping schema 1.12 adds the citation terms `author.nameParticle` and `author.nameSuffix`. A 1.11 reader skips
  them; update the hub CLI before pinning, as it checks every term.
- Some paths now read more, so re-run your resolver tests before moving a pin: the `pep621` `codeRepository`
  labels are lower case and expect normalised `[project.urls]` keys, as `pkg-info` already did, and the `maven`
  `license` row gives each `license` element, not its `url`.
- Resolvers: a `[k=v]` filter compares booleans as `true` and `false`, and a null value never matches, so
  `[primary=true]` now selects `"primary": true` and `[k=None]` no longer selects `null`. A whole number
  compares as its digits, so `[n=2]` also selects `2.0`, and a number with a fraction never matches. This
  fixes the resolver to follow the grammar as written, so it ships in a minor. `mapping-vectors.json` now has
  `schema_version` 1.12: update your resolver and re-run it.
- `mapping-vectors.json` cases can carry a `format` key, the export format whose row the case tests. A
  consumer that checks the case keys accepts it; the `format` inside `raw_input` still names the parser.

### Added

- [Write profiles](docs/write-profiles.md) for DataCite 4.7 XML (`datacite-xml-write-4.7.json`) and BibTeX and RIS
  (`bibliography-write-1.json`) say where a writer puts a term when the read path is not enough. Each has a JSON
  Schema, `datacite-xml-write.schema.json` and `bibliography-write.schema.json`, in the package. The DataCite
  profile writes an SPDX licence with its SPDX id and scheme, so the export's licence path reads it back.
- Each GitHub release also carries both write profiles, their schemas, `mapping.schema.json` and
  `mapping-vectors.json`, all under the one `SHA256SUMS`, so a consumer can pin a release instead of a commit.
- `mapping-vectors.json` has a case of its own for every exported format, tagged with its `format`, on a row with
  a filter, a fallback or a list where the format has one. Before, a format counted as covered when another
  format's case used the same path.
- The mapping export has a `cff-1.2.0` `author.name` row, `authors[].name`, so a tool can read and write an
  author that is an organisation or team (`- name: Example Lab`) in CITATION.cff.
- The Zenodo `swhid` and `codeRepository` rows say what a writer adds to a `related_identifiers` entry:
  Zenodo's importer needs `relation` on every entry and ignores `scheme`.
- `cff-1.2.0` and `cff-preferred` rows for `author.nameParticle` (`name-particle`) and `author.nameSuffix`
  (`name-suffix`), so a tool can keep `van` and `Jr.` apart from the family name.
- A `julia` `author.name` row, `authors[]`: Pkg allows an author string, `"NAME <EMAIL>"`, which has no
  given or family name.
- `codemeta-drift export diff OLD NEW` lists the rows, context terms and term ranges that differ between two
  mapping exports, one line per change or as a JSON report with `--json`. A pull request that changes
  `examples/mapping-*.json` shows this diff in its `pages` job summary. See
  [Compare two exports](docs/mapping-export.md#compare-two-exports).

### Changed

- The `r-description` `codeRepository` row reads `URL + BugReports`, not `URL`. Take the first link on a code
  host, as cffr does.
- The `maven` `name` row falls back to `artifactId`, since `name` is optional.
- The docs open with a start-here path for each reader: check CodeMeta's files, use the mapping in a tool,
  or look up a crosswalk cell on the coverage page.
- The DataCite XML write profile starts with `"schema_version": 1`, like the bibliography profile.
- The `pep621` `codeRepository` row knows the aliases of the well-known `source` label (`sourcecode`,
  `github`) and ranks them as the `pkg-info` row does, so pyproject.toml and its PKG-INFO give the same URL.
  The `pkg-info` row also reads a `homepage` Project-URL before the deprecated `Home-page`.
- The `maven` `license` row reads each `license` element: take its `name` when that is an SPDX id, as the POM
  reference recommends, else its `url`.
- The `composer` `datePublished` row says `time` has a space where ISO 8601 has `T`.
- The hub's SSSOM export gives the DataCite `license` row `skos:closeMatch` again, as CodeMeta's DataCite sheet
  relates `Rights` to `license`: the row's path became `rightsList[rightsIdentifierScheme=SPDX].rightsUri` and
  had fallen back to `skos:relatedMatch`. 29 rows now take a sheet's relation.
- The wheel ships one `curated.json` for every CodeMeta tag instead of `curated-3.1.json` and
  `curated-4.0.json`: a row's `since` and `until` give the tags it is for. The exports are unchanged.
- Aligned the coverage page, documentation, favicon, logo, and social card with the shared University Press / Monograph visual family (warm rag paper `#f4f1ea`, 2px ink-ruled docs header, Venetian red `#a42420` accent, and offset-bars mark).
- Aligned the tools and help across Lookup, Compare and Matrix. Compare's selectors also head the
  path columns. Lookup shows a single match directly and ranks exact matches first.
- The Matrix uses more room for rows and keeps its filters and key compact.
- With `--json`, every exit prints one report with the command's keys, error exits and Ctrl-C
  included. An unexpected error exits 3 with a report, not 1 with a traceback.
- The Matrix count names reviewed formats and their cells apart from the unreviewed crosswalks.
- The bundled schema snapshots moved from `tests/fixtures/schemas/` to `schemas/`: in a checkout, pass
  `export --schemas schemas`. REUSE.toml now gives the CFF, SchemaStore and Composer schemas their upstream
  licences.
- The Matrix draws its red ≈, ✎ and + marks in bold, so they stand out next to the ✓ in greyscale too.
  Opening a cell or filtering the Matrix restyles less of the page.
- The coverage page switches releases with a short list of links instead of a select, which reloaded the page
  on the first arrow key. A link keeps the open view; a single release shows no list.
- Lookup shows the DataCite review notes for every release whose export still has the reviewed path, not
  only for 4.0.
- The Matrix's last column is headed "As written". Lookup's CSV link sits beside the count as a full-size target.

### Fixed

- Field ids for paths an export dropped since v0.8.0 open their term's cell on the coverage page again:
  DataCite `rightsList[].rightsUri`, `maven/name` and seven more did not open anything.
- Arrow keys in the Matrix scroll the focused cell fully into view, and in forced colours the focused cell no
  longer looks like the open one. Lookup's Close button no longer breaks mid-word on phones, and Compare keeps
  its format selects in view on phones.
- A failed older release says which release failed and offers the others. An unknown `?tag=` is named only
  when it looks like a version number.
- The docs' theme radios are named for their own mode, so the checked one says the mode in use.
- The coverage page's reference view now ties crosswalk cells to property rows as the mapping export does, so
  the two agree when a property name repeats in the table (`name` under Thing and under Person).
- `check` and `export` read a CodeMeta CSV file with CR-only line endings, and stop on an unterminated quote
  rather than read the rest of the file as one cell.
- The `publiccode-0.8` `description` row is now null. Its path, `description[].shortDescription`, read nothing
  from a real publiccode.yml, whose `description` is keyed by language tag with no language required. Pick a
  language under `description` and read its `shortDescription`.
- The schema watcher and `watch` accept citesync's `git describe` pin, such as `v0.11.0-11-g90ad62e`, as
  its base release. The poll checks pinned hashes at the `commit` line, which only that hash check needs for a
  describe label. Any other ref gives a "could not run" draft.
- A failing poll section, such as one source's server error, no longer discards the other sections' drafts.
  It becomes a draft titled "Schema watcher could not run" plus the section name, and the poll exits 1 after
  writing all drafts. That draft goes to the job log, not an issue, and each request is retried once after a
  server or network error, a dropped connection included. A pinned file too large for the contents API gets its
  own citesync draft; an empty one is hashed.
- The watcher reports a new CFF `reference` field under `references[]` and `cff-preferred` only, not a third time
  under `preferred-citation`.
- `cff-preferred` rows are checked against the CFF schema's `reference` definition, in `export --schemas` and the
  watcher.
- `hub coverage --codemeta` reads the export's CodeMeta tag, not a branch with the same name.
- `export diff` refuses a context term or `term_ranges` key that is not a term name, as the mapping schema
  does, and a row field name other than lowercase letters and `_`: it printed them as they were, so a newline in
  one added a line to the diff. `export diff - -` is a usage
  error (exit 2), since only one side can come from standard input.
- `export diff --help` and the `hub` commands' help list only the exit codes they use, without `1 findings`.
  `hub --help` describes each command in a line.
- `export` stops with the row number on a `curated.json` row with an unknown format or tag, `since` after
  `until`, or `until` before its format's first tag, instead of leaving it out of every export.
- `export --out` and `hub --out` write LF line endings on Windows too.
- The mapping export docs no longer say DataCite's `codeRepository` row reads `url`: that path is `null`, and
  `url` is the DOI landing page. They also say a `Role` may stand in for any value in `term_ranges`; check the
  value inside it.
- Matrix field labels wrap within their columns instead of overlapping neighboring headers.
- A Lookup link whose format is unavailable no longer displays another format's crosswalk. The
  property search stays in place. Entries without a reviewed path no longer show `null`.
- The theme choice is shared between the coverage page and the docs: picking Light, Dark or System on
  one holds on the other.
- The upstream report reads as whole sentences, links each check code to its entry in
  [the checks docs](docs/checks.md#every-check), and names the commit its findings were read at.
- The About, Key and Options summaries are 44 px targets, and the CSV link beside Format is larger.
- The Matrix shows edge shadows when it scrolls sideways.
- The upstream report flags a crosswalk cell that stops joining even when the cell was empty. Before, an empty
  cell that lost its join looked unchanged, so the site's upstream panel missed it.
- The checker reads a full CodeMeta IRI (`https://w3id.org/codemeta/terms/...`) in the definitions as the same
  address as its `codemeta:` spelling in the context. A mixed spelling no longer gives a false `DEFINITION_IRI`
  or drops the `rangeIncludes` range.
- The `pages` workflow loads the built coverage page in Chromium before it deploys, so a script
  error, an empty matrix, a page wider than a phone screen or an axe violation fails the build.
- Lookup search no longer matches the property's class, so a short query such as `e` or `code` no longer
  matches every property.
- Lookup's result count is announced once typing pauses, not on every keystroke.
- A `?tag=` that names a release the page does not have says so above the views instead of silently showing
  the newest. Choosing the newest release, a Lookup link to it, and the upstream report's cell links open the page
  itself, not `?tag=<newest>`.
- The Matrix key links the mapping file of the latest package release and the matrix page in the docs,
  instead of GitHub's view of the files on `main`.

## [0.11.0] - 2026-12-01

### Upgrade

- Mapping schema 1.11 adds three optional fields. A 1.10 schema copy still validates the file; replace it to
  check the new fields' shapes. See [the file](docs/mapping-export.md#the-file).
- The checker reports four more findings on a CodeMeta 4.0 checkout, the new `RANGE_*` codes below. A CI job
  that counts findings or matches codes sees them.

### Added

- The mapping export gives each CodeMeta term's expected types in `term_ranges`, the context's capitalised keys
  in `context_types`, and the schema.org v30 parents of every class they name in `class_parents`, so a tool can
  type-check a codemeta.json without its own vocabulary. See [the file](docs/mapping-export.md#the-file).
- The checker reports four new range codes. CodeMeta 4.0 has one `RANGE_NONSTANDARD_TYPE` for `schema:String`,
  which exports as `Text`, and three `RANGE_MISMATCH` findings where `rangeIncludes` differs from the property
  table. `RANGE_MISSING` flags a table row with no type. `RANGE_UNKNOWN_TYPE` blocks export when a range type
  or context class can't be resolved. See [every check](docs/checks.md#every-check).

### Changed

- The crosswalk matrix keeps its format and term headers in view, filters by format, term and status, shows the
  reviewed path first, and links to a single cell. See [coverage](docs/coverage.md).
- `hub sssom`'s `mapping_set_version` adds a hash of the file's content to the export's generator version, for
  example `0.11.0+3f9c0a1b2d4e`. The site republishes each set on every push under the same `mapping_set_id`, so a
  reader that caches by version now sees each change, not only the ones a release brings. Compare it as a plain
  string, since SemVer ignores the part after `+`.

### Fixed

- A CSV field longer than 128 KiB exits 3, as other unreadable input does, instead of a traceback with exit 1.
- The Zenodo schema snapshot follows the importer's move from `github/` to `vcs/` in zenodo-rdm (pinned to
  `e91a574`), so the live contract check no longer gets HTTP 404. No mapped path changes. See
  [Zenodo schema](docs/zenodo-schema.md).

## [0.10.0] - 2026-11-30

### Upgrade

- **Breaking:** `hub sssom` rows now run from the format's field to the CodeMeta term, as in CodeMeta's SSSOM
  methodology, so every row's `subject_id` and `object_id` swap. In 0.9.0, `subject_id` held the `term:` id,
  `object_id` the `field:` id, `object_source` `format:<fmt>` and `subject_source_version` the tag. Now
  `subject_id` holds the `field:` id and `subject_source` `format:<fmt>`. `object_id` holds the property
  CodeMeta's context gives the term (`url` is `schema:url`, `preferredCitation` is
  `codemeta:referencePublication`), or the hub's `term:` id for terms with no CodeMeta property, and every person
  sub-term, such as `swhid`, `resourceType`, `author.givenName` and `contributor.@id`. `object_source` holds
  CodeMeta's context IRI at the tag and `object_source_version` the tag; both are empty on a `term:` row. A reader
  that took the hub term from `subject_id` reads `object_label`. Regenerate stored SSSOM files with
  `codemeta-drift hub sssom` rather than joining them with 0.9.0 output. The predicates change too (see Changed).
  The columns also change order, so read them by header name. See [the crosswalk hub](docs/crosswalk-hub.md).
- Update the hub CLI when pinning a 1.10 mapping. Older versions reject the new format and term
  IDs. See [mapping compatibility](docs/mapping-export.md#compatibility).
- Mapping schema 1.10 adds the formats `crossref`, `arxiv` and `cff-preferred`, and the citation terms. A
  citation term has rows only where a mapping was reviewed, so a missing row is not an error. Check only the
  formats you read. See [format ids](docs/mapping-export.md#format-ids) and [terms](docs/mapping-export.md#terms).
- `hub coverage --json` and the page's `data.json` list the reviewed citation terms in `terms` after the base
  terms, and a citation cell's `crosswalk` is null where CodeMeta has no property for it. `no field` now means
  the review found no usable path. Read `terms` and `statuses` instead of assuming 19 columns.

### Added

- Both mapping exports now include Crossref REST, arXiv Atom and CFF preferred citations, along
  with selected citation fields for DataCite. See [mapping terms](docs/mapping-export.md#terms).
- A citation field with a CodeMeta property (`url`, `author.name`, `preferredCitation`) joins that
  property's crosswalk cell, so coverage and `hub crosswalk` read CFF's `preferred-citation` as
  written and DataCite's `creatorName` as notation.
- `hub pair` and `hub crosswalk` gain the citation rows, so `hub pair --from crossref --to cff-preferred`
  joins `containerTitle`, `volume`, `issue` and `pagination`.
- The `codemeta` format has rows for `url`, `author.name`, `contributor.name`, the person
  `resourceType` terms (`@type`) and `preferredCitation` (`referencePublication`), so
  `hub pair --to codemeta` keeps them.
- `mapping-vectors.json` has an arXiv Atom entry as a `raw_input` case.

### Changed

- `hub sssom` gives 29 rows the relation CodeMeta's DataCite, Zenodo, BibTeX and swMATH SSSOM sheets give the
  field the hub reads: `skos:exactMatch`, `skos:closeMatch` or `skos:broadMatch` (13 DataCite, 7 Zenodo, 5 BibTeX
  and 4 swMATH rows), and links the sheet in `see_also`. A sheet's `more_specific_than` is `skos:broadMatch`, and
  `part_of` is `skos:closeMatch` only on a ` + ` path that joins its parts. If the export's path changes, the
  row goes back to `skos:relatedMatch`. The rows also gain `subject_label` (the path) and `object_label`
  (the hub term), and the header gains CodeMeta's `schema` and `codemeta` prefixes for the tag. Refs #55.
- The page headline and each row's tally count the base terms only, as the README does, so a reviewed
  citation column no longer changes them.
- Coverage pages say their citation columns come from the reviewed rows, not CodeMeta's crosswalks.

### Fixed

- The upstream check calls a changed citation cell `changed`, never `fixed`: the curated row is what
  exports a citation term, so it can't go.
- On CodeMeta's main branch, where the property table lists `name` three times, a crosswalk's `name` rows
  still join the software's and a person's name when their neighbouring rows match one table row each.
  The same rule now also joins `maintainer` and `funding` at 4.0 and a person's `email` on main, so their
  cells can change from `unreviewed` in coverage and `hub crosswalk`.

## [0.9.0] - 2026-11-26

### Upgrade

- Read `watch` drafts from the report's `issues` array instead of the top-level list.
- Read JSON error and findings reports from standard output. `--out` receives successful output only;
  check the exit code before reading an existing output file. See [JSON output](docs/checks.md#read-json-output).
- Vendor the 1.9 `mapping.schema.json` and `mapping-vectors.json` with a 1.9 export, and update a
  pinned `codemeta-drift hub`: the 0.8.0 hub refuses 1.9 files. A consumer that reads only some
  formats skips the rows of a format id it does not know.
- `hub coverage --json` has two new cell statuses, `scope` and `notation`, for cells it called
  `corrected` before. A consumer that counts corrected cells adds them back, or reads `statuses` for
  every name. Read `statuses` and `cells[].status` by name, not by position: scope and notation now
  come before corrected. See [the coverage page](docs/coverage.md).
- The CFF `license` row reads `license | license-url`, so it may give a licence URL as well as an SPDX
  id. A writer still puts SPDX ids in `license`. Its SSSOM object id becomes
  `field:cff-1.2.0/license%20%7C%20license-url`, and so does its coverage page fragment
  (`#field/cff-1.2.0/license%20%7C%20license-url`). See [the crosswalk hub](docs/crosswalk-hub.md).
- Schema directories passed to `export --schemas` and `watch --before`/`--after` now also need
  `composer.json`.

### Added

- `export --json` and `hub pair|sssom|crosswalk --json` write the `schema_version` / `errors` report that
  `check --json` and `hub coverage --json` write, and report an error as JSON on standard output.
  See [JSON output](docs/checks.md#read-json-output).
- `hub --format`, `--from` and `--to` take only a known format id; `hub --help` lists them, and every
  subcommand's `--help` ends with an example and the exit codes.
- `report.schema.json`, the JSON Schema of `check --json`, in the package; the tests validate real output
  against it.
- `hub` reads the mapping from standard input given `-`, and `watch` reads `--existing` from it. A closed or
  empty standard input is an input error (exit 3). See [the crosswalk hub](docs/crosswalk-hub.md).
- The [coverage page](https://simonvanlierde.com/codemeta-drift/) uses self-hosted fonts, a red palette
  for wrong or missing cells, and a preview card when sharing its link.
- Mapping schema 1.9: rows for seven more formats in the 3.1 and 4.0 exports: `composer` (a root
  `composer.json`), `dublin-core` (an `oai_dc` record or a DCMI Terms RDF record), `debian` (a source tree's `debian/` directory), `mods` (a MODS 3
  record), `vivo-1.8` (a VIVO software individual), `spase-2.6.1` (a SPASE Software resource) and
  `iso-19115-1-2014` (an ISO 19115-3 record), and an optional row field `kind` (`notation` or `scope`).
  No pattern changes, so a 1.9 file passes the 1.8 schema; the `hub` of 0.8.0 refuses it.
  [Read each format's paths](docs/reading-formats.md) gives each format's reading rules, and
  `mapping-vectors.json` has a parser case for each. The SSSOM files gain their rows too.
- The docs are a searchable site at <https://simonvanlierde.com/codemeta-drift/docs/>, with a menu in
  reading order, previous and next links, and a footer with the project links. The coverage page keeps its
  address.
- The crosswalks nobody reviews say why, on the coverage pages and the site: superseded by a reviewed format
  (DCAT 2, CodeMeta 1), a registry's own schema, or niche. `hub coverage --json` gives each one's `status`,
  `reason` and `url`. See [the coverage page](docs/coverage.md).
- Each GitHub release attaches `mapping-<tag>.json` for every curated CodeMeta tag and a `SHA256SUMS`
  file, so a consumer can pin the export without a CodeMeta checkout. See
  [Pin a release's export](docs/mapping-export.md#pin-a-releases-export).

### Changed

- **Breaking:** `watch` prints one report object, `{"schema_version": 1, "issues": [...], "findings": [],
  "errors": []}`, where it printed the bare list of drafts. Read `issues` for the list. Its findings (exit 1)
  and errors (exit 2 and 3) go to that report on standard output, not to standard error. An error report
  holds only `schema_version` and `errors`. See [JSON output](docs/checks.md#read-json-output).
- An unknown `hub --format`, `--from` or `--to` value is refused by the argument parser with the valid
  choices (exit 2), not by the command after reading the mapping.
- With `--json`, an error or findings report goes to standard output only, and `--out` keeps the successful
  write, so a failed run no longer overwrites an existing `--out` file. `hub coverage --json` used to write its
  error report to `--out`.
- The coverage pages and the site no longer count every curated cell as wrong. Of the 203 corrected
  cells at 4.0, 79 now count as `notation` (≈): the cell names the right field in a form a tool
  can't use as a path, such as Zenodo's `ORCID` for the key `orcid` or MODS's XPath. 42 count as
  `scope` (⊂): the cell is right by CodeMeta's definition, but codemeta-drift reads the term more
  narrowly or also reads another field, such as Maven's fallback `parent.version`. 82 stay
  `corrected`. A curated row's optional `kind` holds the split. The status meanings say "the reviewed
  mapping" instead of "a curated row". See [the coverage page](docs/coverage.md).
- The coverage page says that its `identifier` column means the software's DOI, narrower than
  CodeMeta's definition, and that `swhid` is its own column. It groups the formats that have no
  CodeMeta crosswalk, and the Upstream tab counts causes rather than cells. Its title is "Where
  CodeMeta's crosswalk cells work as written, and where they don't".
- The coverage page's matrix is one tab stop with arrow, Home and End keys. A focused or pointed-at cell
  names its term, and Follow a field hides terms neither format has.
- The coverage page and the docs set body text at 18px and nothing under 14px, and each links to the other.
- The SSSOM `mapping_set_description` calls the subjects codemeta-drift's hub terms, not CodeMeta
  terms, and credits CodeMeta's crosswalks. NOTICE credits them for the exports and coverage pages.
  See [the crosswalk hub](docs/crosswalk-hub.md).
- The per-format reading rules moved from the export guide to [Read each format's paths](docs/reading-formats.md).
  `#the-file` and `#path-grammar` stay put. These anchors are gone:
  - the export guide's `#check-paths-against-json-schemas` (now under
    [Export a mapping](docs/mapping-export.md#export-a-mapping)), `#field-paths-and-value-conversion` (now
    on [Read each format's paths](docs/reading-formats.md)) and `#sssom-spokes` (now on
    [the crosswalk hub page](docs/crosswalk-hub.md))
  - the README's `#how-the-crosswalks-hold-up` (now `#what-it-found`) and `#mapping-export` (now
    `#export-the-mapping`); `#crosswalk-hub` and `#schema-watcher` are now their docs pages
  - `docs/checks.md#understand-the-findings` (now `#finding-codes-exit-codes-and-json-output`)
  - `docs/sssom-compatibility.md#remaining-work-before-an-upstream-offer` (now `#open-points`)

### Fixed

- Check usage errors with `--json` now match the packaged report schema.
- The coverage page's Upstream tab joins a crosswalk's `name` row on CodeMeta's main branch, where the
  property table gained a third `name` row the crosswalks lack. It showed 34 cells as unmatched and
  hid the GitHub `name` fix (codemeta/codemeta#505); it now shows that one cell as fixed.
- The coverage page keeps a chosen cell's detail in view on screens under 480px tall, and its header
  dates the upstream check by the build, not by main's last commit. `#route` opens its tab at the top,
  `#upstream` on an older release drops the fragment, and without JavaScript the page shows no dead controls.
- Template updates check all commits on the update branch and keep it intact when an author cannot be verified.
  They also preserve commits added during an update and leave older pull requests open when a manual update is needed.
- Release attestation bundles use the `.intoto.jsonl` extension so Signed-Releases checks can find them.

## [0.8.0] - 2026-11-10

### Added

- Mapping schema 1.8: `ro-crate` (RO-Crate 1.1 to 1.3) and `croissant` (Croissant 1.0 and 1.1) rows in the 3.1
  and 4.0 exports and the hub. RO-Crate paths start at `@graph[@id=./]`, so a filter value may now hold `/`, and a
  1.8 file fails the 1.7 schema. The [export guide](docs/mapping-export.md) gives the reading rules both formats
  need, and `mapping-vectors.json` (now schema 1.8) has `raw_input` cases for them.

### Fixed

- The export guide says citesync exits 3, not 2, on an unknown major `schema_version` or a missing row.
- Every `field:codemeta/...` SSSOM id opens the first cell of its row's term on the
  [coverage page](https://simonvanlierde.com/codemeta-drift/). Before, `field:codemeta/%40type` and
  `field:codemeta/publisher.name%20%7C%20publisher` opened nothing.
- An issue body shows an empty value as one space in a code span instead of two stray backticks, and an all-space
  value with its own number of spaces.
- `site/build.py --out` refuses a symbolic link instead of ending in a traceback.
- `hub` says to upgrade codemeta-drift when a mapping row it cannot read comes from a newer schema minor.
- The coverage page loads its modules by content hash, so a browser never pairs a new page with a module cached
  from the previous deploy.

## [0.7.2] - 2026-11-10

### Added

- The [coverage page](https://simonvanlierde.com/codemeta-drift/) switches between CodeMeta 3.1 and 4.0, with a link
  for each release in its header. `?tag=3.1` links to the older matrix; the Upstream view compares main with 4.0 only.

### Changed

- The `codemeta` `version` row reads `version | softwareVersion`, so a codemeta.json that holds its version only as
  `softwareVersion` still has one. A writer keeps the alternative the file already has, so it writes `version` into a
  new file and leaves an existing `softwareVersion` where it is. Its SSSOM object id becomes
  `field:codemeta/version%20%7C%20softwareVersion`, which the coverage page opens at `version`. See the
  [mapping export](docs/mapping-export.md).
- Startup no longer loads `importlib.metadata` and `importlib.resources` unless needed, which saves about 10 ms on
  every run.

### Fixed

- Output the command cannot write exits 3, as [documented](docs/checks.md): a full disk, a closed pipe, `--help` or
  `--version` to a full disk, and a usage error whose message cannot be written. A full disk prints
  "codemeta-drift: cannot write the output: ...", in every subcommand. A reader that closes the pipe early, as `head`
  does, gets no message. A closed stdout (`>&-`) keeps the command's own exit code, and with a closed stderr (`2>&-`)
  no message lands in the output. Ctrl-C still ends by SIGINT, also when stderr cannot be written. Before this the
  command exited 120 or 1 with a Python traceback.
- Deeply nested JSON input exits 3 instead of crashing.
- A symlinked input in the checkout, or one in a symlinked folder, is skipped, in a working tree and with `--ref` alike,
  so a clone cannot make the command read a file outside it.
- The schema watcher's issue bodies fence fetched text safely, so a backtick or a line break in an upstream schema key
  no longer breaks out of the code span. A redirect to plain http is refused before it is followed. A `tag` line with
  no value in citesync's pin is reported as malformed instead of crashing the poll.
- When publishing fails, gh's reason now reaches the job log. The watcher polls once per run, so the issues match the
  uploaded drafts.

### Security

- The schema watcher reads its issue token from a `schema-watch` environment that only `main` can use, so a
  workflow run from another branch can't read it. A scheduled run without the token now fails instead of passing
  quietly. See the [schema watcher](docs/schema-watcher.md).

## [0.7.1] - 2026-11-10

### Fixed

- `hub coverage --json --out FILE` writes its error report to the file when the command cannot run, as it would the
  output. Before this it printed the report to standard output and left the file unwritten. See the
  [check docs](docs/checks.md#read-json-output).
- The schema watcher drafts an issue for each malformed line in citesync's `MAPPING_SOURCE`, titled with the line, and
  checks the other pins. Before this one bad line stopped the whole poll before any draft was written.

## [0.7.0] - 2026-11-10

Upgrade step: the `hub` commands of 0.6.0 and older refuse an export with the new formats and terms, so upgrade
codemeta-drift with the file. A PKG-INFO parser must keep `Author` and `Author-email` as lists, even for one name,
or the author rows read no one from them: it splits `Author` at commas outside double quotes, keeps a company
suffix (`Inc`, `LLC`, `Ltd`, `GmbH`, `PBC` or `Corp`, with or without a dot) with the name before it and drops
`et al.`, and splits `Author-email` at commas outside quotes and angle brackets. See the
[mapping export](docs/mapping-export.md).

### Added

- The mapping export lists the CodeMeta context's property terms in `context_terms`, so a tool can flag a codemeta.json
  key the tag does not define, such as `softwareSuggestions` against 4.0. See the
  [mapping export](docs/mapping-export.md).
- The mapping export covers CodeMeta 4.0: `examples/mapping-4.0.json`, `curated-4.0.json` and a
  [4.0 coverage page](docs/coverage-4.0.md). The coverage web page now shows the newest curated tag. 3.1 keeps its export and
  [coverage page](docs/coverage-3.1.md). The 4.0 export adds two formats whose
  crosswalks came with 4.0: `gitlab` (the GitLab API's project JSON) and `code-json-2.0` (the US federal code.json). See the
  [mapping export](docs/mapping-export.md).
- The mapping export (schema 1.7) has rows for two more terms in every format: `publisher`, and `resourceType`,
  the kind of resource, which DataCite requires as `types.resourceTypeGeneral`. The DataCite publisher row reads
  `publisher.name | publisher`: the REST API returns a string, or an object with a `name` when asked with
  `publisher=true`. A publisher given only by `@id` resolves to that object, which is not a name. A format with no
  field for either has a `null` row. See the [mapping export](docs/mapping-export.md).
- The mapping export covers RIS and EndNote's tagged format, with a row for each term. Neither has a CodeMeta
  crosswalk, so each row cites the tag list it was read from (Zotero's RIS translator and EndNote's import format docs), and `schema_version` is 1.7.
  The RIS rows also read the older `A1` author and `Y1` date tags, as `AU[] + A1[]` and `PY | Y1`, so a RIS parser keeps
  `A1` as a list. See the [mapping export](docs/mapping-export.md).
- The coverage page and `hub coverage` mark a curated row for `resourceType` as `no term` (`∅`), since CodeMeta has
  no property for it, and count it in its own `no term` column, outside the as-is, corrected and added counts. See
  [coverage](docs/coverage.md).
- The PyPI page has keywords, classifiers and links to the docs, changelog and DOI.
- `mapping-vectors.json` has `raw_input` cases with the source text for the PKG-INFO parser rules: comma separation,
  quoted names, company suffixes and `et al.`. See the [mapping export](docs/mapping-export.md).

### Changed

- **Breaking:** a command that cannot run, such as on a checkout without `codemeta.jsonld`, exits 3, not 2. 2 now
  means only a usage error, and Ctrl-C ends the command by SIGINT (130), so a shell loop around it stops. The `--json` report's `version` is now `schema_version`, and it has
  `errors`, a list of `{message, help}` objects; `hub coverage --json` has both too. See [checks](docs/checks.md).
- **Breaking:** the SSSOM spokes' `term:`, `field:` and `format:` prefixes and `mapping_set_id` use
  `https://w3id.org/codemeta-drift/`, which redirects to the coverage page, instead of the page's own address.
  A consumer that stored 0.6.0 identifiers replaces `https://simonvanlierde.com/codemeta-drift/` with the w3id base.
  See the [crosswalk hub](docs/crosswalk-hub.md).
- `watch` no longer asks for a mapping row for a new table under pyproject's `tool`: those tables configure
  tools and hold no metadata.
- The PKG-INFO author rows read `Author[] + Author-email[]`, split as the upgrade step says. `Author` is split
  because the pyproject.toml spec writes several names as `Author: A, B`; a `Last, First` name reads as two unless
  it is quoted.
- In both exports, the `github` `name` row reads `name`, not the crosswalk's `full_name` (`owner/repo`), so a
  consumer that resolves it now gets the bare repository name.
- The `hub` commands refuse an export whose `codemeta_tag` is not a numeric version, and one with rows for a format
  added in a later tag, such as `gitlab` or `code-json-2.0` rows in a 3.1 export. See the
  [crosswalk hub](docs/crosswalk-hub.md).
- Update the project template to v0.13.0: new git hooks (`reuse`, `citesync`, `dco-signoff`), `just release`, `just py-matrix`, and a REUSE.toml with `LICENSES/`. `.zenodo.json` is gone, since Zenodo reads `CITATION.cff`.

### Removed

- **Breaking:** Python 3.12 is no longer supported.

### Fixed

- A check with no findings prints nothing, as the README says, instead of an empty line.
- The schema watcher names a malformed `sha256` line in citesync's `MAPPING_SOURCE` instead of failing on
  `ValueError: not enough values to unpack`.

## [0.6.0] - 2026-11-01

Upgrade step: the `hub` commands of 0.5.0 and older refuse an export with the new formats, so upgrade
codemeta-drift with the file. A consumer that vendors the mapping schema vendors the 1.6 schema and
`mapping-vectors.json` with it, and runs the vectors through its resolver: a 1.6 export fails the 1.4 schema that 0.5.0 shipped.

### Added

- The mapping export covers 22 more formats: DataCite, setup.py, Ruby gemspecs, Maven's pom.xml, CPAN's
  META.json, NuGet's .nuspec, Dart's pubspec.yaml, Cabal, `typst.toml`, Quarto's `_extension.yml`, the GitHub
  API, Figshare, bio.tools, Leiningen's project.clj, Octave's DESCRIPTION, publiccode.yml 0.8, swMATH, SPDX 2.3,
  CodeMeta 2.0, DCAT 3, DOAP and Wikidata, and the coverage page and SSSOM spokes cover them too. Each row was
  checked against the format's own tools and spec. See the [mapping export](docs/mapping-export.md).
- Ship `mapping-vectors.json` beside the mapping schema: test cases of path, document and the values the path
  resolves to, for a consumer to run through its own resolver. See the [mapping export](docs/mapping-export.md#path-grammar).

### Changed

- The BibTeX `codeRepository` row reads `repository | url`, since plain BibTeX styles print only `url`.
  See the [coverage page](docs/coverage-3.1.md).
- Schema 1.6 extends the path grammar: `a + b` reads both parts, `[k=v]` also matches a list that holds `v`, and
  a key may carry a prefix. The PKG-INFO author rows use `+`, the Project-URL rows end in `.url`, and the DCAT 3
  and DOAP rows use prefixed names such as `dcterms:title`. See the
  [path grammar](docs/mapping-export.md#path-grammar).

### Fixed

- A person sub-term such as `author.@id` is read from the alternative its term resolved through, not by first
  match, so one person's ORCID never lands on another. See the [mapping export](docs/mapping-export.md#path-grammar).
- The [schema watcher](docs/schema-watcher.md) now also opens a citesync issue when a hash in `MAPPING_SOURCE` differs from the file published at the pinned tag, and its run prints a notice when it skips publishing for lack of a token. The docs name the token permissions it needs.

## [0.5.0] - 2026-11-01

**Breaking:** SSSOM `term:`, `field:` and `format:` identifiers and the `mapping_set_id` have new URIs.
Regenerate stored SSSOM files with `codemeta-drift hub sssom` rather than joining them with 0.4.0 output.

Upgrade step: a consumer that validates the mapping export against a vendored schema vendors the 1.4 schema
with the new export, since R paths contain `@`. Readers that skip formats they don't use read it unchanged.
The `hub` commands of 0.4.0 and older refuse a 1.4 export, so upgrade codemeta-drift with the file.

### Added

- See every crosswalk cell for nine citation and package formats, and why a reviewed mapping changed it, in the
  [coverage matrix](docs/coverage-3.1.md) and on the [coverage page](https://simonvanlierde.com/codemeta-drift/).
  `codemeta-drift hub coverage` writes the matrix as Markdown or JSON. It also lists the CodeMeta crosswalks
  nobody has reviewed, each cell marked as a path, prose, empty or unmatched; `--codemeta <checkout>` adds them.
- The coverage page checks CodeMeta's main branch every Monday and lists the cells that changed since the pinned tag.
- The mapping export covers BibTeX, Python PKG-INFO, R DESCRIPTION and Julia `Project.toml`, each cell reviewed
  against CodeMeta's crosswalk. Its `schema_version` is 1.4, and a path key may now contain `@`, as in R's
  `Authors@R`. See the [mapping export](docs/mapping-export.md).

### Changed

- SSSOM exports carry mapping-set metadata (title, description, version, curator ORCID and provider), and their
  term, field and format identifiers resolve on the coverage page. See the [crosswalk hub](docs/crosswalk-hub.md).

## [0.4.0] - 2026-11-01

**Breaking:** Schema directories passed to `export --schemas` now also need `zenodo.json`.
Copy the [verified structural subset](https://github.com/simonvanlierde/codemeta-drift/blob/v0.4.0/tests/fixtures/schemas/zenodo.json) into your schema directory.
The new watcher uses the same five-file layout; see [Zenodo coverage and limits](docs/zenodo-schema.md).

### Added

- Run an [offline schema recovery example](docs/schema-recovery.md) with an explicit synthetic approval and reproducible mapping hashes.
- Check Zenodo mapping paths against a [verified structural subset](docs/zenodo-schema.md); importer source changes produce review drafts. This does not validate complete deposits.
- Find corresponding fields in two formats and export seven SSSOM spokes with the
  [crosswalk hub](docs/crosswalk-hub.md). The Go spoke relates a module path to the repository field.
- Preview broken schema paths, new fields and a behind mapping pin with the
  [offline schema watcher](docs/schema-watcher.md). It prints deduplicated issue drafts.
- Mapping exports include each original crosswalk cell alongside the exported path, so readers can show corrections and empty cells.
  See the [mapping export contract](docs/mapping-export.md).

### Changed

- The README now leads with checking and exporting. Finding codes, the dated findings report and contributor instructions have [dedicated guides](README.md#documentation).

### Fixed

- Missing Zenodo importer files produce review drafts instead of aborting unrelated schema and pin checks. See [Zenodo coverage](docs/zenodo-schema.md).
- The [recovery example](docs/schema-recovery.md) reports unreadable approvals and existing output directories as CLI errors without modifying existing files.
- Hub commands reject malformed original crosswalk cells, keeping [mapping validation](docs/mapping-export.md) consistent with the export contract.
- SSSOM exports use distinct field and format URI prefixes so reference readers can load them.
  See the [validation and compatibility guide](docs/sssom-compatibility.md).
- Schema conformance checks recognize [array references and tuple item schemas](docs/schema-watcher.md).
- A `CELL_NO_AUTHOR` finding now says the author or contributor has no path, not no row, which was
  wrong when its curated row has a null path, as CFF's contributor row does.
- `export` refuses a crosswalk cell that already reads as a list, such as `authors[]`, with a `CELL_PATH` finding, instead of
  writing `authors[][]` and its sub-terms into the export.
- A check of the working tree skips a directory whose name matches an input file, such as `examples/x.json`, as
  `--ref` already did, instead of exiting 2.

## [0.3.0] - 2026-10-30

### Added

- The export maps `swhid`, the Software Heritage identifier: CFF `identifiers` of type `swh`,
  Zenodo `related_identifiers` with scheme `swh` (or no scheme and a `swh:1:` value), and
  codemeta.json `identifier`, which holds the DOI too. See [the term list](docs/mapping-export.md#the-file).
- The CFF `author.familyName` row's comment says to join `name-particle`, `family-names` and
  `name-suffix` into the family name, so a consumer keeps "van" in Antonie van Leeuwenhoek.

### Changed

- The export's `schema_version` is 1.2, since it adds a term. A reader of 1.0 or 1.1 reads it unchanged.

## [0.2.0] - 2026-10-30

### Added

- The export maps `datePublished` and `contributor`, with the same person sub-terms as
  `author`. CFF 1.2.0, Cargo.toml and pyproject.toml have no contributor list, so their rows are
  `null`; Zenodo's need a curated row, because its crosswalk cells are empty.

### Changed

- The export's `schema_version` is 1.1, since it adds terms. A reader of 1.0 reads it unchanged.
- A consumer now needs rows only for the terms it uses, not for every term in the export.

## [0.1.0] - 2026-10-29

### Added

- `codemeta-drift <checkout> [--ref REF] [--json]` lists where CodeMeta's context,
  definitions, property table, examples, crosswalks and `crosswalk.csv` disagree. Each check
  has a stable code. A malformed input file exits 2, so CI doesn't mistake it for drift.
- `--json` prints one versioned document holding the findings, and `--version` prints the installed version.
- `--ref` reads any tag, branch or commit through one `git cat-file` call, about as fast as
  reading the working tree.
- The mapping export format: a JSON Schema for `mapping-<codemeta-tag>.json`, which says where
  each CodeMeta term sits in six metadata formats, and the export for CodeMeta 3.1.
- `codemeta-drift export [checkout] --tag TAG [--out FILE]` writes the export from the tag's
  commit. Rows read the crosswalk cell when it is a path, and come from a curated file with a
  reason when it is prose, empty or wrong. A cell with neither is listed and the command exits 1,
  as is a curated row whose cell has changed, and two terms whose paths overlap.
- `export --schemas DIR` checks every path against the format's own JSON Schema (CFF 1.2.0,
  pyproject.toml, package.json, Cargo.toml) and reports `PATH_NOT_IN_SCHEMA`.
- Test fixtures: the files the checks read from CodeMeta 3.1 and 4.0, and the output for each,
  and the JSON Schemas of four formats. `tests/fixtures/3.1.sha256` ties the 3.1 files to the
  tag's commit.

[Unreleased]: https://github.com/simonvanlierde/codemeta-drift/compare/v0.11.0...HEAD
[0.11.0]: https://github.com/simonvanlierde/codemeta-drift/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/simonvanlierde/codemeta-drift/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/simonvanlierde/codemeta-drift/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/simonvanlierde/codemeta-drift/compare/v0.7.2...v0.8.0
[0.7.2]: https://github.com/simonvanlierde/codemeta-drift/compare/v0.7.1...v0.7.2
[0.7.1]: https://github.com/simonvanlierde/codemeta-drift/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/simonvanlierde/codemeta-drift/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/simonvanlierde/codemeta-drift/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/simonvanlierde/codemeta-drift/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/simonvanlierde/codemeta-drift/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/simonvanlierde/codemeta-drift/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/simonvanlierde/codemeta-drift/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/simonvanlierde/codemeta-drift/releases/tag/v0.1.0
