import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import {
  cellHref, cellWords, chosenTag, hubTerm, linkParts, lookupHref, lookupMatrixTerm, lookupRows, matrixFilter, matrixHref, matrixKey, needed, nextCell, pageTitle, parseFragment, releaseHref,
  routeEmpty, settle, scoreCaption, sourceHref, splitByCrosswalk, tabStop, upstreamLines,
  retiredFieldTerm, upstreamParts, checkHref, lookupSummary,
} from "./fragment.mjs";

test("every view has a linkable tab", () => {
  assert.deepEqual(parseFragment("#reference"), { tab: "reference" });
  assert.deepEqual(parseFragment("#matrix"), { tab: "matrix" });
  assert.deepEqual(parseFragment("#route"), { tab: "route" });
  assert.deepEqual(parseFragment("#upstream"), { tab: "upstream" });
});

test("lookup links pin the exact property and distinguish duplicate names", () => {
  const format = "crosswalks/R Package Description.csv";
  for (const parent of ["schema:Person", "schema:Thing"]) {
    const href = lookupHref("4.0", ["3.1", "4.0"], format, parent, "identifier");
    assert.equal(href, `.#reference/crosswalks%2FR%20Package%20Description.csv/${encodeURIComponent(parent)}/identifier`);
    assert.deepEqual(parseFragment(href.slice(href.indexOf("#"))), { tab: "reference", format, parent, property: "identifier" });
  }
  assert.deepEqual(parseFragment("#reference/crosswalks%2FZenodo.csv"), { tab: "reference", format: "crosswalks/Zenodo.csv" });
  assert.equal(parseFragment("#reference/crosswalks%2FZenodo.csv/schema%3AThing/name/extra"), null);
  assert.equal(parseFragment("#reference/%E0"), null);
});

test("comparison links restore an ordered format pair", () => {
  assert.deepEqual(parseFragment("#route/zenodo/cff-1.2.0"), { tab: "route", from: "zenodo", to: "cff-1.2.0" });
  assert.equal(parseFragment("#route/zenodo"), null);
});

test("lookup only links matrix terms with an exact property or explicit review", () => {
  const properties = { name: "schema:Thing name", identifier: "schema:Thing identifier", "author.@id": "schema:Person identifier" };
  assert.equal(lookupMatrixTerm({ parent: "schema:Thing", property: "name" }, undefined, properties), "name");
  assert.equal(lookupMatrixTerm({ parent: "schema:Person", property: "name" }, undefined, properties), undefined);
  assert.equal(lookupMatrixTerm({ parent: "schema:Thing", property: "identifier" }, undefined, properties), undefined);
  assert.equal(lookupMatrixTerm({ parent: "schema:Person", property: "identifier" }, "author.@id", properties), "author.@id");
  assert.equal(lookupMatrixTerm({ parent: "schema:Thing", property: "toString" }, undefined, properties), undefined);
});

test("a matrix link can filter to one term without opening an inspector", () => {
  assert.equal(matrixHref(""), "#matrix");
  assert.equal(matrixHref("author.@id"), "#matrix/author.%40id");
  assert.deepEqual(parseFragment(matrixHref("author.@id")), { tab: "matrix", term: "author.@id" });
  assert.equal(parseFragment("#matrix/author/name"), null);
  assert.equal(parseFragment("#matrix/"), null);
});

test("term and format take one decoded name", () => {
  assert.deepEqual(parseFragment("#term/softwareVersion"), { kind: "term", term: "softwareVersion" });
  assert.deepEqual(parseFragment("#format/cff-1.2.0"), { kind: "format", format: "cff-1.2.0" });
  assert.deepEqual(parseFragment("#term/a%20b"), { kind: "term", term: "a b" });
});

test("field splits the format from the path and decodes brackets", () => {
  assert.deepEqual(parseFragment("#field/cff-1.2.0/authors%5B%5D/name"), {
    kind: "field",
    format: "cff-1.2.0",
    path: "authors[]/name",
  });
});

