import ast
import json
import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from codemeta_drift.checks import (
    CLASS_PARENTS,
    DATATYPES,
    VALID_EXAMPLES,
    Finding,
    check,
    code_span,
    context_prefixes,
    context_types,
    csv_rows,
    expand,
    term_ranges,
)
from codemeta_drift.export import class_parents

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"

CONTEXT = {
    "type": "@type",
    "schema": "https://schema.org/",
    "codemeta": "https://w3id.org/codemeta/terms/",
    "Person": {"@id": "schema:Person"},
    "name": {"@id": "schema:name"},
    "readme": {"@id": "codemeta:readme", "@type": "@id"},
}
TABLE = [
    "Parent Type,Property,Type,Description",
    "schema:Thing,name,Text,x",
    "codemeta:SoftwareSourceCode,readme,URL,x",
]
DEFINITIONS = {"@graph": [{"@id": "codemeta:readme", "@type": "rdf:Property", "rdfs:label": "readme"}]}
CROSSWALK = "Property,Fmt\nname,title\nreadme,\n"


ALIASES = {"context": "codemeta.jsonld", "definitions": "codemeta_all.jsonld", "table": "properties_description.csv"}


def snapshot(**changes: object) -> dict[str, str]:
    """A consistent minimal codemeta repository.

    Keyword arguments (a path, or a key of ALIASES) replace a file, or drop it when None. A new
    path must be under crosswalks/ or examples/, so a typo cannot add a stray file.
    """
    files = {
        "codemeta.jsonld": json.dumps({"@context": CONTEXT}),
        "codemeta_all.jsonld": json.dumps(DEFINITIONS),
        "properties_description.csv": "\n".join(TABLE) + "\n",
        "crosswalk.csv": "Parent Type,Property,Type,Description,Fmt\nschema:Thing,name,Text,x,title\nc,readme,URL,x,\n",
        "crosswalks/Fmt.csv": CROSSWALK,
        **{path: json.dumps({"@type": "SoftwareSourceCode", "name": "x"}) for path in VALID_EXAMPLES},
    }
    for key, value in changes.items():
        name = ALIASES.get(key, key)
        assert name in files or name.startswith(("crosswalks/", "examples/")), f"unknown file {name}"
        if value is None:
            del files[name]
        else:
            files[name] = value if isinstance(value, str) else json.dumps(value)
    return files


def codes(files: dict[str, str]) -> list[tuple[str, str]]:
    return [(f.code, f.term) for f in check(files)]


def load_fixture(tag: str) -> dict[str, str]:
    """A release fixture as path -> text, read like the CLI reads a working tree."""
    root = FIXTURES / tag
    return {p.relative_to(root).as_posix(): p.read_text("utf-8") for p in root.rglob("*") if p.is_file()}


def test_consistent_repo_has_no_findings():
    assert check(snapshot()) == []


def test_row_without_term_and_term_without_row():
    files = snapshot(
        table="\n".join([*TABLE, "schema:CreativeWork,encoding,MediaObject,x"]),
        context={"@context": {**CONTEXT, "featureList": {"@id": "schema:featureList"}}},
    )
    assert ("TABLE_NO_TERM", "encoding") in codes(files)
    assert ("TERM_NO_ROW", "featureList") in codes(files)


def test_duplicates_are_keyed_on_parent_type_not_namespace():
    same_name_other_parent = "\n".join([*TABLE, "schema:Person,name,Text,x"])
    assert "TABLE_DUPLICATE" not in {c for c, _ in codes(snapshot(table=same_name_other_parent))}
    true_duplicate = "\n".join([*TABLE, "schema:Thing,name,Text,y"])
    duplicate = Finding("TABLE_DUPLICATE", "properties_description.csv", "name", "schema:Thing,name appears 2 times")
    assert duplicate in check(snapshot(table=true_duplicate))


