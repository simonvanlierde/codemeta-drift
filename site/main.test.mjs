import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { codeMetaSources, termKind } from "./fragment.mjs";

// main.mjs touches the DOM on import, so this reads its source instead of running it.
const source = readFileSync(new URL("./main.mjs", import.meta.url), "utf8");

test("no local variable hides a top-level function", () => {
  const functions = [...source.matchAll(/^(?:async )?function (\w+)/gm)].map((m) => m[1]);
  const hidden = functions.filter((name) => new RegExp(`\\b(?:const|let|var) ${name}\\b`).test(source));
  assert.deepEqual(hidden, []);
});

test("main.mjs parses: CI runs it in no browser", () => {
  execFileSync(process.execPath, ["--check", new URL("./main.mjs", import.meta.url).pathname]);
});

test("the matrix is a first-class tab and upstream remains a linked report", () => {
  assert.match(source, /const TABS = \["reference", "route", "matrix"\]/);
  assert.match(source, /const VIEWS = \[\.\.\.TABS, "upstream"\]/);
});

test("changing releases keeps a lookup or comparison fragment", () => {
  assert.match(source, /location\.assign\(`\?tag=\$\{encodeURIComponent\(select\.value\)\}/);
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