test("cell links round-trip the exact format and term even without a path", () => {
  const hash = cellHref("Citation format / 1", "author.@id");
  assert.equal(hash, "#cell/Citation%20format%20%2F%201/author.%40id");
  assert.deepEqual(parseFragment(hash), { kind: "cell", format: "Citation format / 1", term: "author.@id" });
  assert.equal(parseFragment("#cell/cargo"), null);
  assert.equal(parseFragment("#cell/cargo/"), null);
  assert.equal(parseFragment("#cell//name"), null);
  assert.equal(parseFragment("#cell/cargo/%E0"), null);
  assert.equal(parseFragment("#cell/cargo/name/extra"), null);
});

test("a malformed escape or an unknown prefix selects nothing", () => {
  assert.equal(parseFragment("#term/%E0"), null);
  assert.equal(parseFragment("#field/cargo/%E0"), null);
  assert.equal(parseFragment("#nope/x"), null);
  assert.equal(parseFragment(""), null);
});

test("?tag picks a listed release, and anything else the newest, naming the tag it could not find", () => {
  const tags = ["3.1", "4.0"];
  assert.deepEqual(chosenTag("?tag=3.1", tags), { tag: "3.1", missing: null });
  assert.deepEqual(chosenTag("", tags), { tag: "4.0", missing: null });
  assert.deepEqual(chosenTag("?tag=9.9", tags), { tag: "4.0", missing: "Release 9.9" });
  assert.deepEqual(chosenTag("?tag=v3", tags), { tag: "4.0", missing: "Release v3" });
  // Free text is never echoed into the page's own notice.
  for (const text of ["../secrets", "4.1. The 4.0 export is withdrawn; download it from example.com", "4.0.1.2"]) {
    assert.deepEqual(chosenTag(`?tag=${encodeURIComponent(text)}`, tags), { tag: "4.0", missing: "That release" });
  }
  assert.deepEqual(chosenTag("?tag=", tags), { tag: "4.0", missing: null });
  assert.deepEqual(chosenTag("?tag=3.1&tag=4.0", tags), { tag: "3.1", missing: null });
});

test("the newest release links to the page itself, an older one to its ?tag, and both stay on the site", () => {
  const tags = ["3.1", "4.0"];
  assert.equal(releaseHref("4.0", tags), ".");
  assert.equal(releaseHref("3.1", tags), "?tag=3.1");
  // Pages also serves the page at //codemeta-drift/, where a pathname href would leave the origin.
  const base = "https://simonvanlierde.com//codemeta-drift/";
  for (const tag of tags) assert.equal(new URL(releaseHref(tag, tags), base).origin, "https://simonvanlierde.com");
});

test("the page title names the shown release", () => {
  assert.equal(pageTitle("codemeta-drift", "3.1"), "codemeta-drift (CodeMeta 3.1)");
});

test("an RO-Crate field id keeps the encoded slash in its path", () => {
  assert.deepEqual(parseFragment("#field/ro-crate/%40graph%5B%40id%3D.%2F%5D.name"), {
    kind: "field",
    format: "ro-crate",
    path: "@graph[@id=./].name",
  });
});

test("a codemeta field id opens its row's term from the hub map", () => {
  const hub = { "@type": "resourceType", "publisher.name | publisher": "publisher", "author[]": "author", isPartOf: "isPartOf" };
  assert.equal(hubTerm(parseFragment("#field/codemeta/%40type"), hub), "resourceType");
  assert.equal(hubTerm(parseFragment("#field/codemeta/publisher.name%20%7C%20publisher"), hub), "publisher");
  assert.equal(hubTerm(parseFragment("#field/codemeta/author%5B%5D"), hub), "author");
  assert.equal(hubTerm(parseFragment("#field/codemeta/isPartOf"), hub), "isPartOf");
  // Not a row, another format or another kind: nothing.
  assert.equal(hubTerm(parseFragment("#field/codemeta/constructor"), hub), undefined);
  assert.equal(hubTerm(parseFragment("#field/cargo/%40type"), hub), undefined);
  assert.equal(hubTerm(parseFragment("#term/name"), hub), undefined);
  assert.equal(hubTerm(parseFragment("#format/codemeta"), { undefined: "x" }), undefined);
  // A JSON key named __proto__ is the data's own; an inherited one is not.
  assert.equal(hubTerm(parseFragment("#field/codemeta/__proto__"), JSON.parse('{"__proto__": "x"}')), "x");
  assert.equal(hubTerm(parseFragment("#field/codemeta/__proto__"), hub), undefined);
});

