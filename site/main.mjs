// Draws the coverage matrix, the route between two formats and the upstream check from data.json,
// or an older release's matrix from data-<tag>.json.
// Every string goes in through textContent: cells and reasons come from crosswalk files.

import {
  cellHref, cellWords, chosenTag, compareHref, crosswalkFormats, hubTerm, linkParts, lookupHref, lookupMatrixTerm, lookupRows, matrixFilter, matrixHref, matrixKey, needed, pageTitle, parseFragment,
  lookupSummary, releaseHref, routeEmpty, settle, scoreCaption, sourceHref, splitByCrosswalk, tabStop, upstreamLines, upstreamParts, checkHref,
  codeMetaSources, retiredFieldTerm, termKind,
} from "./fragment.mjs";

// Lets the stylesheet hide the controls that do nothing without this script.
document.documentElement.classList.add("js");

// Citation files first, then package manifests; the matrix rows follow this order.
const LABELS = {
  "cff-1.2.0": "CFF 1.2.0", "cff-preferred": "CFF preferred citation", crossref: "Crossref REST API", arxiv: "arXiv Atom", zenodo: "Zenodo", datacite: "DataCite", bibtex: "BibTeX", "codemeta-2": "CodeMeta 2.0",
  github: "GitHub API", figshare: "Figshare", swmath: "swMATH", wikidata: "Wikidata", ris: "RIS", endnote: "EndNote tagged", gitlab: "GitLab API", "code-json-2.0": "code.json 2.0", "ro-crate": "RO-Crate", croissant: "Croissant", "dublin-core": "Dublin Core", "iso-19115-1-2014": "ISO 19115-1", "spase-2.6.1": "SPASE 2.6.1", "vivo-1.8": "VIVO 1.8", "mods": "MODS", "bio-tools": "bio.tools",
  "dcat-3": "DCAT 3", doap: "DOAP", "spdx-2.3": "SPDX 2.3", pep621: "pyproject.toml", "pkg-info": "Python PKG-INFO",
  "setup-py": "setup.py", cargo: "Cargo", npm: "npm", composer: "Composer composer.json", "r-description": "R DESCRIPTION", julia: "Julia Project.toml",
  "ruby-gem": "Ruby gemspec", maven: "Maven pom.xml", "cpan-meta-2": "CPAN META.json", nuget: "NuGet .nuspec",
  pubspec: "Dart pubspec", cabal: "Haskell Cabal", debian: "Debian source", leiningen: "Leiningen project.clj", octave: "Octave DESCRIPTION",
  "publiccode-0.8": "publiccode.yml 0.8", typst: "typst.toml", quarto: "Quarto extension",
};
const label = (fmt) => Object.hasOwn(LABELS, fmt) ? LABELS[fmt] : fmt;
const ORDER = Object.keys(LABELS);
const rank = (fmt) => (ORDER.includes(fmt) ? ORDER.indexOf(fmt) : ORDER.length);
const statusLabel = (name) => ({
  "as-is": "as written",
  "no term": "no CodeMeta property",
  "no-term": "no property-table row",
}[name] ?? name);

// Terms whose column reads differently from CodeMeta's own property, said in the detail panel.
const TERM_NOTES = {
  identifier: "This page reads identifier as the software's DOI. CodeMeta's own definition takes any identifier.",
  swhid: "CodeMeta has no SWHID term; it keeps one in identifier. This column is the page's own.",
};

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.filter((c) => c !== null && c !== undefined));
  return node;
}

const code = (text) => el("code", {}, text);

function termCode(term, kind = "") {
  const parts = term.split(/(?<=[.@:])|(?<=[a-z])(?=[A-Z])/).flatMap((part, i) => (i ? [el("wbr"), part] : [part]));
  return el("code", {}, ...parts, kind ? el("small", {}, ` (${kind})`) : null);
}

const linked = (text) =>
  el("span", {}, ...linkParts(text).map((part) => (typeof part === "string" ? part : el("a", { href: part.url }, part.url))));

const source = (tag, path, line) => el("a", { href: sourceHref(tag, path, line) }, `${path.split("/").pop()}, line ${line}`);

// One row per format, one column per term: each cell is a status mark, and its path is in the detail.
// The reviewed formats come first; the crosswalks nobody reviewed follow in their own group.
function matrix(data, unreviewed, onPick) {
  const table = document.getElementById("matrix");
  const head = el("tr", {}, el("th", { scope: "col" }, "Format"));
  for (const term of data.terms) head.append(el("th", { scope: "col", class: "term" }, termCode(term, termKind(term, data.properties?.[term]))));
  head.append(el("th", { scope: "col", class: "tally" }, "As written"));
  table.append(el("thead", {}, head));
  const formats = [...data.formats].sort((a, b) => rank(a) - rank(b)).map((format) => ({ format, label: label(format) }));
  const { own, added } = splitByCrosswalk(formats, data.cells);
  const legend = el("span", {}, "Reviewed crosswalks");
  const counted = new Set(data.base_terms);
  const tally = (cells) => usableTally(cells, counted);
  table.append(group(data.terms, own, data, onPick, { legend, tally }));
  if (added.length) {
    const none = el("span", {}, "Reviewed formats with no CodeMeta crosswalk");
    table.append(group(data.terms, added, data, onPick, { legend: none, tally }));
  }
  if (!unreviewed) return;
  const shapes = el("span", {}, "Unreviewed crosswalks · the last column counts cells that read as paths");
  table.append(group(data.terms, unreviewed.formats, unreviewed, onPick, { legend: shapes, tally: pathTally, note: ", not reviewed" }));
  table.lastElementChild.dataset.unreviewed = "";
}

