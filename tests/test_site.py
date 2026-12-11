import contextlib
import gzip
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import tomllib
import types
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import pytest

from codemeta_drift.cli import read_ref
from codemeta_drift.coverage import STATUSES, coverage
from codemeta_drift.export import FORMATS, TERMS

ROOT = Path(__file__).resolve().parents[1]


def build(out: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "site/build.py"), "--out", str(out), *args],
        check=False,
        capture_output=True,
        text=True,
    )


def test_every_counted_status_has_its_bar_style():
    css = (ROOT / "site/style.css").read_text("utf-8")
    for name in STATUSES:
        s = name.replace(" ", "-")
        assert name in {"no field", "no term"} or f".bar .s-{s} " in css


def test_control_borders_clear_non_text_contrast():
    """Button and select borders clear WCAG 2.2 SC 1.4.11 (3:1) on both paper and tint in light and dark themes."""
    css = (ROOT / "site/style.css").read_text("utf-8")

    def lum(color: str) -> float:
        rgb = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    def contrast(a: str, b: str) -> float:
        hi, lo = sorted((lum(a), lum(b)), reverse=True)
        return (hi + 0.05) / (lo + 0.05)

    blocks = [b for b in re.findall(r":root[^{]*\{([^}]*)\}", css) if "--control-border" in b]
    assert len(blocks) == 3
    for block in blocks:
        tokens = dict(re.findall(r"(--[a-z-]+):\s*(#[0-9a-fA-F]{6})", block))
        assert contrast(tokens["--control-border"], tokens["--paper"]) >= 3.0
        assert contrast(tokens["--control-border"], tokens["--tint"]) >= 3.0


def test_og_card_rows_match_the_coverage():
    """The card's hand-copied rows, in its comment's format order; run `just og-card` after changing them."""
    html = (ROOT / "docs/og-card.html").read_text("utf-8")
    rows = json.loads(html.partition("const rows = ")[2].partition(";")[0])
    formats = ["cff-1.2.0", "zenodo", "datacite", "bibtex", "pep621"]
    formats += ["pkg-info", "cargo", "npm", "r-description", "julia"]
    letter = dict(zip(STATUSES, "osqxp--", strict=True))
    data = coverage(json.loads((ROOT / "examples/mapping-4.0.json").read_text("utf-8")))
    found = {(c["format"], c["term"]): letter[c["status"]] for c in data["cells"]}
    assert rows == ["".join(found[fmt, term] for term in TERMS) for fmt in formats]