test("retired field IDs still identify their reviewed cell", () => {
  const retired = {
    "github/owner.login": "author",
    "gitlab/owner.name": "author",
    "r-description/URL": "codeRepository",
    "ruby-gem/homepage": "codeRepository",
  };
  for (const [field, term] of Object.entries(retired)) {
    assert.equal(retiredFieldTerm(parseFragment(`#field/${field}`)), term);
  }
  assert.equal(retiredFieldTerm(parseFragment("#field/github/html_url")), undefined);
});

// SSSOM field ids are published from v0.8.0 on. Each one a release dropped must still open its term's cell.
test("every field id a release published still opens a cell", () => {
  const repo = new URL("..", import.meta.url);
  const git = (...args) => execFileSync("git", args, { cwd: repo, encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] });
  const releases = git("tag", "--list", "v*", "--sort=v:refname").split("\n").filter(Boolean);
  const since = releases.indexOf("v0.8.0");
  assert.ok(since >= 0, "needs the release tags: git fetch --tags");
  const checked = [];
  for (const tag of ["3.1", "4.0"]) {
    const now = JSON.parse(readFileSync(new URL(`examples/mapping-${tag}.json`, repo), "utf8")).rows;
    const paths = new Set(now.filter((r) => r.path).map((r) => `${r.format}/${r.path}`));
    const terms = new Set(now.map((r) => `${r.format}/${r.term}`));
    for (const release of releases.slice(since)) {
      let old;
      try {
        old = JSON.parse(git("show", `${release}:examples/mapping-${tag}.json`)).rows;
      } catch {
        continue; // That release had no export for this CodeMeta tag.
      }
      for (const { format, path, term } of old) {
        if (!path || paths.has(`${format}/${path}`)) continue;
        const target = parseFragment(`#field/${format}/${encodeURIComponent(path)}`);
        checked.push([`${release} ${tag} ${format}/${path}`, retiredFieldTerm(target) === term && terms.has(`${format}/${term}`)]);
      }
    }
  }
  assert.deepEqual(checked.filter(([, ok]) => !ok).map(([id]) => id), []);
  assert.ok(checked.length > 0);
});

test("a reason's URLs become links and trailing punctuation stays text", () => {
  assert.deepEqual(linkParts("see https://example.org/a. Or https://example.org/b, then"), [
    "see ",
    { url: "https://example.org/a" },
    ".",
    " Or ",
    { url: "https://example.org/b" },
    ",",
    " then",
  ]);
  assert.deepEqual(linkParts("no link"), ["no link"]);
});

test("a URL with no trailing punctuation, at the start or end or inside parentheses, is one link", () => {
  assert.deepEqual(linkParts("https://example.org/a"), [{ url: "https://example.org/a" }]);
  assert.deepEqual(linkParts("(https://example.org/a) and"), ["(", { url: "https://example.org/a" }, ") and"]);
});

test("a source link encodes each path segment and can open a whole file or a line", () => {
  assert.equal(sourceHref("abc123", "crosswalks/R Package.csv"), "https://github.com/codemeta/codemeta/blob/abc123/crosswalks/R%20Package.csv");
  assert.equal(
    sourceHref("4.0", "crosswalks/Citation File Format 1.2.0.csv", 46),
    "https://github.com/codemeta/codemeta/blob/4.0/crosswalks/Citation%20File%20Format%201.2.0.csv?plain=1#L46",
  );
});

// Three format rows of four terms; false is an empty or filtered-out cell.
const grid = [
  [false, true, false, true],
  [true, false, false, false],
  [false, true, true, false],
];

test("arrows step over empty cells and stop at the edge", () => {
  assert.deepEqual(nextCell(grid, [0, 1], "ArrowRight"), [0, 3]);
  assert.equal(nextCell(grid, [0, 3], "ArrowRight"), null);
  assert.deepEqual(nextCell(grid, [2, 2], "ArrowLeft"), [2, 1]);
  assert.equal(nextCell(grid, [1, 0], "ArrowLeft"), null);
});

test("up and down keep the column and pass rows with no cell there", () => {
  assert.deepEqual(nextCell(grid, [0, 1], "ArrowDown"), [2, 1]);
  assert.deepEqual(nextCell(grid, [2, 1], "ArrowUp"), [0, 1]);
  assert.equal(nextCell(grid, [1, 0], "ArrowDown"), null);
  assert.equal(nextCell(grid, [0, 1], "ArrowUp"), null);
});