// One tbody: an optional group label row, then a row per format with a button per term and a tally.
function group(terms, formats, data, onPick, { legend, tally, note = "" }) {
  const body = el("tbody");
  body.append(el("tr", { class: "group" }, el("th", { scope: "rowgroup", colspan: String(terms.length + 2) }, legend)));
  const byKey = new Map(data.cells.map((c) => [`${c.format} ${c.term}`, c]));
  for (const { format, label: name, status } of formats) {
    const row = el("tr", { "data-format": format }, el("th", { scope: "row" }, name, status ? el("span", { class: "why" }, status) : null));
    const own = [];
    for (const term of terms) {
      const cell = byKey.get(`${format} ${term}`);
      const td = el("td", cell?.status === "corrected" || cell?.status === "added" ? { class: `wash-${cell.status}` } : {});
      if (cell) {
        own.push(cell);
        const button = el(
          "button",
          { type: "button", class: `cell s-${cell.status.replace(" ", "-")}`, "data-status": cell.status,
            "data-format": format, "data-term": term, "data-path": cell.path ?? "",
            "aria-label": `${name}, ${term}: ${statusLabel(cell.status)}${cell.path ? `, path ${cell.path}` : ""}${note}` },
          el("span", { class: "mark", "aria-hidden": "true" }, data.statuses[cell.status].mark),
        );
        button.addEventListener("click", () => onPick(cell, button));
        td.append(button);
      }
      row.append(td);
    }
    row.append(el("td", { class: "tally" }, ...tally(own, data.statuses)));
    body.append(row);
  }
  return body;
}

// The matrix is one tab stop, the cell last focused; arrows, Home and End move between cells (see matrixKey).
// Hovering or focusing a cell marks its row and column headers.
function roving(table, clearDetails) {
  const heads = table.querySelectorAll("thead th");
  let marked = [];
  const mark = (cell) => {
    for (const head of marked) head.classList.remove("on");
    marked = cell ? [heads[cell.parentElement.cellIndex], cell.closest("tr").firstElementChild] : [];
    for (const head of marked) head.classList.add("on");
  };
  const focused = () => document.activeElement.closest("#matrix .cell");
  table.addEventListener("pointerover", (event) => mark(event.target.closest(".cell") ?? focused()));
  table.addEventListener("pointerleave", () => mark(focused()));
  table.addEventListener("focusout", () => mark(table.querySelector(".cell:hover")));
  table.addEventListener("focusin", (event) => {
    if (!event.target.classList.contains("cell")) return;
    const previous = table.querySelector('.cell[tabindex="0"]');
    if (previous) previous.tabIndex = -1;
    event.target.tabIndex = 0;
    mark(event.target);
  });
  table.addEventListener("keydown", (event) => {
    if (!event.target.classList.contains("cell")) return;
    if (event.key === "Escape") {
      clearDetails();
      return;
    }
    const rows = [...table.querySelectorAll("tbody tr:not(.group)")].map((tr) => [...tr.querySelectorAll("td:not(.tally)")]);
    const td = event.target.parentElement;
    const r = rows.findIndex((row) => row.includes(td));
    const cells = rows.map((row) => row.map((d) => d.firstElementChild && {
      open: !d.inert && !d.hidden && !d.parentElement.hidden,
      // focus() alone leaves a half-visible cell where it is; scrollIntoView honours the box's scroll-padding.
      focus: () => {
        d.firstElementChild.focus({ preventScroll: true });
        d.firstElementChild.scrollIntoView({ block: "nearest", inline: "nearest" });
      },
    }));
    matrixKey(event, cells, [r, rows[r].indexOf(td)]);
  });
}

const usableTally = (cells, base) => {
  if (!cells[0]?.crosswalk) return ["–", el("span", { class: "vh" }, " no CodeMeta crosswalk")];
  const fields = needed(cells, base);
  return [`${fields.filter((c) => c.status === "as-is").length} of ${fields.length}`];
};

// Nothing in a crosswalk nobody reviewed is known to work: count the cells that at least read as a path.
const pathTally = (cells, statuses) => [
  `${cells.filter((c) => c.status === "path").length} `,
  el("span", { "aria-hidden": "true" }, statuses.path.mark),
  el("span", { class: "vh" }, " read as a path"),
];

