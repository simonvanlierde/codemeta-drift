import json
import re
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from codemeta_drift import export as export_module
from codemeta_drift.checks import table_rows
from codemeta_drift.cli import main, read_dir
from codemeta_drift.export import (
    CITATION_TERMS,
    FORMATS,
    NO_PROPERTY,
    TERMS,
    build_rows,
    classify,
    crosswalk_cells,
    crosswalk_rows,
    curated_tags,
    derive,
    export,
    neighbours,
    read_curated,
    shared_paths,
)
from codemeta_drift.paths import resolve

ROOT = Path(__file__).parent.parent
FIXTURE = ROOT / "tests/fixtures/3.1"
SCHEMAS = ROOT / "schemas"
SCHEMA = json.loads((ROOT / "src/codemeta_drift/mapping.schema.json").read_text())
EXAMPLE_FILE = ROOT / "examples/mapping-3.1.json"
EXAMPLE = json.loads(EXAMPLE_FILE.read_text())
CFF = "crosswalks/Citation File Format 1.2.0.csv"
NO_CHAIN = "which has no single-chain path"


def without(*pairs: tuple[str, str]) -> list[dict]:
    """The 3.1 curated rows minus the given (format, term) pairs."""
    return [c for c in read_curated("3.1") if (c["format"], c["term"]) not in pairs]


@pytest.mark.parametrize(
    ("cell", "kind"),
    [
        ("package.keywords", "path"),
        (" title ", "path"),
        ("related_identifiers.isSupplementTo", "path"),
        ("identifiers / person.orcid / doi", "prose"),
        ("description, long_description", "prose"),
        ("dependencies, dev-dependencies, build-dependencies", "prose"),
        ("(identifiers)", "prose"),
        ("", "empty"),
        ("  ", "empty"),
    ],
)
def test_classify(cell: str, kind: str):
    assert classify(cell) == kind


def test_cells_join_by_name_and_type_not_position():
    files = read_dir(FIXTURE)
    cells = crosswalk_cells(files, CFF)
    assert cells[("schema:Thing", "identifier")] == "identifiers / person.orcid / doi"
    assert cells[("schema:Person", "identifier")] == "person.orcid / identifiers / doi"
    assert cells[("schema:Thing", "name")] == "title"

    # The same rows in reverse order: names still find their cells, and repeated names keep their order.
    header, *rows = files[CFF].splitlines()
    rows = [r for r in rows if not r.startswith(("identifier,", "name,"))][::-1] + [
        r for r in rows if r.startswith(("identifier,", "name,"))
    ]
    assert crosswalk_cells({**files, CFF: "\n".join([header, *rows])}, CFF) == cells


def test_third_repeat_and_one_column_rows():
    files = read_dir(FIXTURE)
    files["properties_description.csv"] += "schema:Foo,identifier,Text,x\n"
    files[CFF] = files[CFF].replace("name,title\n", "name\n") + "identifier,third\n"
    cells = crosswalk_cells(files, CFF)
    assert cells[("schema:Person", "identifier")] == "person.orcid / identifiers / doi"
    assert cells[("schema:Foo", "identifier")] == "third"
    assert cells[("schema:Thing", "name")] == ""


def test_property_counts_that_differ_get_no_cell():
    files = read_dir(FIXTURE)
    # The Thing row is gone, so the Person row is first: it must not join as Thing, but its own neighbours match.
    text = files[CFF].replace("identifier,identifiers / person.orcid / doi\n", "")
    cells = crosswalk_cells({**files, CFF: text}, CFF)
    assert {k: v for k, v in cells.items() if k[1] == "identifier"} == {
        ("schema:Person", "identifier"): "person.orcid / identifiers / doi"
    }
    assert cells[("schema:Person", "givenName")] == "person.given-names"


def test_each_row_with_its_neighbours_joins_when_counts_differ():
    files = read_dir(FIXTURE)
    # CodeMeta's main branch: the table gains a ContactPoint name row the crosswalks lack.
    files["properties_description.csv"] += "schema:ContactPoint,name,Text,The name of the contact point\n"
    cells = crosswalk_cells(files, CFF)
    assert cells[("schema:Thing", "name")] == "title"
    assert cells[("schema:Person", "name")] == "entity.name"
    assert ("schema:ContactPoint", "name") not in cells


def test_the_first_thing_row_joins_when_a_later_row_is_missing():
    files = read_dir(FIXTURE)
    # The Person row is gone instead: the Thing row still has its neighbours, so it joins alone.
    text = files[CFF].replace("identifier,person.orcid / identifiers / doi\n", "")
    cells = crosswalk_cells({**files, CFF: text}, CFF)
    assert cells[("schema:Thing", "identifier")] == "identifiers / person.orcid / doi"
    assert ("schema:Person", "identifier") not in cells


TABLE = "Parent Type,Property,Type,Description\n" + "".join(
    f"{p},{n},Text,d\n"
    for p, n in [
        ("schema:Thing", "id"),
        ("schema:Thing", "name"),
        ("schema:Thing", "url"),
        ("schema:ContactPoint", "name"),
    ]
)