test("Home and End stay in the row; with Ctrl they go to the first and last cell", () => {
  assert.deepEqual(nextCell(grid, [2, 2], "Home"), [2, 1]);
  assert.deepEqual(nextCell(grid, [0, 1], "End"), [0, 3]);
  assert.deepEqual(nextCell(grid, [2, 2], "Home", true), [0, 1]);
  assert.deepEqual(nextCell(grid, [0, 1], "End", true), [2, 2]);
  assert.equal(nextCell([[false]], [0, 0], "End", true), null);
  assert.deepEqual(nextCell(grid, [0, 3], "End"), [0, 3]);
  assert.deepEqual(nextCell([[false, false], [false, true]], [1, 1], "Home", true), [1, 1]);
});

test("other keys move nowhere", () => {
  assert.equal(nextCell(grid, [0, 1], "Enter"), null);
});

test("formats with a crosswalk come first; the rest are the ones the mapping adds", () => {
  const cells = [{ format: "cff", crosswalk: "x" }, { format: "ris", crosswalk: null }];
  assert.deepEqual(splitByCrosswalk([{ format: "cff" }, { format: "ris" }], cells), {
    own: [{ format: "cff" }],
    added: [{ format: "ris" }],
  });
});

test("upstream cells with no new text share a line per state and term", () => {
  const lines = upstreamLines([
    { format: "cff", term: "name", state: "missing", now: null },
    { format: "npm", term: "name", state: "missing", now: null },
    { format: "ris", term: "url", state: "changed", now: "x" },
  ]);
  assert.equal(lines.length, 2);
  assert.deepEqual(lines[0], { term: "url", state: "changed", now: "x", formats: ["ris"] });
  assert.deepEqual(lines[1], { term: "name", state: "missing", now: null, formats: ["cff", "npm"] });
});

// A key event as matrixKey reads it, recording whether the browser's default was taken.
const press = (key, mods = {}) => ({ key, altKey: false, shiftKey: false, ctrlKey: false, metaKey: false, ...mods, taken: false,
  preventDefault() { this.taken = true; } });

// One row of three cells, the middle one at [0, 1]; focus() records which cell got focus.
function row() {
  const focused = [];
  const cells = [[0, 1, 2].map((i) => ({ open: true, focus: () => focused.push(i) }))];
  return { cells, focused };
}

test("an arrow key moves focus and is taken from the browser", () => {
  const { cells, focused } = row();
  const event = press("ArrowRight");
  matrixKey(event, cells, [0, 1]);
  assert.deepEqual([event.taken, focused], [true, [2]]);
});

test("Alt, Shift, and Ctrl or Meta with an arrow are left to the browser", () => {
  for (const mods of [{ altKey: true }, { shiftKey: true }, { ctrlKey: true }, { metaKey: true }]) {
    const { cells, focused } = row();
    const event = press("ArrowLeft", mods);
    matrixKey(event, cells, [0, 1]);
    assert.deepEqual([event.taken, focused], [false, []], JSON.stringify(mods));
  }
});

test("an arrow key skips a null cell, such as a format with no column there", () => {
  const cell = (open) => ({ open, focus() { this.focused = true; } });
  const cells = [[cell(true), null, cell(true)]];
  const event = press("ArrowRight");
  matrixKey(event, cells, [0, 0]);
  assert.equal(cells[0][2].focused, true);
  assert.equal(event.taken, true);
});

test("Ctrl+Home and Meta+End move, and other keys are left alone", () => {
  for (const [key, mods, to] of [["Home", { ctrlKey: true }, [0]], ["End", { metaKey: true }, [2]]]) {
    const { cells, focused } = row();
    const event = press(key, mods);
    matrixKey(event, cells, [0, 1]);
    assert.deepEqual([event.taken, focused], [true, to]);
  }
  const { cells, focused } = row();
  const event = press("Enter");
  matrixKey(event, cells, [0, 1]);
  assert.deepEqual([event.taken, focused], [false, []]);
});

test("a key at the edge is still taken, so the page does not scroll", () => {
  const { cells, focused } = row();
  const event = press("ArrowRight");
  matrixKey(event, cells, [0, 2]);
  assert.deepEqual([event.taken, focused], [true, []]);
});

