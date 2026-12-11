import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { codeMetaSources, termKind } from "./fragment.mjs";

// main.mjs touches the DOM on import, so this reads its source instead of running it. Behaviour a browser
// can show is checked in site/smoke/browser.test.mjs; these pin only what it cannot see.
const source = readFileSync(new URL("./main.mjs", import.meta.url), "utf8");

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
  // site/smoke/browser.test.mjs checks the kind labels on the matrix and Compare.
  const html = readFileSync(new URL("./index.html", import.meta.url), "utf8");
  assert.match(html, /Selected properties/);
  assert.match(html, /id="upstream-properties"/);
  assert.match(html, /id="upstream-crosswalks"/);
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
