import copy
import io
import json
from pathlib import Path

import pytest

from codemeta_drift.cli import main
from codemeta_drift.diff import diff, text, validate_terms

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/mapping-4.0.json"
# The 4.0 rows #168 changed, as v0.11.0 shipped them ("old") and as that PR left them ("new").
PR168 = json.loads((Path(__file__).parent / "fixtures/mapping-4.0-pr168-rows.json").read_text("utf-8"))


def _with_rows(mapping: dict, rows: list[dict]) -> dict:
    """``mapping`` with each of ``rows`` in place of the row with its format and term."""
    by_key = {(r["format"], r["term"]): r for r in rows}
    out = copy.deepcopy(mapping)
    out["rows"] = [by_key.get((r["format"], r["term"]), r) for r in out["rows"]]
    return out


@pytest.fixture
def pr168(tmp_path: Path) -> tuple[Path, Path]:
    """The 4.0 export before and after #168, as files."""
    base = json.loads(EXAMPLE.read_text("utf-8"))
    paths = []
    for side in ("old", "new"):
        path = tmp_path / f"{side}.json"
        path.write_text(json.dumps(_with_rows(base, PR168[side])), "utf-8")
        paths.append(path)
    return paths[0], paths[1]


def test_the_pr168_diff_names_every_changed_row_and_path(pr168: tuple[Path, Path]):
    old, new = (json.loads(p.read_text("utf-8")) for p in pr168)
    result = diff(old, new)
    assert result["added"] == result["removed"] == []
    assert result["context_terms"] == {"added": [], "removed": []}
    assert result["term_ranges"] == {}
    assert len(result["changed"]) == 11
    paths = {(c["format"], c["term"]): c["changes"]["path"] for c in result["changed"] if "path" in c["changes"]}
    assert paths == {
        ("datacite", "codeRepository"): [
            "relatedIdentifiers[relationType=IsSupplementTo].relatedIdentifier | url",
            None,
        ],
        ("datacite", "license"): ["rightsList[].rightsUri", "rightsList[rightsIdentifierScheme=SPDX].rightsUri"],
        ("datacite", "swhid"): ["relatedIdentifiers[relatedIdentifierType=SWHID].relatedIdentifier", None],
        ("github", "author"): ["owner.login", None],
        ("gitlab", "author"): ["owner.name", None],
        ("r-description", "codeRepository"): ["URL", None],
        ("ruby-gem", "codeRepository"): ["homepage", "metadata.source_code_uri"],
    }
    # A field one side lacks compares as null: datacite license gained a kind.
    [license_] = [c for c in result["changed"] if c["term"] == "license"]
    assert license_["changes"]["kind"] == [None, "scope"]


def test_rows_context_terms_and_term_ranges_added_and_removed():
    row = {"format": "cargo", "term": "name", "path": "package.name", "source": "s", "crosswalk_cell": "name"}
    old = {"context_terms": ["a", "b"], "term_ranges": {"a": ["Text"], "b": ["URL"]}, "rows": [row]}
    gone = {**row, "term": "version"}
    new = {
        "context_terms": ["b", "c"],
        "term_ranges": {"b": ["URL", "Text"], "c": ["Text"]},
        "rows": [{**row, "format": "pep621"}],
    }
    old["rows"].append(gone)
    result = diff(old, new)
    assert result["added"] == [{**row, "format": "pep621"}]
    assert result["removed"] == [row, gone]
    assert result["changed"] == []
    assert result["context_terms"] == {"added": ["c"], "removed": ["a"]}
    assert result["term_ranges"] == {"a": [["Text"], None], "b": [["URL"], ["URL", "Text"]], "c": [None, ["Text"]]}


def test_an_export_without_context_terms_or_term_ranges_compares_as_empty():
    """Exports before mapping schema 1.11 have no term_ranges."""
    full = {"context_terms": ["a"], "term_ranges": {"a": ["Text"]}, "rows": []}
    assert diff({"rows": []}, full)["term_ranges"] == {"a": [None, ["Text"]]}
    assert diff(full, {"rows": []})["context_terms"] == {"added": [], "removed": ["a"]}


def test_the_text_marks_each_kind_of_change():
    row = {"format": "cargo", "term": "name", "path": "package.name"}
    result = {
        "added": [{**row, "term": "author", "path": "package.authors[]"}],
        "removed": [row],
        "changed": [{"format": "npm", "term": "name", "changes": {"path": ["name", "naïve"]}}],
        "context_terms": {"added": ["b"], "removed": ["a"]},
        "term_ranges": {"b": [["Text"], ["URL"]]},
    }
    assert text(result) == (
        '+ cargo author: "package.authors[]"\n'
        '- cargo name: "package.name"\n'
        '~ npm name: path: "name" -> "naïve"\n'
        "+ context_terms: b\n"
        "- context_terms: a\n"
        '~ term_ranges b: ["Text"] -> ["URL"]\n'
    )