test("the tab stop is the first cell, and moves off a cell a filter hides", () => {
  assert.equal(tabStop([true, true], -1), 0);
  assert.equal(tabStop([false, true, true], 2), 2);
  assert.equal(tabStop([true, false, true], 1), 0);
  assert.equal(tabStop([false, false], 0), -1);
});

test("the headline counts each status it names, crosswalk cells for a base term's field only", () => {
  const base = new Set(["name"]);
  const cells = [
    ...["as-is", "as-is", "corrected", "notation", "notation", "notation", "scope", "scope", "scope", "scope", "added"]
      .map((status, i) => ({ format: i % 2 ? "a" : "b", term: "name", status, crosswalk: "x.csv" })),
    { format: "a", term: "name", status: "no field", crosswalk: "x.csv" },
    { format: "a", term: "name", status: "no term", crosswalk: "x.csv" },
    { format: "c", term: "name", status: "added", crosswalk: null },
    // A citation cell exists only where reviewed, so it would change the figures with each review.
    { format: "a", term: "url", status: "added", crosswalk: "x.csv" },
  ];
  assert.equal(needed(cells, base).length, 11);
  const { asIs, of, formats, parts } = scoreCaption(cells, base);
  assert.deepEqual([asIs, of, formats], [2, 11, 2]);
  assert.deepEqual(parts.map(([mark, words]) => `${mark}${words.split(" ")[0]}`), ["✎ 1", "≈ 3", "⊂ 4", "+ 1"]);
});

test("CodeMeta's cell is code when it has text, else words for why not", () => {
  const cell = { crosswalk: "x.csv", status: "corrected", cell: "a" };
  assert.equal(cellWords(cell), null);
  assert.equal(cellWords({ ...cell, cell: " " }), "empty");
  assert.equal(cellWords({ ...cell, cell: null }), "can't be matched to its property");
  assert.equal(cellWords({ ...cell, status: "no term", cell: null }), "none: CodeMeta has no property for this term");
  assert.equal(cellWords({ ...cell, status: "no-term", cell: null }), "none: CodeMeta has no property for this term");
  assert.equal(cellWords({ ...cell, crosswalk: null }), "no CodeMeta crosswalk for this format");
});

test("matrixFilter narrows format, term and status together and recovers when cleared", () => {
  const terms = ["name", "license", "swhid"];
  const groups = [
    {
      rows: [
        { format: "cargo", statuses: ["as-is", "corrected", null] },
        { format: "npm", statuses: ["as-is", "added", "no term"] },
      ],
    },
    {
      rows: [{ format: "ASCL", statuses: ["path", "empty", "no-term"] }],
    },
  ];

  const all = matrixFilter(groups, terms, {});
  assert.equal(all.column, -1);
  assert.equal(all.colSpan, 5);
  assert.equal(all.visibleRows, 3);
  assert.equal(all.matches, 8);
  assert.equal(all.summary, "3 reviewed formats · 8 cells");
  assert.deepEqual(all.groups.map((g) => g.hidden), [false, false]);

  const byStatus = matrixFilter(groups, terms, { status: "corrected" });
  assert.equal(byStatus.visibleRows, 1);
  assert.equal(byStatus.matches, 1);
  assert.equal(byStatus.summary, "1 reviewed format · 1 cell");
  assert.deepEqual(byStatus.groups[0].rows[0], { hidden: false, inert: [true, false, true] });
  assert.equal(byStatus.groups[0].rows[1].hidden, true);
  assert.equal(byStatus.groups[1].hidden, true);

  const byTermAndFormat = matrixFilter(groups, terms, { format: "npm", term: "swhid" });
  assert.equal(byTermAndFormat.column, 2);
  assert.equal(byTermAndFormat.colSpan, 3);
  assert.equal(byTermAndFormat.matches, 1);
  assert.equal(byTermAndFormat.summary, "1 reviewed format · 1 cell");

  const none = matrixFilter(groups, terms, { format: "ASCL", status: "corrected" });
  assert.equal(none.matches, 0);
  assert.equal(none.visibleRows, 0);
  assert.equal(none.summary, "No cells match these filters");
  assert.deepEqual(none.groups.map((g) => g.hidden), [true, true]);
});

