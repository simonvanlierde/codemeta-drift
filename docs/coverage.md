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

The counts at CodeMeta 4.0 build on each other:

| Count | At 4.0 | What it covers |
| --- | ---: | --- |
| Base terms | 18 | The terms citation tools need, with person subfields and two readings of `identifier` (DOI and SWHID) |
| Base columns | 19 | The base terms plus `resourceType`, which has no CodeMeta property |
| Reviewed crosswalks | 36 of 46 | The [4.0 matrix](coverage-4.0.md#not-reviewed) says why the other 10 are not reviewed |
| Reviewed cells | 648 | 36 reviewed crosswalks times 18 base terms: the cells the README sorts by status |
| Formats on the page | 47 of 48 | Every format in the export except `codemeta.json`; 11 of them have no CodeMeta crosswalk |
| All cells | 923 | One per row of the export in those formats, citation fields included |

The reviewed citation fields add a column each where they have a curated path. The first line of the
[4.0 matrix](coverage-4.0.md) gives the number of terms, and its [Counts](coverage-4.0.md#counts) table
splits the cells by format and status. The page's filters count all of these cells, plus the cells of the
unreviewed crosswalks.