def test_build_writes_the_page_and_upstream_data(tmp_path: Path, repo: Path):
    out = tmp_path / "site"
    before = datetime.now(UTC).date().isoformat()
    assert build(out, "--codemeta", str(repo)).returncode == 0
    data = json.loads((out / "data.json").read_text("utf-8"))
    assert data["coverage"]["codemeta_tag"] == "4.0"
    assert data["tags"] == ["3.1", "4.0"]
    # The repo fixture's HEAD is the 4.0 snapshot, the exported tag: its cells read the same.
    codes = [f["code"] for f in data["upstream"]["drift"]]
    assert codes.count("CROSSWALK_ROWS") == 10
    assert "SKIPPED" not in codes
    assert data["upstream"]["cells"] == []
    assert len(data["upstream"]["commit"]) == 40
    # The header's "checked" day is the build's, not main's last commit's.
    assert data["upstream"]["checked"] in {before, datetime.now(UTC).date().isoformat()}
    # The crosswalks nobody reviewed are read at the export's tag.
    assert data["unreviewed"]["codemeta_tag"] == "4.0"
    assert {fmt["format"] for fmt in data["unreviewed"]["formats"]} == {
        "ASCL",
        "codemeta-V1",
        "csdms",
        "DCAT",
        "OntoSoft",
        "SciCrunchRegistry",
        "Software Discovery Index",
        "Software Ontology",
        "Trove Software Map",
        "usgs-modelcatalog",
    }
    # A cell's line is its row in the crosswalk at that tag; a cell with no crosswalk row has none.
    for cell in data["coverage"]["cells"] + data["unreviewed"]["cells"]:
        if cell["line"] is None:
            continue
        line = (repo / cell["crosswalk"]).read_text("utf-8").splitlines()[cell["line"] - 1]
        assert line.startswith(data["coverage"]["properties"][cell["term"]].split()[-1] + ","), cell
    assert any(c["line"] for c in data["unreviewed"]["cells"])
    assert next(c for c in data["coverage"]["cells"] if c["term"] == "resourceType")["line"] is None
    properties = data["coverage"]["properties"]
    assert properties["author.@id"] == "schema:Person identifier"
    assert properties["author.name"] == "schema:Person name"
    assert properties["contributor.name"] == "schema:Person name"
    assert not any(c["term"] == "contributor.name" and c["crosswalk"] for c in data["coverage"]["cells"])
    assert properties["url"] == "schema:Thing url"
    assert properties["arxivId"] is None
    # The headline counts what needed() in site/fragment.mjs keeps: the base terms' crosswalk cells for a field.
    assert data["coverage"]["base_terms"] == list(TERMS)
    base = set(data["coverage"]["base_terms"])
    fields = [
        c["status"]
        for c in data["coverage"]["cells"]
        if c["term"] in base and c["crosswalk"] and c["status"] not in {"no field", "no term"}
    ]
    readme = " ".join((ROOT / "README.md").read_text("utf-8").split())
    figures = re.findall(r"- (\d+) (?:can be used|name the right|are right by|are wrong|are blank)", readme)
    assert len(figures) == 5
    assert (fields.count("as-is"), len(fields)) == (int(figures[0]), sum(map(int, figures)))
    # The SSSOM file the page publishes is the one its own mapping_set_id names.
    tsv = (out / "spokes-4.0.sssom.tsv").read_text("utf-8")
    assert tsv.startswith("# mapping_set_id: https://w3id.org/codemeta-drift/spokes-4.0.sssom.tsv\n")
    old = (out / "spokes-3.1.sssom.tsv").read_text("utf-8")
    assert old.startswith("# mapping_set_id: https://w3id.org/codemeta-drift/spokes-3.1.sssom.tsv\n")
    # An older release has its own matrix, read at its own tag, and no upstream check.
    older = json.loads((out / "data-3.1.json").read_text("utf-8"))
    assert sorted(older) == ["coverage", "hub", "reference", "unreviewed"]
    assert older["coverage"]["codemeta_tag"] == older["unreviewed"]["codemeta_tag"] == "3.1"
    # Read at 3.1, not the newest tag: these two crosswalks exist only in the 4.0 fixture.
    assert {f["format"] for f in older["unreviewed"]["formats"]}.isdisjoint({"GitLab", "code-json"})
    assert sorted(p.name for p in out.iterdir()) == [
        "data-3.1.json",
        "data.json",
        "favicon.svg",
        "fonts",
        "fragment.mjs",
        "index.html",
        "main.mjs",
        "og.png",
        "spokes-3.1.sssom.tsv",
        "spokes-4.0.sssom.tsv",
        "style.css",
        "theme-icons.svg",
    ]
    assert sorted(p.name for p in (out / "fonts").iterdir()) == [
        "OFL-JetBrains-Mono.txt",
        "OFL-Newsreader.txt",
        "jetbrains-mono-latin-400-normal.woff2",
        "jetbrains-mono-latin-700-normal.woff2",
        "newsreader-latin-400-italic.woff2",
        "newsreader-latin-400-normal.woff2",
    ]