@pytest.mark.parametrize(
    ("names", "k", "pair"),
    [
        (["a", "b", "c"], 0, (None, "b")),
        (["a", "b", "c"], 1, ("a", "c")),
        (["a", "b", "c"], 2, ("b", None)),
        (["a"], 0, (None, None)),
    ],
)
def test_neighbours_stops_at_both_ends(names: list[str], k: int, pair: tuple[str | None, str | None]):
    assert neighbours(names, k) == pair


@pytest.mark.parametrize(
    "crosswalk",
    [
        "Property,X\nid,i\nname,n\ndate,d\n",  # only the row before matches
        "Property,X\ndate,d\nname,n\nurl,u\n",  # only the row after matches
        "Property,X\nid,i\nname,n\nurl,u\nid,i\nname,m\nurl,u\nname,o\n",  # two occurrences have the neighbours
    ],
)
def test_a_thing_row_without_one_neighbour_match_gets_no_cell(crosswalk: str):
    files = {"properties_description.csv": TABLE, "crosswalks/X.csv": crosswalk}
    assert ("schema:Thing", "name") not in crosswalk_cells(files, "crosswalks/X.csv")


def test_a_later_occurrence_with_the_neighbours_joins():
    crosswalk = "Property,X\nname,n\ndate,d\nid,i\nname,m\nurl,u\nname,o\n"
    files = {"properties_description.csv": TABLE, "crosswalks/X.csv": crosswalk}
    assert crosswalk_cells(files, "crosswalks/X.csv")[("schema:Thing", "name")] == "m"


def test_a_first_thing_row_at_the_edge_gets_no_cell():
    table = (
        "Parent Type,Property,Type,Description\n"
        "schema:Thing,name,T,d\nschema:Thing,url,T,d\nschema:ContactPoint,name,T,d\n"
    )
    files = {"properties_description.csv": table, "crosswalks/X.csv": "Property,X\nname,n\nurl,u\n"}
    assert ("schema:Thing", "name") not in crosswalk_cells(files, "crosswalks/X.csv")


def test_crosswalk_rows_give_each_cell_its_first_line():
    files = read_dir(FIXTURE)
    text = 'Property,CFF\nname,"title\nand more"\nidentifier,first\nname,person\nidentifier,second\n'
    rows = crosswalk_rows({**files, CFF: text}, CFF)
    assert rows[("schema:Thing", "name")] == (2, "title\nand more")
    # The row after a two-line cell starts on line 4, and a repeated name keeps its own line.
    assert rows[("schema:Thing", "identifier")] == (4, "first")
    assert rows[("schema:Person", "name")] == (5, "person")
    assert rows[("schema:Person", "identifier")] == (6, "second")


@pytest.mark.parametrize("tag", curated_tags())
def test_export_equals_the_example_and_fits_the_schema(tag: str):
    mapping, findings = export(read_dir(ROOT / "tests/fixtures" / tag), tag)
    assert findings == []
    Draft202012Validator(SCHEMA).validate(mapping)
    assert mapping == json.loads((ROOT / f"examples/mapping-{tag}.json").read_text())


@pytest.mark.parametrize(
    ("fmt", "term", "expected"),
    [
        ("cargo", "name", "package.authors"),
        ("cff-1.2.0", "author.givenName", "person.given-names"),
        ("cff-1.2.0", "identifier", "identifiers / person.orcid / doi"),
        ("cargo", "description", ""),
        ("pep621", "name", None),
        ("codemeta", "name", None),
    ],
)
def test_export_keeps_original_crosswalk_cell(fmt: str, term: str, expected: str | None):
    mapping, findings = export(read_dir(FIXTURE), "3.1")
    assert findings == []
    row = next(r for r in mapping["rows"] if (r["format"], r["term"]) == (fmt, term))
    assert row["crosswalk_cell"] == expected


def test_export_keeps_crosswalk_cell_whitespace():
    files = read_dir(FIXTURE)
    files[CFF] = files[CFF].replace("name,title\n", "name, title \n")
    rows, _ = build_rows(files, "3.1", read_curated("3.1"))
    row = next(r for r in rows if (r["format"], r["term"]) == ("cff-1.2.0", "name"))
    assert row["crosswalk_cell"] == " title "
    assert row["path"] == "title"


def test_cell_paths_get_list_and_person_prefix():
    rows, _ = build_rows(read_dir(FIXTURE), "3.1", [])
    path = {(r["format"], r["term"]): r["path"] for r in rows}
    assert path["cff-1.2.0", "author"] == "authors[]"
    assert path["cff-1.2.0", "author.givenName"] == "authors[].given-names"
    assert path["zenodo", "author.@id"] == "creators[].ORCID"
    assert path["npm", "author"] == "author"
    assert path["codemeta", "contributor.@id"] == "contributor[].@id"
    assert path["zenodo", "datePublished"] == "publication_date"


