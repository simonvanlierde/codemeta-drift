import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "examples/bibliography-write-1.json"


@pytest.mark.parametrize(
    ("kind", "terms", "bibtex", "ris"),
    [
        pytest.param(
            "article",
            {
                "containerTitle": "Journal of Imaginary Lenses",
                "volume": "19",
                "issue": "3",
                "pagination": "S12 \u2013 S19",
                "arxivId": "2611.23456v2",
                "primaryCategory": "cs.DL",
            },
            {"journal": "Journal of Imaginary Lenses", "volume": "19", "number": "3", "pages": "S12 \u2013 S19"},
            {"JF": "Journal of Imaginary Lenses", "VL": "19", "IS": "3", "SP": "S12", "EP": "S19"},
            id="journal-with-range",
        ),
        pytest.param(
            "conference",
            {"containerTitle": "Lens Proceedings", "pagination": "e104"},
            {"booktitle": "Lens Proceedings", "pages": "e104"},
            {"T2": "Lens Proceedings", "SP": "e104"},
            id="conference-with-locator",
        ),
        pytest.param(
            "article",
            {"pagination": "101-120"},
            {"pages": "101-120"},
            {"SP": "101", "EP": "120"},
            id="plain-hyphenated-range",
        ),
        pytest.param(
            "article",
            {"pagination": "12-15, 20"},
            {"pages": "12-15, 20"},
            {"SP": "12-15, 20"},
            id="compound-pages-are-not-a-simple-range",
        ),
        pytest.param(
            "preprint",
            {"arxivId": "2611.23456v2", "primaryCategory": "cs.DL"},
            {"eprint": "2611.23456v2", "archivePrefix": "arXiv", "primaryClass": "cs.DL"},
            {},
            id="preprint-with-category",
        ),
        pytest.param(
            "preprint",
            {"arxivId": "2611.23456v2"},
            {"eprint": "2611.23456v2", "archivePrefix": "arXiv"},
            {},
            id="preprint-with-id-only",
        ),
        pytest.param("preprint", {"primaryCategory": "cs.DL"}, {}, {}, id="category-without-id"),
    ],
)
def test_bibliography_write_profile(kind: str, terms: dict[str, str], bibtex: dict[str, str], ris: dict[str, str]):
    profile = json.loads(PROFILE.read_text("utf-8"))
    assert profile["schema_version"] == 1
    for fmt, expected in (("bibtex", bibtex), ("ris", ris)):
        rules = profile[fmt]
        written = {field: terms[term] for term, field in rules["slots"].items() if terms.get(term)}
        if title := terms.get("containerTitle"):
            venue = rules["containerTitle"]
            written[venue.get(kind, venue["default"])] = title
        if fmt == "ris" and (pages := terms.get("pagination")):
            pagination = rules["pagination"]
            if span := re.fullmatch(pagination["range_pattern"], pages.strip()):
                written.update(zip((pagination["start"], pagination["end"]), span.groups(), strict=True))
            else:
                written[pagination["start"]] = " ".join(pages.split())
        if fmt == "bibtex" and kind == "preprint" and terms.get("arxivId"):
            arxiv = rules["arxivPreprint"]
            written.update(arxiv["fixed"])
            written.update({field: terms[term] for term, field in arxiv["slots"].items() if terms.get(term)})
        assert written == expected
