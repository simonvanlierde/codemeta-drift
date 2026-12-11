// Loads the built coverage page (SITE_DIR, default _site, with the docs in _site/docs) in Chromium: no page
// errors, a filled matrix, no page-wide horizontal scroll, no axe violations, 44px summaries, the Lookup
// links and count announcement, the theme shared with the docs, the release links, field ids, and keyboard,
// phone-width and forced-colour checks. Run with `just site-smoke`, which builds _site first.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { extname, join, normalize } from "node:path";
import process from "node:process";
import { after, before, describe, test } from "node:test";
import AxeBuilder from "@axe-core/playwright";
import { chromium } from "playwright";

const root = process.env.SITE_DIR ?? "_site";
const types = {
  ".css": "text/css",
  ".html": "text/html",
  ".js": "text/javascript",
  ".json": "application/json",
  ".mjs": "text/javascript",
  ".png": "image/png",
  ".svg": "image/svg+xml",
  ".woff2": "font/woff2",
};

let server;
let base;
let browser;

before(async () => {
  server = createServer(async (req, res) => {
    const path = normalize(decodeURIComponent(new URL(req.url, "http://x").pathname));
    try {
      const body = await readFile(join(root, path.endsWith("/") ? `${path}index.html` : path));
      res.writeHead(200, { "content-type": types[extname(path) || ".html"] ?? "application/octet-stream" });
      res.end(body);
    } catch {
      res.writeHead(404).end();
    }
  });
  // Port 0: the OS picks a free one, so parallel runs never collide.
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  base = `http://127.0.0.1:${server.address().port}`;
  browser = await chromium.launch();
});

after(async () => {
  await browser?.close();
  server?.close();
});

// The cell link names the first format and term that build.py writes, so it survives data changes.
const cellLink = async () => {
  const { coverage } = JSON.parse(await readFile(join(root, "data.json"), "utf8"));
  const { format, term } = coverage.cells[0];
  return { format, hash: `#cell/${encodeURIComponent(format)}/${encodeURIComponent(term)}`, term };
};