def test_row_namespace_disagrees_with_context():
    files = snapshot(context={"@context": {**CONTEXT, "readme": {"@id": "schema:readme"}}})
    assert ("TABLE_NAMESPACE", "readme") in codes(files)


def test_namespace_match_needs_the_whole_prefix():
    files = snapshot(context={"@context": {**CONTEXT, "readme": {"@id": "codemetaX:readme"}}})
    assert ("TABLE_NAMESPACE", "readme") in codes(files)


def test_other_prefixes_and_empty_terms_are_not_properties():
    context = {
        **CONTEXT,
        "spdx": "http://spdx.org/licenses/",
        "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
        "dropped": None,
        "noId": {"@type": "@id"},
    }
    assert check(snapshot(context={"@context": context})) == []


def test_term_is_a_property_by_its_first_letter_only():
    files = snapshot(context={"@context": {**CONTEXT, "xRef": {"@id": "schema:xRef"}}})
    assert ("TERM_NO_ROW", "xRef") in codes(files)


def test_table_row_without_property_is_ignored():
    assert check(snapshot(table="\n".join([*TABLE, "schema:Thing,,Text,x"]))) == []


def test_csv_rows_number_lines_from_one_and_skip_short_and_blank_rows():
    assert csv_rows("a,b\nc\n\n,d\ne,f\n", key=1) == [(1, ["a", "b"]), (4, ["", "d"]), (5, ["e", "f"])]


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_csv_rows_read_every_line_ending(newline: str):
    text = newline.join(["Property,X", 'name,"a', 'b"', "url,c", ""])
    assert csv_rows(text) == [(1, ["Property", "X"]), (2, ["name", f"a{newline}b"]), (4, ["url", "c"])]


def test_row_with_empty_parent_still_counts():
    table = "\n".join([TABLE[0], ",name,Text,x", TABLE[2]])
    assert "TERM_NO_ROW" not in {c for c, _ in codes(snapshot(table=table))}


def test_line_numbers_follow_the_file_across_multiline_fields():
    table = "\n".join([TABLE[0], 'schema:Thing,name,Text,"two\nlines"', "schema:Thing,bogus,Text,x", TABLE[2]])
    found = [f for f in check(snapshot(table=table)) if f.code == "CROSSWALK_ROWS"]
    assert [(f.term, f.detail) for f in found] == [("bogus", "no row for properties_description.csv line 4")]


def test_definition_label_typo_names_the_context_alias():
    bad = {"@graph": [{"@id": "codemeta:readme", "@type": "rdf:Property", "rdfs:label": "readMe"}]}
    [finding] = [f for f in check(snapshot(definitions=bad)) if f.code == "DEFINITION_NO_TERM"]
    assert finding.term == "readMe"
    assert "as readme" in finding.detail


def test_definition_type_may_be_a_list():
    bad = {"@graph": [{"@id": "codemeta:readme", "@type": ["rdf:Property"], "rdfs:label": "readMe"}]}
    assert ("DEFINITION_NO_TERM", "readMe") in codes(snapshot(definitions=bad))


def test_definition_nodes_without_type_are_not_properties():
    graph = {"@graph": [*DEFINITIONS["@graph"], {"@id": "codemeta:", "rdfs:label": "ontology"}]}
    assert check(snapshot(definitions=graph)) == []


def test_definition_without_label_is_reported_with_an_empty_term():
    bad = {"@graph": [{"@id": "codemeta:readme", "@type": "rdf:Property"}]}
    [finding] = [f for f in check(snapshot(definitions=bad)) if f.code == "DEFINITION_NO_TERM"]
    assert finding.term == ""


def test_definition_iri_disagrees_with_context():
    bad = {"@graph": [{"@id": "codemeta:name", "@type": "rdf:Property", "rdfs:label": "name"}]}
    assert ("DEFINITION_IRI", "name") in codes(snapshot(definitions=bad))


