"""Compare two mapping exports: rows keyed by format and term, ``context_terms`` and ``term_ranges``."""

import json
from typing import Any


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
