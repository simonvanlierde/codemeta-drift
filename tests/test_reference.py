import csv
import re
from collections import Counter
from pathlib import Path

import pytest

from codemeta_drift.checks import crosswalk_paths
from codemeta_drift.export import crosswalk_rows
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


@pytest.mark.parametrize(
    ("table", "crosswalk", "expected"),
    [
        pytest.param(
            [("schema:Thing", "name"), ("schema:Thing", "version"), ("schema:Person", "name")],
            "name,title\nname,creatorName\nversion,version\n",
            [("populated", "title", 2), ("populated", "version", 4), ("populated", "creatorName", 3)],
            id="repeated-name-before-its-neighbour",
        ),
        pytest.param(
            [("schema:Thing", "identifier"), ("schema:Person", "identifier")],
            "marker,not a known property\nidentifier,doi\nidentifier,\n",
            [("populated", "doi", 3), ("blank", "", 4)],
            id="nth-occurrence",
        ),
        pytest.param(
            [("schema:Thing", "identifier"), ("schema:Person", "identifier"), ("schema:Person", "email")],
            "identifier,doi\n",
            [("ambiguous", None, None), ("ambiguous", None, None), ("missing", None, None)],
            id="count-differs",
        ),
    ],
)
def test_reference_states_follow_the_export_join(
    table: list[tuple[str, str]], crosswalk: str, expected: list[tuple[str, str | None, int | None]]
):
    files = {
        TABLE: "Parent Type,Property,Type,Description\n" + "".join(f"{p},{n},,x\n" for p, n in table),
        CROSSWALK: f"Property,DataCite\n{crosswalk}",
    }
    rows, _ = reference_rows(files, CROSSWALK)
    assert [(r.state, r.cell, r.cell_line) for r in rows] == expected
    assert [r.property_line for r in rows] == list(range(2, len(table) + 2))


@pytest.mark.parametrize("tag", ["3.1", "4.0"])
def test_reference_cells_are_the_export_cells_for_every_crosswalk(tag: str):
    root = FIXTURE.parent / tag
    files = {p.relative_to(root).as_posix(): p.read_text("utf-8") for p in root.rglob("*.csv")}
    for path in crosswalk_paths(files):
        joined = crosswalk_rows(files, path)
        rows, _ = reference_rows(files, path)
        assert {(r.parent, r.property): (r.cell_line, r.cell) for r in rows if r.cell is not None} == joined, path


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
    ("table", "crosswalk", "error", "message"),
    [
        (
            "Parent Type,Property,Type,Description\nschema:Thing,name,Text,Title\n",
            'Property,DataCite\nname,"title',
            csv.Error,
            "unexpected end of data",
        ),
        (
            "Parent Type,Property,Type,Description\n,name,Text,Title\n",
            "Property,DataCite\nname,title\n",
            ValueError,
            f"{TABLE}:2: expected a parent",
        ),
        (
            "Parent Type,Property,Type,Description\nschema:Thing,name,Text\n",
            "Property,DataCite\nname,title\n",
            ValueError,
            f"{TABLE}:2: expected a parent",
        ),
        (
            "Parent Type,Property,Type,Description\nschema:Thing, ,Text,Title\n",
            "Property,DataCite\nname,title\n",
            ValueError,
            f"{TABLE}:2: expected a parent",
        ),
        (
            "Parent,Property,Type,Description\nschema:Thing,name,Text,Title\n",
            "Property,DataCite\nname,title\n",
            ValueError,
            f"{TABLE}: expected a property table header",
        ),
        ("", "Property,DataCite\nname,title\n", ValueError, f"{TABLE}: expected a property table header"),
        (
            "Parent Type,Property,Type,Description\nschema:Thing,name,Text,Title\n",
            "",
            ValueError,
            f"{CROSSWALK}: expected a two-column",
        ),
        (
            "Parent Type,Property,Type,Description\nschema:Thing,name,Text,Title\n",
            "Term,DataCite\nname,title\n",
            ValueError,
            f"{CROSSWALK}: expected a two-column",
        ),
        (
            "Parent Type,Property,Type,Description\nschema:Thing,name,Text,Title\n",
            "Property,DataCite,Notes\nname,title,x\n",
            ValueError,
            f"{CROSSWALK}: expected a two-column",
        ),
        (
            "Parent Type,Property,Type,Description\nschema:Thing,name,Text,Title\n",
            "Property,DataCite\nname\n",
            ValueError,
            f"{CROSSWALK}:2: expected a property and a crosswalk cell",
        ),
        (
            "Parent Type,Property,Type,Description\nschema:Thing,name,Text,Title\n",
            "Property,DataCite\n\nname,title,x\n",
            ValueError,
            f"{CROSSWALK}:3: expected a property and a crosswalk cell",
        ),
        (
            "Parent Type,Property,Type,Description\nschema:Thing,name,Text,Title\n",
            "Property,DataCite\n ,title\n",
            ValueError,
            f"{CROSSWALK}:2: expected a property and a crosswalk cell",
        ),
        (
            "Parent Type,Property,Type,Description\nschema:Thing,name,Text,A\nschema:Thing,name,Text,B\n",
            "Property,DataCite\nname,title\n",
            ValueError,
            f"{TABLE}:3: duplicate property 'name' on 'schema:Thing'",
        ),
    ],
)
def test_reference_rejects_damaged_csv(table: str, crosswalk: str, error: type[Exception], message: str):
    with pytest.raises(error, match=re.escape(message)):
        reference_rows({TABLE: table, CROSSWALK: crosswalk}, CROSSWALK)


def test_reference_needs_both_files():
    with pytest.raises(KeyError):
        reference_rows({TABLE: "Parent Type,Property,Type,Description\n"}, CROSSWALK)


def test_csv_only_rows_keep_their_source_lines():
    files = {
        TABLE: "Parent Type,Property,Type,Description\nschema:Thing,name,Text,Title\n",
        CROSSWALK: "Property,Example\nname,title\n,Notes\nrelatedSoftware,related_software\n",
    }
    rows, unmatched = reference_rows(files, CROSSWALK)
    assert [(row.property, row.cell) for row in rows] == [("name", "title")]
    assert unmatched == [(4, "relatedSoftware", "related_software")]
