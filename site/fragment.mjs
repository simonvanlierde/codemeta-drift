// Reads the page's #fragment and ?tag, builds its outside links, and moves focus in the matrix. Kept free of the DOM so node --test can import it.

// The CodeMeta tag that ?tag= names, if data.json lists it; otherwise the newest, the last in tags, with the
// unlisted tag named in missing. Only a listed tag picks a file to fetch. Text that is not a version number is
// never echoed into the page, so a link cannot put its own sentence in the notice.
export function chosenTag(search, tags) {
  const tag = new URLSearchParams(search).get("tag");
  if (tags.includes(tag)) return { tag, missing: null };
  const missing = !tag ? null : /^v?[0-9]+(\.[0-9]+){0,2}$/.test(tag) ? `Release ${tag}` : "That release";
  return { tag: tags.at(-1), missing };
}

// A release's link, relative so it stays on this origin even at a doubled-slash path: the newest is the page itself.
export function releaseHref(tag, tags) {
  return tag === tags.at(-1) ? "." : `?tag=${encodeURIComponent(tag)}`;
}

export const pageTitle = (title, tag) => `${title} (CodeMeta ${tag})`;

export const cellHref = (format, term) => `#cell/${encodeURIComponent(format)}/${encodeURIComponent(term)}`;

const viewHref = (view, ...parts) => `#${view}${parts.map((p) => `/${encodeURIComponent(p)}`).join("")}`;
export const lookupHref = (tag, tags, format, ...property) => `${releaseHref(tag, tags)}${viewHref("reference", format, ...property)}`;
export const compareHref = (from, to) => viewHref("route", from, to);
export const matrixHref = (term) => term ? viewHref("matrix", term) : "#matrix";

// Keep listed and unlisted rows separate. Within each group, rank exact matches before substrings.
// A query matches the property name, the published field and the reviewed path, not the class: nearly every
// class is schema:SoftwareSourceCode, so a short query would match every row.
export function lookupRows(properties, cells, query = "", exact = null) {
  const listed = [];
  const other = [];
  for (const [i, property] of properties.entries()) {
    const cell = cells[i];
    if (exact) {
      if (property.parent !== exact.parent || property.property !== exact.property) continue;
    } else if (![property.property, cell.cell, cell.review]
      .some((value) => value?.toLowerCase().includes(query))) continue;
    (cell.state === "populated" ? listed : other).push([property, cell]);
  }
  if (query && !exact) {
    const rank = ([property, cell]) => {
      if (property.property.toLowerCase() === query) return 0;
      if ([cell.cell, cell.review].some((value) => value?.toLowerCase() === query)) return 1;
      return 2;
    };
    for (const group of [listed, other]) group.sort((a, b) => rank(a) - rank(b));
  }
  return [...listed, ...other];
}

// A review can disambiguate a narrower matrix term. Otherwise require the exact CodeMeta property.
export function lookupMatrixTerm(property, reviewedTerm, properties) {
  if (reviewedTerm && Object.hasOwn(properties, reviewedTerm)) return reviewedTerm;
  const { parent, property: name } = property;
  if (name === "identifier") return undefined; // Matrix uses separate DOI, ORCID and SWHID columns.
  return Object.hasOwn(properties, name) && properties[name] === `${parent} ${name}` ? name : undefined;
}