def test_example_terms_outside_inline_context_and_keywords():
    example = {"@context": {"x": "schema:x"}, "@id": "y", "type": "z", "schema:foo": 1, "author": [{"bogus": 1}]}
    found = codes(snapshot(**{"examples/codemeta.json": example}))
    assert [t for c, t in found if c == "EXAMPLE_NO_TERM"] == ["author", "bogus"]


@pytest.mark.parametrize("path", VALID_EXAMPLES)
def test_every_valid_example_is_checked(path: str):
    assert ("EXAMPLE_NO_TERM", "bogus") in codes(snapshot(**{path: {"bogus": 1}}))


def test_missing_example_does_not_stop_the_others():
    files = snapshot(**{"codemeta.json": None, "examples/codemeta.json": {"bogus": 1}})
    assert ("EXAMPLE_NO_TERM", "bogus") in codes(files)


def test_name_repeated_in_a_long_table_still_matches():
    """With autojunk on, difflib cannot anchor on a name in over 1% of 200+ rows and reports it as drift."""
    names = [*(f"p{i}" for i in range(200)), "q", "name", "r", "name", "name"]
    context = {"@context": {**CONTEXT, **{n: {"@id": f"schema:{n}"} for n in names}}}
    table = "\n".join([*TABLE, *(f"schema:T{i},{n},Text,x" for i, n in enumerate(names))])
    renamed = [{"q": "q2", "r": "r2"}.get(n, n) for n in names]
    crosswalk = "\n".join(["Property,Fmt", "name", "readme", *renamed]) + "\n"
    found = codes(snapshot(context=context, table=table, **{"crosswalks/Fmt.csv": crosswalk}))
    assert sorted(t for c, t in found if c == "CROSSWALK_ROWS") == ["q", "q2", "r", "r2"]


def test_crosswalk_rows_are_matched_by_name_not_count():
    """A renamed row is reported as both a stray row and a missing one, never as a silent remap."""
    shifted = "Property,Fmt\nname,title\nposition,maint\n"
    findings = [f for f in check(snapshot(**{"crosswalks/Fmt.csv": shifted})) if f.code == "CROSSWALK_ROWS"]
    assert [(f.term, f.file) for f in findings] == [
        ("position", "crosswalks/Fmt.csv"),
        ("readme", "crosswalks/Fmt.csv"),
    ]
    assert "the table has readme there" in findings[0].detail


def test_many_for_one_replacement_does_not_repeat_the_table_names():
    shifted = "Property,Fmt\nposition,maint\n"
    found = [f for f in check(snapshot(**{"crosswalks/Fmt.csv": shifted})) if f.code == "CROSSWALK_ROWS"]
    assert all("the table has" not in f.detail for f in found)


def test_crosswalks_that_agree_are_reported_once():
    files = snapshot(
        **{"crosswalks/Fmt.csv": "Property,Fmt\nname,t\n", "crosswalks/Other.csv": "Property,Other\nname,\n"}
    )
    files["crosswalk.csv"] = files["crosswalk.csv"].replace(",Fmt\n", ",Fmt,Other\n")
    [finding] = [f for f in check(files) if f.code == "CROSSWALK_ROWS"]
    assert finding.file == "crosswalks/*.csv (all 2)"


def test_crosswalks_that_agree_in_part_are_listed():
    short = "Property,Fmt\nname,t\n"
    files = snapshot(**{"crosswalks/Fmt.csv": short, "crosswalks/Two.csv": short, "crosswalks/Ok.csv": CROSSWALK})
    [finding] = [f for f in check(files) if f.code == "CROSSWALK_ROWS"]
    assert finding.file == "crosswalks/Fmt.csv, crosswalks/Two.csv"


def test_aggregate_row_with_empty_parent_and_type_still_counts():
    files = snapshot(
        **{"crosswalk.csv": "Parent Type,Property,Type,Description,Fmt\nschema:Thing,name,Text,x,title\n,readme,,x,\n"}
    )
    assert check(files) == []