def test_the_text_diff_has_one_line_per_change_and_exits_0(
    pr168: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
):
    assert main(["export", "diff", *map(str, pr168)]) == 0
    out = capsys.readouterr().out
    assert '~ ruby-gem codeRepository: path: "homepage" -> "metadata.source_code_uri"' in out.splitlines()
    assert '~ datacite license: kind: null -> "scope"' in out.splitlines()
    assert all(line.startswith("~ ") for line in out.splitlines())


def test_json_prints_one_report_with_the_documented_keys(pr168: tuple[Path, Path], capsys: pytest.CaptureFixture[str]):
    assert main(["export", "diff", *map(str, pr168), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert set(report) == {"schema_version", "added", "removed", "changed", "context_terms", "term_ranges", "errors"}
    assert len(report["changed"]) == 11
    assert report["errors"] == []


@pytest.mark.parametrize("flags", [[], ["--json"]])
def test_identical_inputs_give_an_empty_diff(flags: list[str], capsys: pytest.CaptureFixture[str]):
    assert main(["export", "diff", str(EXAMPLE), str(EXAMPLE), *flags]) == 0
    out = capsys.readouterr().out
    if not flags:
        assert out == ""
        return
    report = json.loads(out)
    assert report["added"] == report["removed"] == report["changed"] == []
    assert report["context_terms"] == {"added": [], "removed": []}
    assert report["term_ranges"] == {}


def test_a_file_that_is_not_a_mapping_exits_3(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    (tmp_path / "bad.json").write_text("[]", "utf-8")
    assert main(["export", "diff", str(tmp_path / "bad.json"), str(EXAMPLE), "--json"]) == 3
    [error] = json.loads(capsys.readouterr().out)["errors"]
    assert "bad.json" in error["message"]


def test_export_help_points_to_export_diff(capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit):
        main(["export", "--help"])
    assert "codemeta-drift export diff --help to compare two exports" in capsys.readouterr().out


@pytest.mark.parametrize("bad_side", [0, 1])
@pytest.mark.parametrize(
    "field",
    [
        {"context_terms": "name"},
        {"context_terms": [1]},
        {"term_ranges": []},
        {"term_ranges": {"name": "Text"}},
        {"term_ranges": {"name": [1]}},
        {"context_terms": ["x\n- context_terms: fake"]},
        {"context_terms": ["Name"]},
        {"term_ranges": {"x\n- context_terms: fake": ["Text"]}},
    ],
)
def test_a_malformed_term_list_is_blamed_on_its_own_file(
    bad_side: int, field: dict, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    paths = [tmp_path / "old.json", tmp_path / "new.json"]
    good = json.loads(EXAMPLE.read_text("utf-8"))
    for i, path in enumerate(paths):
        path.write_text(json.dumps({**good, **field} if i == bad_side else good), "utf-8")
    assert main(["export", "diff", *map(str, paths), "--json"]) == 3
    [error] = json.loads(capsys.readouterr().out)["errors"]
    assert error["message"].startswith(f"cannot read {paths[bad_side]}: ValueError: mapping {next(iter(field))} must ")


def test_an_export_without_context_terms_or_term_ranges_is_valid():
    validate_terms({"rows": []})


@pytest.mark.parametrize("field", ['x\n+ npm license: "forged"', "Path", "see-also"])
def test_a_row_field_name_text_output_cannot_print_raw_is_refused(
    field: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    """``text`` prints a changed field's name raw, so a newline in one would forge an added row."""
    old, new = tmp_path / "old.json", tmp_path / "new.json"
    good = json.loads(EXAMPLE.read_text("utf-8"))
    old.write_text(json.dumps(good), "utf-8")
    good["rows"][0][field] = "y"
    new.write_text(json.dumps(good), "utf-8")
    assert main(["export", "diff", str(old), str(new)]) == 3
    assert capsys.readouterr().err == (
        f"codemeta-drift: cannot read {new}: ValueError: "
        "mapping row 1 has a field name other than lowercase letters and _\n"
    )


def test_both_sides_from_standard_input_is_a_usage_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setattr("sys.stdin", io.StringIO(EXAMPLE.read_text("utf-8")))
    with pytest.raises(SystemExit) as exit_:
        main(["export", "diff", "-", "-", "--json"])
    assert exit_.value.code == 2
    [error] = json.loads(capsys.readouterr().out)["errors"]
    assert error["message"] == "only one of OLD and NEW can be -"