function detail(statuses, formats, coverage, upstream) {
  const reviewed = coverage.statuses;
  const withCrosswalk = crosswalkFormats(coverage.cells);
  const box = document.getElementById("detail");
  const hint = box.firstElementChild;
  const announcement = document.getElementById("picked");
  const changes = new Map((upstream?.cells ?? []).map((c) => [`${c.format} ${c.term}`, c]));
  let picked = null;
  const clear = () => {
    if (!picked) return;
    picked.removeAttribute("aria-current");
    picked = null;
    box.onkeydown = null;
    announcement.textContent = "";
    box.replaceChildren(hint);
    box.classList.remove("is-open");
    document.documentElement.classList.remove("detail-open");
  };
  const pick = (cell, button) => {
    picked?.removeAttribute("aria-current");
    button.setAttribute("aria-current", "true");
    picked = button;
    const was = (cell.cell ?? "").trim();
    const { mark, meaning } = statuses[cell.status];
    const format = formats.get(cell.format);
    const name = format?.label ?? cell.format;
    const rows = [
      ["Reviewed path", cell.path ? code(cell.path) : cell.status in reviewed ? "None" : "Crosswalk not reviewed"],
      ...(cell.reason ? [["Why", linked(cell.reason)]] : []),
      ["CodeMeta's cell", cell.crosswalk
        ? el("span", {}, cellWords(cell) ?? code(was),
          cell.line ? el("span", {}, " in ", source(coverage.codemeta_tag, cell.crosswalk, cell.line)) : null)
        : withCrosswalk.has(cell.format) ? "No upstream cell reviewed for this term" : cellWords(cell)],
      ["CodeMeta property", coverage.properties?.[cell.term] ? code(coverage.properties[cell.term]) : "None"],
    ];
    if (TERM_NOTES[cell.term]) rows.push(["Note", TERM_NOTES[cell.term]]);
    if (format?.status) rows.push(["Not reviewed", el("span", {}, `${format.status}: ${format.reason}. `, el("a", { href: format.url }, format.url))]);
    const now = changes.get(`${cell.format} ${cell.term}`);
    if (now) {
      rows.push(["On main", el("span", {}, ...upstreamParts(now.state, now.cell, now.now).map((part) => (typeof part === "string" ? part : code(part.code))))]);
    }
    const list = el("dl");
    for (const [key, value] of rows) list.append(el("dt", {}, key), el("dd", {}, value));
    const dismiss = () => {
      clear();
      button.focus();
    };
    const close = el("button", { type: "button" }, "Close");
    close.addEventListener("click", dismiss);
    box.onkeydown = (event) => {
      if (event.key === "Escape") dismiss();
    };
    announcement.textContent = `${cell.term} in ${name}: ${statusLabel(cell.status)}${cell.path ? `, path ${cell.path}` : ""}`;
    const status = el("p", { class: "detail-status" },
      el("span", { class: `s-${cell.status.replace(" ", "-")}`, "aria-hidden": "true" }, mark), ` ${statusLabel(cell.status)}`);
    list.append(el("dt", {}, "What this status means"), el("dd", {}, meaning));
    box.replaceChildren(
      el("div", { class: "detail-head" }, el("div", {}, el("p", { class: "detail-format" }, name), el("h2", {}, termCode(cell.term, termKind(cell.term, coverage.properties?.[cell.term])))), close),
      el("div", { class: "detail-meta" }, status,
        el("a", { href: cellHref(cell.format, cell.term) }, "Link to this cell")),
      list,
    );
    box.scrollTop = 0;
    box.classList.add("is-open");
    // Class hooks on <html>, not :has(), so opening a cell does not restyle the whole matrix.
    document.documentElement.classList.add("detail-open");
    button.scrollIntoView({ block: "nearest", inline: "nearest" });
  };
  return { pick, clear };
}

// Every mark in words: the reviewed statuses, then the shapes of the crosswalks nobody reviewed.
function markKey(statuses, shapes) {
  const box = document.getElementById("key");
  const quick = document.getElementById("matrix-quick-key");
  for (const name of ["as-is", "scope", "notation", "corrected", "added"]) {
    if (statuses[name]) quick.append(el("li", {}, el("b", {}, statuses[name].mark), ` ${statusLabel(name)}`));
  }
  for (const [heading, set] of [["Reviewed crosswalks", statuses], ["Not reviewed", shapes ?? {}]]) {
    // A mark can mean one thing for reviewed cells and another for unreviewed ones, so each group lists its own.
    const seen = new Set();
    const list = el("dl");
    for (const [name, { mark, meaning }] of Object.entries(set)) {
      if (seen.has(mark)) continue;
      seen.add(mark);
      list.append(el("dt", {}, el("span", { class: "mark", "aria-hidden": "true" }, mark), ` ${statusLabel(name)}`), el("dd", {}, meaning));
    }
    if (list.childElementCount) box.append(el("p", {}, heading), list);
  }
}

