"""Compare two mapping exports: rows keyed by format and term, ``context_terms`` and ``term_ranges``."""

import json
import re
from pathlib import Path
from typing import Any

TERM = re.compile(
    json.loads(Path(__file__).with_name("mapping.schema.json").read_text("utf-8"))["properties"]["context_terms"][
        "items"
    ]["pattern"]
)
"""The schema's term name pattern. ``text`` prints term names raw, so a newline in one would forge a line."""

FIELD = re.compile(r"[a-z_]+")
"""A row field name ``text`` prints raw. The schema leaves row keys open; every field it names matches this."""


def validate_terms(mapping: dict[str, Any]) -> None:
    """Reject term lists and row field names that ``text`` cannot print safely.

    ``context_terms`` must be a list of term names (the schema's pattern), ``term_ranges`` a map of term -> type
    list, and each row field name must match ``FIELD``. ``hub.validate_mapping`` checks the rows only and accepts
    unknown row fields; both term fields may be absent, as in exports before schema 1.11.
    """
    for i, row in enumerate(mapping["rows"], 1):
        if not all(FIELD.fullmatch(field) for field in row):
            msg = f"mapping row {i} has a field name other than lowercase letters and _"
            raise ValueError(msg)
    terms = mapping.get("context_terms", [])
    if not isinstance(terms, list) or not all(isinstance(t, str) and TERM.fullmatch(t) for t in terms):
        msg = "mapping context_terms must be a list of term names"
        raise ValueError(msg)
    ranges = mapping.get("term_ranges", {})
    if not isinstance(ranges, dict) or not all(
        TERM.fullmatch(term) and isinstance(types, list) and all(isinstance(t, str) for t in types)
        for term, types in ranges.items()
    ):
        msg = "mapping term_ranges must map each term to a list of type names"
        raise ValueError(msg)


def diff(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """What changed from ``old`` to ``new``.

    ``added`` and ``removed`` are whole rows. ``changed`` lists each row in both with its ``format``,
    ``term`` and ``changes``: field -> [old, new], a field one side lacks being null. ``context_terms``
    holds the terms ``added`` and ``removed``; ``term_ranges`` maps each term whose ranges differ to
    [old, new]. Everything is sorted, so the same inputs give the same output.
    """
    before = {(r["format"], r["term"]): r for r in old["rows"]}
    after = {(r["format"], r["term"]): r for r in new["rows"]}
    changed = []
    for key in sorted(before.keys() & after.keys()):
        a, b = before[key], after[key]
        if fields := {f: [a.get(f), b.get(f)] for f in sorted(a.keys() | b.keys()) if a.get(f) != b.get(f)}:
            changed.append({"format": key[0], "term": key[1], "changes": fields})
    # 1.10 exports have no term_ranges.
    terms_a, terms_b = set(old.get("context_terms", [])), set(new.get("context_terms", []))
    ranges_a, ranges_b = old.get("term_ranges", {}), new.get("term_ranges", {})
    return {
        "added": [after[k] for k in sorted(after.keys() - before.keys())],
        "removed": [before[k] for k in sorted(before.keys() - after.keys())],
        "changed": changed,
        "context_terms": {"added": sorted(terms_b - terms_a), "removed": sorted(terms_a - terms_b)},
        "term_ranges": {
            t: [ranges_a.get(t), ranges_b.get(t)]
            for t in sorted(ranges_a.keys() | ranges_b.keys())
            if ranges_a.get(t) != ranges_b.get(t)
        },
    }


def text(result: dict[str, Any]) -> str:
    """One line per change: ``+`` an added row, ``-`` a removed one, ``~`` a changed field; values as JSON."""

    def show(value: object) -> str:
        return json.dumps(value, ensure_ascii=False)

    lines = [f"+ {r['format']} {r['term']}: {show(r.get('path'))}" for r in result["added"]]
    lines += [f"- {r['format']} {r['term']}: {show(r.get('path'))}" for r in result["removed"]]
    lines += [
        f"~ {c['format']} {c['term']}: {field}: {show(a)} -> {show(b)}"
        for c in result["changed"]
        for field, (a, b) in c["changes"].items()
    ]
    lines += [f"+ context_terms: {t}" for t in result["context_terms"]["added"]]
    lines += [f"- context_terms: {t}" for t in result["context_terms"]["removed"]]
    lines += [f"~ term_ranges {t}: {show(a)} -> {show(b)}" for t, (a, b) in result["term_ranges"].items()]
    return "".join(f"{line}\n" for line in lines)