// SSSOM identifiers use term, field and format fragments. Cell links name the exact row and column.
// A bare view name opens its tab.
// Returns null for a fragment that selects nothing, including a malformed escape.
export function parseFragment(hash) {
  const [kind, ...rest] = hash.replace(/^#/, "").split("/");
  if (!rest.length && ["reference", "matrix", "route", "upstream"].includes(kind)) return { tab: kind };
  let parts;
  try {
    parts = rest.map(decodeURIComponent);
  } catch {
    return null;
  }
  if (kind === "reference" && parts.length <= 3 && parts.length > 0 && parts.every(Boolean)) {
    const [format, parent, property] = parts;
    if (property) return { tab: kind, format, parent, property };
    return parent ? { tab: kind, format, query: parent } : { tab: kind, format };
  }
  if (kind === "matrix" && parts.length === 1 && parts[0]) return { tab: kind, term: parts[0] };
  if (kind === "route" && parts.length === 2 && parts.every(Boolean)) return { tab: kind, from: parts[0], to: parts[1] };
  if (kind === "term") return { kind, term: parts[0] };
  if (kind === "format") return { kind, format: parts[0] };
  if (kind === "cell" && parts.length === 2 && parts.every(Boolean)) return { kind, format: parts[0], term: parts[1] };
  if (kind !== "field") return null;
  return { kind, format: parts[0], path: parts.slice(1).join("/") };
}

// Previously published field IDs still point to the cell that explains the correction.
// fragment.test.mjs fails on a published id that is missing here.
const RETIRED_FIELDS = new Map([
  ["cff-1.2.0/license", "license"],
  ["datacite/relatedIdentifiers[relatedIdentifierType=SWHID].relatedIdentifier", "swhid"],
  ["datacite/relatedIdentifiers[relationType=IsSupplementTo].relatedIdentifier | url", "codeRepository"],
  ["datacite/rightsList[].rightsUri", "license"],
  ["github/owner.login", "author"],
  ["gitlab/owner.name", "author"],
  ["maven/licenses.license[].url", "license"],
  ["maven/name", "name"],
  ["pep621/project.urls.Source | project.urls.Repository | project.urls.Homepage", "codeRepository"],
  ["pkg-info/Project-URL[label=source].url | Project-URL[label=repository].url | Project-URL[label=sourcecode].url | Project-URL[label=github].url | Home-page", "codeRepository"],
  ["publiccode-0.8/description[].shortDescription", "description"],
  ["r-description/URL", "codeRepository"],
  ["ruby-gem/homepage", "codeRepository"],
]);

export const retiredFieldTerm = (target) =>
  target.kind === "field" ? RETIRED_FIELDS.get(`${target.format}/${target.path}`) : undefined;

// codemeta.json is the hub and has no cells: a codemeta field id opens the term of its row, from the data file's
// path-to-term map. Undefined for any other target or a path with no row.
export function hubTerm(target, hub) {
  if (target.kind !== "field" || target.format !== "codemeta" || !Object.hasOwn(hub, target.path))
    return undefined;
  return hub[target.path];
}

// A reason split into text and {url} parts; a full stop, comma, colon or semicolon after a URL stays text.
export function linkParts(text) {
  return text.split(/(https?:\/\/[^\s)]+)/).flatMap((part, i) => {
    if (i % 2 === 0) return part ? [part] : [];
    const [, url, tail] = part.match(/^(.*?)([.,;:]?)$/);
    return tail ? [{ url }, tail] : [{ url }];
  });
}

// A crosswalk file at a CodeMeta tag, opened at one 1-based line.
export const sourceHref = (tag, path, line) =>
  `https://github.com/codemeta/codemeta/blob/${tag}/${path.split("/").map(encodeURIComponent).join("/")}${line === undefined ? "" : `?plain=1#L${line}`}`;

// Display-only labels, not changes to mapping or fragment identifiers.
export function termKind(term, property) {
  if (term === "swhid") return "derived";
  return property ? "" : "extra";
}

export function codeMetaSources(tag) {
  return {
    properties: `https://github.com/codemeta/codemeta/blob/${tag}/properties_description.csv`,
    crosswalks: `https://github.com/codemeta/codemeta/tree/${tag}/crosswalks`,
  };
}

// Where a key moves focus in the matrix. rows holds one array per format row, true where a cell can take focus
// (a button not hidden by a filter); at is [row, column]. Up and down keep the column and pass over rows that
// have no cell there. Returns the new [row, column], or null when the key moves nowhere.
export function nextCell(rows, [r, c], key, ctrl = false) {
  const along = (row, from, step) => {
    for (let i = from; i >= 0 && i < row.length; i += step) if (row[i]) return i;
    return -1;
  };
  const down = (step) => {
    for (let i = r + step; i >= 0 && i < rows.length; i += step) if (rows[i][c]) return [i, c];
    return null;
  };
  const inRow = (i) => (i < 0 ? null : [r, i]);
  if (ctrl && (key === "Home" || key === "End")) {
    const order = key === "Home" ? rows.keys() : [...rows.keys()].reverse();
    for (const i of order) {
      const j = key === "Home" ? along(rows[i], 0, 1) : along(rows[i], rows[i].length - 1, -1);
      if (j >= 0) return [i, j];
    }
    return null;
  }
  if (key === "ArrowRight") return inRow(along(rows[r], c + 1, 1));
  if (key === "ArrowLeft") return inRow(along(rows[r], c - 1, -1));
  if (key === "Home") return inRow(along(rows[r], 0, 1));
  if (key === "End") return inRow(along(rows[r], rows[r].length - 1, -1));
  if (key === "ArrowDown") return down(1);
  if (key === "ArrowUp") return down(-1);
  return null;
}

