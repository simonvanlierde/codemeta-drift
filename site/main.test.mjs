import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { test } from "node:test";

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

test("choosing the default tab keeps ?tag and stays on the site", () => {
  assert.match(source, /name === defaultTab\(\) \? location\.search \|\| "\."/);
  assert.doesNotMatch(source, /location\.pathname/);
});

test("the release links are redrawn on every tab choice and fragment change", () => {
  // CI runs no browser: this pins the two call sites that keep the links' fragment current.
  assert.match(source, /history\.replaceState\([^\n]*\n\s*drawReleases\(\);/);
  assert.match(source, /follow\(hub, clearFilters\);\n\s*drawReleases\(\);/);
});

test("codemeta field ids are looked up through hubTerm with the shown release's map", () => {
  assert.match(source, /const term = hubTerm\(target, hub\);\n.*cells\.find\(match\) \?\? \(term === undefined \? undefined : cells\.find\(\(b\) => b\.dataset\.term === term\)\)/);
  assert.match(source, /follow\(hub, clearFilters\);\n\s*window\.addEventListener\("hashchange"/);
  assert.match(source, /^function follow\(hub, clearFilters\) \{/m);
  assert.match(source, /const \{ coverage, hub, unreviewed, upstream, reference \} = tag === newest \? latest : \{ \.\.\.\(await load\(`data-\$\{tag\}\.json`\)\)/);
});

test("the route distinguishes an absent citation row from a null path", () => {
  assert.match(source, /path \? code\(path\) : path === null \? "No usable path" : "No reviewed path"/);
});

test("the unreviewed group follows the same term columns as reviewed groups", () => {
  assert.match(source, /table\.append\(group\(data\.terms, unreviewed\.formats, unreviewed,/);
});

test("clearing cell details drops the Escape handler on the inspector", () => {
  assert.match(source, /const clear = \(\) => \{[\s\S]*?box\.onkeydown = null;/);
});

test("the headline and row tallies count only the base terms", () => {
  // needed() and usableTally() are tested in fragment.test.mjs; this pins what main.mjs passes them.
  assert.equal(source.match(/new Set\(data\.base_terms\)/g)?.length, 2);
  assert.match(source, /needed\(data\.cells, base\)/);
  assert.match(source, /usableTally\(cells, counted\)/);
  assert.doesNotMatch(source, /new Set\(data\.terms\)/);
});
