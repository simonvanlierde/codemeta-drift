import copy
import csv
import io
import json
import re
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from codemeta_drift import hub
from codemeta_drift.cli import main
from codemeta_drift.export import ALL_TERMS, SCHEMA_VERSION, curated_tags
from codemeta_drift.hub import PREDICATES, _yaml_quoted, codemeta_id, pair_rows, relation, sssom, validate_mapping

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(params=curated_tags())
def example(request: pytest.FixtureRequest) -> Path:
    return ROOT / f"examples/mapping-{request.param}.json"


@pytest.fixture
def mapping(example: Path):
    return json.loads(example.read_text("utf-8"))


def test_pair_matches_hand_written_pep621_cargo(mapping: dict):
    rows = pair_rows(mapping, "pep621", "cargo")
    by_term = {row["term"]: row for row in rows}
    assert by_term["name"] == {"term": "name", "source": "project.name", "target": "package.name"}
    assert by_term["author.givenName"] == {
        "term": "author.givenName",
        "source": "project.authors[].name",
        "target": "package.authors[]",
    }
    assert "identifier" not in by_term


def test_go_spoke_only_has_repository_correspondence(mapping: dict):
    assert pair_rows(mapping, "gomod", "cargo") == [
        {"term": "codeRepository", "source": "module", "target": "package.repository"}
    ]


@pytest.mark.parametrize("fmt", ["missing", ""])
def test_pair_rejects_missing_format(mapping: dict, fmt: str):
    present = ", ".join(sorted({row["format"] for row in mapping["rows"]} | {"gomod"}))
    with pytest.raises(ValueError, match=f"^source and target must be present formats: {re.escape(present)}$"):
        pair_rows(mapping, fmt, "cargo")