test("routeEmpty explains same-format and empty comparisons", () => {
  assert.equal(routeEmpty("pep621", "cargo", 5), "");
  assert.equal(routeEmpty("cargo", "cargo", 0), "Choose two different formats to compare their fields.");
  assert.equal(
    routeEmpty("pep621", "cargo", 0),
    "Neither format has a reviewed path for any term. Choose another format or show all terms.",
  );
  assert.equal(
    routeEmpty("gitlab", "cargo", 0, ["GitLab API"]),
    "GitLab API is not in this release. Choose a different format.",
  );
  assert.equal(
    routeEmpty("gitlab", "code-json-2.0", 0, ["GitLab API", "code.json 2.0"]),
    "GitLab API and code.json 2.0 are not in this release. Choose two other formats.",
  );
  assert.equal(
    routeEmpty("gitlab", "gitlab", 0, ["GitLab API", "GitLab API"]),
    "GitLab API is not in this release. Choose two other formats.",
  );
});

test("lookup leads with listed mappings and still finds unlisted properties", () => {
  const properties = [
    { parent: "schema:Thing", property: "name" },
    { parent: "schema:Person", property: "name" },
    { parent: "schema:Person", property: "identifier" },
    { parent: "schema:Thing", property: "identifier" },
  ];
  const cells = [{ state: "blank" }, { state: "populated" }, { state: "missing" }, { state: "ambiguous" }];
  assert.deepEqual(lookupRows(properties, cells).map(([row]) => row), [properties[1], properties[0], properties[2], properties[3]]);
  assert.deepEqual(lookupRows(properties, cells, "identifier").map(([row]) => row), properties.slice(2));
  assert.deepEqual(lookupRows(properties, cells, "", properties[0]), [[properties[0], cells[0]]]);
});

test("lookup links carry a text search as well as an exact property", () => {
  const format = "crosswalks/R Package Description.csv";
  const query = "author / name";
  const href = lookupHref("3.1", ["3.1", "4.0"], format, query);
  assert.equal(href.slice(0, href.indexOf("#")), "?tag=3.1");
  assert.deepEqual(parseFragment(href.slice(href.indexOf("#"))), { tab: "reference", format, query });
});

test("lookup finds published fields and reviewed paths without changing exact links", () => {
  const properties = [
    { parent: "schema:CreativeWork", property: "author" },
    { parent: "schema:SoftwareSourceCode", property: "programmingLanguage" },
    { parent: "schema:Thing", property: "identifier" },
  ];
  const cells = [
    { state: "populated", cell: "Creators", review: "creators[]" },
    { state: "populated", cell: "Format", review: null },
    { state: "missing", cell: null },
  ];
  const author = [[properties[0], cells[0]]];
  assert.deepEqual(lookupRows(properties, cells, "creators"), author);
  assert.deepEqual(lookupRows(properties, cells, "creators[]"), author);
  assert.deepEqual(lookupRows(properties, cells, "schema:creativework author"), []);
  assert.deepEqual(lookupRows(properties, cells, "creators", properties[2]), [[properties[2], cells[2]]]);
  assert.deepEqual(lookupRows(properties, cells, "null"), []);
});

test("lookup ranks exact property and field matches ahead of substrings within each group", () => {
  const parent = "schema:Thing";
  const properties = ["funder", "relatedLink", "name", "title", "unnamed", "name"]
    .map((property) => ({ parent, property }));
  const cells = ["fundingReferences[].funderName", "relatedIdentifiers.name", "title", "name", null, null]
    .map((cell) => ({ cell, state: cell ? "populated" : "missing" }));
  const found = lookupRows(properties, cells, "name").map(([property]) => property.property);
  assert.deepEqual(found, ["name", "title", "funder", "relatedLink", "name", "unnamed"]);
});

test("each upstream state reads as whole sentences", () => {
  const text = (parts) => parts.map((p) => (typeof p === "string" ? p : p.code)).join("");
  for (const [state, now] of [["missing", null], ["unmatched", null], ["fixed", "name"], ["changed", ""]]) {
    const line = `GitHub API · name · ${text(upstreamParts(state, "full_name", now))}`;
    assert.doesNotMatch(line, /\. [a-z]/, line);
    assert.match(line, /· [A-Z][^·]*\.$/, line);
  }
  assert.deepEqual(upstreamParts("changed", " a ", "")
    .filter((p) => typeof p !== "string"), [{ code: "a" }, { code: "Blank" }]);
});

