// Draws the coverage matrix, the route between two formats and the upstream check from data.json,
// or an older release's matrix from data-<tag>.json.
// Every string goes in through textContent: cells and reasons come from crosswalk files.

import {
  cellHref, cellWords, chosenTag, crosswalkFormats, hubTerm, linkParts, matrixFilter, matrixKey, needed, pageTitle, parseFragment, releaseLinks,
  routeEmpty, scoreCaption, sourceHref, splitByCrosswalk, tabStop, upstreamLines,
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
const label = (fmt) => LABELS[fmt] ?? fmt;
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

// What each upstream state says about a cell on CodeMeta's main branch.
const STATES = {
  missing: "has no crosswalk file or property table on main",
  unmatched: "can't be compared: on main, CodeMeta's property table and this crosswalk list the property a different number of times",
  fixed: "now says what the reviewed mapping says, so the correction can go",
  changed: "has new text",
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

const termCode = (term) =>
  el("code", {}, ...term.split(/(?<=[.@])|(?<=[a-z])(?=[A-Z])/).flatMap((part, i) => (i ? [el("wbr"), part] : [part])));

const linked = (text) =>
  el("span", {}, ...linkParts(text).map((part) => (typeof part === "string" ? part : el("a", { href: part.url }, part.url))));

const source = (tag, path, line) => el("a", { href: sourceHref(tag, path, line) }, `${path.split("/").pop()}, line ${line}`);

// One row per format, one column per term: each cell is a status mark, and its path is in the detail.
// The reviewed formats come first; the crosswalks nobody reviewed follow in their own group.
function matrix(data, unreviewed, onPick) {
  const table = document.getElementById("matrix");
  const head = el("tr", {}, el("th", { scope: "col" }, "Format"));
  for (const term of data.terms) head.append(el("th", { scope: "col", class: "term" }, termCode(term)));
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
      const td = el("td");
      if (cell) {
        own.push(cell);
        const button = el(
          "button",
          { type: "button", class: `cell s-${cell.status.replace(" ", "-")}`, "data-status": cell.status,
            "data-format": format, "data-term": term, "data-path": cell.path ?? "",
            "aria-label": `${name}, ${term}: ${statusLabel(cell.status)}${cell.path ? `, ${cell.path}` : ""}${note}` },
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
      focus: () => d.firstElementChild.focus(),
    }));
    matrixKey(event, cells, [r, rows[r].indexOf(td)]);
  });
}

const usableTally = (cells, base) => {
  if (!cells[0]?.crosswalk) return ["–", el("span", { class: "vh" }, " no CodeMeta crosswalk")];
  const fields = needed(cells, base);
  return [`${fields.filter((c) => c.status === "as-is").length} of ${fields.length}`, el("span", { class: "vh" }, " usable as written")];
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
      rows.push(["On main", el("span", {}, `The cell ${STATES[now.state]}`, now.now ? el("span", {}, ": ", code(now.now)) : null, ".")]);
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
      el("div", { class: "detail-head" }, el("div", {}, el("p", { class: "detail-format" }, name), el("h2", {}, termCode(cell.term))), close),
      el("div", { class: "detail-meta" }, status,
        el("a", { href: cellHref(cell.format, cell.term) }, "Link to this cell")),
      list,
    );
    box.scrollTop = 0;
    box.classList.add("is-open");
    button.scrollIntoView({ block: "nearest", inline: "nearest" });
  };
  return { pick, clear };
}

// Every mark in words: the reviewed statuses, then the shapes of the crosswalks nobody reviewed.
function markKey(statuses, shapes) {
  const box = document.getElementById("key");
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
  format.append(el("option", { value: "" }, "All formats"), ...[...formats]
    .sort(([, a], [, b]) => a.label.localeCompare(b.label))
    .map(([id, entry]) => el("option", { value: id }, entry.label)));
  term.append(el("option", { value: "" }, "All terms"), ...[...data.terms].sort()
    .map((name) => el("option", { value: name }, name)));
  status.append(el("option", { value: "" }, "All statuses"));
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
    const available = cells.map((cell) => !cell.closest("[hidden], [inert]"));
    const next = tabStop(available, cells.findIndex((cell) => cell.tabIndex === 0));
    for (const [i, cell] of cells.entries()) {
      cell.tabIndex = i === next ? 0 : -1;
      if (!available[i] && cell.hasAttribute("aria-current")) clearDetails();
    }
    reset.hidden = !controls.some((control) => control.value);
    results.textContent = state.summary;
    scroll.scrollTo(0, 0);
  };
  const clear = () => {
    for (const control of controls) control.value = "";
    apply();
  };
  for (const control of controls) control.addEventListener("change", apply);
  reset.addEventListener("click", () => {
    clear();
    format.focus();
  });
  apply();
  return clear;
}

