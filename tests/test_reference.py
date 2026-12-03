import csv
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

import pytest

from codemeta_drift.reference import reference_rows
from codemeta_drift.reference_html import render_reference

FIXTURE = Path(__file__).parent / "fixtures/4.0"
TABLE = "properties_description.csv"
CROSSWALK = "crosswalks/DataCite.csv"


def test_datacite_reference_preserves_every_tagged_row_and_distinguishes_gaps():
    files = {path: (FIXTURE / path).read_text(encoding="utf-8") for path in (TABLE, CROSSWALK)}
    with (FIXTURE / TABLE).open(encoding="utf-8", newline="") as stream:
        source = list(csv.reader(stream))[1:]

    rows = reference_rows(files, CROSSWALK)
    assert len(rows) == 83
    assert [(r.parent, r.property, r.type, r.description) for r in rows] == [tuple(row) for row in source if row[1]]
    assert Counter(row.state for row in rows) == {"populated": 23, "blank": 50, "missing": 10}
    by_key = {(row.parent, row.property): row for row in rows}
    assert (name := by_key["schema:Thing", "name"]).cell == "title "
    assert (name.property_line, name.cell_line) == (50, 47)
    assert by_key["schema:Person", "name"].cell == "creatorName "
    assert by_key["schema:Thing", "identifier"].cell == "identifier"
    assert by_key["schema:Person", "identifier"].cell == "nameIdentifier"
    assert by_key["codemeta:SoftwareSourceCode", "funding"].cell == "awardNumber "
    assert (blank := by_key["schema:SoftwareSourceCode", "codeRepository"]).cell == ""
    assert blank.cell_line == 2
    assert (missing := by_key["schema:CreativeWork", "creditText"]).cell is None
    assert missing.cell_line is None


def test_reordered_blocks_do_not_swap_repeated_identifiers():
    files = {
        TABLE: (
            "Parent Type,Property,Type,Description\n"
            "schema:Thing,description,Text,Description\n"
            "schema:Thing,identifier,URL,Software identifier\n"
            "schema:Thing,url,URL,Page\n"
            "schema:Person,familyName,Text,Family name\n"
            "schema:Person,identifier,URL,Person identifier\n"
            "schema:Person,email,Text,Email\n"
        ),
        CROSSWALK: (
            "Property,DataCite\n"
            "familyName,familyName\n"
            "identifier,orcid\n"
            "email,email\n"
            "description,abstract\n"
            "identifier,doi\n"
            "url,url\n"
        ),
    }
    identifiers = {r.parent: r for r in reference_rows(files, CROSSWALK) if r.property == "identifier"}
    for parent, right_cell in [("schema:Thing", "doi"), ("schema:Person", "orcid")]:
        row = identifiers[parent]
        assert (row.state, row.cell) in {("populated", right_cell), ("ambiguous", None)}


def test_unanchored_duplicate_cells_are_ambiguous():
    files = {
        TABLE: (
            "Parent Type,Property,Type,Description\n"
            "schema:Thing,identifier,URL,Software identifier\n"
            "schema:Person,identifier,URL,Person identifier\n"
        ),
        CROSSWALK: "Property,DataCite\nmarker,not a known property\nidentifier,orcid\nidentifier,doi\n",
    }
    rows = reference_rows(files, CROSSWALK)
    assert [r.parent for r in rows] == ["schema:Thing", "schema:Person"]
    assert [(r.state, r.cell, r.cell_line) for r in rows] == [("ambiguous", None, None)] * 2


def test_physical_source_lines_account_for_multiline_csv_records():
    files = {
        TABLE: """Parent Type,Property,Type,Description
schema:Thing,name,Text,"first
second"
schema:Thing,url,URL,Page
""",
        CROSSWALK: 'Property,DataCite\nname,"title\nand related titles "\nurl,url\n',
    }
    name, url = reference_rows(files, CROSSWALK)
    assert (name.property_line, name.cell_line, name.description, name.cell) == (
        2,
        2,
        "first\nsecond",
        "title\nand related titles ",
    )
    assert (url.property_line, url.cell_line) == (4, 4)


