import hashlib
import json
from pathlib import Path

import pytest

from codemeta_drift.cli import read_dir
from codemeta_drift.conformance import SCHEMA_FILES, conform, resolve_schema
from codemeta_drift.export import build_rows
from codemeta_drift.paths import parse

FIXTURES = Path(__file__).parent / "fixtures"
SCHEMA_DIR = Path(__file__).parents[1] / "schemas"
SCHEMAS = {f: json.loads((SCHEMA_DIR / name).read_text()) for f, name in SCHEMA_FILES.items()}
EXAMPLE = json.loads((Path(__file__).parent.parent / "examples/mapping-3.1.json").read_text())


def test_vendored_schemas_match_sources():
    lines = (SCHEMA_DIR / "SOURCES").read_text().splitlines()
    sources = {name: digest for name, _, digest in (line.split() for line in lines if not line.startswith("#"))}
    assert sources.keys() == set(SCHEMA_FILES.values())
    for name, digest in sources.items():
        assert hashlib.sha256((SCHEMA_DIR / name).read_bytes()).hexdigest() == digest


@pytest.mark.parametrize("tag", [p.stem for p in sorted(FIXTURES.glob("*.sha256"))])
def test_fixture_matches_its_codemeta_tag(tag: str):
    lines = (FIXTURES / f"{tag}.sha256").read_text().splitlines()
    manifest = {name: digest for digest, name in (line.split("  ", 1) for line in lines if not line.startswith("#"))}
    files = {p.relative_to(FIXTURES / tag).as_posix(): p for p in (FIXTURES / tag).rglob("*") if p.is_file()}
    assert manifest.keys() == files.keys()
    for name, digest in manifest.items():
        assert hashlib.sha256(files[name].read_bytes()).hexdigest() == digest, name


def test_example_paths_are_in_their_schemas():
    assert conform(EXAMPLE["rows"], SCHEMAS) == []


def test_raw_crosswalk_paths_fail():
    """The 3.1 crosswalk cells that parse as paths, with no curated rows."""
    rows, _ = build_rows(read_dir(FIXTURES / "3.1"), "3.1", [])
    assert [str(f) for f in conform(rows, SCHEMAS)] == [
        "PATH_NOT_IN_SCHEMA zenodo: author.@id: creators[].ORCID: no 'ORCID'",
        "PATH_NOT_IN_SCHEMA zenodo: identifier: id: no 'id'",
        "PATH_NOT_IN_SCHEMA zenodo: swhid: id: no 'id'",
        "PATH_NOT_IN_SCHEMA zenodo: codeRepository: related_identifiers.isSupplementTo: no 'isSupplementTo'",
        "PATH_NOT_IN_SCHEMA cargo: keywords: package.keyword: no 'keyword'",
    ]


@pytest.mark.parametrize(
    ("fmt", "path", "why"),
    [
        ("cff-1.2.0", "identifiers.url", "no 'url'"),  # the 3.1 sameAs cell: identifiers is a list
        ("cff-1.2.0", "title[]", "'title' is not a list"),
        ("cff-1.2.0", "identifiers[kind=doi].value", "items of 'identifiers' have no 'kind'"),
        ("cff-1.2.0", "authors[].orcid", None),  # through items, anyOf and $ref
        ("cff-1.2.0", "identifiers[type=doi].value", None),
        ("pep621", "project.urls.Source", None),  # additionalProperties
        ("pep621", "project.url", "no 'url'"),
        ("npm", "author.name", None),
        ("cargo", "package.authors[]", None),
        ("pep621", "project/description", "not a path"),
        ("pep621", "!!!", "not a path"),
        ("pep621", "project.urls.Source | project.homepage", "not a path"),  # one alternative at a time
    ],
)
def test_resolve_schema(fmt: str, path: str, why: str | None):
    assert resolve_schema(SCHEMAS[fmt], path) == why


def test_every_alternative_and_no_null_or_unchecked_format():
    rows = [
        {"format": "pep621", "term": "codeRepository", "path": "project.urls.Source | project.homepage"},
        {"format": "pep621", "term": "identifier", "path": None},
        {"format": "codemeta", "term": "name", "path": "nonsense"},
    ]
    assert [f.detail for f in conform(rows, SCHEMAS)] == ["project.homepage: no 'homepage'"]