def test_aggregate_format_both_ways():
    files = snapshot(**{"crosswalks/New.csv": CROSSWALK.replace("Fmt", "New")})
    files["crosswalk.csv"] = files["crosswalk.csv"].replace(",Fmt\n", ",Fmt,Gone\n", 1)
    found = {(f.file, f.term, f.detail) for f in check(files) if f.code == "AGGREGATE_FORMAT"}
    assert found == {
        ("crosswalk.csv", "New", "no column for crosswalks/New.csv"),
        ("crosswalk.csv", "Gone", "column has no file in crosswalks/"),
    }


def test_two_crosswalks_with_one_format_name():
    new = CROSSWALK.replace("Fmt", "New")
    found = [
        f for f in check(snapshot(**{"crosswalks/New.csv": new, "crosswalks/New2.csv": new})) if "FORMAT" in f.code
    ]
    assert found == [
        Finding("CROSSWALK_FORMAT", "crosswalks/New.csv, crosswalks/New2.csv", "New", "files share one format name"),
        Finding("AGGREGATE_FORMAT", "crosswalk.csv", "New", "no column for crosswalks/New.csv, crosswalks/New2.csv"),
    ]


def test_no_crosswalk_files_skips_the_format_comparison():
    files = snapshot(**{"crosswalks/Fmt.csv": None})
    assert "AGGREGATE_FORMAT" not in {c for c, _ in codes(files)}


@pytest.mark.parametrize(
    ("dropped", "skipped"),
    [
        (["definitions"], ["codemeta_all.jsonld"]),
        (["crosswalk.csv"], ["crosswalk.csv"]),
        (["context"], ["codemeta.jsonld"]),
        (["table"], ["properties_description.csv"]),
        (["table", "context"], ["codemeta.jsonld", "properties_description.csv"]),
    ],
)
def test_missing_file_skips_its_checks_only(dropped: list[str], skipped: list[str]):
    findings = check(snapshot(**dict.fromkeys(dropped)))
    assert [f.file for f in findings if f.code == "SKIPPED"] == skipped
    assert all(f.code == "SKIPPED" for f in findings)


@pytest.mark.parametrize(
    "change",
    [
        {"context": "{bad"},
        {"context": {"@context": ["https://w3id.org/codemeta/3.0"]}},
        {"definitions": {"@graph": [{"@type": "rdf:Property"}]}},
        {"crosswalk.csv": ""},
    ],
)
def test_malformed_input_raises_instead_of_reporting(change: dict[str, object]):
    """The CLI turns these into exit 2; check() must not swallow them as findings or as silence."""
    with pytest.raises((ValueError, KeyError, IndexError, TypeError, AttributeError)):
        check(snapshot(**change))


@pytest.mark.parametrize("tag", ["3.1", "4.0"])
def test_release_matches_golden_output(tag: str):
    """Each release fixture prints its recorded findings.

    The golden files pin the output; they do not prove it right, the unit tests above do. Review
    the diff before regenerating with
    `uv run codemeta-drift tests/fixtures/<tag> > tests/fixtures/<tag>.expected`.
    """
    files = load_fixture(tag)
    expected = (FIXTURES / f"{tag}.expected").read_text("utf-8").splitlines()
    assert [str(f) for f in check(files)] == expected


def test_4_0_evidence_for_the_alignment_issue():
    """The facts the alignment issue quotes, pinned so a refactor cannot lose them."""
    found = codes(load_fixture("4.0"))
    for fact in [
        *(("TABLE_NO_TERM", t) for t in ("encoding", "fileFormat", "softwareSuggestions")),
        *(("TERM_NO_ROW", t) for t in ("archivedAt", "encodingFormat", "featureList")),
        ("EXAMPLE_NO_TERM", "softwareSuggestions"),
        ("DEFINITION_NO_TERM", "contiIntegration"),
        ("AGGREGATE_FORMAT", "GitLab"),
        ("AGGREGATE_FORMAT", "code.json"),
    ]:
        assert fact in found


