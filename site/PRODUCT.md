# Product

## Platform

web

## Stack

Static HTML, CSS and two JavaScript modules (`main.mjs` and the `fragment.mjs` it imports).
`site/build.py` copies them and writes the data from the mapping exports: `data.json` for the
newest release, with the list of tags, and a `data-<tag>.json` per older release. Each holds the
term of each codemeta path. `data.json` also holds the HEAD of a CodeMeta clone when given one.
GitHub Pages serves it at <https://simonvanlierde.com/codemeta-drift/>, rebuilt on each push to
main and every Monday.

## Users and purpose

Show CodeMeta maintainers and citation-tool authors which crosswalk cells work as written, which
name the right field in another notation or scope, which are wrong, and which are missing, for the
formats citation tools read. Each cell shows CodeMeta's text, the reviewed path and the reason. Each CodeMeta release with a reviewed export has its own
matrix, the newest by default. A second tab follows one field between two formats through its
CodeMeta term. A third, checked weekly, shows what changed on CodeMeta's main branch.

## Constraints

Read-only. No uploads, analytics, external hosts or stored state. The page shows the reviewed
export and the checker's findings only and never proposes a mapping. A path that corresponds is
not a value that converts, and the copy says so.

## Accessibility

Each cell is a button whose name carries its status. Keyboard focus is visible, cell targets are
at least 44 px, row and column labels stay visible while the matrix scrolls, filtered-out cells leave the tab
order, and light, dark and forced colours are covered.