def test_reference_uses_tagged_rows_and_exposes_all_tagged_formats(
    tmp_path: Path, repo: Path, git: Callable[..., None]
):
    crosswalk = repo / "crosswalks/DataCite.csv"
    crosswalk.write_text(crosswalk.read_text("utf-8").replace("name,title", "name,not_the_release_title"), "utf-8")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "newer crosswalk")
    out = tmp_path / "site"
    result = build(out, "--codemeta", str(repo))
    assert result.returncode == 0, result.stderr
    for tag, name, count in (("4.0", "data.json", 83), ("3.1", "data-3.1.json", 73)):
        ref = json.loads((out / name).read_text("utf-8"))["reference"]
        assert ref["commit"] == subprocess.check_output(["git", "-C", str(repo), "rev-parse", tag], text=True).strip()
        assert len(ref["properties"]) == count
        checkout_files = subprocess.check_output(
            ["git", "-C", str(repo), "ls-tree", "-r", "--name-only", tag, "crosswalks"], text=True
        ).splitlines()
        assert {fmt["file"] for fmt in ref["formats"]} == {path for path in checkout_files if path.endswith(".csv")}
        for fmt in ref["formats"]:
            assert len(fmt["cells"]) == count
        swmath = next(fmt for fmt in ref["formats"] if fmt["file"] == "crosswalks/swMATH.csv")
        assert swmath["unmatched"] == (
            [{"line": 75, "property": "relatedSoftware", "cell": "related_software"}] if tag == "3.1" else []
        )
        data = next(fmt for fmt in ref["formats"] if fmt["file"] == "crosswalks/DataCite.csv")
        by_key = {
            (row["parent"], row["property"]): cell for row, cell in zip(ref["properties"], data["cells"], strict=True)
        }
        assert by_key["schema:Thing", "name"]["cell"] == "title "
        assert by_key["schema:Person", "name"]["cell"] == "creatorName "
        assert "review" not in by_key["schema:Person", "name"]
        # Both exports keep these DataCite paths, so both releases show the review.
        assert by_key["schema:Thing", "name"]["review"] == "titles[].title"
        assert by_key["schema:SoftwareSourceCode", "programmingLanguage"]["review"] is None
        if tag == "4.0":
            assert "encodingFormat" in ref["context_only"]
    assert not (out / "reference").exists()
    assert 'id="tab-reference"' in (out / "index.html").read_text("utf-8")


@pytest.mark.parametrize("filename", ["data.json", "data-3.1.json"])
def test_reference_does_not_conflate_published_paths_and_scoped_evidence(tmp_path: Path, repo: Path, filename: str):
    out = tmp_path / "site"
    result = build(out, "--codemeta", str(repo))
    assert result.returncode == 0, result.stderr
    ref = json.loads((out / filename).read_text("utf-8"))["reference"]
    formats = {fmt["file"]: fmt for fmt in ref["formats"]}
    zenodo = formats["crosswalks/Zenodo.csv"]
    assert zenodo["mapping"] == "zenodo"
    assert {
        (row["parent"], row["property"]): (cell["cell"], cell["review"], cell["scope"], cell["term"])
        for row, cell in zip(ref["properties"], zenodo["cells"], strict=True)
        if "review" in cell
    } == {
        ("schema:Thing", "identifier"): ("id", "doi", "DOI only", "identifier"),
        ("schema:Person", "identifier"): ("ORCID", "creators[].orcid", "Creator ORCID only", "author.@id"),
    }
    cargo = formats["crosswalks/Cargo.csv"]
    assert cargo["mapping"] == "cargo"
    assert all("review" not in cell for cell in cargo["cells"])


def test_asset_urls_carry_their_content_hash(tmp_path: Path):
    out = tmp_path / "site"
    assert build(out).returncode == 0

    def stamp(name: str) -> str:
        return hashlib.sha256((out / name).read_bytes()).hexdigest()[:12]

    assert f'from "./fragment.mjs?v={stamp("fragment.mjs")}";' in (out / "main.mjs").read_text("utf-8")
    assert f'src="main.mjs?v={stamp("main.mjs")}"' in (out / "index.html").read_text("utf-8")
    assert f'href="style.css?v={stamp("style.css")}"' in (out / "index.html").read_text("utf-8")
    assert f'href="theme-icons.svg?v={stamp("theme-icons.svg")}#system"' in (out / "index.html").read_text("utf-8")