def test_swhid_rows_sit_beside_the_doi():
    rows, findings = build_rows(read_dir(FIXTURE), "3.1", read_curated("3.1"))
    path = {(r["format"], r["term"]): r["path"] for r in rows}
    assert findings == []
    assert path["cff-1.2.0", "swhid"] == "identifiers[type=swh].value"
    assert path["codemeta", "swhid"] == path["codemeta", "identifier"] == "identifier"
    assert path["zenodo", "swhid"] == "related_identifiers[scheme=swh].identifier"


def test_datacite_xml_write_profile_is_not_a_rest_read_mapping() -> None:
    profile = json.loads((ROOT / "examples/datacite-xml-write-4.7.json").read_text("utf-8"))
    slots = profile["slots"]
    assert profile["schema"] == "https://schema.datacite.org/meta/kernel-4.7/metadata.xsd"
    assert slots["codeRepository"] == [
        {
            "element": "relatedIdentifiers/relatedIdentifier",
            "fixed": {"relationType": "IsSupplementTo", "relatedIdentifierType": "URL"},
        }
    ]
    assert slots["license"] == [
        {
            "element": "rightsList/rights",
            "attribute": "rightsURI",
            "spdx": {
                "attribute": "rightsIdentifier",
                "fixed": {"rightsIdentifierScheme": "SPDX", "schemeURI": "https://spdx.org/licenses/"},
            },
        }
    ]
    for tag in curated_tags():
        rest = {r["term"]: r["path"] for r in read_curated(tag) if r["format"] == "datacite"}
        shipped = json.loads((ROOT / f"examples/mapping-{tag}.json").read_text("utf-8"))["rows"]
        terms = {r["term"] for r in shipped if r["format"] == "datacite"}
        assert slots.keys() <= terms, "a write slot names a term the datacite mapping lacks"
        assert rest["codeRepository"] is None
        assert rest["license"] == "rightsList[rightsIdentifierScheme=SPDX].rightsUri"


@pytest.mark.parametrize(
    ("spdx_id", "uri", "read"),
    [
        ("MIT", "https://spdx.org/licenses/MIT.html", ["https://spdx.org/licenses/MIT.html"]),
        (None, "https://example.org/terms", []),
    ],
)
def test_the_datacite_license_slot_round_trips_through_the_read_path(spdx_id: str | None, uri: str, read: list):
    """A licence written with its SPDX id reads back; DataCite's REST JSON spells the XML's rightsURI rightsUri."""
    (slot,) = json.loads((ROOT / "examples/datacite-xml-write-4.7.json").read_text("utf-8"))["slots"]["license"]
    attributes = {slot["attribute"]: uri}
    if spdx_id:
        attributes |= {slot["spdx"]["attribute"]: spdx_id, **slot["spdx"]["fixed"]}
    rest = {"rightsList": [{"rightsUri" if k == "rightsURI" else k: v for k, v in attributes.items()}]}
    for tag in curated_tags():
        path = {r["term"]: r["path"] for r in read_curated(tag) if r["format"] == "datacite"}["license"]
        assert resolve(rest, path) == read


@pytest.mark.parametrize(
    ("profile", "schema"),
    [
        ("examples/datacite-xml-write-4.7.json", "datacite-xml-write.schema.json"),
        ("examples/bibliography-write-1.json", "bibliography-write.schema.json"),
    ],
)
def test_each_write_profile_holds_to_its_schema(profile: str, schema: str):
    data = json.loads((ROOT / profile).read_text("utf-8"))
    validator = Draft202012Validator(json.loads((ROOT / "src/codemeta_drift" / schema).read_text("utf-8")))
    Draft202012Validator.check_schema(validator.schema)
    validator.validate(data)
    assert not validator.is_valid({**data, "schema_version": 2})
    assert not validator.is_valid({**data, "unknown": {}})
    assert not validator.is_valid({k: v for k, v in data.items() if k != "schema_version"})


@pytest.mark.parametrize("tag", curated_tags())
def test_the_codemeta_version_row_also_reads_software_version(tag: str):
    """schema:softwareVersion is a CodeMeta term too: a file holding only it still has a version."""
    rows = {(r["format"], r["term"]): r for r in read_curated(tag)}
    assert rows["codemeta", "version"]["path"] == "version | softwareVersion"


@pytest.mark.parametrize(("fmt", "label"), [("zenodo", "crosswalks/Zenodo.csv"), ("cff-1.2.0", CFF)])
def test_swhid_on_the_doi_path_is_shared_outside_codemeta(fmt: str, label: str):
    """Only codemeta.json holds the SWHID and the DOI in one key; elsewhere that path is a wrong row."""
    curated = [c | {"path": "doi"} if (c["format"], c["term"]) == (fmt, "swhid") else c for c in read_curated("3.1")]
    _, findings = build_rows(read_dir(FIXTURE), "3.1", curated)
    assert [str(f) for f in findings] == [f"PATH_SHARED {label}: swhid: 'doi' overlaps identifier's 'doi'"]