RANGE_FACTS: dict[str, dict[str, Any]] = {
    "3.0": {
        "ranges": {
            "author": ["Organization", "Person"],
            "citation": ["CreativeWork", "URL"],
            "startDate": ["Date", "DateTime"],
        },
        "found": [("RANGE_UNKNOWN_TYPE", "reviewBody")],
    },
    "3.1": {"ranges": {"identifier": ["PropertyValue", "URL"], "funding": ["Text"]}, "found": []},
    "4.0": {
        "ranges": {
            "citation": ["CreativeWork", "Text"],
            "funding": ["Grant", "Text"],
            "maintainer": ["Organization", "Person"],
            "citeAsID": ["Text", "URL"],
            "buildInstructions": ["CreativeWork", "URL"],
        },
        "found": [
            ("RANGE_NONSTANDARD_TYPE", "citeAsID"),
            *(("RANGE_MISMATCH", t) for t in ("buildInstructions", "developmentStatus", "embargoEndDate")),
            *(("TERM_NO_ROW", t) for t in ("archivedAt", "encodingFormat", "featureList")),
            *(("TABLE_NO_TERM", t) for t in ("encoding", "fileFormat", "position", "softwareSuggestions")),
        ],
    },
}


@pytest.mark.parametrize("tag", RANGE_FACTS)
def test_term_ranges_of_each_release(tag: str):
    """Ranges use schema.org names, every class climbs to Thing, and the known gaps are findings.

    3.0 has the type cell 'The actual body of the review' and 'Datetime'; 4.0 has schema:String.
    """
    files = load_fixture(tag)
    ranges, _ = term_ranges(files)
    named = {*context_types(files), *(t for r in ranges.values() for t in r)}
    assert named <= DATATYPES | CLASS_PARENTS.keys()
    parents = class_parents(named)
    assert named - DATATYPES <= parents.keys()
    assert set().union(*(roots(parents, name) for name in parents)) == {"Thing"}
    for term, expected in RANGE_FACTS[tag]["ranges"].items():
        assert ranges[term] == expected
    found, facts = codes(files), RANGE_FACTS[tag]["found"]
    assert [f for f in facts if f not in found] == []
    assert sorted(f for f in found if f[0].startswith("RANGE_")) == sorted(
        f for f in facts if f[0].startswith("RANGE_")
    )


def roots(parents: Mapping[str, Sequence[str]], name: str, path: tuple[str, ...] = ()) -> set[str]:
    """Where every chain of parents from a class ends; fails on a cycle."""
    assert name not in path, f"cycle at {name}"
    if not parents[name]:
        return {name}
    return set().union(*(roots(parents, parent, (*path, name)) for parent in parents[name]))


def test_every_class_parent_chain_ends_at_thing():
    assert set().union(*(roots(CLASS_PARENTS, name) for name in CLASS_PARENTS)) == {"Thing"}


def test_roots_follows_every_parent():
    assert roots({"A": ["Thing", "B"], "B": ["Other"], "Thing": [], "Other": []}, "A") == {"Thing", "Other"}


UNKNOWN = "is not a schema.org v30 type this check knows"


