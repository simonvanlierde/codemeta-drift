---
description: "Set up a codemeta-drift checkout: tests, git hooks, fixture updates, the coverage page, the docs site and mutation tests."
---

# Develop codemeta-drift

You need Git, [uv](https://docs.astral.sh/uv/), [just](https://just.systems),
[prek](https://github.com/j178/prek) and [Node](https://nodejs.org/). The coverage page's browser test also needs
[pnpm](https://pnpm.io).

Clone the repository:

```sh
git clone https://github.com/simonvanlierde/codemeta-drift.git
cd codemeta-drift
```

Then, from the checkout:

```sh
uv sync
uv tool install prek   # once per machine
prek install           # git hooks
just check             # lint, types, tests, the site tests and the dependency audit (needs network)
just hooks             # the YAML, Markdown, workflow and citation checks CI also runs
```

The tests use no GitHub token or gh login. Only tests marked `live` reach the network:
`uv run pytest -m live` runs them.

## Coverage matrix and page

`docs/coverage-3.1.md` and `docs/coverage-4.0.md` are generated from each example export and, for
the crosswalks nobody has reviewed, from CodeMeta's files at the export's tag. A test fails while
they are stale. After changing the reviewed rows (`curated-<tag>.json`) or the export, regenerate both tags' exports and
pages with a CodeMeta clone that has the tags:

```sh
for tag in 3.1 4.0; do
  uv run codemeta-drift export ../codemeta --tag $tag --out examples/mapping-$tag.json
  uv run codemeta-drift hub coverage examples/mapping-$tag.json --codemeta ../codemeta --out docs/coverage-$tag.md
done
```

To preview the page, build it with a full CodeMeta clone (the build reads every tag with an
export) and serve the output:

```sh
uv run site/build.py --out _site --codemeta ../codemeta
just docs && cp -R _docs _site/docs
python3 -m http.server -d _site
```

The docs pages are then at `/docs/`. `just site-smoke ../codemeta` builds the page and loads it in
Chromium through Playwright: it fails on a page error, an empty matrix, a page wider than the window at
320 or 1280 px, or an axe violation, in light and dark. It installs the packages in `package.json` and
Playwright's Chromium on its first run. The `pages` workflow runs the same test before it deploys. The coverage page opens on **Lookup** when
built with a CodeMeta checkout. This view reads the full property table and per-format CSVs for the
selected release without using the generated aggregate. The reference shows missing entries and
lists CSV rows outside the property table separately. Search by property, published field or reviewed path.
Changing releases keeps the search. Checked interpretations are tied to the exact original cells. A row
link keeps the release, CSV, parent type and property. Open the full source from **CSV** beside the
format picker. A single match opens directly. With more
than one match, select a row to see its source and review.
**Compare** shows reviewed paths for two formats. If a format is missing from the selected release,
choose a replacement to see results. **Compare options** can include terms with no path in either
format. **Matrix** opens the full citation matrix. The release selector
applies to all three views. **Upstream changes** in the footer always compares the newest release.

`just docs-serve` previews the docs alone, rebuilt on each
save, without the coverage page's fonts. The `pages` workflow builds both on every pull request
and deploys from main and every Monday. The `docs` workflow fails a pull request on a broken
link or any other warning.

The docs build has its own project in `docs-site/`, locked in `docs-site/uv.lock`. After changing
its dependencies, run `just docs-sync` and commit the lock.
[`site/DESIGN.md`](https://github.com/simonvanlierde/codemeta-drift/blob/main/site/DESIGN.md) holds the design rules.

## Social card

[`docs/assets/og.png`](https://github.com/simonvanlierde/codemeta-drift/blob/main/docs/assets/og.png) is the 1200x630 card shown when the coverage page or
the docs are shared. It is rendered from [`docs/og-card.html`](https://github.com/simonvanlierde/codemeta-drift/blob/main/docs/og-card.html). Edit the HTML,
then run:

```sh
just og-card
```

`just og-card` writes the PNG's hash into the docs' `og:image` URL (`?v=`), and `site/build.py`
does the same for the page. A test fails while the hash is stale.

Then look at the PNG at 300 px wide and cropped to the centre square, as some sites show it.

## Schema watcher workflow

The weekly [schema watcher workflow](https://github.com/simonvanlierde/codemeta-drift/blob/main/.github/workflows/schema-watch.yml)
runs the live tests, then one poll that uploads the draft JSON as an artifact and publishes the
drafts. The poll job holds the token and installs no dev packages. A failed scheduled run opens a
"Weekly schema watch failed" issue. To run the same read-only poll locally:

```sh
uv run python -m codemeta_drift.poll --out schema-watch.json
```

Publishing is opt-in. The workflow publishes only when the `MAPPING_WATCH_TOKEN` secret is set in
the `schema-watch` environment, which allows deployments from `main` only and has no reviewers.
`just watch-env` sets it up.

Keep the token in the environment, not as a repository secret, which every workflow on every
branch can read. Use a fine-grained token for simonvanlierde/codemeta-drift and
simonvanlierde/citesync with only Issues: read and write; both repositories are public, so it needs no Contents
permission. Without it, a manual run prints a notice that publishing was skipped, and a scheduled
run fails after uploading the drafts. A run from another branch stops at the environment, so test a branch with the
local poll. A local `--publish` run uses `gh` credentials and must not run beside another publisher.

## Mutation tests

`just mutation` tests modified copies of `checks.py`, `cli.py`, `conformance.py`, `coverage.py`, `diff.py`, `export.py`, `hub.py`, `paths.py`, `poll.py` and `watcher.py`.
The full run fails on unlisted survivors and lists mutants with no tests as uncovered.
List a mutation that cannot alter behaviour, with its reason, in [`tests/mutation-baseline.txt`](https://github.com/simonvanlierde/codemeta-drift/blob/main/tests/mutation-baseline.txt).
The command also fails when tests catch a listed mutation.
`just mutation-diff` runs only the functions your branch changed since `origin/main`; give it another ref to compare against.
CI runs `just mutation` weekly, on Mondays ([`mutation.yml`](https://github.com/simonvanlierde/codemeta-drift/blob/main/.github/workflows/mutation.yml)), and a ready pull request that changes `src/` or the mutation tooling gets the diff run.
The advisory check fails on unlisted survivors or mutants with no tests. It never blocks a merge.

## Update expected findings

The [fixtures](https://github.com/simonvanlierde/codemeta-drift/tree/main/tests/fixtures/) `3.1` and `4.0` are unmodified CodeMeta files. Each has a sibling file, `3.1.expected` or `4.0.expected`, with the expected findings.
`3.0` holds only the two files the range check reads. `3.0.sha256` and `3.1.sha256` pin the bytes of their tag, and a test checks them.

When you intentionally change that output:

1. Inspect the change and confirm the new findings are correct.

2. Regenerate the expected output:

   ```sh
   uv run codemeta-drift tests/fixtures/4.0 > tests/fixtures/4.0.expected
   ```

   Use `3.1` in both paths for the other snapshot. Exit code 1 is expected.

3. Review the diff before committing the expected file.

See [CONTRIBUTING.md](https://github.com/simonvanlierde/codemeta-drift/blob/main/.github/CONTRIBUTING.md) for commit and sign-off rules.
