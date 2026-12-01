# Shared structured-name cases

This is an unchanged copy of CRediT Matrix's `conformance/names/people.json`.
`SOURCE.json` records the source path, Git blob revision and SHA-256 of these bytes.
The Git blob identifies these bytes and can be retrieved after the source fixture changes.

To update, review the canonical cases, copy the JSON without reformatting, and record
`git hash-object people.json` and `sha256sum people.json` in `SOURCE.json`.
The tests verify both hashes.

Structured name fields are authoritative. Display names alone do not establish family order.
Each tool keeps its own validation rules. A normalized ORCID can have an invalid checksum.

The corpus is copied under CRediT Matrix’s MIT license, retained in `LICENSE`.