class ReferenceMarkup(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: set[str] = set()
        self.links: list[str] = []
        self.rows: list[list[str]] = []
        self.in_row = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.add(tag)
        if tag == "a" and (href := dict(attrs).get("href")):
            self.links.append(href)
        if tag == "tr":
            self.in_row = True
            self.rows.append([])

    def handle_endtag(self, tag: str) -> None:
        if tag == "tr":
            self.in_row = False

    def handle_data(self, data: str) -> None:
        if self.in_row and data.strip():
            self.rows[-1].append(data)


def test_reference_html_separates_raw_text_and_reviewed_paths_and_pins_links():
    markup = ReferenceMarkup()
    snippet = "<img src=bad onerror=bad>"
    crosswalk = "crosswalks/DataCite draft.csv"
    files = {
        TABLE: "Parent Type,Property,Type,Description\n"
        f"schema:Thing,identifier,URL,{snippet}\n"
        "schema:Person,identifier,URL,Person identifier\n",
        crosswalk: f"Property,DataCite\nidentifier,{snippet}\nidentifier,nameIdentifier\n",
    }
    commit = "3657b0fa6c75cbf8e541ac1ab9af9acfb080f2c0"
    markup.feed(
        render_reference(
            reference_rows(files, crosswalk),
            tag="4.0",
            commit=commit,
            crosswalk=crosswalk,
            reviewed={("schema:Thing", "identifier"): "doi"},
        )
    )
    assert {"table", "th", "td"} <= markup.tags
    assert not ({"img", "script"} & markup.tags)
    assert len(markup.rows) == 3
    assert snippet in "".join(markup.rows[1])
    assert "schema:Thing" in "".join(markup.rows[1])
    assert "doi" in markup.rows[1]
    assert "schema:Person" in "".join(markup.rows[2])
    assert "nameIdentifier" in "".join(markup.rows[2])
    assert "doi" not in markup.rows[2]
    base = f"https://github.com/codemeta/codemeta/blob/{commit}"
    for source in ("properties_description.csv", "crosswalks/DataCite%20draft.csv"):
        for line in (2, 3):
            assert any(link.startswith(f"{base}/{source}") and link.endswith(f"#L{line}") for link in markup.links)


def test_reference_statuses_distinguish_source_gaps_from_review_outcomes():
    files = {
        TABLE: (
            "Parent Type,Property,Type,Description\n"
            "schema:Thing,identifier,URL,Software identifier\n"
            "schema:Person,identifier,URL,Person identifier\n"
            "schema:Thing,url,URL,Page\n"
            "schema:Thing,name,Text,Title\n"
            "schema:Thing,description,Text,Description\n"
        ),
        CROSSWALK: "Property,DataCite\nidentifier,orcid\nidentifier,doi\nunknown,extra\nurl,\nname,title\n",
    }
    markup = ReferenceMarkup()
    markup.feed(
        render_reference(
            reference_rows(files, CROSSWALK),
            tag="4.0",
            commit="3657b0fa6c75cbf8e541ac1ab9af9acfb080f2c0",
            crosswalk=CROSSWALK,
            reviewed={("schema:Thing", "url"): None},
        )
    )
    _, identifier, person_id, url, name, description = (" ".join(part) for part in markup.rows)
    assert "Ambiguous row" in identifier
    assert "Ambiguous row" in person_id
    assert "Blank cell" in url
    assert "No direct equivalent" in url
    assert "Not reviewed" in name
    assert "Missing row" in description


@pytest.mark.parametrize(
    ("table_row", "crosswalk_row", "error"),
    [
        ("schema:Thing,name,Text,Title", 'name,"unterminated', csv.Error),
        ("schema:Thing,,Text,Title", "name,title", ValueError),
    ],
)
def test_reference_rejects_damaged_csv(table_row: str, crosswalk_row: str, error: type[Exception]):
    files = {
        TABLE: f"Parent Type,Property,Type,Description\n{table_row}\n",
        CROSSWALK: f"Property,DataCite\n{crosswalk_row}\n",
    }
    with pytest.raises(error):
        reference_rows(files, CROSSWALK)
