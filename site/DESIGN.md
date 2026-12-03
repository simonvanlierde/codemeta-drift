# Design

A proofreader's pass over the crosswalks: the sheet is paper and ink, and a red pen marks what the crosswalk got wrong or left out. Product context is in [PRODUCT.md](PRODUCT.md); [style.css](style.css) is
the source of truth for values.

- **Paper and ink, one Venetian red.** Shared University Press / Monograph family ground: warm rag paper `#f4f1ea`, ink `#1b1a18`, faint `#59554d`. Venetian red (`--mark`, `#a42420`) marks both the brand accent/links and what a crosswalk gets wrong (a strong wash) or leaves out (a light wash); a cell that names the right field in another notation gets the red mark with no wash. Cells that work stay ink, and so do cells that are right by CodeMeta's definition but not by the page's narrower reading, or that need only another field beside them; a format with no field is a faint dash. Dark mode keeps the roles on charcoal paper (`#181715`) with a lighter red (`#f08c84`).
- **Mark.** A Venetian red offset-bars stamp (`logo.svg` / `favicon.svg`) shared across the coverage page, Zensical docs header, and social card.
- **Contrast.** Every text pair clears AA. Light: ink 15.4:1, faint 6.6:1, red 6.5:1 on paper and 5.5:1 on its strong
  wash. Dark: ink 14.7:1, faint 8.2:1, red 7.5:1 on paper and 5.7:1 on its strong wash. Links use the red. `--control-border` clears 3:1 against paper and tint in both themes for button and select boundaries.
- **Marks and words, not colour alone.** ✓ as written, ⊂ scope, ≈ notation, ✎ corrected, + added, – no field, ∅ no CodeMeta property. The status picker and the matrix key use the same marks.
- **Type.** Newsreader for prose and JetBrains Mono for every path, term and check code, both OFL and self-hosted as
  latin woff2 in `fonts/` (Newsreader 400 and italic; JetBrains Mono 400 and 700), with the licence texts beside them. The CSP
  allows only the page's own files, so no font host. Fallbacks are the system serif and mono stacks. Body text is 18px Newsreader.
  Filter labels, row names and counts use the system sans serif.
- **Flat.** Hairlines and one dashed rule under the masthead. The selected tab uses ink. Form controls
  have a 4 px radius and use the paper tint on hover. Lookup rows and matrix cells stay square so their
  edges align with the rules. The selected cell gets a 2 px ink inset.
- **Navigation.** Lookup opens by default. Compare shows two formats, and Matrix shows citation coverage across formats.
  The footer links the main-branch change report.
  The old `#route`, `#matrix`, `#upstream` and cell links still work.
- **Lookup.** Search and format sit above a compact list of properties and published fields. Select a row
  to open the source and review beside it on wide screens, or below it on narrow screens. On a phone,
  a fresh unfiltered list starts closed. Rows with an entry come first. Unlisted rows start collapsed
  when there are entries. Search matches property names, published fields and reviewed paths.
  Search and exact links include unlisted properties.
  The answer links to the original row, property definition and matching matrix term when available.
- **Releases.** One selector applies to Lookup, Compare and Matrix. The main-branch report always compares
  with the newest release, even when opened from an older lookup.
- **Docs.** The header links to `docs/`. The docs logo links back here.
- **Theme.** The borderless toggle uses the same icons and System, Light, Dark cycle as the docs.
  The selected theme is remembered by the landing page.
- **Coverage counts.** The matrix key holds the release-wide review. The visible count follows the
  active filters. The last column still counts cells across the whole format.
- **Matrix.** Formats are grouped by reviewed crosswalks, reviewed formats with no CodeMeta crosswalk,
  and unreviewed crosswalks. The reviewed groups use a fixed order that puts citation and repository
  metadata ahead of package manifests. Unreviewed crosswalks are alphabetical by label.
  Format names and term headers stay visible inside the scrolling sheet. From 1050 px, term headers
  angle up to fit more columns. They stay horizontal on smaller screens and when one term is selected.
  Each cell holds its status mark. The last column counts cells that work as written across the whole
  format.
- **Filters.** Format, term and status narrow the sheet together. Only rows with matching cells remain,
  and a selected term limits the sheet to its column. With a status selected, other cells are dimmed
  and cannot receive focus. The result count reflects the filters.
- **Key and details.** The matrix key explains the terms, statuses and tally. The inspector
  puts the reviewed path and reason first, then shows CodeMeta's original cell and property.
  It links to the original crosswalk line when available and to the exact cell in the matrix.
  It sits beside the sheet from 1050 px. At narrower widths it appears at the bottom when a cell is selected.
  A short red rule marks each selection and appears without motion when reduced motion is requested.
- **Unreviewed crosswalks.** The marks describe the cell's contents: • path, ¶ prose, ○ empty, ∅ no property-table row, ? unmatched.
  Prose and unmatched cells use red text. The last column counts cells that read as paths.
- **Keyboard.** The matrix has one cell in the tab order. Arrows move past empty or filtered cells.
  Home and End go to the ends of the row and Ctrl+Home and Ctrl+End go to the first and last cell.
  Enter or Space opens the inspector, Tab reaches its controls and Escape dismisses it.
- **Route.** The source path, CodeMeta term and target path sit side by side, joined by short rules.
  A missing path is italic red with a dashed rule on wide screens. On a phone each term sits above
  two paths aligned under the format headings.
  The checked checkbox hides terms without a path in either format. Each term opens its matrix column.
- **Copy.** Plain and specific. Upstream state names the commit and date it was read from.

Don't add inline script or style, another host, or a mark whose meaning lives only in colour.

`data.json` is this page's own data, written by `build.py`, and can change with the page. Read the
mapping export or the SSSOM files instead; those are the contract.

The SSSOM export's subject (`field:`) and `term:` identifiers resolve on this page; its `schema:` and
`codemeta:` objects resolve at schema.org and CodeMeta. `#term/<term>`, `#field/<format>/<path>` and
`#format/<format>` choose the first matching cell and scroll to it. codemeta.json has no row, so
its field IDs open the first cell of their row's term. The Go spoke's one ID has no cell.
`#cell/<format>/<term>` links to an exact intersection, including cells without a reviewed path.