function route(data) {
  const from = document.getElementById("from");
  const to = document.getElementById("to");
  const list = document.getElementById("route-list");
  const heading = document.querySelector(".route-head");
  const sourceName = document.getElementById("route-from");
  const targetName = document.getElementById("route-to");
  const formats = [...data.formats].sort((a, b) => rank(a) - rank(b));
  for (const select of [from, to]) for (const fmt of formats) select.append(el("option", { value: fmt }, label(fmt)));
  from.value = "pep621";
  to.value = "cargo";
  const paths = new Map(data.cells.map((c) => [`${c.format} ${c.term}`, c.path]));
  const end = (fmt, term) => {
    const path = paths.get(`${fmt} ${term}`);
    return el("span", { class: path ? "stop" : "stop gap" },
      el("span", { class: "route-format" }, `${label(fmt)} `),
      path ? code(path) : path === null ? "No usable path" : "No reviewed path");
  };
  const hide = document.getElementById("hide-none");
  const empty = document.getElementById("route-empty");
  const draw = () => {
    sourceName.textContent = label(from.value);
    targetName.textContent = label(to.value);
    list.replaceChildren();
    if (from.value !== to.value) {
      for (const term of data.terms) {
        if (hide.checked && !paths.get(`${from.value} ${term}`) && !paths.get(`${to.value} ${term}`)) continue;
        list.append(el("li", {}, end(from.value, term), el("span", { class: "hub" }, code(term)), end(to.value, term)));
      }
    }
    const message = routeEmpty(from.value, to.value, list.childElementCount);
    heading.hidden = Boolean(message);
    empty.textContent = message;
  };
  from.addEventListener("change", draw);
  to.addEventListener("change", draw);
  hide.addEventListener("change", draw);
  draw();
}

function upstreamSection(upstream, tag) {
  if (!upstream) return;
  const tab = document.getElementById("tab-upstream");
  tab.hidden = false;
  const date = upstream.date.slice(0, 10);
  // The build's own day: a quiet upstream keeps its commit date, but the check still ran.
  document.getElementById("checked").textContent = `upstream main checked ${upstream.checked} at ${upstream.commit.slice(0, 7)}`;
  const intro = document.getElementById("upstream-intro");
  intro.append(`CodeMeta's main branch at commit `, el("a", { href: `https://github.com/codemeta/codemeta/commit/${upstream.commit}` },
    upstream.commit.slice(0, 7)), `, ${date}. `,
    upstream.cells.length ? `Compared with ${tag}, main changes ${upstream.cells.length} of the matrix's cells:`
      : `Every cell in the matrix reads the same there as at ${tag}.`);
  const list = document.getElementById("upstream-cells");
  const lines = upstreamLines(upstream.cells);
  for (const { term, state, now, formats } of lines) {
    const names = formats.map(label);
    const where = names.length === 1 ? names[0] : `${names.length} formats (${names.join(", ")})`;
    list.append(el("li", {}, code(term), ` in ${where} ${STATES[state]}`, ...(now === null ? [] : [": ", code(now)])));
  }
  // One line per cause: 34 cells that share one cause are one thing to look at.
  document.getElementById("upstream-count").textContent = String(lines.length);
  const counts = new Map();
  for (const f of upstream.drift) counts.set(f.code, (counts.get(f.code) ?? 0) + 1);
  const table = document.getElementById("drift");
  table.append(el("thead", {}, el("tr", {}, el("th", { scope: "col" }, "Check"), el("th", { scope: "col" }, "Findings"))));
  const body = el("tbody");
  for (const [name, n] of [...counts].sort()) body.append(el("tr", {}, el("td", {}, code(name)), el("td", {}, String(n))));
  table.append(body);
}