@pytest.mark.parametrize(
    ("cell", "given", "ranges", "found"),
    [
        ("Datetime  or Text", None, ["DateTime", "Text"], []),
        (" Text ", None, ["Text"], []),
        ("   ", None, None, ["RANGE_MISSING properties_description.csv: readme: line 3 has no type"]),
        (
            "Text or Datum",
            None,
            ["Text"],
            [f"RANGE_UNKNOWN_TYPE properties_description.csv: readme: 'Datum' {UNKNOWN}"],
        ),
        (
            "URL",
            [{"@id": "schema:URL"}, {"@id": "schema:CreativeWork"}],
            ["CreativeWork", "URL"],
            [
                (
                    "RANGE_MISMATCH codemeta_all.jsonld: readme: rangeIncludes gives CreativeWork or URL,"
                    " properties_description.csv gives URL"
                )
            ],
        ),
        (
            "Text or URL",
            [{"@id": "schema:String"}, {"@id": "schema:URL"}],
            ["Text", "URL"],
            [f"RANGE_NONSTANDARD_TYPE codemeta_all.jsonld: readme: 'String' {UNKNOWN}; read as Text"],
        ),
        (
            "Date or DateTime",
            {"@id": "schema:Date"},
            ["Date"],
            [
                (
                    "RANGE_MISMATCH codemeta_all.jsonld: readme: rangeIncludes gives Date,"
                    " properties_description.csv gives Date or DateTime"
                )
            ],
        ),
        ("", {"@id": "schema:URL"}, ["URL"], ["RANGE_MISSING properties_description.csv: readme: line 3 has no type"]),
        ("", None, None, ["RANGE_MISSING properties_description.csv: readme: line 3 has no type"]),
        # Nothing known in rangeIncludes: the table's range stays, with no empty RANGE_MISMATCH.
        ("Text", [], ["Text"], []),
        (
            "Text",
            {"@id": "schema:Widget"},
            ["Text"],
            [f"RANGE_UNKNOWN_TYPE codemeta_all.jsonld: readme: 'Widget' {UNKNOWN}"],
        ),
    ],
)
def test_term_range_merges_table_and_definitions(cell: str, given: object, ranges: list[str] | None, found: list[str]):
    """The definitions' rangeIncludes wins over the table; spellings are normalised; schema:String reads as Text."""
    node = {**DEFINITIONS["@graph"][0], **({"schema:rangeIncludes": given} if given is not None else {})}
    files = snapshot(
        table="\n".join([*TABLE[:2], f"codemeta:SoftwareSourceCode,readme,{cell},x"]), definitions={"@graph": [node]}
    )
    got, findings = term_ranges(files)
    assert got == {"name": ["Text"], **({"readme": ranges} if ranges else {})}
    assert [str(f) for f in findings] == found


def test_a_term_under_several_parents_reports_a_repeated_finding_once_and_each_empty_row():
    rows = [
        "codemeta:SoftwareSourceCode,readme,URL or Widget,x",
        "schema:CreativeWork,readme,Widget,x",
        "schema:Thing,readme,,x",
    ]
    ranges, findings = term_ranges(snapshot(table="\n".join([*TABLE[:2], *rows])))
    assert ranges["readme"] == ["URL"]
    assert [str(f) for f in findings] == [
        f"RANGE_UNKNOWN_TYPE properties_description.csv: readme: 'Widget' {UNKNOWN}",
        "RANGE_MISSING properties_description.csv: readme: line 5 has no type",
    ]


@pytest.mark.parametrize(
    "spelling", ["schema:CreativeWork", "https://schema.org/CreativeWork", "http://schema.org/CreativeWork"]
)
def test_range_type_iri_spellings_are_equivalent(spelling: str):
    node = {**DEFINITIONS["@graph"][0], "schema:rangeIncludes": [{"@id": "schema:URL"}, {"@id": spelling}]}
    files = snapshot(definitions={"@graph": [node]})
    ranges, findings = term_ranges(files)
    assert ranges["readme"] == ["CreativeWork", "URL"]
    assert [f.code for f in findings] == ["RANGE_MISMATCH"]


@pytest.mark.parametrize("defined", ["codemeta:readme", "https://w3id.org/codemeta/terms/readme"])
@pytest.mark.parametrize("context", ["codemeta:readme", "https://w3id.org/codemeta/terms/readme"])
def test_a_full_and_a_prefixed_codemeta_iri_are_one_address(context: str, defined: str):
    node = {**DEFINITIONS["@graph"][0], "@id": defined, "schema:rangeIncludes": {"@id": "schema:CreativeWork"}}
    files = snapshot(definitions={"@graph": [node]}, context={"@context": {**CONTEXT, "readme": {"@id": context}}})
    ranges, findings = term_ranges(files)
    assert ranges["readme"] == ["CreativeWork"]
    assert [f.code for f in findings] == ["RANGE_MISMATCH"]
    assert "DEFINITION_IRI" not in [code for code, _ in codes(files)]


