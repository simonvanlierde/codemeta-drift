---
description: "Look up CodeMeta crosswalk evidence, pin a reviewed mapping, or check a CodeMeta checkout."
---

# Documentation

codemeta-drift checks where CodeMeta's mappings for citation and package formats work as written.
It is independent of the CodeMeta project.

- [Trace a field to its source](https://simonvanlierde.com/codemeta-drift/?tag=4.0#reference/crosswalks%2FDataCite.csv/schema%3ACreativeWork/author).
  The CodeMeta 4.0 crosswalk for DataCite maps `author` to `creators`. The lookup links to that
  CSV line and shows the reviewed API path `creators[]`.
- [Pin a mapping for your tool](mapping-export.md#pin-the-export). Use the version and checksum to
  get the same reviewed field paths on every run. Paths say where values sit, not how to convert them.
- [Check a CodeMeta checkout](https://github.com/simonvanlierde/codemeta-drift#try-it).
  Run the command to find disagreements between CodeMeta's own files.

The [coverage notes](coverage.md) explain where the review reads CodeMeta more narrowly.
For example, the `identifier` column means the software's DOI.
