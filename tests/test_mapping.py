import json
import re
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from codemeta_drift.export import FORMATS as ALL_FORMATS
from codemeta_drift.export import curated_tags, generator, latest_tag

ROOT = Path(__file__).parent.parent
SCHEMA = json.loads((ROOT / "src/codemeta_drift/mapping.schema.json").read_text())
EXAMPLE = json.loads((ROOT / f"examples/mapping-{latest_tag()}.json").read_text())
PATH = re.compile(SCHEMA["$defs"]["row"]["properties"]["path"]["pattern"])

FORMATS = ("cff-1.2.0", "codemeta", "zenodo", "pep621", "cargo", "npm")
TERMS = ("name", "version", "author", "license", "identifier", "swhid", "codeRepository", "description", "keywords")


def test_schema_is_valid_2020_12():
    Draft202012Validator.check_schema(SCHEMA)


def test_example_validates():
    Draft202012Validator(SCHEMA).validate(EXAMPLE)


def test_example_has_a_row_for_every_format_and_term():
    pairs = [(row["format"], row["term"]) for row in EXAMPLE["rows"]]
    assert len(pairs) == len(set(pairs))
    assert {(f, t) for f in FORMATS for t in TERMS} <= set(pairs)


@pytest.mark.parametrize("path", sorted({row["path"] for row in EXAMPLE["rows"] if row["path"]}))
def test_path_grammar_accepts_example_paths(path: str):
    assert PATH.fullmatch(path)


@pytest.mark.parametrize(
    "path",
    [
        "",
        "a..b",
        ".a",
        "a.",
        "a[0]",
        "a[]x",
        "a[type=]",
        "a[=doi]",
        "a[]]",
        "a.[]",
        "a|b",
        "a | ",
        "a  | b",
        "a b",
        "1a",
        "@@a",
        "a[@@x=1]",
        "a.@",
    ],
)
def test_path_grammar_rejects_malformed_paths(path: str):
    assert not PATH.fullmatch(path)


def test_unknown_schema_major_fails_validation():
    errors = list(Draft202012Validator(SCHEMA).iter_errors({**EXAMPLE, "schema_version": "2.0"}))
    assert [e.json_path for e in errors] == ["$.schema_version"]


def test_a_minor_with_new_optional_fields_validates():
    """A 1.0 consumer validates a 1.1 file that adds optional fields, as the contract promises."""
    later = {
        **EXAMPLE,
        "schema_version": "1.1",
        "created": "2027-01-01",
        "generator": {**EXAMPLE["generator"], "url": "https://example.org"},
        "rows": [{**row, "predicate_id": "skos:exactMatch"} for row in EXAMPLE["rows"]],
    }
    Draft202012Validator(SCHEMA).validate(later)


def test_example_generator_is_this_release():
    assert EXAMPLE["generator"] == generator()


def test_person_sub_terms_line_up_with_their_term():
    """Each alternative of a sub-term, and each + part of it, starts with the matching one of its term."""
    paths = {(row["format"], row["term"]): row["path"] for row in EXAMPLE["rows"]}
    for (fmt, term), path in paths.items():
        parent = paths.get((fmt, term.split(".")[0])) if "." in term else None
        if path is None or parent is None:
            continue
        subs, terms = path.split(" | "), parent.split(" | ")
        assert len(subs) == len(terms), (fmt, term)
        for sub, alt in zip(subs, terms, strict=True):
            parts, term_parts = sub.split(" + "), alt.split(" + ")
            # A one-chain term may still have + parts in a sub-term (VIVO's two shapes of author name).
            if len(term_parts) == 1:
                assert all(part.startswith(alt) for part in parts), (fmt, term)
            else:
                assert len(parts) == len(term_parts), (fmt, term)
                assert all(p.startswith(t) for p, t in zip(parts, term_parts, strict=True)), (fmt, term)


EXAMPLES = {tag: json.loads((ROOT / f"examples/mapping-{tag}.json").read_text()) for tag in curated_tags()}


@pytest.mark.parametrize("tag", curated_tags())
def test_pkg_info_authors_are_lists(tag: str):
    """Author holds comma-separated names (pyproject.toml spec) and Author-email RFC 822 addresses: both are lists."""
    rows = EXAMPLES[tag]["rows"]
    paths = {row["path"] for row in rows if row["format"] == "pkg-info" and row["term"].startswith("author")}
    assert paths == {"Author[] + Author-email[]", None}


def test_a_cell_gives_the_same_path_at_every_tag():
    """A row whose crosswalk cell is the same at two tags reads the same path at both: a fix reaches every export."""
    seen: dict[tuple[str, str, str | None], tuple[str, str | None]] = {}
    for tag, mapping in EXAMPLES.items():
        for row in mapping["rows"]:
            key = (row["format"], row["term"], row.get("crosswalk_cell"))
            other = seen.setdefault(key, (tag, row["path"]))
            assert other[1] == row["path"], (key, other[0], tag)