TOY = {
    "$ref": "#/$defs/a",
    "$defs": {
        "a": {"$ref": "#/$defs/b"},
        "b": {"$ref": "#/$defs/a", "properties": {"deep": {}}},
        "s/l": {"properties": {"slash": {}}},
        "t~l": {"properties": {"tilde": {}}},
    },
    "allOf": [{"properties": {"all": {}}}, {"$ref": "#"}, {"$ref": "#/allOf/0"}],
    "oneOf": [{"properties": {"one": {}}}, {"$ref": "#/$defs/s~1l"}, {"$ref": "#/$defs/t~0l"}],
    "patternProperties": {"^x-": {}},
}


@pytest.mark.parametrize(
    ("path", "why"),
    [
        ("deep", None),  # through two $refs that cycle
        ("all", None),
        ("one", None),
        ("slash", None),  # ~1 is / in a JSON pointer
        ("tilde", None),  # ~0 is ~
        ("x-any", None),
        ("y-any", "no 'y-any'"),
    ],
)
def test_resolve_follows_refs_and_combinators(path: str, why: str | None):
    assert resolve_schema(TOY, path) == why


def test_local_ref_can_index_a_schema_array():
    schema = {
        "allOf": [{"properties": {"hidden": {"type": "string"}}}],
        "properties": {"project": {"$ref": "#/allOf/0"}},
    }
    assert resolve_schema(schema, "project.hidden") is None


@pytest.mark.parametrize("ref", ["#/$defs/a~1b~0c", "#/$defs/"])
def test_local_ref_preserves_escaped_and_empty_tokens(ref: str):
    schema = {
        "$defs": {"a/b~c": {"properties": {"name": {}}}, "": {"properties": {"name": {}}}},
        "properties": {"project": {"$ref": ref}},
    }
    assert resolve_schema(schema, "project.name") is None


@pytest.mark.parametrize("index", ["01", "-1", "1", "8", "-"])
def test_invalid_array_ref_does_not_resolve(index: str):
    schema = {"allOf": [{"properties": {"name": {}}}], "properties": {"project": {"$ref": f"#/allOf/{index}"}}}
    assert resolve_schema(schema, "project.name") == "no 'name'"


def test_unsupported_local_anchor_does_not_resolve_as_root():
    schema = {"properties": {"name": {}, "project": {"$ref": "#not-a-pointer"}}}
    assert resolve_schema(schema, "project.name") == "no 'name'"


@pytest.mark.parametrize("key", ["items", "prefixItems"])
def test_tuple_array_schemas_resolve(key: str):
    schema = {"properties": {"authors": {"type": "array", key: [{"properties": {"name": {}}}]}}}
    assert resolve_schema(schema, "authors[].name") is None


def test_local_ref_can_point_to_root():
    schema = {"properties": {"name": {}, "project": {"$ref": "#"}}}
    assert resolve_schema(schema, "project.name") is None


def test_zenodo_path_coverage_includes_current_github_metadata():
    assert "zenodo" in SCHEMAS
    for path in ("version", "creators[].orcid", "contributors[].type", "related_identifiers[scheme=swh].identifier"):
        assert resolve_schema(SCHEMAS["zenodo"], path) is None
    assert conform([{"format": "zenodo", "term": "name", "path": "not_a_zenodo_field"}], SCHEMAS)


def test_a_key_may_contain_at_as_the_export_grammar_allows():
    assert [step.key for step in parse("Authors@R[role=aut].given")[0][0]] == ["Authors@R", "given"]


def test_cff_preferred_rows_are_checked_against_the_cff_reference_schema():
    rows = [
        {"format": "cff-preferred", "term": "author", "path": "authors[].family-names"},
        {"format": "cff-preferred", "term": "volumeNumber", "path": "volume"},
        {"format": "cff-preferred", "term": "author", "path": "authors[].nope"},
        # A root-only CFF key is not a reference key.
        {"format": "cff-preferred", "term": "x", "path": "cff-version"},
    ]
    assert [str(f) for f in conform(rows, SCHEMAS)] == [
        "PATH_NOT_IN_SCHEMA cff-preferred: author: authors[].nope: no 'nope'",
        "PATH_NOT_IN_SCHEMA cff-preferred: x: cff-version: no 'cff-version'",
    ]