function crosswalkReference(data) {
  if (!data?.formats.length) return;
  document.getElementById("tab-reference").hidden = false;
  const format = document.getElementById("reference-format");
  const search = document.getElementById("reference-search");
  const body = document.getElementById("reference-rows");
  const summary = document.getElementById("reference-summary");
  const context = document.getElementById("reference-context");
  const formats = [...data.formats].sort((a, b) => a.label.localeCompare(b.label));
  for (const item of formats) format.append(el("option", { value: item.file }, item.label));
  format.value = formats.find((item) => item.file === "crosswalks/DataCite.csv")?.file ?? formats[0].file;
  if (data.context_only.length || data.table_only.length) {
    context.hidden = false;
    context.append("This view follows the property table. ",
      el("a", { href: sourceHref(data.commit, "codemeta.jsonld") }, "The JSON-LD context"),
      data.context_only.length ? ` adds ${data.context_only.join(", ")}.` : " differs.",
      data.table_only.length ? ` Only in the property table: ${data.table_only.join(", ")}.` : "");
  }
  const draw = () => {
    const selected = formats.find((item) => item.file === format.value);
    const query = search.value.trim().toLowerCase();
    const rows = [];
    for (const [i, property] of data.properties.entries()) {
      if (!`${property.parent} ${property.property}`.toLowerCase().includes(query)) continue;
      const cell = selected.cells[i];
      const original = cell.state === "populated" ? code(cell.cell) : {
        blank: "Blank cell", missing: "Missing row", ambiguous: "Ambiguous row",
      }[cell.state];
      const raw = cell.line === null ? original : el("a", { href: sourceHref(data.commit, selected.file, cell.line) }, original);
      const reviewed = !Object.hasOwn(cell, "review") ? "Not reviewed" : cell.review === null ? "No direct equivalent" : code(cell.review);
      rows.push(el("tr", {},
        el("th", { scope: "row" }, el("a", { href: sourceHref(data.commit, "properties_description.csv", property.line) }, termCode(property.property)),
          el("br"), el("small", {}, code(property.parent))),
        el("td", { "data-source-state": cell.state }, raw),
        el("td", {}, reviewed)));
    }
    body.replaceChildren(...rows);
    summary.replaceChildren(
      `${rows.length} of ${data.properties.length} property rows · `,
      el("a", { href: sourceHref(data.commit, selected.file) }, "Original CSV"));
  };
  format.addEventListener("change", draw);
  search.addEventListener("input", draw);
  draw();
}

// Arrow keys, Home and End move between visible tabs. Non-default views have linkable fragments.
const TABS = ["reference", "matrix", "route", "upstream"];
const defaultTab = () => document.getElementById("tab-reference").hidden ? "matrix" : "reference";

function showTab(name, focus = false) {
  document.getElementById("score").hidden = name !== "matrix";
  for (const other of TABS) {
    const tab = document.getElementById(`tab-${other}`);
    const on = other === name;
    tab.setAttribute("aria-selected", String(on));
    tab.tabIndex = on ? 0 : -1;
    document.getElementById(`panel-${other}`).hidden = !on;
    if (on && focus) tab.focus();
  }
}

