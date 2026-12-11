---
description: "Find which fields correspond between two metadata formats, write SSSOM spokes or a CodeMeta crosswalk CSV."
---

# Find corresponding fields in two formats

Each reviewed mapping term is a hub. Most map to a CodeMeta property, but some represent
extra citation fields or JSON-LD types. Each format's field for that term is a spoke. Two spokes on the same
hub are corresponding fields. `codemeta-drift hub` reads the reviewed mapping export and joins it
by term. It tells you which fields correspond, not how to convert their values. A Cargo author
string and a CFF person object still need different parsers, and a Go module path is not a
repository URL.

```sh
codemeta-drift hub pair examples/mapping-4.0.json --from pep621 --to cargo
codemeta-drift hub sssom examples/mapping-4.0.json --out spokes.sssom.tsv
codemeta-drift hub crosswalk examples/mapping-4.0.json ../codemeta --format cargo
```

`--format`, `--from` and `--to` take a format id from the list `codemeta-drift hub --help` prints, and every
subcommand's `--help` ends with an example and the exit codes. A mapping `-` is read from standard input. Add
`--json` to `pair`, `sssom` or `crosswalk` for a [JSON report](checks.md#read-json-output) in place of the text.

`coverage` writes the [coverage matrix](coverage-4.0.md): each term and format with its status
(as-is, meaning CodeMeta's cell is already the path; scope; notation; corrected; added; no field;
or no term) and the reason for every reviewed cell. Add `--json` for the cells as data, which the
[coverage page](https://simonvanlierde.com/codemeta-drift/) reads: the newest release at its
bare address, an older one at `?tag=3.1`. With `--codemeta <checkout>`,
it also lists the crosswalks nobody has reviewed, read at the export's tag, under `unreviewed` in
the JSON: `formats` gives each crosswalk's `status` (`superseded`, `registry` or `niche`), `reason` and
`url`, all three `null` when no reason is listed yet; `cells` give each cell a status (`path`, `prose`, `empty`,
`no-term` or `unmatched`) that `statuses` explains.

`pair` writes CSV columns `term,source,target`. It skips a term when either format has
`path: null` or no row, and rejects an unknown source or target format. Paths keep their
alternatives, order and selectors.

`sssom` writes an SSSOM (Simple Standard for Sharing Ontological Mappings)
[1.0 TSV](https://mapping-commons.github.io/sssom/1.0/spec-formats-tsv/) table with an embedded
metadata block and explicit CURIE prefixes. It covers the 48 formats in the 4.0 JSON export and
`gomod`. The Go spoke has only `codeRepository`, corresponding to the `module` directive.

Each row runs from a format's field (the subject) to a CodeMeta term (the object), the direction
CodeMeta's [SSSOM methodology](sssom-compatibility.md#compare-with-codemetas-methodology) uses.
`subject_label` holds the path as the export writes it, and `object_label` the hub term, such as
`version` for the object `schema:version`. A CodeMeta term's `object_source` is CodeMeta's
context at the export's tag, such as `https://w3id.org/codemeta/4.0`; a hub term has none.

A row gets a stronger predicate than `skos:relatedMatch` only where one of CodeMeta's own SSSOM sheets
(DataCite, Zenodo, BibTeX and swMATH) relates the field the hub reads to that CodeMeta term; `see_also`
then links that sheet. The sheet's `exact_match` becomes `skos:exactMatch`, `close_match`
`skos:closeMatch`, and `more_specific_than` `skos:broadMatch`, as
[the comparison with CodeMeta's methodology](sssom-compatibility.md#relations) sets out. That covers 29
rows: 13 DataCite, 7 Zenodo, 5 BibTeX and 4 swMATH. If the export's path for such a row changes, the row
goes back to `skos:relatedMatch` until someone checks it against the sheet again. Every other row is
`skos:relatedMatch`: matching paths do not make the fields mean the same. Examples are name components
stored in one string, SPDX identifiers stored as URLs, and Go module paths.

| Prefix | Holds | Example |
| --- | --- | --- |
| `field:` | A format and its complete path, percent-encoded | `field:cargo/package.name` |
| `schema:` | A CodeMeta term, at the schema.org IRI CodeMeta's context gives it | `schema:name`, `schema:author` |
| `codemeta:` | A term CodeMeta's context defines itself, for the citation term `preferredCitation` | `codemeta:referencePublication` |
| `term:` | A hub term: terms with no CodeMeta property, and every person sub-term, such as `swhid`, `resourceType`, `author.givenName` and `contributor.@id` | `term:swhid`, `term:author.givenName` |
| `format:` | The format itself, in `subject_source` | `format:cargo` |

A person sub-term keeps its `term:` id because its property is shared: `author.givenName` and
`contributor.givenName` are both schema.org's `givenName`, and `author.name` is the software's `name`.
So every hub term has its own object, and joining spokes on `object_id` gives the same pairs as `hub pair`.
The hub keeps these ids until CodeMeta says how such a term expands to an IRI
([open point 1](sssom-compatibility.md#open-points)).

`schema:` and `codemeta:` take the prefixes of CodeMeta's context at the export's tag: `https://schema.org/`
and `https://w3id.org/codemeta/terms/` from 4.0, `http://schema.org/` and `https://codemeta.github.io/terms/`
before it.

`field:`, `term:` and `format:` expand under `https://w3id.org/codemeta-drift/`, which redirects to the
[coverage page](https://simonvanlierde.com/codemeta-drift/). The page opens the matching cell:
`field:cargo/package.name` is <https://w3id.org/codemeta-drift/#field/cargo/package.name>.

- The page has no codemeta.json row, so `field:codemeta/...` opens the first cell of its row's
  term instead. `swhid` shares `identifier`'s, since codemeta.json holds both there.
- A link to a retired mapping opens the current review for that cell.
- `format:codemeta`, the Go spoke's `field:gomod/module` and `format:gomod` have no cell.

The header names the set (`mapping_set_id`, title, description and version), its curator by
ORCID (`creator_id`) and this repository as `mapping_provider`.
`mapping_set_version` is the export's generator version plus the first 12 hex digits of a SHA-256 of
the rest of the file, such as `0.11.0+3f9c0a1b2d4e`. The site rebuilds the set on every push under the
same `mapping_set_id`, and the hash part changes exactly when the content does. Compare the version as a
plain string: SemVer ignores everything after `+` when it orders versions.

Before writing output, the hub rejects unsupported schema versions, malformed headers and rows,
duplicate (format, term) rows, and unknown terms or formats. It ignores optional fields it does not
use. `codemeta_tag` must be a numeric version, such as `3.1` or `4.0`. A format added in a later
tag is rejected in an older export: `gitlab` and `code-json-2.0` require 4.0 or later.

`crosswalk` writes CodeMeta's two-column CSV layout, `Property,<format>`. It takes row order and
duplicate property names from the checkout's `properties_description.csv`, and uses the parent type to tell
software identifiers from person identifiers. Person rows use the author's paths, since CodeMeta has no
separate contributor person rows. Unmapped properties have empty cells. Cells hold this export's paths,
with their selectors and alternatives, in place of CodeMeta's prose.

No crosswalk, term or field has its own w3id registration.

## Validate the SSSOM export

The [compatibility guide](sssom-compatibility.md) validates the export with the SSSOM reference
tool and compares it with CodeMeta's experimental SSSOM methodology.