def test_coverage_of_a_row_with_an_unknown_kind_exits_3(
    mapping: dict, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    """Not a KeyError (exit 1, as if it were findings) and not a status the report does not list."""
    mapping["rows"][0]["kind"] = "bogus"
    path = tmp_path / "mapping.json"
    path.write_text(json.dumps(mapping), "utf-8")
    assert main(["hub", "coverage", str(path)]) == 3
    assert "invalid or unsupported mapping row 1" in capsys.readouterr().err


# CodeMeta's context prefixes at each tag: 4.0 moved schema.org to https and its own terms to w3id.
CONTEXT_PREFIXES = {
    "3.1": {"schema": "http://schema.org/", "codemeta": "https://codemeta.github.io/terms/"},
    "4.0": {"schema": "https://schema.org/", "codemeta": "https://w3id.org/codemeta/terms/"},
}


def test_sssom_header_names_the_set_and_its_prefixes(mapping: dict):
    text = sssom(mapping)
    # The metadata block is YAML behind "# ", as SSSOM readers parse it.
    header = yaml.safe_load("\n".join(line[2:] for line in text.splitlines() if line.startswith("#")))
    formats = len({row["format"] for row in mapping["rows"]}) + 1
    site = "https://w3id.org/codemeta-drift/"
    assert header == {
        "mapping_set_id": f"{site}spokes-{mapping['codemeta_tag']}.sssom.tsv",
        "mapping_set_version": header["mapping_set_version"],
        "mapping_set_title": f"codemeta-drift crosswalk hub spokes for CodeMeta {mapping['codemeta_tag']}",
        # Counted from the rows, with Go's spoke, so a new format can't leave the number stale. The sentence
        # carries the attribution Apache-2.0 asks for.
        "mapping_set_description": f"Field correspondences from {formats} metadata formats to CodeMeta's terms"
        " (codemeta-drift's hub terms where CodeMeta has none), from the reviewed mapping export, which starts from"
        " CodeMeta's crosswalks (Apache-2.0, the CodeMeta contributors). The paths correspond; their values may need"
        " conversion.",
        "mapping_provider": "https://github.com/simonvanlierde/codemeta-drift/",
        "creator_id": ["orcid:0009-0006-6953-909X"],
        "see_also": ["https://github.com/simonvanlierde/codemeta-drift/blob/main/docs/crosswalk-hub.md"],
        "license": "https://spdx.org/licenses/Apache-2.0.html",
        "sssom_version": "1.0",
        "curie_map": {
            "term": f"{site}#term/",
            "field": f"{site}#field/",
            "format": f"{site}#format/",
            "orcid": "https://orcid.org/",
            "skos": "http://www.w3.org/2004/02/skos/core#",
            "semapv": "https://w3id.org/semapv/vocab/",
            **CONTEXT_PREFIXES[mapping["codemeta_tag"]],
        },
    }
    assert re.fullmatch(re.escape(mapping["generator"]["version"]) + r"\+[0-9a-f]{12}", header["mapping_set_version"])


def test_sssom_header_keeps_a_one_dot_zero_version_a_string(mapping: dict):
    data = mapping
    data["generator"]["version"] = "1.0"
    header = yaml.safe_load("\n".join(line[2:] for line in sssom(data).splitlines() if line.startswith("#")))
    assert re.fullmatch(r"1\.0\+[0-9a-f]{12}", header["mapping_set_version"])


def test_sssom_rows_run_from_format_fields_to_codemeta_terms(mapping: dict):
    text = sssom(mapping)
    rows = list(
        csv.DictReader(
            io.StringIO("\n".join(line for line in text.splitlines() if not line.startswith("#"))), delimiter="\t"
        )
    )
    expected_formats = {
        "format:cff-1.2.0",
        "format:codemeta",
        "format:crossref",
        "format:arxiv",
        "format:cff-preferred",
        "format:zenodo",
        "format:pep621",
        "format:cargo",
        "format:npm",
        "format:composer",
        "format:pkg-info",
        "format:r-description",
        "format:julia",
        "format:bibtex",
        "format:datacite",
        "format:setup-py",
        "format:ruby-gem",
        "format:maven",
        "format:cpan-meta-2",
        "format:nuget",
        "format:pubspec",
        "format:cabal",
        "format:typst",
        "format:quarto",
        "format:ris",
        "format:endnote",
        "format:github",
        "format:figshare",
        "format:bio-tools",
        "format:leiningen",
        "format:octave",
        "format:publiccode-0.8",
        "format:swmath",
        "format:spdx-2.3",
        "format:codemeta-2",
        "format:dcat-3",
        "format:doap",
        "format:wikidata",
        "format:gomod",
        "format:ro-crate",
        "format:croissant",
        "format:dublin-core",
        "format:debian",
        "format:mods",
        "format:vivo-1.8",
        "format:spase-2.6.1",
        "format:iso-19115-1-2014",
    }
    if mapping["codemeta_tag"] != "3.1":
        expected_formats |= {"format:gitlab", "format:code-json-2.0"}
    assert {row["subject_source"] for row in rows} == expected_formats
    for row in rows:
        assert row["mapping_justification"] == "semapv:ManualMappingCuration"
        assert row["subject_id"].startswith(f"field:{row['subject_source'].removeprefix('format:')}/")
        hub_term = row["object_id"].startswith("term:")
        assert hub_term or row["object_id"].startswith(("schema:", "codemeta:"))
        context = "" if hub_term else f"https://w3id.org/codemeta/{mapping['codemeta_tag']}"
        assert (row["object_source"], row["object_source_version"] != "") == (context, not hub_term)
        related = row["predicate_id"] == "skos:relatedMatch"
        assert related or row["predicate_id"] in {"skos:exactMatch", "skos:closeMatch", "skos:broadMatch"}
        assert related == (row["see_also"] == ""), "a row with a stronger predicate names its evidence"
    go = [row for row in rows if row["subject_source"] == "format:gomod"]
    assert [(row["subject_id"], row["object_id"]) for row in go] == [("field:gomod/module", "schema:codeRepository")]


def _rows(mapping: dict, fmt: str) -> dict[str, dict[str, str]]:
    text = "\n".join(line for line in sssom(mapping).splitlines() if not line.startswith("#"))
    rows = csv.DictReader(io.StringIO(text), delimiter="\t")
    return {row["object_label"]: row for row in rows if row["subject_source"] == f"format:{fmt}"}


@pytest.mark.parametrize(
    ("fmt", "term", "subject_id", "object_id"),
    [
        ("crossref", "author.@id", "field:crossref/author%5B%5D.ORCID", "term:author.%40id"),
        ("crossref", "pagination", "field:crossref/page%20%7C%20article-number", "term:pagination"),
        ("arxiv", "arxivId", "field:arxiv/link%5Brel%3Dalternate%5D.href%20%7C%20id", "term:arxivId"),
        ("arxiv", "primaryCategory", "field:arxiv/primary_category.term", "term:primaryCategory"),
        (
            "cff-preferred",
            "identifier",
            "field:cff-preferred/doi%20%7C%20identifiers%5Btype%3Ddoi%5D.value",
            "schema:identifier",
        ),
        ("cff-preferred", "pagination", "field:cff-preferred/start%20%2B%20end", "term:pagination"),
        ("codemeta", "url", "field:codemeta/url", "schema:url"),
    ],
)
def test_sssom_citation_rows(mapping: dict, fmt: str, term: str, subject_id: str, object_id: str):
    row = _rows(mapping, fmt)[term]
    assert (row["subject_id"], row["object_id"], row["predicate_id"]) == (subject_id, object_id, "skos:relatedMatch")


def test_pair_joins_citation_rows(mapping: dict):
    by_term = {row["term"]: row for row in pair_rows(mapping, "crossref", "cff-preferred")}
    assert by_term["pagination"] == {"term": "pagination", "source": "page | article-number", "target": "start + end"}
    assert by_term["containerTitle"]["target"] == "journal | collection-title"
    to_codemeta = {row["term"]: row["target"] for row in pair_rows(mapping, "crossref", "codemeta")}
    assert (to_codemeta["url"], to_codemeta["author.name"]) == ("url", "author[].name")
    datacite = {row["term"]: row["target"] for row in pair_rows(mapping, "datacite", "codemeta")}
    assert datacite["contributor.name"] == "contributor[].name"
    assert (datacite["author.resourceType"], datacite["contributor.resourceType"]) == (
        "author[].@type",
        "contributor[].@type",
    )
    cff = {row["term"]: row["target"] for row in pair_rows(mapping, "cff-1.2.0", "codemeta")}
    assert cff["preferredCitation"] == "referencePublication"


def _predicates(rows: dict[str, dict[str, str]]) -> dict[str, set[str]]:
    """The terms under each predicate other than relatedMatch."""
    out: dict[str, set[str]] = {}
    for term, row in rows.items():
        if row["predicate_id"] != "skos:relatedMatch":
            out.setdefault(row["predicate_id"], set()).add(term)
    return out


def test_sssom_datacite_rows_follow_codemetas_sssom_methodology(mapping: dict):
    """Subjects are format fields and objects CodeMeta terms; a person sub-term's object is its hub term.

    exactMatch or closeMatch only where CodeMeta's DataCite sheet relates the same field so; a hub term where
    CodeMeta has no property, or for a person sub-term.
    """
    rows = _rows(mapping, "datacite")
    exact = {
        "name": "schema:name",
        "version": "schema:version",
        "author": "schema:author",
        "author.givenName": "term:author.givenName",
        "author.familyName": "term:author.familyName",
        "contributor": "schema:contributor",
        "contributor.givenName": "term:contributor.givenName",
        "contributor.familyName": "term:contributor.familyName",
        "identifier": "schema:identifier",
        "keywords": "schema:keywords",
    }
    close = {"license": "schema:license", "publisher": "schema:publisher", "author.name": "term:author.name"}
    related = {
        "author.@id": "term:author.%40id",
        "contributor.@id": "term:contributor.%40id",
        "description": "schema:description",
        "datePublished": "schema:datePublished",
        "resourceType": "term:resourceType",
        # Citation terms: a property where the property table has one, else the hub's own id.
        "url": "schema:url",
        "contributor.name": "term:contributor.name",
        "author.resourceType": "term:author.resourceType",
        "contributor.resourceType": "term:contributor.resourceType",
        "isVersionOf": "term:isVersionOf",
        "hasVersion": "term:hasVersion",
    }
    assert {term: row["object_id"] for term, row in rows.items()} == exact | close | related
    assert _predicates(rows) == {"skos:exactMatch": exact.keys(), "skos:closeMatch": close.keys()}
    assert "/datacite/" in rows["version"]["see_also"]
    assert "/datacite/" in rows["license"]["see_also"]
    assert rows["author.givenName"]["subject_id"] == "field:datacite/creators%5B%5D.givenName"
    assert rows["author.givenName"]["subject_label"] == "creators[].givenName"
    # The comment column is the row's source, then its comment when it has one.
    source = {r["term"]: r for r in mapping["rows"] if r["format"] == "datacite"}
    assert rows["version"]["comment"] == "crosswalk:crosswalks/DataCite.csv@" + mapping["codemeta_tag"]
    assert (
        rows["identifier"]["comment"]
        == f"{source['identifier']['source']}; doi is a bare DOI, without https://doi.org/."
    )


@pytest.mark.parametrize(
    ("fmt", "expected"),
    [
        # The hub reads .zenodo.json, whose keys are those of the record's metadata object in Zenodo's REST API,
        # the sheet's metadata/...; license is the id the API nests in license.id.
        (
            "zenodo",
            {
                "skos:exactMatch": {"name", "version", "license", "description", "keywords", "datePublished"},
                # metadata/doi more_specific_than identifier.
                "skos:broadMatch": {"identifier"},
            },
        ),
        (
            "bibtex",
            {"skos:exactMatch": {"author", "license", "description", "publisher"}, "skos:broadMatch": {"identifier"}},
        ),
        ("swmath", {"skos:exactMatch": {"name", "codeRepository", "description", "keywords"}}),
    ],
)
def test_sssom_rows_take_the_relation_of_codemetas_sheet(mapping: dict, fmt: str, expected: dict[str, set[str]]):
    rows = _rows(mapping, fmt)
    assert _predicates(rows) == expected
    assert {row["see_also"] for row in rows.values() if row["see_also"]} == {
        f"https://github.com/codemeta/codemeta/blob/5f192575310181535e83ea6259d156723775ad86/crosswalks-sssom/{fmt}/"
        + ("swmath-codemeta-mapping.csv" if fmt == "swmath" else f"{fmt}-codemeta-mappings.csv")
    }


def test_sssom_part_of_is_a_close_match_only_on_the_joined_path(mapping: dict):
    """The sheet's year and month are part_of datePublished, joined $(year)+$(month); the hub reads date | year."""
    assert _rows(mapping, "bibtex")["datePublished"]["predicate_id"] == "skos:relatedMatch"
    row = next(r for r in mapping["rows"] if (r["format"], r["term"]) == ("bibtex", "datePublished"))
    row["path"] = "year + month"
    assert _rows(mapping, "bibtex")["datePublished"]["predicate_id"] == "skos:closeMatch"


def test_sssom_reads_more_specific_than_as_the_broader_object():
    """A source term more specific than the CodeMeta term has it as a broader concept: skos:broadMatch."""
    assert PREDICATES["more_specific_than"] == "skos:broadMatch"
    assert PREDICATES["more_generic_than"] == "skos:narrowMatch"


def test_sssom_objects_are_terms_of_the_tags_context(mapping: dict):
    """A schema: or codemeta: object is a term CodeMeta's context defines, not an IRI the hub made up."""
    tag = mapping["codemeta_tag"]
    context = json.loads((ROOT / f"tests/fixtures/{tag}/codemeta.jsonld").read_text("utf-8"))["@context"]
    ids = {value["@id"] if isinstance(value, dict) else value for value in context.values()}
    text = "\n".join(line for line in sssom(mapping).splitlines() if not line.startswith("#"))
    objects = {row["object_id"] for row in csv.DictReader(io.StringIO(text), delimiter="\t")}
    assert {o for o in objects if not o.startswith("term:")} <= ids


def test_every_hub_term_has_its_own_object():
    """Joining spokes on object_id gives the same pairs as joining them on term."""
    assert len({codemeta_id(term) for term in ALL_TERMS}) == len(ALL_TERMS)


def test_a_citation_term_on_a_codemeta_property_gets_its_codemeta_id(mapping: dict):
    assert _rows(mapping, "cff-1.2.0")["preferredCitation"]["object_id"] == "codemeta:referencePublication"


def test_sssom_exact_match_lapses_when_the_checked_path_changes(mapping: dict):
    row = next(r for r in mapping["rows"] if (r["format"], r["term"]) == ("datacite", "version"))
    row["path"] = "versions[].version"
    assert _rows(mapping, "datacite")["version"]["predicate_id"] == "skos:relatedMatch"
    assert relation(row) == ""


def test_sssom_prefixes_have_distinct_uri_namespaces(mapping: dict):
    prefixes = {}
    curie_map = sssom(mapping).split("# curie_map:\n", 1)[1]
    for line in curie_map.splitlines():
        if line.startswith("#   "):
            prefix, uri = line.removeprefix("#   ").split(": ", 1)
            prefixes[prefix] = uri
    assert len(set(prefixes.values())) == len(prefixes), "SSSOM readers reject duplicate URI prefixes"


def test_cli_writes_pair_csv(example: Path, capsys: pytest.CaptureFixture[str]):
    assert main(["hub", "pair", str(example), "--from", "gomod", "--to", "cargo"]) == 0
    assert capsys.readouterr().out == "term,source,target\ncodeRepository,module,package.repository\n"


def test_cli_rejects_bad_mapping_without_partial_output(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    source = tmp_path / "mapping.json"
    source.write_text('{"schema_version":"2.0"}')
    assert main(["hub", "sssom", str(source)]) == 3
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "codemeta-drift:" in captured.err


def test_crosswalk_preserves_table_order_and_duplicate_properties(
    example: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    (tmp_path / "properties_description.csv").write_text(
        "Parent Type,Property\nschema:Person,identifier\nschema:Thing,identifier\nschema:Thing,name\n"
        "schema:Thing,unknown\nschema:CreativeWork,contributor\n"
    )
    assert main(["hub", "crosswalk", str(example), str(tmp_path), "--format", "cff-1.2.0"]) == 0
    assert capsys.readouterr().out == (
        "Property,cff-1.2.0\nidentifier,authors[].orcid\n"
        "identifier,doi | identifiers[type=doi].value\nname,title\nunknown,\ncontributor,\n"
    )


@pytest.mark.parametrize("cell", [[], {}, 7, True])
def test_hub_rejects_malformed_original_cells(mapping: dict, cell: object):
    data = mapping
    data["rows"][0]["crosswalk_cell"] = cell
    with pytest.raises(ValueError, match="mapping row"):
        validate_mapping(data)


def test_cli_writes_sssom_to_out_and_nothing_to_stdout(
    mapping: dict, example: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    out = tmp_path / "spokes.sssom.tsv"
    assert main(["hub", "sssom", str(example), "--out", str(out)]) == 0
    assert capsys.readouterr().out == ""
    assert out.read_text("utf-8") == sssom(mapping)


def test_cli_coverage_prints_markdown_and_json_on_request(
    mapping: dict, example: Path, capsys: pytest.CaptureFixture[str]
):
    assert main(["hub", "coverage", str(example)]) == 0
    text = capsys.readouterr().out
    assert f"\n# Crosswalk coverage at CodeMeta {mapping['codemeta_tag']}\n" in text
    assert "| Mark | Status | Meaning |" in text
    assert main(["hub", "coverage", str(example), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["codemeta_tag"] == mapping["codemeta_tag"]


def test_a_row_from_a_newer_minor_says_to_upgrade(mapping: dict):
    mapping["schema_version"] = "1.99"
    mapping["rows"][0]["format"] = "future-format"
    with pytest.raises(ValueError, match=r"row 1 \(schema_version 1\.99 is newer than this build's 1\.\d+; upgrade"):
        validate_mapping(mapping)


@pytest.mark.parametrize("version", ["1.0", SCHEMA_VERSION])
def test_a_row_from_an_older_or_the_current_minor_is_not_called_newer(mapping: dict, version: str):
    mapping["schema_version"] = version
    mapping["rows"][0]["format"] = "future-format"
    with pytest.raises(ValueError, match=r"row 1$"):
        validate_mapping(mapping)


@pytest.mark.parametrize("data", [[], {"schema_version": 1.0}])
def test_mapping_must_be_an_object_with_a_version_string(data: object):
    with pytest.raises(ValueError, match=r"^mapping must have a schema_version string$"):
        validate_mapping(data)


def _without_cargo(mapping: dict, tmp_path: Path) -> Path:
    mapping["rows"] = [row for row in mapping["rows"] if row["format"] != "cargo"]
    path = tmp_path / "mapping.json"
    path.write_text(json.dumps(mapping))
    return path


def test_crosswalk_rejects_a_format_the_mapping_has_no_rows_for(
    mapping: dict, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    (tmp_path / "properties_description.csv").write_text("Parent Type,Property\nschema:Thing,name\n")
    path = _without_cargo(mapping, tmp_path)
    assert main(["hub", "crosswalk", str(path), str(tmp_path), "--format", "cargo"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "unknown format 'cargo'" in captured.err


@pytest.mark.parametrize("argv", [["crosswalk", ".", "--format", "nope"], ["pair", "--from", "nope", "--to", "cargo"]])
def test_an_unknown_format_id_is_refused_by_the_parser_with_the_choices(
    argv: list[str], example: Path, capsys: pytest.CaptureFixture[str]
):
    with pytest.raises(SystemExit) as exit_:
        main(["hub", argv[0], str(example), *argv[1:]])
    assert exit_.value.code == 2
    assert "invalid choice: 'nope' (choose from" in capsys.readouterr().err


def test_hub_help_lists_every_format(capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit):
        main(["hub", "--help"])
    assert "cargo" in capsys.readouterr().out


def test_hub_reads_the_mapping_from_standard_input(
    example: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    assert main(["hub", "sssom", str(example)]) == 0
    expected = capsys.readouterr().out
    monkeypatch.setattr("sys.stdin", io.StringIO(example.read_text("utf-8")))
    assert main(["hub", "sssom", "-"]) == 0
    assert capsys.readouterr().out == expected


def test_hub_json_wraps_each_output_in_the_report(example: Path, capsys: pytest.CaptureFixture[str]):
    assert main(["hub", "pair", str(example), "--from", "gomod", "--to", "cargo", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert (report["schema_version"], report["errors"]) == (1, [])
    assert report["rows"] == [{"term": "codeRepository", "source": "module", "target": "package.repository"}]


@pytest.mark.parametrize("as_json", [True, False])
def test_pair_usage_error_is_json_on_stdout_or_a_line_on_stderr(
    mapping: dict, tmp_path: Path, capsys: pytest.CaptureFixture[str], *, as_json: bool
):
    path = _without_cargo(mapping, tmp_path)
    assert main(["hub", "pair", str(path), "--from", "cargo", "--to", "zenodo", *(["--json"] if as_json else [])]) == 2
    captured = capsys.readouterr()
    message = "source and target must be present formats"
    if as_json:
        assert captured.err == ""
        assert message in json.loads(captured.out)["errors"][0]["message"]
    else:
        assert captured.out == ""
        assert captured.err.startswith(f"codemeta-drift: {message}")


@pytest.mark.parametrize("fmt", ["gitlab", "code-json-2.0"])
def test_mapping_rejects_a_format_before_its_first_tag(mapping: dict, fmt: str):
    mapping["codemeta_tag"] = "3.1"
    mapping["rows"] = [{"format": fmt, "term": "name", "path": "name", "source": "curated:test"}]
    with pytest.raises(ValueError, match="mapping row"):
        validate_mapping(mapping)


def test_sssom_header_writes_printable_ascii_as_is():
    # Readers see the version as written; only a quote, a backslash and non-ASCII are escaped.
    assert _yaml_quoted(' 0.10.0+Xa~"\\é') == '" 0.10.0+Xa~\\U00000022\\U0000005c\\U000000e9"'


def test_sssom_keeps_a_comment_with_line_breaks_on_one_line(mapping: dict):
    before = len(sssom(mapping).splitlines())
    mapping["rows"][0]["comment"] = "x\r\n# mapping_set_id: https://example.org/\u2028y"
    lines = sssom(mapping).splitlines()
    body = lines[next(i for i, line in enumerate(lines) if not line.startswith("#")) :]
    assert not any(line.startswith("#") for line in body)
    assert len(lines) == before
    assert "; x # mapping_set_id: https://example.org/ y" in "\n".join(body)


@pytest.mark.parametrize(
    "version",
    ["1.0'", "0.10.0\n# license: x", "0.9.0 (hand)", "1.0\u2028x", "1.0\x85x", "1.0-\U0001f600", "1.0\x7f", 'a"b\\c'],
)
def test_sssom_header_keeps_any_version_string_intact(mapping: dict, version: str):
    mapping["generator"]["version"] = version
    validate_mapping(mapping)
    lines = sssom(mapping).splitlines()
    header = yaml.safe_load("\n".join(line[2:] for line in lines if line.startswith("#")))
    assert re.fullmatch(re.escape(version) + r"\+[0-9a-f]{12}", header["mapping_set_version"])
    assert sum(line.startswith("# license:") for line in lines) == 1


def _set_version(text: str) -> str:
    return next(line for line in text.splitlines() if line.startswith("# mapping_set_version:"))


def test_sssom_version_changes_with_the_content_and_only_then(mapping: dict, monkeypatch: pytest.MonkeyPatch):
    # The site republishes the set on every push under one mapping_set_id; a reader caching by version must see edits,
    # to the rows and to the metadata block alike.
    before = sssom(mapping)
    assert _set_version(sssom(copy.deepcopy(mapping))) == _set_version(before)
    monkeypatch.setattr(hub, "CREATOR", "orcid:0000-0002-1825-0097")
    assert _set_version(sssom(mapping)) != _set_version(before)
    monkeypatch.undo()
    mapping["rows"][0]["comment"] = "edited"
    assert _set_version(sssom(mapping)) != _set_version(before)


@pytest.mark.parametrize("tag", ["main", "v4.0", "4..0", "--help", "4.0\n", "\u0664.\u0660"])
def test_mapping_rejects_non_numeric_tags(mapping: dict, tag: str):
    mapping["codemeta_tag"] = tag
    with pytest.raises(ValueError, match=r"^mapping codemeta_tag must be a numeric version$"):
        validate_mapping(mapping)


DAMAGE = {
    "version": lambda d: d.update(schema_version="2.0"),
    "duplicate": lambda d: d["rows"].append(d["rows"][0]),
    "path": lambda d: d["rows"][0].update(path="authors[][]"),
    "type": lambda d: d["rows"][0].update(format=3),
    "source": lambda d: d["rows"][0].pop("source"),
    "generator": lambda d: d.update(generator={"name": 1, "version": None}),
    "kind": lambda d: d["rows"][0].update(kind="bogus"),
    "rows": lambda d: d.update(rows=None),
    "no-tag": lambda d: d.pop("codemeta_tag"),
    "empty-tag": lambda d: d.update(codemeta_tag=""),
    "no-generator": lambda d: d.update(generator=None),
    "empty-generator-name": lambda d: d["generator"].update(name=""),
    "generator-version-not-string": lambda d: d["generator"].update(version=1),
    "rows-not-list": lambda d: d.update(rows={}),
    "row-not-object": lambda d: d["rows"].insert(0, "row"),
    "row-missing-term": lambda d: d["rows"][0].pop("term"),
    "unknown-format": lambda d: d["rows"][0].update(format="nonesuch"),
    "term-not-string": lambda d: d["rows"][0].update(term=None),
    "unknown-term": lambda d: d["rows"][0].update(term="nonesuch"),
    "source-not-string": lambda d: d["rows"][0].update(source=7),
    "source-bad-pattern": lambda d: d["rows"][0].update(source="elsewhere"),
    "comment-not-string": lambda d: d["rows"][0].update(comment=7),
    "see-also-not-string": lambda d: d["rows"][0].update(see_also=7),
    "see-also-not-https": lambda d: d["rows"][0].update(see_also="http://example.org"),
    "path-not-string": lambda d: d["rows"][0].update(path=7),
}


@pytest.mark.parametrize("damage", DAMAGE.values(), ids=DAMAGE.keys())
def test_each_single_flaw_in_a_mapping_is_rejected(mapping: dict, damage: Callable[[dict], object]):
    damage(mapping)
    with pytest.raises(ValueError, match="mapping"):
        validate_mapping(mapping)


def test_a_mapping_without_its_tag_says_which_keys_it_needs(mapping: dict):
    del mapping["codemeta_tag"]
    with pytest.raises(ValueError, match=r"^mapping needs codemeta_tag, generator name/version and rows$"):
        validate_mapping(mapping)


def test_a_row_with_an_https_see_also_is_accepted(mapping: dict):
    mapping["rows"][0]["see_also"] = "https://example.org/x"
    mapping["rows"][0]["comment"] = "why"
    validate_mapping(mapping)


def test_sssom_encodes_every_path_and_term_and_appends_a_comment(mapping: dict):
    """Path and hub term are percent-encoded, slashes included; the comment follows the source after a semicolon."""
    mapping["rows"] = [
        {
            "format": "cff-1.2.0",
            "term": "author.familyName",
            "path": "authors[].family-names",
            "source": "curated:family",
            "comment": "why",
        },
        {"format": "cff-1.2.0", "term": "author.@id", "path": "authors[].orcid", "source": "curated:orcid"},
        {"format": "ro-crate", "term": "name", "path": "@graph[@id=./].name", "source": "curated:root"},
    ]
    validate_mapping(mapping)
    text = sssom(mapping)
    got = list(
        csv.DictReader(
            io.StringIO("\n".join(line for line in text.splitlines() if not line.startswith("#"))), delimiter="\t"
        )
    )
    assert [(r["subject_id"], r["object_id"], r["comment"]) for r in got] == [
        ("field:cff-1.2.0/authors%5B%5D.family-names", "term:author.familyName", "curated:family; why"),
        ("field:cff-1.2.0/authors%5B%5D.orcid", "term:author.%40id", "curated:orcid"),
        ("field:ro-crate/%40graph%5B%40id%3D.%2F%5D.name", "schema:name", "curated:root"),
        (
            "field:gomod/module",
            "schema:codeRepository",
            "curated:go.mod's module directive is a module path, not a repository URL",
        ),
    ]


def test_a_row_with_only_the_four_required_keys_is_accepted(mapping: dict):
    mapping["rows"][0] = {key: mapping["rows"][0][key] for key in ("format", "term", "path", "source")}
    validate_mapping(mapping)


def _newest() -> dict:
    return json.loads((ROOT / f"examples/mapping-{curated_tags()[-1]}.json").read_text("utf-8"))


def test_every_evidence_key_names_a_row_of_the_newest_export():
    """A key whose path the export no longer has would silently send its row back to relatedMatch.

    A part_of key holds the sheet's joined path, which the export does not read on purpose.
    """
    rows = {(r["format"], r["term"], r["path"]) for r in _newest()["rows"]}
    assert {key for key, relation in hub.EVIDENCE.items() if relation != "part_of"} - rows == set()


def test_crosswalk_hub_page_states_the_strong_row_counts():
    counts = {
        fmt: sum(r["predicate_id"] != "skos:relatedMatch" for r in _rows(_newest(), fmt).values()) for fmt in hub.SHEETS
    }
    page = (ROOT / "docs/crosswalk-hub.md").read_text("utf-8")
    stated = f"That covers {sum(counts.values())} rows: {counts['datacite']} DataCite, {counts['zenodo']} Zenodo, "
    assert stated + f"{counts['bibtex']} BibTeX and {counts['swmath']} swMATH." in " ".join(page.split())