# Formats with a place for the publisher and the resource type; every other format has a null row.
PUBLISHER = {
    "crossref",
    "cff-preferred",
    "codemeta",
    "codemeta-2",
    "bibtex",
    "datacite",
    "dcat-3",
    "doap",
    "wikidata",
    "ris",
    "endnote",
    "code-json-2.0",
    "ro-crate",
    "croissant",
    "dublin-core",
    "mods",
    "vivo-1.8",
    "spase-2.6.1",
    "iso-19115-1-2014",
}
RESOURCE_TYPE = {
    "crossref",
    "cff-preferred",
    "codemeta",
    "codemeta-2",
    "cff-1.2.0",
    "zenodo",
    "figshare",
    "datacite",
    "dcat-3",
    "wikidata",
    "ris",
    "endnote",
    "ro-crate",
    "croissant",
    "dublin-core",
    "mods",
    "vivo-1.8",
    "iso-19115-1-2014",
}


def test_example_null_rows():
    nulls = {(row["format"], row["term"]) for row in EXAMPLE["rows"] if row["path"] is None}
    contributor = ("contributor", "contributor.givenName", "contributor.familyName", "contributor.@id")
    assert nulls == (
        {(f, t) for f in ("pep621", "cargo", "npm") for t in ("author.@id", "identifier", "swhid", "contributor.@id")}
        | {(f, t) for f in ("cff-1.2.0", "pep621", "cargo") for t in contributor}
        | {(f, "datePublished") for f in ("pep621", "cargo", "npm")}
        | {("composer", t) for t in ("author.@id", "identifier", "swhid", "publisher", "resourceType", *contributor)}
        | {("pkg-info", t) for t in ("author.@id", "identifier", "swhid", "datePublished", *contributor)}
        | {("r-description", t) for t in ("identifier", "swhid", "keywords")}
        | {("julia", t) for t in ("license", "identifier", "swhid", "codeRepository", "description", "keywords")}
        | {("julia", t) for t in ("datePublished", *contributor)}
        | {("datacite", t) for t in ("swhid", "codeRepository")}
        | {("bibtex", t) for t in ("author.@id", *contributor)}
        | {
            ("setup-py", t)
            for t in (
                "author.@id",
                "contributor",
                "contributor.givenName",
                "contributor.familyName",
                "contributor.@id",
                "identifier",
                "swhid",
                "datePublished",
            )
        }
        | {
            ("ruby-gem", t)
            for t in (
                "author.@id",
                "contributor",
                "contributor.givenName",
                "contributor.familyName",
                "contributor.@id",
                "identifier",
                "swhid",
                "keywords",
                "datePublished",
            )
        }
        | {("maven", t) for t in ("author.@id", "contributor.@id", "identifier", "swhid", "keywords", "datePublished")}
        | {("cpan-meta-2", t) for t in ("author.@id", "contributor.@id", "identifier", "swhid", "datePublished")}
        | {
            ("nuget", t)
            for t in (
                "author.@id",
                "contributor",
                "contributor.givenName",
                "contributor.familyName",
                "contributor.@id",
                "identifier",
                "swhid",
                "datePublished",
            )
        }
        | {
            ("pubspec", t)
            for t in (
                "author.@id",
                "contributor",
                "contributor.givenName",
                "contributor.familyName",
                "contributor.@id",
                "license",
                "identifier",
                "swhid",
                "datePublished",
            )
        }
        | {
            ("cabal", t)
            for t in (
                "author.@id",
                "contributor",
                "contributor.givenName",
                "contributor.familyName",
                "contributor.@id",
                "identifier",
                "swhid",
                "datePublished",
            )
        }
        | {
            ("typst", t)
            for t in (
                "author.@id",
                "contributor",
                "contributor.givenName",
                "contributor.familyName",
                "contributor.@id",
                "identifier",
                "swhid",
                "datePublished",
            )
        }
        | {
            ("quarto", t)
            for t in (
                "author.@id",
                "contributor",
                "contributor.givenName",
                "contributor.familyName",
                "contributor.@id",
                "license",
                "identifier",
                "swhid",
                "codeRepository",
                "description",
                "keywords",
                "datePublished",
            )
        }
        | {
            ("github", t)
            for t in (
                "version",
                "author",
                "author.givenName",
                "author.familyName",
                "author.@id",
                "contributor",
                "contributor.givenName",
                "contributor.familyName",
                "contributor.@id",
                "identifier",
                "swhid",
                "datePublished",
            )
        }
        | {
            ("figshare", t)
            for t in (
                "version",
                "contributor",
                "contributor.givenName",
                "contributor.familyName",
                "contributor.@id",
                "swhid",
                "codeRepository",
            )
        }
        | {
            ("bio-tools", t)
            for t in (
                "swhid",
                "datePublished",
            )
        }
        | {
            ("leiningen", t)
            for t in (
                "author",
                "author.givenName",
                "author.familyName",
                "author.@id",
                "contributor",
                "contributor.givenName",
                "contributor.familyName",
                "contributor.@id",
                "identifier",
                "swhid",
                "keywords",
                "datePublished",
            )
        }
        | {
            ("octave", t)
            for t in (
                "author.@id",
                "contributor",
                "contributor.givenName",
                "contributor.familyName",
                "contributor.@id",
                "identifier",
                "swhid",
                "keywords",
            )
        }
        | {
            ("publiccode-0.8", t)
            for t in (
                "description",
                "author",
                "author.givenName",
                "author.familyName",
                "author.@id",
                "contributor",
                "contributor.givenName",
                "contributor.familyName",
                "contributor.@id",
                "identifier",
                "swhid",
                "keywords",
            )
        }
        | {
            ("swmath", t)
            for t in (
                "version",
                "author.@id",
                "contributor",
                "contributor.givenName",
                "contributor.familyName",
                "contributor.@id",
                "identifier",
                "swhid",
                "datePublished",
            )
        }
        | {
            ("spdx-2.3", t)
            for t in (
                "author.@id",
                "contributor",
                "contributor.givenName",
                "contributor.familyName",
                "contributor.@id",
                "identifier",
                "keywords",
            )
        }
        | {("dcat-3", t) for t in ("swhid", "codeRepository")}
        | {
            ("doap", t)
            for t in (
                "identifier",
                "swhid",
            )
        }
        | {
            ("wikidata", t)
            for t in (
                "author.givenName",
                "author.familyName",
                "author.@id",
                "contributor.givenName",
                "contributor.familyName",
                "contributor.@id",
            )
        }
        | {(f, "publisher") for f in ALL_FORMATS if f not in PUBLISHER}
        | {(f, "resourceType") for f in ALL_FORMATS if f not in RESOURCE_TYPE}
        | {
            (fmt, t)
            for fmt in ("ris", "endnote")
            for t in (
                "author.@id",
                "contributor",
                "contributor.givenName",
                "contributor.familyName",
                "contributor.@id",
                "license",
                "swhid",
            )
        }
        | {(f, t) for f in ("gitlab", "code-json-2.0") for t in ("author.givenName", "author.familyName", "author.@id")}
        | {(f, t) for f in ("gitlab", "code-json-2.0") for t in ("identifier", "swhid", "datePublished", *contributor)}
        | {(f, t) for f in ("ro-crate", "croissant") for t in ("swhid", "codeRepository")}
        | {("dublin-core", t) for t in ("version", "swhid", "codeRepository")}
        | {("debian", t) for t in ("author", "author.givenName", "author.familyName", "author.@id", *contributor)}
        | {("debian", t) for t in ("identifier", "swhid", "keywords", "datePublished")}
        | {("mods", t) for t in ("swhid", "codeRepository")}
        | {("vivo-1.8", t) for t in ("license", "codeRepository", *contributor)}
        | {("iso-19115-1-2014", t) for t in ("swhid", "codeRepository")}
        | {("spase-2.6.1", t) for t in ("author.@id", "license", "swhid", "keywords", *contributor[1:])}
        | {("gitlab", "version"), ("gitlab", "author"), ("code-json-2.0", "author")}
        | {(fmt, t) for fmt in ("arxiv", "cff-preferred") for t in contributor}
        | {
            (fmt, t)
            for fmt in ("crossref", "arxiv")
            for t in ("version", "license", "swhid", "codeRepository", "keywords")
        }
        | {("arxiv", t) for t in ("author.givenName", "author.familyName", "author.@id", "identifier")}
    )