export const crosswalkFormats = (cells) => new Set(cells.filter((c) => c.crosswalk).map((c) => c.format));

// The matrix's two format groups: those with a CodeMeta crosswalk, and those the reviewed mapping adds.
export function splitByCrosswalk(formats, cells) {
  const has = crosswalkFormats(cells);
  return { own: formats.filter((f) => has.has(f.format)), added: formats.filter((f) => !has.has(f.format)) };
}

// The upstream list: a line per cell with new text, then one per state and term for the cells with none,
// such as a property CodeMeta added to the table but not to the crosswalks.
export function upstreamLines(cells) {
  const lines = cells.filter((c) => c.now !== null).map(({ term, state, now, format }) => ({ term, state, now, formats: [format] }));
  const groups = new Map();
  for (const c of cells.filter((c) => c.now === null)) {
    const key = `${c.state} ${c.term}`;
    if (!groups.has(key)) groups.set(key, { term: c.term, state: c.state, now: null, formats: [] });
    groups.get(key).formats.push(c.format);
  }
  return [...lines, ...groups.values()];
}

// What an upstream state says about a reviewed cell on CodeMeta's main branch, as sentences.
// Text parts are strings; {code} parts are cell text. before is the reviewed cell, now the cell on main.
export function upstreamParts(state, before, now) {
  const change = () => ["Changed from ", { code: before?.trim() || "Blank" }, " to ", { code: now?.trim() || "Blank" }];
  return {
    missing: ["No crosswalk file or property table on main."],
    unmatched: ["Can't be compared: on main, CodeMeta's property table and this crosswalk list the property a different number of times."],
    fixed: [...change(), ", which matches the checked path. Review the local override."],
    changed: [...change(), ". Check the reviewed mapping."],
  }[state];
}

// docs/checks.md gives each finding code an anchor of its own name.
export const checkHref = (code) => `docs/checks/#${code}`;

// A key on a matrix cell. Arrows, Home and End move focus (see nextCell) and are taken from the browser;
// Alt+Arrow is its Back and Forward and Shift extends a selection, so those pass, and with Ctrl or Meta only
// Home and End act. cells holds one array per format row, each entry null or {open, focus()}, open false for a
// cell a filter hides; at is the [row, column] the key was pressed on.
export function matrixKey(event, cells, at) {
  if (!/^(Arrow(Up|Down|Left|Right)|Home|End)$/.test(event.key)) return;
  const ctrl = event.ctrlKey || event.metaKey;
  if (event.altKey || event.shiftKey || (ctrl && !/^(Home|End)$/.test(event.key))) return;
  event.preventDefault();
  const to = nextCell(cells.map((row) => row.map((c) => c?.open ?? false)), at, event.key, ctrl);
  if (to) cells[to[0]][to[1]].focus();
}

// The matrix's one tab stop: the current one (an index, -1 for none) while it is shown, else the first shown cell.
export const tabStop = (shown, current) => (current >= 0 && shown[current] ? current : shown.indexOf(true));

// The crosswalk cells a person had to judge: not 'no field', and not 'no term', which no crosswalk can have.
// The tally and the headline count these, for the base terms (a Set) only: citation columns have cells only where
// reviewed, so counting them would make the figures depend on which reviews exist.
export const needed = (cells, base) =>
  cells.filter((c) => base.has(c.term) && c.crosswalk && c.status !== "no field" && c.status !== "no term");

// The headline's figures, and its caption after the figure as [mark, words] pairs; the marks are for the eye only.
export function scoreCaption(cells, base) {
  const fields = needed(cells, base);
  const n = (status) => fields.filter((c) => c.status === status).length;
  return {
    asIs: n("as-is"),
    of: fields.length,
    formats: crosswalkFormats(cells).size,
    parts: [
      ["✎ ", `${n("corrected")} are wrong, ambiguous or prose, `],
      ["≈ ", `${n("notation")} need only a notation change, `],
      ["⊂ ", `${n("scope")} are right by CodeMeta's definition, but codemeta-drift reads the term more narrowly or also reads another field, and `],
      ["+ ", `${n("added")} are blank where the format has a field.`],
    ],
  };
}