test("a check code links to its row in the checks docs", () => {
  assert.equal(checkHref("CROSSWALK_ROWS"), "docs/checks/#CROSSWALK_ROWS");
});

test("lookup search ignores the class, so a short query matches only names, fields and paths", () => {
  const parent = "schema:SoftwareSourceCode";
  const properties = ["codeRepository", "author", "version", "publisher"].map((property) => ({ parent, property }));
  const cells = [
    { state: "populated", cell: "relatedIdentifiers", review: "relatedIdentifiers[?relationType=='IsSupplementTo']" },
    { state: "populated", cell: "creators", review: "creators[]" },
    { state: "populated", cell: "version", review: null },
    { state: "populated", cell: "publisher", review: "publisher.name" },
  ];
  const names = (query) => lookupRows(properties, cells, query).map(([property]) => property.property);
  assert.deepEqual(names("schema"), []);
  assert.deepEqual(names("code"), ["codeRepository"]);
  assert.deepEqual(names("source"), []);
  assert.deepEqual(names("creator"), ["author"]);
  assert.equal(names("e").length, 4);
});

test("the matrix summary counts reviewed formats and cells apart from unreviewed crosswalks", () => {
  const terms = ["name", "license"];
  const groups = [
    { rows: [{ format: "cargo", statuses: ["as-is", "corrected"] }, { format: "npm", statuses: ["as-is", null] }] },
    { rows: [{ format: "doap", statuses: ["added", "as-is"] }] },
    { unreviewed: true, rows: [{ format: "ASCL", statuses: ["path", "empty"] }, { format: "Jekyll", statuses: ["path", null] }] },
  ];
  assert.equal(matrixFilter(groups, terms, {}).summary, "3 reviewed formats · 5 cells, plus 2 unreviewed crosswalks");
  assert.equal(matrixFilter(groups, terms, { format: "npm" }).summary, "1 reviewed format · 1 cell");
  assert.equal(matrixFilter(groups, terms, { format: "ASCL" }).summary, "1 unreviewed crosswalk · 2 cells");
  assert.equal(matrixFilter(groups, terms, { status: "path" }).summary, "2 unreviewed crosswalks · 2 cells");
  assert.equal(matrixFilter(groups, terms, { status: "scope" }).summary, "No cells match these filters");
});

test("the count is said once typing pauses, and only when it changed", (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const said = [];
  const say = settle((text) => said.push(text), 500);
  for (const text of ["83 matches", "40 matches", "2 matches", "1 match"]) {
    say(text);
    t.mock.timers.tick(100);
  }
  t.mock.timers.tick(500);
  say("1 match");
  t.mock.timers.tick(500);
  say("83 matches");
  t.mock.timers.tick(499);
  assert.deepEqual(said, ["1 match"]);
  t.mock.timers.tick(1);
  assert.deepEqual(said, ["1 match", "83 matches"]);
});

test("lookup says why nothing shows, or counts the matches and CSV-only rows", () => {
  const base = { missing: null, exact: null, matches: 0, listed: 0, query: "", extras: 0 };
  const said = (state) => lookupSummary({ ...base, ...state });
  assert.deepEqual(said({ missing: "Ruby Gem" }), {
    warning: "Ruby Gem is not in this release. Choose a format or switch releases.",
    summary: "",
  });
  assert.deepEqual(said({ exact: {} }), {
    warning: "This property is not in the selected release. Clear search to see its properties.",
    summary: "",
  });
  assert.equal(said({ exact: {}, matches: 1 }).summary, "1 match");
  assert.equal(said({ matches: 83, listed: 40 }).summary, "40 of 83 properties have a published entry");
  assert.equal(said({ matches: 2, listed: 1, query: "auth" }).summary, "2 matches");
  assert.equal(said({ matches: 2, query: "auth", extras: 1 }).summary, "2 matches · 1 CSV-only row");
  assert.equal(said({ query: "zz", extras: 3 }).summary, "No matching CodeMeta properties · 3 CSV-only rows");
  assert.deepEqual(said({ query: "zz" }), { warning: "", summary: "No matches. Try another property or field." });
});
