---
description: "Links to the crosswalk coverage matrix for each CodeMeta release, and to the web page that also checks CodeMeta's main branch."
---

# Crosswalk coverage

One reviewed matrix per supported CodeMeta tag: [4.0](coverage-4.0.md) and [3.1](coverage-3.1.md). The
[web page](https://simonvanlierde.com/codemeta-drift/) shows the newest; `?tag=3.1` shows 3.1.

## What the counts cover

The matrix covers selected fields used by citation tools. For the full property tables and original CSVs,
see the [CodeMeta sources for 4.0](https://github.com/codemeta/codemeta/tree/4.0) or
[3.1](https://github.com/codemeta/codemeta/tree/3.1). The page labels extra citation fields and JSON-LD
types that aren't CodeMeta properties.

At CodeMeta 4.0, the base matrix has 19 columns, including person subfields, two readings of
`identifier` (DOI and SWHID), and `resourceType`, which has no CodeMeta property. The reviewed
citation fields add columns where they have a curated path. I reviewed 36 of
CodeMeta's 46 crosswalks. The page shows 47 of the export's 48 formats (`codemeta.json` has no
row), 11 of them with no CodeMeta crosswalk. The README's 648 cells are 36 crosswalks times 18
columns. The page's filters count all 917 cells.
