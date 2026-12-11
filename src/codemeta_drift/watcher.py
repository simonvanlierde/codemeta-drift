"""Compare downloaded schemas and prepare deduplicated issue drafts without external writes."""

import hashlib
import json
import re
from typing import Any

from codemeta_drift.checks import code_span
from codemeta_drift.conformance import array_items, branches, resolve_schema, with_derived
from codemeta_drift.paths import PIECES, parse


def schema_paths(root: dict[str, Any]) -> set[str]:
    """Enumerate declared property paths, following local refs and list items, without recursive loops."""

    def walk(node: object, prefix: str, seen: frozenset[int]) -> set[str]:
        paths = set()
        for branch in branches(root, node):
            if id(branch) in seen:
                continue
            visited = seen | {id(branch)}
            properties = branch.get("properties", {})
            if not isinstance(properties, dict):
                msg = "schema properties must be an object"
                raise ValueError(msg)  # noqa: TRY004 - report malformed JSON as one validation error
            for key, child in properties.items():
                path = f"{prefix}.{key}" if prefix else key
                paths.add(path)
                paths |= walk(child, path, visited)
            if prefix:
                for item in array_items(branch):
                    paths |= walk(item, f"{prefix}[]", visited)
        return paths

    return walk(root, "", frozenset())


# Subtrees that hold no metadata, so a new field there needs no mapping row: pyproject's [tool] tables
# configure tools, and SchemaStore adds one for each new tool. CFF's preferred-citation is a reference, reported
# once under cff-preferred.
NOT_METADATA = {"pep621": ("tool",), "cff-1.2.0": ("preferred-citation",)}


def schema_changes(rows: list[dict[str, Any]], before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, str]]:
    """List broken mapped paths and newly declared paths without any mapping, in stable order."""
    if before.keys() != after.keys():
        msg = "before and after must contain the same format schemas"
        raise ValueError(msg)
    before, after = with_derived(before), with_derived(after)
    changes = []
    for fmt, schema in sorted(after.items()):
        if not isinstance(schema, dict) or not isinstance(before[fmt], dict):
            msg = f"{fmt} schema must be an object"
            raise ValueError(msg)  # noqa: TRY004 - report malformed JSON as one validation error
        paths = {
            path
            for row in rows
            if row["format"] == fmt and row["path"] is not None
            for path in PIECES.split(row["path"])
        }
        changes.extend(
            {"format": fmt, "kind": "broken", "path": path, "detail": reason}
            for path in sorted(paths)
            if (reason := resolve_schema(schema, path))
        )
        covered = set()
        # Sorted so a path outside the grammar always meets the rest in one order.
        for path in sorted(paths):
            try:
                [[steps]] = parse(path)
            except ValueError:  # already reported above as broken: not a path
                continue
            prefix = ""
            for key, is_list, filter_key, _ in steps:
                field = f"{prefix}.{key}" if prefix else key
                covered.add(field)
                if filter_key:
                    covered.add(f"{field}[].{filter_key}")
                prefix = field + ("[]" if is_list else "")
        changes.extend(
            {"format": fmt, "kind": "unmapped", "path": path, "detail": "new field has no mapping row"}
            for path in sorted(schema_paths(schema) - schema_paths(before[fmt]) - covered)
            if path.split(".")[0].removesuffix("[]") not in NOT_METADATA.get(fmt, ())
        )
    return changes


DESCRIBE_LABEL = re.compile(r"-[0-9]+-g[0-9a-f]+$")
"""The suffix `git describe` adds to a tag: commits since it and the abbreviated hash."""


def pin_ref(source: str) -> tuple[str, str | None]:
    """The tag and, when present, commit of citesync's MAPPING_SOURCE (one `tag <x>` line, at most one `commit <x>`).

    A `git describe` label tag needs the commit line: GitHub does not resolve the label as a ref.
    """
    values = {
        key: [parts[1] for line in source.splitlines() if len(parts := line.split()) > 1 and parts[0] == key]
        for key in ("tag", "commit")
    }
    if len(values["tag"]) != 1:
        msg = "MAPPING_SOURCE must contain exactly one tag line"
        raise ValueError(msg)
    if len(values["commit"]) > 1:
        msg = "MAPPING_SOURCE must contain at most one commit line"
        raise ValueError(msg)
    tag, commit = values["tag"][0], next(iter(values["commit"]), None)
    if commit is None and DESCRIBE_LABEL.search(tag):
        msg = f"MAPPING_SOURCE tag {tag} is a git describe label and needs a commit line"
        raise ValueError(msg)
    return tag, commit


def release_version(tag: str) -> tuple[int, int, int]:
    """Numeric release version of `vX.Y.Z`, or of a `git describe` label `vX.Y.Z-N-g<hex>` (its base release).

    A describe label names a commit after X.Y.Z, so it is behind only a later release. Other refs are rejected
    rather than guessing their order.
    """
    m = re.fullmatch(r"v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:" + DESCRIBE_LABEL.pattern + ")?", tag)
    if not m:
        msg = f"expected a stable release tag or its git describe label, got {tag!r}"
        raise ValueError(msg)
    major, minor, patch = map(int, m.groups())
    return major, minor, patch


def schema_plans(changes: list[dict[str, str]]) -> list[dict[str, str]]:
    """One codemeta-drift issue listing the schema changes, titled by their fingerprint; none for no changes."""
    if not changes:
        return []
    digest = hashlib.sha256(json.dumps(changes, sort_keys=True).encode()).hexdigest()[:12]
    return [
        {
            "repo": "simonvanlierde/codemeta-drift",
            "title": f"Review schema changes {digest}",
            "body": "These schema fields need review:\n\n"
            + "\n".join(f"- {c['format']}: {c['kind']} {code_span(c['path'])} ({c['detail']})" for c in changes),
        }
    ]


def pin_plans(pin_tag: str, latest_tag: str) -> list[dict[str, str]]:
    """One citesync issue when the pin is behind the latest release; none when it is equal or newer."""
    if release_version(pin_tag) >= release_version(latest_tag):
        return []
    return [
        {
            "repo": "simonvanlierde/citesync",
            "title": f"Update mapping pin to {latest_tag}",
            "body": f"The mapping pin is {pin_tag}; the latest stable mapping release is {latest_tag}.\n"
            "Review the export and update MAPPING_SOURCE with its matching files and hashes.",
        }
    ]


def issue_plans(
    changes: list[dict[str, str]], pin_tag: str, latest_tag: str, existing_titles: set[str]
) -> list[dict[str, str]]:
    """Prepare one schema issue and one behind-pin issue, suppressing existing titles.

    Existing titles must include closed issues too: closing an issue is a human decision, and
    an unchanged next run must not reopen it. This function sends nothing and mutates no state.
    """
    plans = schema_plans(changes) + pin_plans(pin_tag, latest_tag)
    return [plan for plan in plans if plan["title"] not in existing_titles]