def test_data_json_stays_within_its_transfer_budget(tmp_path: Path):
    """The page fetches data.json on every visit; page-weight.mjs counts only what the HTML links."""
    out = tmp_path / "site"
    assert build(out).returncode == 0
    # NOTE: without a clone the file has no upstream, unreviewed or reference data, about 21 kB of the
    # deployed file's gzip size. 60 kB here keeps the deployed file under about 80 kB.
    assert len(gzip.compress((out / "data.json").read_bytes())) < 60_000


def test_build_without_a_clone_has_no_upstream_or_unreviewed(tmp_path: Path):
    out = tmp_path / "site"
    assert build(out).returncode == 0
    data = json.loads((out / "data.json").read_text("utf-8"))
    older = json.loads((out / "data-3.1.json").read_text("utf-8"))
    assert data["upstream"] is data["unreviewed"] is older["unreviewed"] is None
    assert not (out / "reference").exists()
    assert data["reference"] is older["reference"] is None


def test_a_clone_without_an_older_tag_fails_cleanly(tmp_path: Path, repo: Path, git: Callable[..., None]):
    out = tmp_path / "site"
    assert build(out, "--codemeta", str(repo)).returncode == 0
    before = sorted(p.name for p in out.iterdir())
    git(repo, "tag", "-d", "3.1")
    result = build(out, "--codemeta", str(repo))
    assert result.returncode == 2
    assert "3.1" in result.stderr
    assert "Traceback" not in result.stderr
    assert sorted(p.name for p in out.iterdir()) == before


def test_a_malformed_upstream_file_fails_cleanly(tmp_path: Path, repo: Path, git: Callable[..., None]):
    (repo / "properties_description.csv").write_bytes(b"Parent Type,Property\nschema:Thing,n\xefme\n")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "broken")
    result = build(tmp_path / "site", "--codemeta", str(repo))
    assert result.returncode == 2
    assert "Traceback" not in result.stderr


def test_out_that_is_a_file_is_a_usage_error(tmp_path: Path):
    (tmp_path / "afile").write_text("keep me")
    result = build(tmp_path / "afile")
    assert result.returncode == 2
    assert (tmp_path / "afile").read_text() == "keep me"


def load_build() -> types.ModuleType:
    spec = importlib.util.spec_from_file_location("site_build", ROOT / "site/build.py")
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_lookup_reviews_show_only_while_the_export_has_their_path(repo: Path):
    module = load_build()
    _, files = read_ref(repo, "refs/tags/4.0")
    mapping = json.loads((ROOT / "examples/mapping-4.0.json").read_text("utf-8"))

    def reviewed(rows: list[dict[str, Any]]) -> set[tuple[str, str, str, str]]:
        ref = module.reference_data(files, "commit", {**mapping, "rows": rows})
        return {
            (fmt["file"], row["parent"], row["property"], cell["cell"])
            for fmt in ref["formats"]
            for row, cell in zip(ref["properties"], fmt["cells"], strict=True)
            if "review" in cell
        }

    assert reviewed(mapping["rows"]) == set(module.REVIEWS)
    for key, (fmt, term, *_) in module.REVIEWS.items():
        moved = [r for r in mapping["rows"] if (r["format"], r["term"]) != (fmt, term)]
        assert key not in reviewed([*moved, {"format": fmt, "term": term, "path": "elsewhere"}]), key


