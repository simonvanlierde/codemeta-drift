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

Help metadata implementers look up an original crosswalk entry for an exact release, format and
property. Show checked interpretations only where the evidence supports them. Citation-tool authors
can compare paths and open the coverage matrix. Maintainers can open a separate report from the
footer to find what changed on CodeMeta’s main branch.

## Constraints

Read-only. No uploads, analytics or external hosts. The theme is the only preference stored in the browser. The page shows tagged crosswalks, reviewed paths
and consistency findings. It never writes to those sources. A path that corresponds is
not a value that converts, and the copy says so.

## Accessibility

Each cell is a button whose name carries its status. Keyboard focus is visible, cell targets are
at least 44 px, row and column labels stay visible while the matrix scrolls, filtered-out cells leave the tab
order, and light, dark and forced colours are covered.
