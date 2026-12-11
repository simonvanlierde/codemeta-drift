---
description: "The DataCite XML and BibTeX/RIS write profiles: what each one says, its schema, how to pin it, and how it is versioned."
---

# Write profiles

The [mapping export](mapping-export.md) says where to read each CodeMeta term. Two write profiles
say where a writer puts a term when the read path is not enough. They supplement the export and do
not change any read path. [citesync](https://github.com/simonvanlierde/citesync) uses both.

| Profile | Schema | Writes |
| --- | --- | --- |
| [`datacite-xml-write-4.7.json`](https://github.com/simonvanlierde/codemeta-drift/blob/main/examples/datacite-xml-write-4.7.json) | [`datacite-xml-write.schema.json`](https://github.com/simonvanlierde/codemeta-drift/blob/main/src/codemeta_drift/datacite-xml-write.schema.json) | DataCite 4.7 XML |
| [`bibliography-write-1.json`](https://github.com/simonvanlierde/codemeta-drift/blob/main/examples/bibliography-write-1.json) | [`bibliography-write.schema.json`](https://github.com/simonvanlierde/codemeta-drift/blob/main/src/codemeta_drift/bibliography-write.schema.json) | BibTeX and RIS |

Both schemas are JSON Schema 2020-12 and ship in the `codemeta_drift` package. Each one describes
every field, so this page gives only the rules a schema can't hold.

## DataCite XML

The profile places known software metadata in the XML schema. It does not derive XML locations from
the REST read paths in the mapping export. For example, it can put a known source repository in a
typed related identifier without treating every related identifier as a source repository when
reading.

Each term in `slots` has a list of write slots. An `element` is a slash-separated XML element path
relative to the resource. Person sub-terms are relative to the selected creator or contributor. An
optional `attribute` names where the value goes instead of element text. Optional `fixed` attributes
identify a role, relation or scheme. If a term has two slots, such as a publication date and year,
the writer supplies the right value to each slot. DataCite's schema still governs order, required
fields and values.

The `license` slot has an `spdx` object. When the licence is an SPDX licence, the writer puts its
SPDX id (`MIT`) in `spdx.attribute` and adds the `spdx.fixed` attributes. The mapping export reads a
licence only from a rights entry with `rightsIdentifierScheme="SPDX"`, so this is what lets the
licence read back. Any other licence gets `rightsURI` alone, or the element text when it has no URI,
and the read path skips it.

## BibTeX and RIS

The profile covers publication details that the mapping export does not map for BibTeX or RIS. Its
field choices match citesync's Python writer. Writers still handle whitespace and format escaping.

- Use `slots` to map a nonempty term to its output field. For `containerTitle`, use the
  `conference` field for conference papers and `default` for other work types.
- BibTeX writes pagination as text. RIS matches the entire trimmed value against `range_pattern`.
  The two captures go to `start` and `end`. If it does not match, put the whole value in
  `start` after collapsing whitespace and omit `end`.
- Use BibTeX's `arxivPreprint` only for a preprint with an `arxivId`. Write its fixed field and any
  nonempty slots. RIS `N1` is a general note, not an identifier slot, even when a writer puts an
  arXiv identifier in it.

## Pin a profile

Releases after 0.11.0 carry both profiles and their schemas beside the mapping exports, under the
same `SHA256SUMS`. Pin the release, not a commit, and check each download:

```bash
v=0.12.0
for f in bibliography-write-1.json bibliography-write.schema.json SHA256SUMS; do
  curl -fsSLO "https://github.com/simonvanlierde/codemeta-drift/releases/download/v$v/$f"
done
gh attestation verify bibliography-write-1.json --repo simonvanlierde/codemeta-drift
sha256sum -c --ignore-missing SHA256SUMS
```

On macOS, use `shasum -a 256 -c --ignore-missing` in place of `sha256sum -c --ignore-missing`.
Validate the profile against the schema from the same release, and move the two together.

## Versioning

A profile's `schema_version` is an integer, and its schema accepts only that value. Any change to a
profile's shape bumps it, and the reader stops on a version it does not know. A change of field
values, such as a new slot for a term, keeps the version: read the
[CHANGELOG](https://github.com/simonvanlierde/codemeta-drift/blob/main/CHANGELOG.md) before you move
the pin. A file name changes only when its target format does, such as a new DataCite kernel. BibTeX
and RIS have no version, so `bibliography-write-1.json` keeps its name.