function filters(data, formats, shapes, clearDetails) {
  const format = document.getElementById("matrix-format");
  const term = document.getElementById("matrix-term");
  const status = document.getElementById("matrix-status");
  const reset = document.getElementById("matrix-reset");
  const results = document.getElementById("matrix-results");
  const empty = document.getElementById("matrix-empty");
  const board = document.getElementById("matrix-board");
  const table = document.getElementById("matrix");
  const terms = [...table.querySelectorAll("thead .term")];
  const bodies = [...table.tBodies].map((body) => ({
    body,
    unreviewed: "unreviewed" in body.dataset,
    heading: body.rows[0].cells[0],
    rows: [...body.querySelectorAll("tr[data-format]")].map((row) => {
      const fields = [...row.querySelectorAll("td:not(.tally)")];
      return {
        row,
        format: row.dataset.format,
        fields,
        statuses: fields.map((field) => field.firstElementChild?.dataset.status ?? null),
      };
    }),
  }));
  const cells = [...table.querySelectorAll(".cell")];
  format.append(el("option", { value: "" }, "All"), ...[...formats]
    .sort(([, a], [, b]) => a.label.localeCompare(b.label))
    .map(([id, entry]) => el("option", { value: id }, entry.label)));
  term.append(el("option", { value: "" }, "All"), ...[...data.terms].sort()
    .map((name) => el("option", { value: name }, name)));
  status.append(el("option", { value: "" }, "All"));
  for (const [label, set] of [["Reviewed mappings", data.statuses], ["Unreviewed crosswalks", shapes]]) {
    if (set) status.append(el("optgroup", { label }, ...Object.entries(set)
      .map(([name, { mark }]) => el("option", { value: name }, `${mark} ${statusLabel(name)}`))));
  }
  const controls = [format, term, status];
  const scroll = table.parentElement;

  const apply = () => {
    const state = matrixFilter(bodies, data.terms, { format: format.value, term: term.value, status: status.value });
    for (const [i, head] of terms.entries()) head.hidden = state.column !== -1 && state.column !== i;
    for (const [g, { body, heading, rows }] of bodies.entries()) {
      const groupState = state.groups[g];
      heading.colSpan = state.colSpan;
      for (const [r, { row, fields }] of rows.entries()) {
        const rowState = groupState.rows[r];
        for (const [i, field] of fields.entries()) {
          field.hidden = state.column !== -1 && state.column !== i;
          field.inert = rowState.inert[i];
        }
        row.hidden = rowState.hidden;
      }
      body.hidden = groupState.hidden;
    }

    board.hidden = !state.matches;
    empty.hidden = Boolean(state.matches);
    const available = cells.map((cell) => {
      // The panel may still be hidden when the initial tab stop is assigned.
      const field = cell.parentElement;
      const row = field.parentElement;
      return !field.hidden && !field.inert && !row.hidden && !row.parentElement.hidden;
    });
    const next = tabStop(available, cells.findIndex((cell) => cell.tabIndex === 0));
    for (const [i, cell] of cells.entries()) {
      cell.tabIndex = i === next ? 0 : -1;
      if (!available[i] && cell.hasAttribute("aria-current")) clearDetails();
    }
    reset.hidden = !controls.some((control) => control.value);
    results.textContent = state.summary;
    scroll.scrollTo(0, 0);
  };
  const open = (requested = "") => {
    format.value = status.value = "";
    term.value = data.terms.includes(requested) ? requested : "";
    apply();
  };
  const href = () => matrixHref(term.value);
  for (const control of controls) control.addEventListener("change", apply);
  term.addEventListener("change", () => history.replaceState(null, "", href()));
  reset.addEventListener("click", () => {
    open();
    history.replaceState(null, "", href());
    format.focus();
  });
  apply();
  return { href, open };
}

function route(data) {
  const from = document.getElementById("from");
  const to = document.getElementById("to");
  const list = document.getElementById("route-list");
  const formats = [...data.formats].sort((a, b) => rank(a) - rank(b));
  for (const select of [from, to]) for (const fmt of formats) select.append(el("option", { value: fmt }, label(fmt)));
  from.value = "pep621";
  to.value = "cargo";
  const paths = new Map(data.cells.map((c) => [`${c.format} ${c.term}`, c.path]));
  const end = (fmt, term) => {
    const path = paths.get(`${fmt} ${term}`);
    const field = path
      ? el("code", {}, ...path.split(".").flatMap((part, i) => i ? [".", el("wbr"), part] : [part]))
      : path === null ? "No usable path" : "No reviewed path";
    return el("span", { class: path ? "stop" : "stop gap" },
      el("span", { class: "route-format" }, `${label(fmt)} `), field);
  };
  const showUnmapped = document.getElementById("show-unmapped");
  const empty = document.getElementById("route-empty");
  const draw = () => {
    const unavailable = [from.value, to.value].filter((fmt) => !formats.includes(fmt)).map(label);
    showUnmapped.disabled = Boolean(unavailable.length || from.value === to.value);
    list.replaceChildren();
    if (!unavailable.length && from.value !== to.value) {
      for (const term of data.terms) {
        if (!showUnmapped.checked && !paths.get(`${from.value} ${term}`) && !paths.get(`${to.value} ${term}`)) continue;
        const link = el("a", { class: "hub", href: matrixHref(term), "aria-label": `See ${term} across formats in the matrix` },
          termCode(term, termKind(term, data.properties?.[term])));
        list.append(el("li", {}, end(from.value, term), link, end(to.value, term)));
      }
    }
    empty.textContent = routeEmpty(from.value, to.value, list.childElementCount, unavailable);
  };
  const href = () => compareHref(from.value, to.value);
  for (const select of [from, to]) select.addEventListener("change", () => {
    select.querySelector("option:disabled")?.remove();
    history.replaceState(null, "", href());
    draw();
  });
  showUnmapped.addEventListener("change", draw);
  draw();
  const open = (target) => {
    for (const [select, fmt] of [[from, target.from], [to, target.to]]) {
      if (!fmt) continue;
      select.querySelector("option:disabled")?.remove();
      // Keep the requested format in the link so switching back restores it.
      if (!formats.includes(fmt)) select.prepend(el("option", { value: fmt, disabled: "" }, "Choose…"));
      select.value = fmt;
    }
    draw();
  };
  return { open, href };
}