@pytest.mark.parametrize("cell", [False, 42, ["package.keyword"], {}])
def test_crosswalk_cell_rejects_non_text_values(cell: object):
    row = {**EXAMPLE["rows"][0], "crosswalk_cell": cell}
    errors = list(Draft202012Validator(SCHEMA).iter_errors({**EXAMPLE, "rows": [row]}))
    assert [e.json_path for e in errors] == ["$.rows[0].crosswalk_cell"]


def test_original_cell_is_optional_for_older_exports():
    older = {
        **EXAMPLE,
        "schema_version": "1.2",
        "rows": [{k: v for k, v in row.items() if k != "crosswalk_cell"} for row in EXAMPLE["rows"]],
    }
    Draft202012Validator(SCHEMA).validate(older)


def test_each_export_lists_its_tags_context_terms():
    """The terms a consumer checks codemeta.json keys against are those of the tag's codemeta.jsonld."""
    assert "softwareSuggestions" in EXAMPLES["3.1"]["context_terms"]
    assert "softwareSuggestions" not in EXAMPLES["4.0"]["context_terms"]
    for mapping in EXAMPLES.values():
        assert mapping["context_terms"] == sorted(mapping["context_terms"])
        assert {"name", "author", "codeRepository"} <= set(mapping["context_terms"])
