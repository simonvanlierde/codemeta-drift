import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { codeMetaSources, termKind } from "./fragment.mjs";

// main.mjs touches the DOM on import, so this reads its source instead of running it.
// site/smoke/browser.test.mjs runs it in a browser.
const source = readFileSync(new URL("./main.mjs", import.meta.url), "utf8");

test("changing releases keeps a lookup or comparison fragment", () => {
  // The newest release goes to the page itself, not to ?tag=<newest>.
  assert.match(source, /location\.assign\(`\$\{releaseHref\(select\.value, tags\)\}/);
  assert.match(source, /location\.hash\.slice\(1\)/);
});

test("opening and closing a lookup result leaves the search URL alone", () => {
  const close = source.match(/^  const dismiss = \(\) => \{([\s\S]*?)\n  \};/m);
  const open = source.match(/if \(selected === entry\) return dismiss\(\);([\s\S]*?)\n      \}\);/);
  assert.ok(close && open);
  assert.doesNotMatch(close[1] + open[1], /history\.replaceState/);
});

test("codemeta field ids are looked up through hubTerm with the shown release's map", () => {
  assert.match(source, /const term = hubTerm\(target, hub\);\n.*cells\.find\(match\) \?\? \(term === undefined \? undefined : cells\.find\(\(b\) => b\.dataset\.term === term\)\)/);
  assert.match(source, /follow\(hub, grid, lookup, compare, Boolean\(latest\.upstream\)\);\n\s*window\.addEventListener\("hashchange"/);
  assert.match(source, /^function follow\(hub, grid, lookup, compare, canShowUpstream, focus = false\) \{/m);
  assert.match(source, /const \{ coverage, hub, unreviewed, upstream, reference \} = tag === newest \? latest : \{ \.\.\.\(await load\(`data-\$\{tag\}\.json`\)\)/);
});

test("the route distinguishes an absent citation row from a null path", () => {
  assert.match(source, /: path === null \? "No usable path" : "No reviewed path"/);
});

test("the unreviewed group follows the same term columns as reviewed groups", () => {
  assert.match(source, /table\.append\(group\(data\.terms, unreviewed\.formats, unreviewed,/);
});

test("clearing cell details drops the Escape handler on the inspector", () => {
  assert.match(source, /const clear = \(\) => \{[\s\S]*?box\.onkeydown = null;/);
});

test("the coverage summary and row tallies count only the base terms", () => {
  // needed() and usableTally() are tested in fragment.test.mjs; this pins what main.mjs passes them.
  assert.equal(source.match(/new Set\(data\.base_terms\)/g)?.length, 2);
  assert.match(source, /needed\(data\.cells, base\)/);
  assert.match(source, /usableTally\(cells, counted\)/);
  assert.doesNotMatch(source, /new Set\(data\.terms\)/);
});

test("the matrix and route do not call every column a CodeMeta term", () => {
  const html = readFileSync(new URL("./index.html", import.meta.url), "utf8");
  assert.match(html, /Selected properties/);
  assert.match(html, /id="upstream-properties"/);
  assert.match(html, /id="upstream-crosswalks"/);
  assert.match(source, /terms\) head\.append.*termKind/);
  assert.match(source, /class: "hub", href: matrixHref.*\n.*termCode\(term, termKind/);
});

test("labels extra citation fields and JSON-LD types without renaming mapping terms", () => {
  for (const term of ["volume", "issue", "containerTitle", "resourceType", "author.resourceType"]) {
    assert.equal(termKind(term, null), "extra");
  }
  assert.equal(termKind("swhid", null), "derived");
  assert.equal(termKind("preferredCitation", "codemeta:SoftwareSourceCode referencePublication"), "");
  assert.equal(termKind("author.givenName", "schema:Person givenName"), "");
});

test("links to the full vocabulary and original crosswalks for the selected release", () => {
  assert.deepEqual(codeMetaSources("3.1"), {
    properties: "https://github.com/codemeta/codemeta/blob/3.1/properties_description.csv",
    crosswalks: "https://github.com/codemeta/codemeta/tree/3.1/crosswalks",
  });
});

test("the downloads link the latest release's mapping file and this site's matrix page, not GitHub blob views", () => {
  const html = readFileSync(new URL("./index.html", import.meta.url), "utf8");
  assert.doesNotMatch(html + source, /blob\/main\/(examples|docs)/);
  assert.match(html, /id="export-file" href="https:\/\/github\.com\/simonvanlierde\/codemeta-drift\/releases\/latest\/download\/mapping-4\.0\.json"/);
  assert.match(html, /id="matrix-md" href="https:\/\/simonvanlierde\.com\/codemeta-drift\/docs\/coverage-4\.0\/"/);
});