function upstreamSection(upstream, tag, tags) {
  if (!upstream) return;
  document.getElementById("upstream-link").hidden = false;
  const intro = document.getElementById("upstream-intro");
  intro.append(`Compared with CodeMeta ${tag}. Checked ${upstream.checked} at `,
    el("a", { href: `https://github.com/codemeta/codemeta/commit/${upstream.commit}` }, upstream.commit.slice(0, 7)),
    ` (commit dated ${upstream.date.slice(0, 10)}). `,
    upstream.cells.length ? `${upstream.cells.length} reviewed cell${upstream.cells.length === 1 ? "" : "s"} changed.`
      : "No changes in the reviewed cells.");
  const list = document.getElementById("upstream-cells");
  for (const { term, state, now, formats } of upstreamLines(upstream.cells)) {
    const names = formats.map(label);
    const where = names.length === 1 ? names[0] : `${names.length} formats (${names.join(", ")})`;
    const original = upstream.cells.find((cell) => cell.term === term && cell.format === formats[0]);
    const parts = upstreamParts(state, original.cell, now).map((part) => (typeof part === "string" ? part : code(part.code)));
    list.append(el("li", {}, where, " · ", code(term), " · ", ...parts, " ",
      el("a", { href: `${releaseHref(tag, tags)}${cellHref(formats[0], term)}` }, "Reviewed cell")));
  }
  document.getElementById("upstream-findings").textContent =
    `${upstream.drift.length} consistency findings on main at ${upstream.commit.slice(0, 7)}`;
  const counts = new Map();
  for (const f of upstream.drift) counts.set(f.code, (counts.get(f.code) ?? 0) + 1);
  const table = document.getElementById("drift");
  table.append(el("thead", {}, el("tr", {}, el("th", {}, "Check"), el("th", {}, "Findings"))));
  const body = el("tbody");
  for (const [name, n] of [...counts].sort()) body.append(el("tr", {}, el("td", {}, el("a", { href: checkHref(name) }, code(name))), el("td", {}, String(n))));
  table.append(body);
}