def test_a_failure_after_the_data_leaves_out_replaceable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Whatever fails mid-build, the next build can replace what it left: data.json goes in first."""
    module = load_build()
    out = tmp_path / "site"

    def full(*_: object, **__: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(sys, "argv", ["build.py", "--out", str(out)])
    monkeypatch.setattr(module, "sssom", full)
    with contextlib.suppress(OSError, SystemExit):
        module.main()
    monkeypatch.undo()
    assert build(out).returncode == 0


def test_out_that_is_a_symlink_is_a_usage_error(tmp_path: Path):
    (tmp_path / "target").mkdir()
    (tmp_path / "target" / "keep").write_text("keep me")
    (tmp_path / "link").symlink_to(tmp_path / "target", target_is_directory=True)
    (tmp_path / "dangling").symlink_to(tmp_path / "nowhere")
    assert build(tmp_path / "link").returncode == 2
    assert build(tmp_path / "dangling").returncode == 2
    assert (tmp_path / "target" / "keep").read_text() == "keep me"


def test_every_codemeta_field_id_opens_a_term(tmp_path: Path):
    """The SSSOM export's codemeta subject ids and term: objects resolve on the page.

    codemeta has no cells, so its subjects resolve through data's hub.
    """
    out = tmp_path / "site"
    assert build(out).returncode == 0
    tags = json.loads((out / "data.json").read_text("utf-8"))["tags"]
    for tag in tags:
        name = "data.json" if tag == tags[-1] else f"data-{tag}.json"
        data = json.loads((out / name).read_text("utf-8"))
        spokes = (out / f"spokes-{tag}.sssom.tsv").read_text("utf-8")
        pairs = re.findall(r"^field:codemeta/(\S+)\t[^\t]*\t\S+\t\S+\t(\S+)\t", spokes, re.MULTILINE)
        assert len(pairs) > 10
        # The first row of each path names its term: identifier's path is swhid's too.
        expected = {}
        for path, term in pairs:
            expected.setdefault(unquote(path), unquote(term))
        assert data["hub"] == expected
        assert data["hub"]["identifier"] == "identifier"
        assert set(expected.values()) <= set(data["coverage"]["terms"])
        # Every hub-term object opens a term too, person sub-terms included.
        objects = {unquote(o) for o in re.findall(r"\tterm:(\S+)\t", spokes)}
        assert "author.givenName" in objects
        assert objects <= set(data["coverage"]["terms"])


def test_every_spoke_field_id_opens_a_cell(tmp_path: Path):
    """Every other format's SSSOM subject id names a coverage cell; gomod's module path has none (crosswalk-hub.md)."""
    out = tmp_path / "site"
    assert build(out).returncode == 0
    tags = json.loads((out / "data.json").read_text("utf-8"))["tags"]
    for tag in tags:
        name = "data.json" if tag == tags[-1] else f"data-{tag}.json"
        cells = {(c["format"], c["path"]) for c in json.loads((out / name).read_text("utf-8"))["coverage"]["cells"]}
        spokes = (out / f"spokes-{tag}.sssom.tsv").read_text("utf-8")
        ids = set(re.findall(r"^field:(?!codemeta/)([^/\s]+)/(\S+)\t", spokes, re.MULTILINE))
        assert any(fmt == "ro-crate" for fmt, _ in ids)
        assert {(f, unquote(p)) for f, p in ids} - cells == {("gomod", "module")}


def test_every_id_main_mjs_looks_up_is_in_the_page():
    source = (ROOT / "site/main.mjs").read_text("utf-8")
    html = (ROOT / "site/index.html").read_text("utf-8")
    ids = set(re.findall(r'getElementById\("([\w-]+)"\)', source))
    assert ids
    assert {i for i in ids if f'id="{i}"' not in html} == set()


def test_page_keeps_its_csp_and_no_inline_code():
    html = (ROOT / "site/index.html").read_text("utf-8")
    assert "default-src 'none'" in html
    assert not re.search(r"<script(?![^>]*\bsrc=)", html)
    assert "<style" not in html
    assert " style=" not in html


def test_page_names_its_social_card_and_the_build_ships_it(tmp_path: Path):
    html = (ROOT / "site/index.html").read_text("utf-8")
    for tag in (
        '<meta property="og:image:width" content="1200">',
        '<meta property="og:image:height" content="630">',
        '<meta name="twitter:card" content="summary_large_image">',
    ):
        assert tag in html
    assert re.search(r'<meta property="og:image:alt" content="[^"]*simonvanlierde.com/codemeta-drift">', html)
    assert 'property="og:title"' in html
    assert 'property="og:description"' in html
    out = tmp_path / "site"
    assert build(out).returncode == 0
    # IHDR width and height sit at bytes 16-24 of a PNG
    assert (out / "og.png").read_bytes()[16:24] == (1200).to_bytes(4, "big") + (630).to_bytes(4, "big")
    # A redrawn card at an unchanged URL would stay cached by link previews.
    digest = hashlib.sha256((out / "og.png").read_bytes()).hexdigest()[:12]
    built = (out / "index.html").read_text("utf-8")
    assert f'<meta property="og:image" content="https://simonvanlierde.com/codemeta-drift/og.png?v={digest}">' in built


def test_docs_card_url_carries_the_card_hash():
    # `just og-card` stamps it; a redrawn card at an unchanged URL would stay cached by link previews.
    digest = hashlib.sha256((ROOT / "docs/assets/og.png").read_bytes()).hexdigest()[:8]
    assert f'og_image = "assets/og.png?v={digest}"' in (ROOT / "zensical.toml").read_text("utf-8")


def test_build_refuses_a_directory_it_did_not_make(tmp_path: Path):
    (tmp_path / "notes.txt").write_text("keep me")
    result = build(tmp_path)
    assert result.returncode == 2
    assert (tmp_path / "notes.txt").read_text() == "keep me"


def test_every_format_has_a_label():
    """The page shows a raw format id, sorted last, for a format LABELS lacks."""
    source = (ROOT / "site/main.mjs").read_text("utf-8")
    block = re.search(r"const LABELS = \{(.*?)\};", source, re.DOTALL)
    assert block
    labels = set(re.findall(r'"?([a-z0-9.-]+)"?: "', block[1]))
    assert labels == set(FORMATS) - {"codemeta"}  # codemeta is the hub, not a spoke


def test_every_docs_page_is_in_the_menu():
    # Top level only: the decision records stay out of the menu on purpose.
    def pages(entries: list) -> Iterator[str]:
        for entry in entries:
            for value in entry.values():
                if isinstance(value, list):
                    yield from pages(value)
                else:
                    yield value

    nav = tomllib.loads((ROOT / "zensical.toml").read_text("utf-8"))["project"]["nav"]
    assert set(pages(nav)) == {p.name for p in (ROOT / "docs").glob("*.md")}


def test_docs_description_is_the_package_description():
    docs = tomllib.loads((ROOT / "zensical.toml").read_text("utf-8"))["project"]["site_description"]
    assert docs == tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["description"]


def test_docs_and_page_describe_the_same_card():
    def alt(path: str) -> str:
        found = re.search(r'<meta property="og:image:alt" content="([^"]*)"', (ROOT / path).read_text("utf-8"))
        assert found, path
        return found[1]

    assert alt("docs-overrides/main.html") == alt("site/index.html")


def test_development_docs_name_every_mutated_module():
    mutated = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["tool"]["mutmut"]["only_mutate"]
    docs = (ROOT / "docs/development.md").read_text("utf-8").partition("## Mutation tests")[2]
    sentence = docs.partition(".\n")[0]
    assert re.findall(r"`(\w+\.py)`", sentence) == sorted(Path(m).name for m in mutated)


@pytest.mark.parametrize(
    ("tag", "fmt", "term", "original", "path"),
    [
        ("3.1", "ruby-gem", "codeRepository", "homepage", "metadata.source_code_uri"),
        ("4.0", "ruby-gem", "codeRepository", "homepage", "metadata.source_code_uri"),
        ("3.1", "github", "author", "login", None),
        ("4.0", "github", "author", "login", None),
        ("4.0", "gitlab", "author", "creator_id", None),
    ],
)
def test_review_does_not_confuse_homepages_with_repositories_or_owners_with_authors(
    tag: str, fmt: str, term: str, original: str, path: str | None
):
    mapping = json.loads((ROOT / f"examples/mapping-{tag}.json").read_text("utf-8"))
    cell = next(c for c in coverage(mapping)["cells"] if (c["format"], c["term"]) == (fmt, term))
    assert cell["cell"] == original
    assert cell["path"] == path
    assert cell["status"] == "corrected"