def test_contributor_cells_derive_like_author_cells():
    rows, findings = build_rows(
        read_dir(FIXTURE), "3.1", without(("npm", "contributor"), ("cff-1.2.0", "contributor.givenName"))
    )
    path = {(r["format"], r["term"]): r["path"] for r in rows}
    assert path["npm", "contributor"] == "contributors"
    detail = "cell 'person.given-names' is relative to contributor, which has no single-chain path"
    assert [str(f) for f in findings] == [f"CELL_NO_AUTHOR {CFF}: contributor.givenName: {detail}"]


@pytest.mark.parametrize("people", ["creators[] | contributors[]", "authors[] + maintainers[]"])
def test_a_person_sub_term_needs_a_single_chain_person_path(people: str):
    assert derive(FORMATS["cff-1.2.0"], "author.givenName", "person.given-names", {"author": people}) is None
    assert derive(FORMATS["cff-1.2.0"], "author.givenName", "person.given-names", {"author": "authors[]"}) == (
        "authors[].given-names"
    )


def test_prose_and_empty_cells_without_a_curated_row_are_refused():
    rows, findings = build_rows(read_dir(FIXTURE), "3.1", without(("cff-1.2.0", "license"), ("cargo", "description")))
    assert [str(f) for f in findings] == [
        f"CELL_PROSE {CFF}: license: prose cell 'license / license-url', and no curated row",
        "CELL_EMPTY crosswalks/Cargo.csv: description: empty cell, no curated row",
    ]
    assert len(rows) == 908


def test_curated_row_that_repeats_the_cell_is_refused():
    row = {"format": "npm", "term": "keywords", "path": "keywords", "cell": "keywords", "reason": "x"}
    _, findings = build_rows(read_dir(FIXTURE), "3.1", [*read_curated("3.1"), row])
    assert [str(f) for f in findings] == [
        "CURATED_REPEATS crosswalks/NodeJS.csv: keywords: curated row repeats the cell 'keywords'"
    ]


def test_curated_row_whose_cell_changed_is_stale():
    files = read_dir(FIXTURE)
    files["crosswalks/Cargo.csv"] = files["crosswalks/Cargo.csv"].replace("package.keyword\n", "package.tags\n")
    _, findings = build_rows(files, "3.1", read_curated("3.1"))
    assert [str(f) for f in findings] == [
        (
            "CURATED_STALE crosswalks/Cargo.csv: keywords: the curated row is for the cell 'package.keyword', "
            "the cell is now 'package.tags'"
        ),
    ]


def test_unknown_and_duplicate_curated_rows_are_reported():
    curated = read_curated("3.1")
    typo = {"format": "cff-1.2.0", "term": "author.@ID", "path": "authors[].orcid", "reason": "x"}
    _, findings = build_rows(read_dir(FIXTURE), "3.1", [*curated, typo, curated[0]])
    assert [str(f) for f in findings] == [
        "CURATED_DUPLICATE curated.json: author.@id: second row for cff-1.2.0",
        "CURATED_UNUSED curated.json: author.@ID: no cff-1.2.0 row has this term",
    ]


def test_a_citation_row_is_named_by_its_own_file_and_index():
    curated = read_curated("3.1")
    citation = [c for c in curated if c.get("file") == "citation-crosswalks.json"]
    _, findings = build_rows(read_dir(FIXTURE), "3.1", [*curated, citation[0]])
    assert [str(f) for f in findings] == ["CURATED_DUPLICATE citation-crosswalks.json: name: second row for crossref"]
    broken = [{k: v for k, v in c.items() if k != "reason"} if c is citation[1] else c for c in curated]
    with pytest.raises(ValueError, match=r"^citation-crosswalks\.json: row 2 has no reason$"):
        build_rows(read_dir(FIXTURE), "3.1", broken)


@pytest.mark.parametrize("path", ["project/description", "!!!", "a | b |"])
def test_curated_path_outside_the_grammar_is_refused(path: str):
    row = {"format": "pep621", "term": "description", "path": path, "reason": "x"}
    _, findings = build_rows(read_dir(FIXTURE), "3.1", [*without(("pep621", "description")), row])
    assert [str(f) for f in findings] == [f"CURATED_PATH pep621: description: {path!r} is not a path"]


def test_curated_row_without_a_reason_names_the_file():
    curated = [
        {k: v for k, v in c.items() if k not in {"path", "reason"}} if i == 2 else c
        for i, c in enumerate(read_curated("3.1"))
    ]
    with pytest.raises(ValueError, match=r"curated\.json: row 3 has no path, reason$"):
        build_rows(read_dir(FIXTURE), "3.1", curated)


def test_unknown_tag_names_it():
    with pytest.raises(KeyError, match=r"9\.9"):
        read_curated("9.9")