// The detail panel's words for CodeMeta's cell, or null when the cell has text to show as code.
export function cellWords(cell) {
  if (!cell.crosswalk) return "no CodeMeta crosswalk for this format";
  if ((cell.cell ?? "").trim()) return null;
  if (cell.status === "no term" || cell.status === "no-term") return "none: CodeMeta has no property for this term";
  return cell.cell === null ? "can't be matched to its property" : "empty";
}

// Which rows, groups and cells stay active under the matrix's format, term and status filters.
// groups holds [{ unreviewed, rows: [{ format, statuses }] }], where each status is a string or null for an empty
// td. The summary counts reviewed formats and their cells apart from the unreviewed crosswalks.
export function matrixFilter(groups, terms, { format = "", term = "", status = "" }) {
  const column = terms.indexOf(term);
  const colSpan = column === -1 ? terms.length + 2 : 3;
  let matches = 0;
  let visibleRows = 0;
  const reviewed = { rows: 0, cells: 0 };
  const unreviewed = { rows: 0, cells: 0 };
  const out = groups.map(({ rows, unreviewed: shapes = false }) => {
    const tally = shapes ? unreviewed : reviewed;
    let groupRows = 0;
    const nextRows = rows.map((row) => {
      const formatMatches = !format || row.format === format;
      let rowMatches = 0;
      const inert = row.statuses.map((cellStatus, i) => {
        const hidden = column !== -1 && column !== i;
        const dim = Boolean(status && cellStatus !== status);
        if (cellStatus !== null && formatMatches && !hidden && !dim) rowMatches++;
        return dim;
      });
      if (rowMatches) groupRows++;
      matches += rowMatches;
      tally.cells += rowMatches;
      return { hidden: !rowMatches, inert };
    });
    visibleRows += groupRows;
    tally.rows += groupRows;
    return { hidden: !groupRows, rows: nextRows };
  });
  const plural = (n, one) => `${n.toLocaleString("en")} ${one}${n === 1 ? "" : "s"}`;
  const formats = plural(reviewed.rows, "reviewed format");
  const crosswalks = plural(unreviewed.rows, "unreviewed crosswalk");
  const summary = reviewed.rows && unreviewed.rows ? `${formats} · ${plural(reviewed.cells, "cell")}, plus ${crosswalks}`
    : reviewed.rows ? `${formats} · ${plural(reviewed.cells, "cell")}`
      : unreviewed.rows ? `${crosswalks} · ${plural(unreviewed.cells, "cell")}` : "No cells match these filters";
  return { column, colSpan, groups: out, matches, visibleRows, summary };
}

// Lookup's notice and count. missing names a requested crosswalk this release lacks (null when it has it), exact is
// the pinned property or null, matches and listed count the rows and those with a published entry, and extras the
// CSV-only rows the query found. The summary is empty while there is a warning.
export function lookupSummary({ missing, exact, matches, listed, query, extras }) {
  const warning = missing ? `${missing} is not in this release. Choose a format or switch releases.`
    : exact && !matches ? "This property is not in the selected release. Clear search to see its properties." : "";
  if (warning) return { warning, summary: "" };
  const count = matches === 1 ? "1 match"
    : matches ? (query ? `${matches} matches` : `${listed} of ${matches} properties have a published entry`)
      : extras ? "No matching CodeMeta properties" : "No matches. Try another property or field.";
  return { warning, summary: extras ? `${count} · ${extras} CSV-only ${extras === 1 ? "row" : "rows"}` : count };
}

export function routeEmpty(from, to, count, unavailable = []) {
  if (unavailable.length) {
    const names = [...new Set(unavailable)];
    const verb = names.length === 1 ? "is" : "are";
    const action = unavailable.length === 1 ? "Choose a different format." : "Choose two other formats.";
    return `${names.join(" and ")} ${verb} not in this release. ${action}`;
  }
  if (count > 0) return "";
  return from === to
    ? "Choose two different formats to compare their fields."
    : "Neither format has a reviewed path for any term. Choose another format or show all terms.";
}

// Returns a function that passes its text to say once calls pause for wait ms, and only when the text differs
// from the last text said, so a live region speaks the settled count, not one per keystroke.
export function settle(say, wait = 500) {
  let timer;
  let last;
  return (text) => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (text !== last) say((last = text));
    }, wait);
  };
}