function permalink(tag, tags, file, property, announcement) {
  const { parent } = property;
  const action = navigator.clipboard ? "Copy lookup link" : "Open exact lookup";
  const link = el("a", {
    href: lookupHref(tag, tags, file, parent, property.property),
    "aria-label": `${action} to ${parent} ${property.property}`,
  }, action);
  link.addEventListener("click", async (event) => {
    if (!navigator.clipboard || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    try {
      await navigator.clipboard.writeText(link.href);
      announcement.textContent = "";
      announcement.textContent = `Link copied for ${parent} ${property.property}.`;
      link.textContent = "Copied";
      setTimeout(() => { link.textContent = action; }, 1600);
    } catch {
      location.assign(link.href);
    }
  });
  return link;
}

function interpretation(cell, mapping) {
  if (!Object.hasOwn(cell, "review")) return null;
  const evidence = cell.term
    ? el("a", { href: cellHref(mapping, cell.term) }, "Review evidence")
    : cell.evidence ? el("a", { href: cell.evidence[1] }, cell.evidence[0]) : null;
  return el("div", { class: "reference-check" },
    el("h3", {}, "Reviewed path"),
    cell.review === null ? "No direct equivalent" : code(cell.review),
    cell.scope ? el("p", { class: "reference-secondary" }, cell.scope) : null, evidence);
}

function setupTheme() {
  const button = document.getElementById("theme");
  const icon = button.querySelector("use");
  const [sprite] = icon.getAttribute("href").split("#");
  const key = "codemeta-drift-theme";
  const modes = ["system", "light", "dark"];
  const labels = ["Switch to light mode", "Switch to dark mode", "Switch to system preference"];
  let current = 0;
  try {
    current = Math.max(0, modes.indexOf(localStorage.getItem(key)));
  } catch {
    // The control still works for this page when browser storage is blocked.
  }

  const apply = () => {
    const mode = modes[current];
    if (mode === "system") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = mode;
    icon.setAttribute("href", `${sprite}#${mode}`);
    button.setAttribute("aria-label", labels[current]);
    button.title = labels[current];
  };
  apply();
  button.hidden = false;
  button.addEventListener("click", () => {
    current = (current + 1) % modes.length;
    apply();
    try {
      // Stored even for system: an unset key tells docs/assets/docs.js to keep the docs' own choice.
      localStorage.setItem(key, modes[current]);
    } catch {
      // The preference has already been applied.
    }
  });
}

function crosswalkReference(data, tag, tags, matrixProperties) {
  if (!data?.formats.length) return null;
  const format = document.getElementById("reference-format");
  const search = document.getElementById("reference-search");
  const body = document.getElementById("reference-rows");
  const unlisted = document.getElementById("reference-unlisted");
  const columns = document.getElementById("reference-columns");
  const disclosure = document.getElementById("reference-disclosure");
  const unmatched = document.getElementById("reference-unmatched");
  const summary = document.getElementById("reference-summary");
  const announce = settle((text) => { document.getElementById("reference-count-status").textContent = text; });
  const source = document.getElementById("reference-source");
  const context = document.getElementById("reference-context");
  const notice = document.getElementById("reference-notice");
  const reset = document.getElementById("reference-reset");
  const announcement = document.getElementById("reference-copy-status");
  const answer = document.getElementById("reference-answer");
  const dock = document.getElementById("reference-dock");
  const layout = document.getElementById("reference-layout");
  const wide = matchMedia("(min-width: 880px)");
  const formats = [...data.formats].sort((a, b) => a.label.localeCompare(b.label));
  for (const item of formats) format.append(el("option", { value: item.file }, item.label));
  const first = formats.find((item) => item.file === "crosswalks/DataCite.csv") ?? formats[0];
  format.value = first.file;
  if (data.context_only.length || data.table_only.length) {
    context.hidden = false;
    context.append("Lookup follows the property table. ",
      el("a", { href: sourceHref(data.commit, "codemeta.jsonld") }, "The JSON-LD context"),
      data.context_only.length ? ` adds ${data.context_only.join(", ")}.` : " differs.",
      data.table_only.length ? ` Only in the property table: ${data.table_only.join(", ")}.` : "");
  }

  let exact = null;
  let expanded = false;
  let selected = null;
  const value = (cell) => cell.state === "populated" ? termCode(cell.cell) : el("span", { class: "reference-secondary" },
    cell.state === "ambiguous" ? "Can’t match the source row to this property" : "No mapping listed");
  const placeAnswer = () => {
    const parent = wide.matches || !selected?.row ? dock : selected.row;
    if (answer.parentElement === parent) return;
    const focused = answer.contains(document.activeElement) ? document.activeElement : null;
    parent.append(answer);
    focused?.focus({ preventScroll: true });
  };
  const dismiss = () => {
    const button = selected?.button;
    pick(null);
    button?.focus();
  };
  answer.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && selected?.button) dismiss();
  });
  const pick = (entry, current, focus = false) => {
    selected?.button?.setAttribute("aria-expanded", "false");
    selected = entry ?? null;
    placeAnswer();
    answer.hidden = !entry;
    if (!entry) {
      answer.replaceChildren();
      return;
    }
    const { property, cell, button } = entry;
    button?.setAttribute("aria-expanded", "true");
    const heading = el("h2", { id: "reference-property", tabindex: "-1" }, termCode(property.property));
    const term = lookupMatrixTerm(property, cell.term, matrixProperties);
    answer.replaceChildren(
      el("div", { class: "reference-answer-heading" },
        el("div", {}, heading, el("p", { class: "reference-secondary" }, termCode(property.parent), " · ", current.label)),
        button ? el("button", { class: "view-button", type: "button" }, "Close") : null),
      el("div", { class: "reference-evidence" },
        el("div", { class: "reference-published" },
          el("h3", {}, "Published field"), el("p", {}, value(cell)),
          cell.line === null ? null : el("a", { href: sourceHref(data.commit, current.file, cell.line) }, "Original CSV row")),
        interpretation(cell, current.mapping) ?? el("div", {}, el("h3", {}, "Review"), el("p", {}, "No reviewed path for this entry."))),
      el("div", { class: "reference-links" },
        el("a", { href: sourceHref(data.commit, "properties_description.csv", property.line) }, "Property definition"),
        permalink(tag, tags, current.file, property, announcement),
        term ? el("a", { href: matrixHref(term) }, "See across formats") : null),
    );
    answer.querySelector("button")?.addEventListener("click", dismiss);
    if (focus) heading.focus({ preventScroll: !wide.matches });
  };

  const draw = () => {
    const current = formats.find((item) => item.file === format.value);
    const query = search.value.trim().toLowerCase();
    const matches = current ? lookupRows(data.properties, current.cells, query, exact) : [];
    const listed = matches.filter(([, cell]) => cell.state === "populated").length;
    const single = Boolean(query && matches.length === 1);
    layout.classList.toggle("reference-single", single);
    const entries = single ? [] : matches.map(([property, cell]) => {
      const row = el("li");
      const button = el("button", { type: "button", class: "reference-row", "aria-controls": "reference-answer", "aria-expanded": "false" },
        el("span", { class: "reference-name" }, termCode(property.property),
          el("small", { class: "reference-secondary" }, el("span", { class: "vh" }, "Class "), code(property.parent.replace(/^schema:/, "")))),
        el("span", { class: "reference-preview" }, value(cell)));
      const entry = { property, cell, button, row };
      button.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && selected === entry) dismiss();
      });
      button.addEventListener("click", () => {
        if (selected === entry) return dismiss();
        pick(entry, current, true);
      });
      row.append(button);
      return entry;
    });
    const fold = !query && listed > 0 && listed < entries.length;
    const folded = fold && !expanded;
    const visible = folded ? entries.slice(0, listed) : entries;
    const previous = selected?.button ? visible.find(({ property }) => property === selected.property) : null;
    columns.hidden = !entries.length;
    body.hidden = single || !listed;
    body.replaceChildren(...entries.slice(0, listed).map(({ row }) => row));
    unlisted.replaceChildren(...entries.slice(listed).map(({ row }) => row));
    unlisted.hidden = single || listed === entries.length || folded;
    pick(single ? { property: matches[0][0], cell: matches[0][1] } : previous, current);
    const extras = exact || !current ? [] : current.unmatched.filter((row) =>
      [row.property, row.cell].some((value) => value.toLowerCase().includes(query)));
    unmatched.querySelector("ul").replaceChildren(...extras.map((row) => el("li", {},
      el("a", { class: "reference-row", href: sourceHref(data.commit, current.file, row.line) },
        termCode(row.property), row.cell.trim() ? code(row.cell) : "Empty cell"))));
    unmatched.hidden = !extras.length;
    disclosure.hidden = !fold;
    disclosure.textContent = expanded ? "Hide properties without an entry" : `Show ${entries.length - listed} without an entry`;
    disclosure.setAttribute("aria-expanded", String(!unlisted.hidden));
    reset.hidden = !query && !exact;
    source.hidden = !current;
    if (current) source.href = sourceHref(data.commit, current.file);
    const missing = current ? null : format.selectedOptions[0]?.dataset.missing ?? "That crosswalk";
    const said = lookupSummary({ missing, exact, matches: matches.length, listed, query, extras: extras.length });
    notice.textContent = said.warning;
    notice.hidden = !said.warning;
    summary.textContent = said.summary;
  };
  const href = () => {
    const query = search.value.trim();
    const parts = exact ? [exact.parent, exact.property] : query ? [query] : [];
    return lookupHref(tag, tags, format.value, ...parts);
  };
  const filter = () => {
    exact = selected = null;
    history.replaceState(null, "", href());
    draw();
    announce(summary.textContent);
  };
  wide.addEventListener("change", placeAnswer);
  format.addEventListener("change", () => {
    format.querySelector("option:disabled")?.remove();
    expanded = false;
    filter();
  });
  disclosure.addEventListener("click", () => {
    expanded = !expanded;
    draw();
  });
  search.addEventListener("input", filter);
  reset.addEventListener("click", () => {
    search.value = "";
    filter();
    search.focus();
  });
  draw();
  const open = (target) => {
    if (!target.format) return;
    format.querySelector("option:disabled")?.remove();
    const current = formats.find((item) => item.file === target.format);
    if (!current) {
      const name = target.format.split("/").at(-1).replace(/\.csv$/, "") || "That crosswalk";
      format.prepend(el("option", { value: target.format, disabled: "", "data-missing": name }, "Choose…"));
    }
    format.value = target.format;
    exact = target.property ? target : null;
    search.value = target.property ?? target.query ?? "";
    selected = null;
    expanded = false;
    draw();
  };
  return { open, href };
}