@pytest.mark.parametrize(
    ("iri", "full"),
    [
        ("codemeta:readme", "https://w3id.org/codemeta/terms/readme"),
        ("ex:readme", "https://example.org/vocab#readme"),  # a namespace may end in # as well as /
        ("codemeta:a:b", "https://w3id.org/codemeta/terms/a:b"),  # the prefix ends at the first colon
        ("https://w3id.org/codemeta/terms/readme", "https://w3id.org/codemeta/terms/readme"),
        ("other:readme", "other:readme"),
    ],
)
def test_expand_uses_the_contexts_own_prefixes(iri: str, full: str):
    files = snapshot(context={"@context": {**CONTEXT, "ex": "https://example.org/vocab#"}})
    assert expand(iri, context_prefixes(files)) == full


@pytest.mark.parametrize("context", ["codemeta:readme", "https://w3id.org/codemeta/terms/readme"])
def test_a_definition_without_a_context_term_names_the_alias_in_any_spelling(context: str):
    node = {"@id": "https://w3id.org/codemeta/terms/readme", "@type": "rdf:Property", "rdfs:label": "readMe"}
    files = snapshot(definitions={"@graph": [node]}, context={"@context": {**CONTEXT, "readme": {"@id": context}}})
    [finding] = [f for f in check(files) if f.code == "DEFINITION_NO_TERM"]
    assert f"has {node['@id']} as readme" in finding.detail


@pytest.mark.parametrize("unknown", [False, True])
def test_a_definition_without_a_label_keeps_its_range(*, unknown: bool):
    node = {
        "@id": "codemeta:readme",
        "@type": "rdf:Property",
        "schema:rangeIncludes": [{"@id": "schema:CreativeWork"}, *([{"@id": "schema:EntryPoint"}] if unknown else [])],
    }
    files = snapshot(definitions={"@graph": [node]})
    ranges, _ = term_ranges(files)
    assert ranges["readme"] == ["CreativeWork"]
    expected = [("DEFINITION_NO_TERM", ""), ("RANGE_MISMATCH", "readme")]
    if unknown:
        expected.insert(1, ("RANGE_UNKNOWN_TYPE", "codemeta:readme"))
    assert codes(files) == expected


def test_a_schema_org_definition_does_not_override_the_table():
    node = {
        "@id": "schema:name",
        "@type": "rdf:Property",
        "rdfs:label": "name",
        "schema:rangeIncludes": {"@id": "schema:URL"},
    }
    codemeta_node = {**DEFINITIONS["@graph"][0], "schema:rangeIncludes": {"@id": "schema:CreativeWork"}}
    files = snapshot(definitions={"@graph": [node, codemeta_node]})
    ranges, findings = term_ranges(files)
    assert ranges == {"name": ["Text"], "readme": ["CreativeWork"]}
    assert [(f.code, f.term) for f in findings] == [("RANGE_MISMATCH", "readme")]


def test_a_table_without_a_type_column_gives_no_range():
    files = snapshot(table="Parent Type,Property\nschema:Thing,name\ncodemeta:SoftwareSourceCode,readme\n")
    got, findings = term_ranges(files)
    assert got == {}
    assert [str(f) for f in findings] == [
        "RANGE_MISSING properties_description.csv: name: line 2 has no type",
        "RANGE_MISSING properties_description.csv: readme: line 3 has no type",
    ]


def test_unknown_context_class_is_a_finding():
    files = snapshot(context={"@context": {**CONTEXT, "Widget": {"@id": "schema:Widget"}}})
    assert [str(f) for f in check(files)] == [
        f"RANGE_UNKNOWN_TYPE codemeta.jsonld: Widget: context class 'Widget' {UNKNOWN}"
    ]