def test_curated_row_keeps_see_also_and_comment():
    row = {
        "format": "pep621",
        "term": "name",
        "path": "project.name",
        "reason": "x",
        "see_also": "https://a",
        "comment": "c",
    }
    rows, _ = build_rows(read_dir(FIXTURE), "3.1", [*without(("pep621", "name")), row])
    assert next(r for r in rows if r["format"] == "pep621" and r["term"] == "name") == {
        "format": "pep621",
        "term": "name",
        "path": "project.name",
        "source": "curated:x",
        "crosswalk_cell": None,
        "see_also": "https://a",
        "comment": "c",
    }


def test_missing_crosswalk_or_curated_row_is_refused():
    files = {p: t for p, t in read_dir(FIXTURE).items() if p != "crosswalks/Zenodo.csv"}
    _, findings = build_rows(files, "3.1", without(("pep621", "name")))
    assert "CELL_MISSING pep621: name: no crosswalk, and no curated row" in map(str, findings)
    assert "CELL_MISSING crosswalks/Zenodo.csv: name: no cell joined to the property table, and no curated row" in map(
        str, findings
    )


def test_shared_paths_checks_each_alternative_both_ways():
    rows = [
        {"term": "name", "path": "x | y"},
        {"term": "version", "path": "z | w"},
        {"term": "identifier", "path": "list.id"},
        {"term": "author", "path": "list[]"},
        {"term": "license", "path": "p.q"},
        {"term": "description", "path": "y"},
        {"term": "keywords", "path": "p"},
        {"term": "swhid", "path": "list.id"},
    ]
    # In codemeta, swhid shares identifier's path on purpose: both are values of one property, told apart by spelling.
    assert [f.detail for f in shared_paths("f", "codemeta", rows)] == [
        "'list[]' overlaps identifier's 'list.id'",
        "'y' overlaps name's 'y'",
        "'p' overlaps license's 'p.q'",
        "'list.id' overlaps author's 'list[]'",
    ]


def test_wrong_path_shaped_cells_shared_by_two_terms_are_refused():
    """Without their curated rows, Cargo name and npm identifier read paths of other terms."""
    _, findings = build_rows(read_dir(FIXTURE), "3.1", without(("cargo", "name"), ("npm", "identifier")))
    assert [str(f) for f in findings] == [
        "PATH_SHARED crosswalks/Cargo.csv: author: 'package.authors[]' overlaps name's 'package.authors'",
        "PATH_SHARED crosswalks/NodeJS.csv: identifier: 'name' overlaps name's 'name'",
    ]


def test_sub_term_without_an_author_row_says_so():
    files = read_dir(FIXTURE)
    files[CFF] = files[CFF].replace("author,authors\n", "")
    _, findings = build_rows(files, "3.1", read_curated("3.1"))
    assert [str(f) for f in findings] == [
        f"CELL_MISSING {CFF}: author: no cell joined to the property table, and no curated row",
        f"CELL_NO_AUTHOR {CFF}: author.givenName: cell 'person.given-names' is relative to author, {NO_CHAIN}",
        f"CELL_NO_AUTHOR {CFF}: author.familyName: cell 'person.family-names' is relative to author, {NO_CHAIN}",
    ]


def test_a_cell_that_already_reads_as_a_list_is_refused():
    files = read_dir(FIXTURE)
    files[CFF] = files[CFF].replace("author,authors\n", "author,authors[]\n")
    rows, findings = build_rows(files, "3.1", read_curated("3.1"))
    assert [str(f) for f in findings] == [
        f"CELL_PATH {CFF}: author: cell 'authors[]' gives 'authors[][]', which is not a path",
        f"CELL_NO_AUTHOR {CFF}: author.givenName: cell 'person.given-names' is relative to author, {NO_CHAIN}",
        f"CELL_NO_AUTHOR {CFF}: author.familyName: cell 'person.family-names' is relative to author, {NO_CHAIN}",
    ]
    assert not [r for r in rows if r["path"] and "[][]" in r["path"]]


@pytest.mark.parametrize("tag", curated_tags())
def test_cli_export_reads_the_tag_and_writes_the_example(tag: str, repo: Path, tmp_path: Path):
    """The working tree has an edit, so the rows must come from the tag; the bytes are the example's.

    Consumers pin each example's sha256, so key order, indent, escaping and the last newline all count.
    """
    cargo = repo / "crosswalks/Cargo.csv"
    cargo.write_text(cargo.read_text().replace("version,package.version", "version,see the docs"))
    out = tmp_path / "mapping.json"
    assert main(["export", str(repo), "--tag", tag, "--out", str(out), "--schemas", str(SCHEMAS)]) == 0
    assert out.read_bytes() == (ROOT / f"examples/mapping-{tag}.json").read_bytes()


