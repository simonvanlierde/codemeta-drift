// Loads the built coverage page (SITE_DIR, default _site) in Chromium: no page errors, a filled matrix,
// no page-wide horizontal scroll, and no axe violations. Run with `just site-smoke`, which builds _site first.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { extname, join, normalize } from "node:path";
import { after, before, describe, test } from "node:test";
import AxeBuilder from "@axe-core/playwright";
import { chromium } from "playwright";

const root = process.env.SITE_DIR ?? "_site";
const types = {
  ".html": "text/html", ".mjs": "text/javascript", ".js": "text/javascript", ".css": "text/css",
  ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2",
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
  return { hash: `#cell/${encodeURIComponent(format)}/${encodeURIComponent(term)}`, format, term };
};

describe("coverage page", { concurrency: true }, () => {
  for (const width of [320, 1280]) {
    for (const colorScheme of ["light", "dark"]) {
      test(`page at ${width}px, ${colorScheme}`, async (t) => {
        const cell = await cellLink();
        // axe reads the page through a context of its own, so it needs newContext(), not browser.newPage().
        const context = await browser.newContext({ viewport: { width, height: 900 }, colorScheme });
        const page = await context.newPage();
        const errors = [];
        page.on("pageerror", (err) => errors.push(err.message));
        page.on("console", (msg) => msg.type() === "error" && errors.push(msg.text()));
        try {
          for (const hash of ["", "#matrix", "#route", cell.hash]) {
            await t.test(hash || "/", async () => {
              // A fresh load each time: a hash change alone would keep the first load's state.
              await page.goto("about:blank");
              await page.goto(`${base}/${hash}`);
              await page.waitForFunction(() => document.getElementById("load-status").hidden
                || document.body.textContent.includes("Could not load"));
              assert.equal(await page.locator("body").getByText("Could not load").count(), 0);
              assert.equal(await page.locator("#load-status").isHidden(), true);
              if (hash === cell.hash) {
                const focused = await page.evaluate(() => ({ ...document.activeElement.dataset }));
                assert.equal(focused.format, cell.format);
                assert.equal(focused.term, cell.term);
              }
              // The matrix scrolls in its own box, which hides a page-wide overflow from screenshots.
              const [scrollWidth, clientWidth] = await page.evaluate(() =>
                [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
              assert.ok(scrollWidth <= clientWidth, `the page is ${scrollWidth}px wide in a ${clientWidth}px window`);
              // #matrix shows the same view as the cell link, which adds the open cell details; axe skips the copy.
              if (hash !== "#matrix") {
                const { violations } = await new AxeBuilder({ page }).analyze();
                assert.deepEqual(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(", ")}`), []);
              }
              // axe checked the view the link opens; the cell count needs the Matrix tab.
              await page.locator("#tab-matrix").click();
              assert.ok(await page.locator("#matrix .cell:visible").count() > 0, "the matrix shows cells");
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