describe("coverage page", { concurrency: true }, () => {
  for (const width of [320, 1280]) {
    for (const colorScheme of ["light", "dark"]) {
      test(`page at ${width}px, ${colorScheme}`, async (t) => {
        const cell = await cellLink();
        // axe reads the page through a context of its own, so it needs newContext(), not browser.newPage().
        const context = await browser.newContext({ colorScheme, viewport: { height: 900, width } });
        const page = await context.newPage();
        const errors = [];
        page.on("pageerror", (err) => errors.push(err.message));
        page.on("console", (msg) => msg.type() === "error" && errors.push(msg.text()));
        try {
          for (const hash of ["", "#matrix", "#route", cell.hash]) {
            // biome-ignore lint/performance/noAwaitInLoops: the subtests share one page, so they run in order.
            await t.test(hash || "/", async () => {
              // A fresh load each time: a hash change alone would keep the first load's state.
              await page.goto("about:blank");
              await page.goto(`${base}/${hash}`);
              await page.waitForFunction(
                () =>
                  document.getElementById("load-status").hidden || document.body.textContent.includes("Could not load"),
              );
              assert.equal(await page.locator("body").getByText("Could not load").count(), 0);
              assert.equal(await page.locator("#load-status").isHidden(), true);
              if (hash === cell.hash) {
                const focused = await page.evaluate(() => ({ ...document.activeElement.dataset }));
                assert.equal(focused.format, cell.format);
                assert.equal(focused.term, cell.term);
              }
              // The matrix scrolls in its own box, which hides a page-wide overflow from screenshots.
              const [scrollWidth, clientWidth] = await page.evaluate(() => [
                document.documentElement.scrollWidth,
                document.documentElement.clientWidth,
              ]);
              assert.ok(scrollWidth <= clientWidth, `the page is ${scrollWidth}px wide in a ${clientWidth}px window`);
              // About, Key or Options, whichever the view shows, is a touch target. evaluate() needs one match.
              const [text, height] = await page
                .locator(".view-intro .key > summary:visible")
                .evaluate((e) => [e.textContent, e.getBoundingClientRect().height]);
              assert.ok(height >= 44, `${text} is ${height}px tall`);
              // #matrix shows the same view as the cell link, which adds the open cell details; axe skips the copy.
              if (hash !== "#matrix") {
                const { violations } = await new AxeBuilder({ page }).analyze();
                assert.deepEqual(
                  violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(", ")}`),
                  [],
                );
              }
              // axe checked the view the link opens; the cell count needs the Matrix tab.
              await page.locator("#tab-matrix").click();
              assert.ok((await page.locator("#matrix .cell:visible").count()) > 0, "the matrix shows cells");
              assert.deepEqual(errors, []);
            });
          }
        } finally {
          await context.close();
        }
      });
    }
  }
});

const newestTag = async () => JSON.parse(await readFile(join(root, "data.json"), "utf8")).coverage.codemeta_tag;

const open = async (url, options = {}) => {
  const context = await browser.newContext({ viewport: { height: 900, width: 1280 }, ...options });
  const page = await context.newPage();
  await page.goto(url);
  return { context, page };
};

describe("lookup and theme", { concurrency: true }, () => {
  test("lookup links and one count announcement", async () => {
    const tag = await newestTag();
    const { context, page } = await open(`${base}/`);
    try {
      await page.locator("#load-status").waitFor({ state: "hidden" });
      assert.equal(
        await page.locator("#matrix-md").getAttribute("href"),
        `https://simonvanlierde.com/codemeta-drift/docs/coverage-${tag}/`,
      );
      // The docs build holds the page the matrix link names.
      await readFile(join(root, "docs", `coverage-${tag}`, "index.html"));
      assert.equal(
        await page.locator("#export-file").getAttribute("href"),
        `https://github.com/simonvanlierde/codemeta-drift/releases/latest/download/mapping-${tag}.json`,
      );
      await page.evaluate(() => {
        const status = document.getElementById("reference-count-status");
        window.said = [];
        new MutationObserver(() => window.said.push(status.textContent)).observe(status, {
          characterData: true,
          childList: true,
          subtree: true,
        });
      });
      await page.locator("#reference-search").pressSequentially("author", { delay: 60 });
      // The count settles 500ms after the last keystroke: wait for it, then one more settle window for a repeat.
      await page.waitForFunction(() => window.said.length > 0);
      await page.waitForTimeout(600);
      const said = await page.evaluate(() => window.said);
      assert.equal(said.length, 1, `announced ${JSON.stringify(said)}`);
      assert.ok(said[0].trim(), "the announcement has text");
    } finally {
      await context.close();
    }
  });

  test("dark on the coverage page carries to the docs", async () => {
    // A light system scheme, so only the stored choice can make the docs dark.
    const { context, page } = await open(`${base}/`, { colorScheme: "light" });
    try {
      // The button cycles system, light, dark.
      await page.locator("#theme").click();
      await page.locator("#theme").click();
      assert.equal(await page.evaluate(() => document.documentElement.dataset.theme), "dark");
      await page.goto(`${base}/docs/`);
      await page.waitForFunction(() => document.body.dataset.mdColorScheme === "slate", null, { timeout: 5000 });
      // Each theme radio is named for its own mode, so the checked one says the mode in use.
      assert.equal(await page.getByRole("radio", { name: "Dark theme" }).isChecked(), true);
      assert.equal(await page.getByRole("radio", { name: "Light theme" }).isChecked(), false);
    } finally {
      await context.close();
    }
  });
});

describe("matrix marks and details", { concurrency: true }, () => {
  test("red marks are bold and fill their cell with a wash", async () => {
    const { context, page } = await open(`${base}/#matrix`);
    try {
      await page.locator("#load-status").waitFor({ state: "hidden" });
      const seen = await page.evaluate(() => {
        // A probe resolves the theme variables to the rgb() form getComputedStyle reports.
        const probe = document.body.appendChild(document.createElement("div"));
        const colour = (name) => {
          probe.style.backgroundColor = `var(${name})`;
          return getComputedStyle(probe).backgroundColor;
        };
        const washes = { corrected: colour("--mark-wash"), added: colour("--mark-light"), notation: colour("--paper") };
        probe.remove();
        return Object.entries(washes).map(([status, wash]) => {
          const cell = document.querySelector(`#matrix .cell.s-${status}`);
          const td = getComputedStyle(cell.parentElement).backgroundColor;
          return [status, getComputedStyle(cell).fontWeight, td === wash || (status === "notation" && td === "rgba(0, 0, 0, 0)")];
        });
      });
      assert.deepEqual(seen, [["corrected", "700", true], ["added", "700", true], ["notation", "700", true]]);
    } finally {
      await context.close();
    }
  });

  test("an open cell's details take a column, or the bottom of a narrow window", async () => {
    const wide = await open(`${base}/#matrix`);
    try {
      await wide.page.locator("#load-status").waitFor({ state: "hidden" });
      const columns = () => wide.page.locator("#matrix-board").evaluate((e) => getComputedStyle(e).gridTemplateColumns.split(" ").length);
      assert.equal(await columns(), 1);
      await wide.page.locator("#matrix .cell").first().click();
      assert.equal(await columns(), 2);
      await wide.page.locator("#detail .detail-head button").click();
      assert.equal(await columns(), 1);
    } finally {
      await wide.context.close();
    }
    const narrow = await open(`${base}/#matrix`, { viewport: { height: 900, width: 400 } });
    try {
      await narrow.page.locator("#load-status").waitFor({ state: "hidden" });
      const padding = () => narrow.page.evaluate(() => getComputedStyle(document.documentElement).scrollPaddingBottom);
      assert.equal(await padding(), "auto");
      await narrow.page.locator("#matrix .cell").first().click();
      assert.notEqual(await padding(), "auto");
      // The details stay open on another tab, but only the Matrix tab shows them.
      await narrow.page.locator("#tab-route").click();
      assert.equal(await padding(), "auto");
      await narrow.page.locator("#tab-matrix").click();
      assert.notEqual(await padding(), "auto");
    } finally {
      await narrow.context.close();
    }
  });
});

const ready = (page) => page.locator("#load-status").waitFor({ state: "hidden" });

describe("links, keyboard and narrow views", { concurrency: true }, () => {
  test("a release link keeps the view, and one release shows no links", async () => {
    const { tags } = JSON.parse(await readFile(join(root, "data.json"), "utf8"));
    const hash = "#reference/crosswalks%2FDataCite.csv";
    const { context, page } = await open(`${base}/${hash}`);
    try {
      await ready(page);
      const links = page.locator("#releases a");
      assert.deepEqual(await links.allTextContents(), tags);
      assert.equal(await page.locator('#releases [aria-current="page"]').textContent(), tags.at(-1));
      // A link, not a select: an arrow key on it changes nothing.
      await links.first().focus();
      await page.keyboard.press("ArrowDown");
      assert.equal(page.url(), `${base}/${hash}`);
      await links.first().click();
      await page.waitForURL(`${base}/?tag=${tags[0]}${hash}`);
      await ready(page);
      assert.equal(await page.locator('#releases [aria-current="page"]').textContent(), tags[0]);
      // With one release there is nothing to switch to.
      await page.route("**/data.json", async (route) => {
        const response = await route.fetch();
        route.fulfill({ response, json: { ...(await response.json()), tags: tags.slice(-1) } });
      });
      await page.goto(`${base}/#matrix`);
      await ready(page);
      assert.equal(await page.locator("#release-control").isHidden(), true);
    } finally {
      await context.close();
    }
  });

  test("a failed older release names itself and keeps the release links", async () => {
    const { tags } = JSON.parse(await readFile(join(root, "data.json"), "utf8"));
    const { context, page } = await open("about:blank");
    try {
      await page.route(`**/data-${tags[0]}.json`, (route) => route.fulfill({ status: 404 }));
      await page.goto(`${base}/?tag=${tags[0]}`);
      await page.getByText(`Could not load CodeMeta ${tags[0]}. Choose another release`).waitFor();
      assert.equal(await page.locator("#release-control").isVisible(), true);
    } finally {
      await context.close();
    }
  });

  test("field ids open their cell, a retired one with a note, and lookup rows leave the URL alone", async () => {
    const { hub } = JSON.parse(await readFile(join(root, "data.json"), "utf8"));
    const [path, term] = Object.entries(hub)[0];
    const { context, page } = await open("about:blank");
    const focused = () => page.evaluate(() => ({ ...document.activeElement.dataset }));
    try {
      await page.goto(`${base}/#field/codemeta/${encodeURIComponent(path)}`);
      await ready(page);
      assert.equal((await focused()).term, term);
      await page.goto("about:blank");
      await page.goto(`${base}/#field/datacite/${encodeURIComponent("rightsList[].rightsUri")}`);
      await ready(page);
      const retired = await focused();
      assert.deepEqual([retired.format, retired.term], ["datacite", "license"]);
      await page.getByText("This link names a retired mapping").waitFor();
      // Opening and closing a Lookup row changes neither the address nor the history.
      await page.goto(`${base}/`);
      await ready(page);
      const before = await page.evaluate(() => [location.href, history.length]);
      await page.locator("#reference-rows .reference-row").first().click();
      await page.locator("#reference-answer .reference-answer-heading button").click();
      assert.deepEqual(await page.evaluate(() => [location.href, history.length]), before);
    } finally {
      await context.close();
    }
  });

  test("at 320px the focused cell stays in view, Close stays one line and the CSV link is a full target", async () => {
    const { context, page } = await open(`${base}/#matrix`, { viewport: { height: 640, width: 320 } });
    try {
      await ready(page);
      assert.equal(await page.locator("#matrix thead th.tally").textContent(), "As written");
      // Columns that are not CodeMeta properties say so, in the matrix and in Compare.
      assert.ok(await page.locator("#matrix thead th.term small").count() > 0);
      const named = await page.locator("#matrix .cell[data-path]:not([data-path=''])").first()
        .evaluate((b) => [b.dataset.path, b.getAttribute("aria-label")]);
      assert.ok(named[1].includes(`, path ${named[0]}`), named[1]);
      await page.locator("#matrix .cell").first().focus();
      const hidden = [];
      for (let i = 0; i < 6; i++) {
        // biome-ignore lint/performance/noAwaitInLoops: each key press moves on from the last.
        await page.keyboard.press("ArrowRight");
        hidden.push(await page.evaluate(() => {
          const cell = document.activeElement.getBoundingClientRect();
          const scroll = document.querySelector(".scroll");
          const box = scroll.getBoundingClientRect();
          const format = document.querySelector("#matrix tbody th[scope=row]").getBoundingClientRect();
          const inside = cell.left >= format.right - 1 && cell.right <= box.left + scroll.clientLeft + scroll.clientWidth + 1;
          return inside ? null : `${document.activeElement.getAttribute("aria-label")} at ${cell.left}-${cell.right}`;
        }));
      }
      assert.deepEqual(hidden.filter(Boolean), []);
      await page.locator("#tab-reference").click();
      const csv = await page.locator("#reference-source").boundingBox();
      assert.ok(csv.width >= 44 && csv.height >= 44, `the CSV link is ${csv.width}x${csv.height}`);
      // Field names break at camelCase, as property names do, not at any letter.
      assert.ok(await page.locator(".reference-preview code wbr").count() > 0);
      await page.locator("#reference-rows .reference-row").first().click();
      const lines = await page.locator("#reference-answer .reference-answer-heading button").evaluate((b) => {
        const range = document.createRange();
        range.selectNodeContents(b);
        return range.getClientRects().length;
      });
      assert.equal(lines, 1);
      // Compare's selects head the path columns, so they stay in view down the list.
      await page.locator("#tab-route").click();
      // Two citation formats, which share the extra citation columns.
      await page.locator("#from").selectOption("cff-1.2.0");
      await page.locator("#to").selectOption("datacite");
      assert.ok(await page.locator("#route-list .hub small").count() > 0);
      await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
      const tools = await page.locator(".compare-tools").evaluate((e) => [e.getBoundingClientRect().top, innerHeight]);
      assert.ok(tools[0] >= 0 && tools[0] < tools[1], `the format selects are at ${tools[0]}px`);
    } finally {
      await context.close();
    }
  });

  test("in forced colours the focused cell looks unlike the open one", async () => {
    const { context, page } = await open(`${base}/#matrix`, { forcedColors: "active" });
    try {
      await ready(page);
      await page.locator("#matrix .cell").first().click();
      await page.keyboard.press("ArrowRight");
      const [open, focus] = await page.evaluate(() =>
        [document.querySelector('.cell[aria-current="true"]'), document.activeElement].map((e) => {
          const style = getComputedStyle(e);
          return { border: style.borderTopStyle, outline: style.outlineStyle };
        }));
      assert.deepEqual([open.border, focus.outline], ["solid", "dashed"]);
    } finally {
      await context.close();
    }
  });
});
