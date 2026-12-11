# Design

A proofreader's pass over the crosswalks: the sheet is paper and ink, and a red pen marks what the crosswalk got wrong or left out. Product context is in [PRODUCT.md](PRODUCT.md); [style.css](style.css) is
the source of truth for values.

- **Paper and ink, one Venetian red.** Shared University Press / Monograph family ground: warm rag paper `#f4f1ea`, ink `#1b1a18`, faint `#59554d`. Venetian red (`--mark`, `#a42420`) marks both the brand accent/links and what a crosswalk gets wrong (a strong wash) or leaves out (a light wash); a cell that names the right field in another notation gets the red mark with no wash. Cells that work stay ink, and so do cells that are right by CodeMeta's definition but not by the page's narrower reading, or that need only another field beside them; a format with no field is a faint dash. Dark mode keeps the roles on charcoal paper (`#181715`) with a lighter red (`#f08c84`).
- **Mark.** A Venetian red offset-bars stamp (`site/favicon.svg`, `docs/assets/logo.svg`) shared across the coverage page, Zensical docs header, and social card.
- **Contrast.** Every text pair clears AA. Light: ink 15.4:1, faint 6.6:1, red 6.5:1 on paper and 5.5:1 on its strong
  wash. Dark: ink 14.7:1, faint 8.2:1, red 7.5:1 on paper and 5.7:1 on its strong wash. Links use the red. `--control-border` clears 3:1 against paper and tint in both themes for button and select boundaries.
- **Marks and words, not colour alone.** ✓ as written, ⊂ scope, ≈ notation, ✎ corrected, + added, – no field, ∅ no CodeMeta property. The red marks are bold, so they hold their own beside the ink ✓ without colour. The status picker and the matrix key use the same marks.
- **Type.** Newsreader for prose and JetBrains Mono for every path, term and check code, both OFL and self-hosted as
  latin woff2 in `fonts/` (Newsreader 400 and italic; JetBrains Mono 400 and 700), with the licence texts beside them. The CSP
  allows only the page's own files, so no font host. Fallbacks are the system serif and mono stacks. Body text is 18px Newsreader.
  Filter labels, row names and counts use the system sans serif.
- **Flat.** Hairlines and one dashed rule under the masthead. A red rule marks the selected tab. Form controls use tinted paper and an ink rule, with an editorial red focus ring. Selects keep their native menus. Lookup rows and matrix cells stay square so their
  edges align with the rules. The selected cell gets a 2 px ink inset.
- **Navigation.** Lookup opens by default. Compare shows two formats, and Matrix shows citation coverage across formats.
  The footer links the main-branch change report.
  The old `#route`, `#matrix`, `#upstream` and cell links still work.
- **Tabs.** Each view starts with a short purpose, an optional explanation and a ruled control row.
  Disclosure summaries are 44 px targets, like the controls; negative margins keep the row at text height.
- **Lookup.** Search matches property names, published fields and reviewed paths, not the class: almost every
  class is `schema:SoftwareSourceCode`. Exact matches come
  first within each group. Clear search inside the field or open the full CSV beside the count. One match shows its evidence directly, without a repeated result row.
  When browsing, select a row to open the evidence beside it on wide screens or below it on phones.
  Clipped field previews keep the list readable. The evidence shows the full field, exact source,
  review status and a matching Matrix term when available. Properties without a published entry
  follow the listed rows, with their own disclosure while browsing. The visible count updates as you
  type; a hidden live region announces it once typing pauses for 500 ms, and only when it changed.
- **Releases.** One short list of release links applies to Lookup, Compare and Matrix; the shown release has
  `aria-current="page"`, and a single release shows no list. A link keeps the open view. The newest release is the page itself,
  and every link to it has no `?tag=`; a `?tag=` the page does not have shows the newest and a one-line note. The main-branch report
  always compares with the newest release, even when opened from an older lookup.
- **Downloads.** The Matrix key links the release's mapping file from the latest package release and its
  matrix page in the docs, never a GitHub view of `main`.
- **Docs.** The header links to `docs/`. The docs logo links back here.
- **Theme.** The borderless toggle uses the same icons and System, Light, Dark cycle as the docs.
  Both store the choice under one key, `codemeta-drift-theme`, so a choice on either page holds on the other.
- **Coverage counts.** The count follows the filters and names reviewed formats and their cells apart from
  unreviewed crosswalks. On wider screens it shares a row with the
  common marks. The key holds the full legend and release-wide review at every width. The last
  column, As written, counts the cells across the whole format that work as written.
- **Matrix.** Formats are grouped by reviewed crosswalks, reviewed formats with no CodeMeta crosswalk,
  and unreviewed crosswalks. The reviewed groups use a fixed order that puts citation and repository
  metadata ahead of package manifests. Unreviewed crosswalks are alphabetical by label.
  Format names and term headers stay visible inside the scrolling sheet. Edge shadows show that it scrolls
  sideways, the left one after the format column. Headers wrap horizontally
  within their columns. The sheet uses the full width before a cell is selected. Each cell holds
  its status mark.
- **Filters.** Format, term and status share one row and narrow the sheet together. Only rows with matching cells remain,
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
- **Compare.** The two format selectors head their result columns. The term links to Matrix.
  On narrow screens the term sits above both paths. Compare options can include terms with no
  path in either format. A missing path is italic red with words that explain why.
- **Copy.** Plain and specific. Upstream state names the commit and date it was read from.

Don't add inline script or style, another host, or a mark whose meaning lives only in colour.

`data.json` is this page's own data, written by `build.py`, and can change with the page. Read the
mapping export or the SSSOM files instead; those are the contract.

The SSSOM export's subject (`field:`) and `term:` identifiers resolve on this page; its `schema:` and
`codemeta:` objects resolve at schema.org and CodeMeta. `#term/<term>`, `#field/<format>/<path>` and
`#format/<format>` choose the first matching cell and scroll to it. codemeta.json has no row, so
its field IDs open the first cell of their row's term. The Go spoke's one ID has no cell.
`#cell/<format>/<term>` links to an exact intersection, including cells without a reviewed path.