@pytest.mark.parametrize(
    ("case", "why"), [("not-a-repo", "not a git repository"), ("repo-without-tag", "Needed a single revision")]
)
def test_cli_export_without_the_tag_exits_3(
    case: str, why: str, tmp_path: Path, git: Callable[..., None], capsys: pytest.CaptureFixture[str]
):
    shutil.copytree(FIXTURE, tmp_path, dirs_exist_ok=True)
    if case == "repo-without-tag":
        git(tmp_path, "init", "-q")
        git(tmp_path, "add", "-A")
        git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "3.1")
    assert main(["export", str(tmp_path), "--tag", "3.1"]) == 3
    err = capsys.readouterr().err
    assert err.startswith(f"codemeta-drift: cannot read {tmp_path} at tag 3.1: fatal:")
    assert why in err


def test_cli_export_lists_refused_cells(tagged: Callable, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    files = read_dir(FIXTURE)
    files[CFF] = files[CFF].replace("description,abstract", "description,abstract / summary")
    out = tmp_path / "out.json"
    assert main(["export", str(tagged(files)), "--tag", "3.1", "--out", str(out), "--schemas", str(SCHEMAS)]) == 1
    out_text, err = capsys.readouterr()
    assert out_text == ""  # standard output, often redirected to the export file, stays empty
    assert err == f"CELL_PROSE {CFF}: description: prose cell 'abstract / summary', and no curated row\n"
    assert not out.exists()


@pytest.mark.parametrize("source", ["properties_description.csv", "codemeta_all.jsonld", "codemeta.jsonld"])
def test_cli_export_refuses_an_unknown_range_type(
    source: str, tagged: Callable[[dict[str, str]], Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    files = read_dir(FIXTURE)
    if source == "properties_description.csv":
        files[source] = files[source].replace("name,Text,", "name,Text or EntryPoint,", 1)
        term = "name"
    elif source == "codemeta.jsonld":
        term = "EntryPoint"
        context = json.loads(files[source])
        context["@context"][term] = {"@id": "schema:EntryPoint"}
        files[source] = json.dumps(context)
    else:
        term = "buildInstructions"
        files[source] = json.dumps(
            {
                "@graph": [
                    {
                        "@id": "codemeta:buildInstructions",
                        "rdfs:label": term,
                        "schema:rangeIncludes": [{"@id": "schema:URL"}, {"@id": "schema:EntryPoint"}],
                    }
                ]
            }
        )
    out = tmp_path / "out.json"
    assert main(["export", str(tagged(files)), "--tag", "3.1", "--json", "--out", str(out)]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["mapping"] is None
    assert [(f["code"], f["file"], f["term"]) for f in report["findings"]] == [("RANGE_UNKNOWN_TYPE", source, term)]
    assert "EntryPoint" in report["findings"][0]["detail"]
    assert not out.exists()


@pytest.mark.parametrize(("cell", "ranges"), [("", None), ("schema:String", ["Text"])])
def test_cli_export_writes_despite_an_empty_or_nonstandard_range(
    cell: str, ranges: list[str] | None, tagged: Callable[[dict[str, str]], Path], tmp_path: Path
):
    """An empty or nonstandard range type (RANGE_MISSING, RANGE_NONSTANDARD_TYPE) does not block the export."""
    files = read_dir(FIXTURE)
    source = "properties_description.csv"
    files[source] = files[source].replace("schema:Thing,name,Text,", f"schema:Thing,name,{cell},", 1)
    files[source] = files[source].replace("schema:Person,name,Text,", f"schema:Person,name,{cell},", 1)
    out = tmp_path / "out.json"
    assert main(["export", str(tagged(files)), "--tag", "3.1", "--out", str(out)]) == 0
    assert json.loads(out.read_text())["term_ranges"].get("name") == ranges


def test_cli_export_path_not_in_schema_exits_1_and_writes_nothing(repo: Path, tmp_path: Path):
    schemas = tmp_path / "schemas"
    shutil.copytree(SCHEMAS, schemas)
    (schemas / "package.json").write_text('{"type": "object"}')
    out = tmp_path / "out.json"
    assert main(["export", str(repo), "--tag", "3.1", "--out", str(out), "--schemas", str(schemas)]) == 1
    assert not out.exists()


@pytest.mark.parametrize("name", ["properties_description.csv", "codemeta.jsonld"])
def test_cli_export_without_the_property_table_or_context_exits_3(
    tagged: Callable, capsys: pytest.CaptureFixture[str], name: str
):
    files = {p: t for p, t in read_dir(FIXTURE).items() if p != name}
    assert main(["export", str(tagged(files)), "--tag", "3.1"]) == 3
    assert name in capsys.readouterr().err


def test_cli_export_bad_schemas_dir_exits_3_and_names_the_file(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    assert main(["export", str(repo), "--tag", "3.1", "--schemas", str(tmp_path / "none")]) == 3
    assert str(tmp_path / "none" / "cff-1.2.0.json") in capsys.readouterr().err


def test_cli_export_unwritable_out_exits_3_and_names_the_file(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    out = tmp_path / "no-dir" / "out.json"
    assert main(["export", str(repo), "--tag", "3.1", "--out", str(out)]) == 3
    assert capsys.readouterr().err.startswith(f"codemeta-drift: cannot read or write {out}: FileNotFoundError:")


def test_cli_export_bad_curated_row_exits_3_and_names_the_file(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    rows = [{k: v for k, v in c.items() if k != "reason"} for c in read_curated("3.1")]
    monkeypatch.setattr(export_module, "read_curated", lambda _: rows)
    assert main(["export", str(repo), "--tag", "3.1"]) == 3
    assert "ValueError: curated.json: row 1 has no reason" in capsys.readouterr().err


@pytest.mark.parametrize("args", [["--tag", "9.9"], ["--tag", "../3.1"]])
def test_cli_export_exits_2(args: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    assert main(["export", str(tmp_path), *args]) == 2
    assert capsys.readouterr().err == f"codemeta-drift: no curated rows for {args[1]}; have 3.1, 4.0\n"


def test_cli_export_prints_from_the_current_directory(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.chdir(repo)
    monkeypatch.setattr("sys.argv", ["codemeta-drift", "export", "--tag", "3.1"])
    assert main() == 0
    assert capsys.readouterr().out == EXAMPLE_FILE.read_text()


def test_plain_check_still_runs():
    assert main([str(FIXTURE)]) == 1


def test_help_names_the_export_subcommand(capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit):
        main(["--help"])
    assert "codemeta-drift export" in capsys.readouterr().out


@pytest.mark.parametrize("tag", curated_tags())
def test_placeholder_keys_are_not_property_names(tag: str):
    """A term in NO_PROPERTY has a key no crosswalk cell may join to, so the property table must never list it."""
    properties = {row[1] for _, row in table_rows(read_dir(ROOT / "tests/fixtures" / tag))}
    assert not {key for term in NO_PROPERTY for _, key in [TERMS[term]]} & properties


@pytest.mark.parametrize(
    ("tags", "ordered"),
    [(["10.0", "3.1", "4.0"], ["3.1", "4.0", "10.0"]), (["3.10", "3.9", "4.0"], ["3.9", "3.10", "4.0"])],
)
def test_curated_tags_are_in_version_order(
    tags: list[str], ordered: list[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    (tmp_path / "curated.json").write_text(json.dumps({"codemeta_tags": tags, "rows": []}))
    monkeypatch.setattr(export_module, "PACKAGE", tmp_path)
    assert export_module.curated_tags() == ordered
    assert export_module.latest_tag() == ordered[-1]


def test_a_format_starts_at_its_since_tag():
    assert {"gitlab", "code-json-2.0"}.isdisjoint(export_module.formats("3.1"))
    assert {"gitlab", "code-json-2.0"} <= export_module.formats("4.0").keys()
    assert {"gitlab", "code-json-2.0"} <= export_module.formats("10.0").keys()


def test_the_guide_defines_every_citation_term():
    docs = (ROOT / "docs/mapping-export.md").read_text("utf-8")
    table = docs.partition("curated citation terms where a mapping was reviewed.\n\n")[2].partition("\n\n")[0]
    first = [line.split(" | ")[0] for line in table.splitlines()[2:]]
    assert {term for cell in first for term in re.findall(r"`([^`]+)`", cell)} == set(CITATION_TERMS)


def test_format_lists_match_the_formats():
    """The schema's format description and the docs' row order each list every format; test_site checks the labels."""
    described = SCHEMA["$defs"]["row"]["properties"]["format"]["description"]
    listed = described.removeprefix("Stable format id: ").split(". ")[0].split(", ")
    docs = " ".join((ROOT / "docs/mapping-export.md").read_text("utf-8").split())
    order = re.search(r"in the order (`.*?`), and within a format", docs)
    assert order
    assert listed == list(FORMATS)
    assert re.findall(r"`([a-z0-9.-]+)`", order[1]) == list(FORMATS)


@pytest.mark.parametrize("tag", ["3.1", "4.0"])
def test_reordering_the_context_keeps_the_export_bytes(tag: str):
    """The export is pinned by its sha256, so a reordered codemeta.jsonld must not change it."""
    files = read_dir(ROOT / "tests/fixtures" / tag)
    mapping, _ = export(files, tag)
    assert list(mapping["term_ranges"]) == sorted(mapping["term_ranges"])
    context = json.loads(files["codemeta.jsonld"])
    context["@context"] = dict(reversed(context["@context"].items()))
    reordered, _ = export({**files, "codemeta.jsonld": json.dumps(context)}, tag)
    assert json.dumps(reordered) == json.dumps(mapping)


def curated_copy(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *extra: dict, tags: list[str] | None = None) -> None:
    """Point the package at a copy of its curated files, with ``extra`` rows appended and ``tags`` as codemeta_tags."""
    for name in ("curated.json", "citation-crosswalks.json"):
        shutil.copy(export_module.PACKAGE / name, tmp_path / name)
    data = json.loads((tmp_path / "curated.json").read_text("utf-8"))
    data["rows"] += extra
    data["codemeta_tags"] = tags or data["codemeta_tags"]
    (tmp_path / "curated.json").write_text(json.dumps(data), "utf-8")
    monkeypatch.setattr(export_module, "PACKAGE", tmp_path)


def test_a_new_tag_keeps_every_row_its_formats_have(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """A row with no until carries to the next CodeMeta tag; a format that starts at 4.0 keeps its rows."""
    curated_copy(monkeypatch, tmp_path, tags=["3.1", "4.0", "9.9"])
    keys = {tag: [(c["format"], c["term"]) for c in read_curated(tag)] for tag in ("3.1", "4.0", "9.9")}
    assert keys["9.9"] == keys["4.0"]
    assert {fmt for fmt, _ in keys["9.9"]} - {fmt for fmt, _ in keys["3.1"]} == {"gitlab", "code-json-2.0"}


def test_since_and_until_give_each_tag_one_row():
    reasons = {
        tag: [c["reason"] for c in read_curated(tag) if (c["format"], c["term"]) == ("zenodo", "contributor")]
        for tag in ("3.1", "4.0")
    }
    assert len(reasons["3.1"]) == len(reasons["4.0"]) == 1
    assert "maintainer" not in reasons["3.1"][0]
    assert "maintainer" in reasons["4.0"][0]


def test_a_bad_curated_row_is_named_by_its_row_in_the_file():
    """The 3.1 rows skip the 4.0-only ones, so the message counts rows of curated.json, not of the tag's rows."""
    last = len(json.loads((export_module.PACKAGE / "curated.json").read_text("utf-8"))["rows"])
    curated = read_curated("3.1")
    tagged = [c for c in curated if "file" not in c]
    broken = [{k: v for k, v in c.items() if k != "reason"} if c is tagged[-1] else c for c in curated]
    with pytest.raises(ValueError, match=rf"^curated\.json: row {last} has no reason$"):
        build_rows(read_dir(FIXTURE), "3.1", broken)


ROW = {"format": "zenodo", "term": "version", "path": "metadata.version", "reason": "x"}


@pytest.mark.parametrize(
    ("row", "why"),
    [
        ({**ROW, "format": "zenodoo"}, "has format 'zenodoo', not a format id"),
        ({**ROW, "until": "3.0"}, "has until '3.0', not one of codemeta_tags"),
        ({**ROW, "since": "9.9"}, "has since '9.9', not one of codemeta_tags"),
        ({**ROW, "since": "4.0", "until": "3.1"}, "has since '4.0' after until '3.1'"),
        ({k: v for k, v in ROW.items() if k != "format"}, "has no format"),
        ({**{k: v for k, v in ROW.items() if k != "term"}, "until": "3.1"}, "has no term"),
    ],
)
def test_a_curated_row_no_tag_can_use_is_refused(row: dict, why: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Every row is checked before the tag picks its rows, so a typo cannot drop a row from every export."""
    curated_copy(monkeypatch, tmp_path, row)
    last = len(json.loads((tmp_path / "curated.json").read_text("utf-8"))["rows"])
    for tag in curated_tags():
        with pytest.raises(ValueError, match=rf"^curated\.json: row {last} {re.escape(why)}$"):
            read_curated(tag)


@pytest.mark.parametrize(
    "bounds", [{"until": "3.1"}, {"since": "3.1", "until": "3.1"}], ids=["until", "since-and-until"]
)
@pytest.mark.parametrize("fmt", ["gitlab", "code-json-2.0"])
def test_a_curated_row_that_ends_before_its_format_starts_is_refused(
    fmt: str, bounds: dict, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """The 3.1 export has no rows for a format that starts at 4.0, and 4.0 is past the row's until."""
    curated_copy(monkeypatch, tmp_path, {**ROW, "format": fmt, **bounds})
    last = len(json.loads((tmp_path / "curated.json").read_text("utf-8"))["rows"])
    for tag in curated_tags():
        with pytest.raises(ValueError, match=rf"^curated\.json: row {last} ends before format '{fmt}' starts at 4\.0$"):
            read_curated(tag)


def test_a_curated_row_that_ends_where_its_format_starts_is_kept(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    curated_copy(monkeypatch, tmp_path, {**ROW, "format": "gitlab", "until": "4.0"})
    last = len(json.loads((tmp_path / "curated.json").read_text("utf-8"))["rows"])
    assert [c["row"] for c in read_curated("4.0") if c.get("row") == last] == [last]


def test_a_row_whose_since_is_its_until_is_for_that_tag_only(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    curated_copy(monkeypatch, tmp_path, {**ROW, "since": "4.0", "until": "4.0"})
    last = len(json.loads((tmp_path / "curated.json").read_text("utf-8"))["rows"])
    assert [c["row"] for c in read_curated("4.0") if c.get("row") == last] == [last]
    assert [c["row"] for c in read_curated("3.1") if c.get("row") == last] == []
