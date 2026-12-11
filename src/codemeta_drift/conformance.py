"""Check that every path in a mapping export names a property in its format's own JSON Schema.

A step resolves when the schema in reach has the key under ``properties``, a matching
``patternProperties`` entry, or an ``additionalProperties`` schema. Local ``$ref``s are followed,
and a key found in any branch of ``allOf``, ``anyOf`` or ``oneOf`` counts. ``key[]`` and
``key[k=v]`` need item schemas (``items`` or ``prefixItems``); a filter needs ``k`` in an item schema.
An external ``$ref`` is not followed, so a key only reachable through one does not resolve.
"""

import re
from collections.abc import Iterator, Mapping
from typing import Any

from codemeta_drift.checks import Finding
from codemeta_drift.paths import PIECES, parse

SCHEMA_FILES = {
    "cff-1.2.0": "cff-1.2.0.json",
    "pep621": "pyproject.json",
    "npm": "package.json",
    "cargo": "cargo.json",
    "composer": "composer.json",
    "zenodo": "zenodo.json",
}
"""The schema file for each format that has one. Zenodo uses a verified structural subset; codemeta is not checked."""

type Schema = dict[str, Any]


def with_derived(schemas: Mapping[str, Schema]) -> dict[str, Schema]:
    """The schemas plus ``cff-preferred``: a CFF ``preferred-citation`` is a ``definitions/reference`` object."""
    derived = dict(schemas)
    if isinstance(cff := schemas.get("cff-1.2.0"), dict):
        # Root properties go so that only reference keys resolve; definitions stay for the $refs.
        derived["cff-preferred"] = {key: value for key, value in cff.items() if key != "properties"} | {
            "$ref": "#/definitions/reference"
        }
    return derived


def branches(root: Schema, node: object, seen: frozenset[int] = frozenset()) -> Iterator[Schema]:
    """The node and every schema it stands for through local $ref, allOf, anyOf and oneOf."""
    if not isinstance(node, dict) or id(node) in seen:
        return
    seen |= {id(node)}
    yield node
    ref = node.get("$ref")
    if isinstance(ref, str) and (ref == "#" or ref.startswith("#/")):
        target: Any = root
        for token in ref[1:].split("/")[1:]:
            part = token.replace("~1", "/").replace("~0", "~")
            if isinstance(target, dict):
                target = target.get(part, {})
            elif isinstance(target, list) and re.fullmatch(r"0|[1-9][0-9]*", part) and int(part) < len(target):
                target = target[int(part)]
            else:
                target = {}
        yield from branches(root, target, seen)
    for combinator in ("allOf", "anyOf", "oneOf"):
        for sub in node.get(combinator, ()):
            yield from branches(root, sub, seen)


def child(node: Schema, key: str) -> object:
    """The schema of ``key`` inside one object schema, or None when the object has no such key."""
    if key in node.get("properties", {}):
        return node["properties"][key]
    for pattern, sub in node.get("patternProperties", {}).items():
        if re.search(pattern, key):
            return sub
    extra = node.get("additionalProperties")
    return extra if isinstance(extra, dict) else None


def array_items(node: Schema) -> Iterator[Schema]:
    """Item schemas for homogeneous arrays and both draft-07 and modern tuple arrays."""
    for key in ("items", "prefixItems"):
        value = node.get(key)
        if isinstance(value, dict):
            yield value
        elif isinstance(value, list):
            yield from (item for item in value if isinstance(item, dict))


def resolve_schema(root: Schema, path: str) -> str | None:
    """Why one path piece (no `` | `` or `` + ``) is not in the schema, or None when every step resolves."""
    try:
        [[steps]] = parse(path)
    except ValueError:  # not a path, or several alternatives
        return "not a path"
    nodes: list[object] = [root]
    for key, is_list, k, _ in steps:
        found: list[object] = [c for n in nodes for b in branches(root, n) if (c := child(b, key)) is not None]
        if not found:
            return f"no {key!r}"
        if is_list:
            found = [item for n in found for b in branches(root, n) for item in array_items(b)]
            if not found:
                return f"{key!r} is not a list"
            if k and not any(child(b, k) is not None for n in found for b in branches(root, n)):
                return f"items of {key!r} have no {k!r}"
        nodes = found
    return None


def conform(rows: list[dict[str, Any]], schemas: Mapping[str, Schema]) -> list[Finding]:
    """A ``PATH_NOT_IN_SCHEMA`` finding for each path alternative its format's schema lacks.

    Rows of a format with no entry in ``schemas`` (after ``with_derived``), and rows whose path is null, are not
    checked.
    """
    schemas = with_derived(schemas)
    return [
        Finding("PATH_NOT_IN_SCHEMA", row["format"], row["term"], f"{alternative}: {why}")
        for row in rows
        if (schema := schemas.get(row["format"])) is not None
        for alternative in PIECES.split(row["path"] or "")
        if alternative and (why := resolve_schema(schema, alternative))
    ]