def drop_zenodo_row(files: dict[str, str]) -> None:
    files["crosswalks/Zenodo.csv"] = files["crosswalks/Zenodo.csv"].replace("\nprogrammingLanguage,\n", "\n", 1)


def rename_context_term(files: dict[str, str]) -> None:
    doc = json.loads(files["codemeta.jsonld"])
    doc["@context"]["codeRepo"] = doc["@context"].pop("codeRepository")
    files["codemeta.jsonld"] = json.dumps(doc)


def add_example_term(files: dict[str, str]) -> None:
    files["examples/codemeta.json"] = json.dumps({**json.loads(files["examples/codemeta.json"]), "bogusTerm": 1})


def duplicate_table_row(files: dict[str, str]) -> None:
    header, first, rest = files["properties_description.csv"].split("\n", 2)
    files["properties_description.csv"] = f"{header}\n{first}\n{first}\n{rest}"


@pytest.mark.parametrize(
    ("fault", "expected"),
    [
        (drop_zenodo_row, [("CROSSWALK_ROWS", "crosswalks/Zenodo.csv", "programmingLanguage")]),
        (
            rename_context_term,
            [
                ("TABLE_NO_TERM", "properties_description.csv", "codeRepository"),
                ("TERM_NO_ROW", "codemeta.jsonld", "codeRepo"),
                ("EXAMPLE_NO_TERM", "examples/codemeta.json", "codeRepository"),
            ],
        ),
        (add_example_term, [("EXAMPLE_NO_TERM", "examples/codemeta.json", "bogusTerm")]),
        (duplicate_table_row, [("TABLE_DUPLICATE", "properties_description.csv", "codeRepository")]),
    ],
)
def test_seeded_drift_in_the_4_0_release_is_found(
    fault: Callable[[dict[str, str]], None], expected: list[tuple[str, str, str]]
):
    """One fault added to the real 4.0 files shows up as new findings, on top of the release's own."""
    files = load_fixture("4.0")
    before = set(check(files))
    fault(files)
    new = {(f.code, f.file, f.term) for f in set(check(files)) - before}
    assert set(expected) <= new


@pytest.mark.parametrize(
    ("text", "span"),
    [
        ("a.b", "`a.b`"),
        ("a`@x", "``a`@x``"),
        ("x``y`z", "```x``y`z```"),
        ("`a", "`` `a ``"),
        ("a`", "`` a` ``"),
        ("ab`", "`` ab` ``"),
        ("a\nb", "`a b`"),
        # A lone CR ends a line in CommonMark too, which would end the list item before the span closes.
        ("a\r\r# b", "`a  # b`"),
        ("a\r\nb", "`a b`"),
        # CommonMark strips one space each side when both are there; the pad puts them back.
        (" a ", "`  a  `"),
        # All-space content is not stripped; an empty span cannot be written, so it shows one space.
        (" ", "` `"),
        ("  ", "`  `"),
        ("", "` `"),
    ],
)
def test_code_span_fences_past_every_backtick_run(text: str, span: str):
    assert code_span(text) == span


def test_docs_list_every_finding_code_of_checks():
    section = (ROOT / "docs/checks.md").read_text("utf-8").partition("## Every check")[2].partition("\n## ")[0]
    # Each code carries an anchor of its own name, which the coverage page links to.
    documented = set(re.findall(r"^\| `([A-Z_]+)`\{#\1\} \|", section, re.MULTILINE))
    tree = ast.parse((ROOT / "src/codemeta_drift/checks.py").read_text("utf-8"))
    # Under `just mutation` the file also holds each mutant's copy (name ends __mutmut_<n>), with altered strings.
    mutated = {
        id(node)
        for fn in ast.walk(tree)
        if isinstance(fn, ast.FunctionDef) and re.search(r"__mutmut_\d+$", fn.name)
        for node in ast.walk(fn)
    }
    codes = {
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in mutated
    }
    assert documented == {c for c in codes if re.fullmatch(r"[A-Z][A-Z_]{5,}", c)}