const TABS = ["reference", "route", "matrix"];
const VIEWS = [...TABS, "upstream"];
let defaultView = "matrix";
let releaseCount = 0;

function showView(name, focus = false) {
  const primary = TABS.includes(name);
  document.documentElement.dataset.view = name;
  document.getElementById("tabs").hidden = !primary;
  document.getElementById("release-control").hidden = !primary || releaseCount < 2;
  for (const other of VIEWS) {
    const on = other === name;
    document.getElementById(`panel-${other}`).hidden = !on;
    if (TABS.includes(other)) {
      const tab = document.getElementById(`tab-${other}`);
      tab.setAttribute("aria-selected", String(on));
      tab.tabIndex = on ? 0 : -1;
      if (on && focus) tab.focus();
    } else if (on && focus) {
      document.getElementById(`${other}-heading`).focus();
    }
  }
}

function tabs(lookup, compare, grid) {
  const list = document.getElementById("tabs");
  const visible = () => TABS.filter((name) => !document.getElementById(`tab-${name}`).hidden);
  const choose = (name, focus) => {
    showView(name, focus);
    history.replaceState(null, "", name === "reference" ? lookup.href() : name === "route" ? compare.href() : grid.href());
  };
  for (const name of TABS) document.getElementById(`tab-${name}`).addEventListener("click", () => choose(name, false));
  list.addEventListener("keydown", (event) => {
    const names = visible();
    const at = names.indexOf(document.activeElement.id.replace("tab-", ""));
    const next = { ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: names.length - 1 }[event.key];
    if (at < 0 || next === undefined) return;
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    choose(names[(next + names.length) % names.length], true);
  });
}

// Opens what the fragment names (see parseFragment). The first matching cell is chosen and scrolled to.
function follow(hub, grid, lookup, compare, canShowUpstream, focus = false) {
  const target = parseFragment(location.hash);
  if (!target) {
    if (!location.hash) showView(defaultView);
    return;
  }
  if (target.tab) {
    if ((target.tab === "reference" && !lookup) || (target.tab === "upstream" && !canShowUpstream)) {
      showView(defaultView);
      return;
    }
    if (target.tab === "reference") lookup.open(target);
    if (target.tab === "route") compare.open(target);
    if (target.tab === "matrix") grid.open(target.term);
    showView(target.tab, focus);
    return;
  }
  const match = {
    term: (b) => b.dataset.term === target.term,
    format: (b) => b.dataset.format === target.format,
    field: (b) => b.dataset.format === target.format && b.dataset.path === target.path,
    cell: (b) => b.dataset.format === target.format && b.dataset.term === target.term,
  }[target.kind];
  const cells = [...document.querySelectorAll("#matrix .cell")];
  const term = hubTerm(target, hub);
  const matching = cells.find(match) ?? (term === undefined ? undefined : cells.find((b) => b.dataset.term === term));
  const retired = matching ? undefined : retiredFieldTerm(target);
  const button = matching ?? (retired && cells.find((b) => b.dataset.format === target.format && b.dataset.term === retired));
  if (!button) return;
  showView("matrix");
  // A filtered-out cell can't take focus: show every cell first.
  if (button.closest("[hidden], [inert]")) grid.open();
  button.click();
  if (retired) {
    document.getElementById("detail").prepend(el("p", { class: "hint", role: "status" },
      "This link names a retired mapping for ", code(target.path), ". The current review is below."));
  }
  const scroll = button.closest(".scroll");
  if (scroll) {
    const head = scroll.querySelector("thead")?.offsetHeight ?? 0;
    const row = button.closest("tr");
    const td = button.parentElement;
    scroll.scrollTo({
      top: Math.max(0, row.offsetTop - head - 8),
      left: Math.max(0, td.offsetLeft - scroll.clientWidth / 2),
    });
    if (scroll.getBoundingClientRect().top < 0) scroll.scrollIntoView({ block: "start" });
  }
  button.focus({ preventScroll: true });
}

