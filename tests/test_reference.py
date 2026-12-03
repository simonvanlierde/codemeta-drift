import csv
from collections import Counter
from pathlib import Path

import pytest

from codemeta_drift.reference import reference_rows

FIXTURE = Path(__file__).parent / "fixtures/4.0"
TABLE = "properties_description.csv"
CROSSWALK = "crosswalks/DataCite.csv"


def test_datacite_reference_preserves_every_tagged_row_and_distinguishes_gaps():
    files = {path: (FIXTURE / path).read_text(encoding="utf-8") for path in (TABLE, CROSSWALK)}
    with (FIXTURE / TABLE).open(encoding="utf-8", newline="") as stream:
        source = list(csv.reader(stream))[1:]

    rows, unmatched = reference_rows(files, CROSSWALK)
    assert not unmatched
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
    rows, _ = reference_rows(files, CROSSWALK)
    identifiers = {row.parent: row for row in rows if row.property == "identifier"}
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
    rows, unmatched = reference_rows(files, CROSSWALK)
    assert unmatched == [(2, "marker", "not a known property")]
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
    (name, url), _ = reference_rows(files, CROSSWALK)
    assert (name.property_line, name.cell_line, name.description, name.cell) == (
        2,
        2,
        "first\nsecond",
        "title\nand related titles ",
    )
    assert (url.property_line, url.cell_line) == (4, 4)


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


def test_csv_only_rows_keep_their_source_lines():
    files = {
        TABLE: "Parent Type,Property,Type,Description\nschema:Thing,name,Text,Title\n",
        CROSSWALK: "Property,Example\nname,title\n,Notes\nrelatedSoftware,related_software\n",
    }
    rows, unmatched = reference_rows(files, CROSSWALK)
    assert [(row.property, row.cell) for row in rows] == [("name", "title")]
    assert unmatched == [(4, "relatedSoftware", "related_software")]