function tabs() {
  const list = document.getElementById("tabs");
  const visible = () => TABS.filter((name) => !document.getElementById(`tab-${name}`).hidden);
  const choose = (name, focus) => {
    showTab(name, focus);
    history.replaceState(null, "", name === defaultTab() ? location.search || "." : `#${name}`);
    drawReleases();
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
function follow(hub, clearFilters) {
  const target = parseFragment(location.hash);
  if (!target) {
    if (!location.hash) showTab(defaultTab());
    return;
  }
  if (target.tab) {
    if (!document.getElementById(`tab-${target.tab}`).hidden) showTab(target.tab);
    else {
      // Drop links to tabs this release or build does not provide.
      showTab(defaultTab());
      history.replaceState(null, "", location.search || ".");
      drawReleases();
    }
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
  const button = cells.find(match) ?? (term === undefined ? undefined : cells.find((b) => b.dataset.term === term));
  if (!button) return;
  showTab("matrix");
  // A filtered-out cell can't take focus: show every cell first.
  if (button.closest("[hidden], [inert]")) clearFilters();
  button.click();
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

// The headline: of the crosswalk cells for a field the format has, how many work as written, as a figure and a bar.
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
    el("p", {}, el("strong", {}, `${asIs} of ${of}`), " cells work as written"),
    el("details", {}, el("summary", {}, `Across ${formats} CodeMeta crosswalks`),
      el("p", {}, ...parts.flatMap(([mark, words]) => [el("span", { "aria-hidden": "true" }, mark), words])))));
}

// One link per CodeMeta release with a reviewed export. A link reloads the page, which draws everything once.
// Redraws the release links from the current fragment: called on every tab choice and fragment change.
let drawReleases = () => {};

function releases(tags, shown) {
  const nav = document.getElementById("tags");
  drawReleases = () => nav.replaceChildren(...releaseLinks(tags, shown, location.hash)
    .map(({ tag, href, current }) => el("a", { href, ...(current && { "aria-current": "page" }) }, tag)));
  nav.hidden = tags.length < 2;
  document.getElementById("tag").hidden = !nav.hidden;
  drawReleases();
}

async function load(file) {
  const response = await fetch(file, { cache: "no-cache" });
  if (!response.ok) throw new Error(`${file}: HTTP ${response.status}`);
  return response.json();
}

async function start() {
  const latest = await load("data.json");
  const newest = latest.tags.at(-1);
  const tag = chosenTag(location.search, latest.tags);
  // Before the older file loads, so a failed load still leaves the way back to the newest.
  releases(latest.tags, tag);
  // Only the newest release is compared with CodeMeta's main branch.
  const { coverage, hub, unreviewed, upstream, reference } = tag === newest ? latest : { ...(await load(`data-${tag}.json`)), upstream: null };
  const checked = document.getElementById("checked");
  if (!latest.upstream) checked.textContent = "upstream not checked in this build";
  else if (!upstream) checked.textContent = `upstream main is compared with ${newest} only`;
  document.getElementById("tag").textContent = `CodeMeta ${coverage.codemeta_tag}`;
  document.title = pageTitle(document.title, coverage.codemeta_tag);
  const matrixLink = document.getElementById("matrix-md");
  matrixLink.href = matrixLink.href.replace(/coverage\.md$/, `coverage-${coverage.codemeta_tag}.md`);
  const exportFile = document.getElementById("export-file");
  exportFile.href = exportFile.href.replace(/mapping-[^/]+\.json$/, `mapping-${coverage.codemeta_tag}.json`);
  exportFile.textContent = `mapping-${coverage.codemeta_tag}.json`;
  if (coverage.schema_version) document.getElementById("schema").textContent = `, schema ${coverage.schema_version}`;
  document.getElementById("version").textContent = `codemeta-drift ${coverage.generator.version}`;
  score(coverage);
  // A format's label, and for an unreviewed crosswalk its status, reason and url.
  const formats = new Map([...coverage.formats.map((f) => [f, { label: label(f) }]), ...(unreviewed?.formats ?? []).map((f) => [f.format, f])]);
  const statuses = { ...coverage.statuses, ...unreviewed?.statuses };
  const inspector = detail(statuses, formats, coverage, upstream);
  matrix(coverage, unreviewed, inspector.pick);
  roving(document.getElementById("matrix"), inspector.clear);
  const clearFilters = filters(coverage, formats, unreviewed?.statuses, inspector.clear);
  markKey(coverage.statuses, unreviewed?.statuses);
  route(coverage);
  crosswalkReference(reference);
  upstreamSection(upstream, coverage.codemeta_tag);
  document.getElementById("load-status").hidden = true;
  document.getElementById("tabs").hidden = false;
  tabs();
  showTab(defaultTab());
  follow(hub, clearFilters);
  window.addEventListener("hashchange", () => {
    follow(hub, clearFilters);
    drawReleases();
  });
}

start().catch((err) => {
  document.getElementById("checked").textContent = "";
  const status = document.getElementById("load-status");
  status.replaceChildren("Could not load crosswalk coverage. Reload the page or ",
    el("a", { href: "https://simonvanlierde.com/codemeta-drift/docs/coverage/" }, "open the coverage docs"), ".");
  status.classList.add("note");
  status.hidden = false;
  console.error(err);
});