// Summarise the release-wide review, not the current filter results.
function score(data) {
  const base = new Set(data.base_terms);
  const fields = needed(data.cells, base);
  const count = (status) => fields.filter((c) => c.status === status).length;
  const { asIs, of, formats, parts } = scoreCaption(data.cells, base);
  const bar = el("div", { class: "bar", "aria-hidden": "true" });
  for (const status of Object.keys(data.statuses).filter((s) => s !== "no field" && s !== "no term")) {
    const part = el("span", { class: `s-${status}` });
    part.style.flexGrow = String(count(status));
    bar.append(part);
  }
  document.getElementById("score").append(bar, el("figcaption", {},
    el("p", {}, el("strong", {}, `${asIs} of ${of}`), ` cells work as written across selected fields in ${formats} reviewed crosswalks.`),
    el("p", {}, ...parts.flatMap(([mark, words]) => [el("span", { "aria-hidden": "true" }, mark), words]))));
}

// A link per release; a link is followed only when chosen, so arrow keys never reload the page. Each takes the
// current view along: its href is set when it is used, since the fragment changes after the page loads.
function releases(tags, tag) {
  releaseCount = tags.length;
  const list = document.getElementById("releases");
  for (const version of tags) {
    const link = el("a", { href: releaseHref(version, tags), ...(version === tag && { "aria-current": "page" }) }, version);
    const follow = () => {
      const chosen = parseFragment(location.hash);
      const format = document.getElementById("reference-format").value;
      const fragment = (!chosen || (chosen.tab === "reference" && !chosen.format)) && format
        ? lookupHref(version, tags, format).split("#", 2)[1]
        : location.hash.slice(1);
      link.href = `${releaseHref(version, tags)}${fragment ? `#${fragment}` : ""}`;
    };
    // pointerdown and focus also cover a middle click and the context menu's "open in new tab".
    for (const type of ["click", "pointerdown", "focus"]) link.addEventListener(type, follow);
    list.append(el("li", {}, link));
  }
  // Shown before any view, so a failed load of an older release still offers the others.
  document.getElementById("release-control").hidden = releaseCount < 2;
}

async function load(file) {
  const response = await fetch(file, { cache: "no-cache" });
  if (!response.ok) throw new Error(`${file}: HTTP ${response.status}`);
  return response.json();
}

// The release the page tried to show, named in the load error when it is not the newest.
let failedRelease = null;

async function start() {
  const latest = await load("data.json");
  const newest = latest.tags.at(-1);
  const { tag, missing } = chosenTag(location.search, latest.tags);
  if (missing) {
    const notice = document.getElementById("release-notice");
    notice.textContent = `${missing} is not on this page; showing ${tag}.`;
    notice.hidden = false;
  }
  // Before the older file loads, so a failed load still leaves the way back to the newest.
  releases(latest.tags, tag);
  // Only the newest release is compared with CodeMeta's main branch.
  failedRelease = tag === newest ? null : tag;
  const { coverage, hub, unreviewed, upstream, reference } = tag === newest ? latest : { ...(await load(`data-${tag}.json`)), upstream: null };
  failedRelease = null;
  document.getElementById("tag").textContent = `CodeMeta ${coverage.codemeta_tag}`;
  document.title = pageTitle(document.title, coverage.codemeta_tag);
  const links = codeMetaSources(coverage.codemeta_tag);
  document.getElementById("upstream-properties").href = links.properties;
  document.getElementById("upstream-crosswalks").href = links.crosswalks;
  const matrixLink = document.getElementById("matrix-md");
  matrixLink.href = matrixLink.href.replace(/coverage-[^/]+\/$/, `coverage-${coverage.codemeta_tag}/`);
  const exportFile = document.getElementById("export-file");
  exportFile.href = exportFile.href.replace(/mapping-[^/]+\.json$/, `mapping-${coverage.codemeta_tag}.json`);
  if (coverage.schema_version) document.getElementById("schema").textContent = `, schema ${coverage.schema_version}`;
  score(coverage);
  // A format's label, and for an unreviewed crosswalk its status, reason and url.
  const formats = new Map([...coverage.formats.map((f) => [f, { label: label(f) }]), ...(unreviewed?.formats ?? []).map((f) => [f.format, f])]);
  const statuses = { ...coverage.statuses, ...unreviewed?.statuses };
  const inspector = detail(statuses, formats, coverage, upstream);
  matrix(coverage, unreviewed, inspector.pick);
  roving(document.getElementById("matrix"), inspector.clear);
  const grid = filters(coverage, formats, unreviewed?.statuses, inspector.clear);
  markKey(coverage.statuses, unreviewed?.statuses);
  const compare = route(coverage);
  const lookup = crosswalkReference(reference, tag, latest.tags, coverage.properties ?? {});
  document.getElementById("tab-reference").hidden = !lookup;
  defaultView = lookup ? "reference" : "matrix";
  upstreamSection(latest.upstream, newest, latest.tags);
  document.getElementById("load-status").hidden = true;
  tabs(lookup, compare, grid);
  showView(defaultView);
  follow(hub, grid, lookup, compare, Boolean(latest.upstream));
  window.addEventListener("hashchange", () => follow(hub, grid, lookup, compare, Boolean(latest.upstream), true));
}

setupTheme();
start().catch((err) => {
  const status = document.getElementById("load-status");
  status.replaceChildren(failedRelease ? `Could not load CodeMeta ${failedRelease}. Choose another release, reload the page, or `
    : "Could not load crosswalk coverage. Reload the page or ",
    el("a", { href: "https://simonvanlierde.com/codemeta-drift/docs/coverage/" }, "open the coverage docs"),
    ". The ", el("a", { href: "https://codemeta.github.io/crosswalk/" }, "published CodeMeta crosswalks"), " are also available.");
  status.classList.add("note");
  status.hidden = false;
  console.error(err);
});
