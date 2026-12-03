"""Join a CodeMeta property table to the original cells of one crosswalk."""

import csv
import io
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from codemeta_drift.checks import TABLE, Row


@dataclass(frozen=True)
class ReferenceRow:
    """One CodeMeta property-table row and its original crosswalk cell, if identifiable."""

    parent: str
    property: str
    type: str
    description: str
    property_line: int
    state: Literal["populated", "blank", "missing", "ambiguous"]
    cell: str | None
    cell_line: int | None


def _records(text: str) -> list[Row]:
    """Read nonblank CSV records with their first physical line."""
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    records, start = [], 1
    for row in reader:
        if any(value.strip() for value in row):
            records.append((start, row))
        start = reader.line_num + 1
    return records


def _matches(names: list[str], source_names: list[str]) -> dict[int, int]:
    """Crosswalk row index by property-table row index, without guessing duplicate identities."""
    if names == source_names:
        # The two-column crosswalk has no parent field. Upstream requires identical row order.
        return dict(enumerate(range(len(names))))

    counts = Counter(names)
    source_counts = Counter(source_names)
    unique_source = {name: i for i, name in enumerate(source_names) if source_counts[name] == 1}
    matches = {i: unique_source[name] for i, name in enumerate(names) if counts[name] == 1 and name in unique_source}

    def signatures(seq: list[str]) -> list[tuple[str | None, str, str | None]]:
        padded = [None, *seq, None]
        return list(zip(padded[:-2], seq, padded[2:], strict=True))

    table_signatures, source_signatures = signatures(names), signatures(source_names)
    table_tally, source_tally = Counter(table_signatures), Counter(source_signatures)
    for i, signature in enumerate(source_signatures):
        before, name, after = signature
        # A duplicate in a misaligned table needs two matching neighbours, unique as a group in both files.
        if (
            counts[name] > 1
            and before is not None
            and after is not None
            and table_tally[signature] == source_tally[signature] == 1
        ):
            matches[table_signatures.index(signature)] = i
    return matches


def reference_rows(files: Mapping[str, str], crosswalk: str) -> tuple[list[ReferenceRow], list[tuple[int, str, str]]]:
    """Read each property-table row, preserving exact cell text and 1-based physical source lines.

    An empty cell has a source line. A missing row has none. An ambiguous row has one or more
    crosswalk occurrences that could not be tied to a parent type. Return unknown crosswalk keys
    separately as (line, key, cell). Invalid headers, malformed keyed rows or repeated property-table
    keys raise ValueError. Invalid CSV quoting raises csv.Error. Missing files raise KeyError.
    """
    table = _records(files[TABLE])
    if not table or table[0][1] != ["Parent Type", "Property", "Type", "Description"]:
        msg = f"{TABLE}: expected a property table header"
        raise ValueError(msg)
    source = _records(files[crosswalk])
    if not source or len(source[0][1]) != 2 or source[0][1][0] != "Property":
        msg = f"{crosswalk}: expected a two-column crosswalk header"
        raise ValueError(msg)

    table = table[1:]
    # A row without a CodeMeta property is a source-format note, not a mapping.
    source = [(line, row) for line, row in source[1:] if row[0]]
    seen = set()
    for line, row in table:
        if len(row) != 4 or not row[0].strip() or not row[1].strip():
            msg = f"{TABLE}:{line}: expected a parent, property, type and description"
            raise ValueError(msg)
        key = (row[0], row[1])
        if key in seen:
            msg = f"{TABLE}:{line}: duplicate property {row[1]!r} on {row[0]!r}"
            raise ValueError(msg)
        seen.add(key)
    for line, row in source:
        if len(row) != 2 or not row[0].strip():
            msg = f"{crosswalk}:{line}: expected a property and a crosswalk cell"
            raise ValueError(msg)

    names = [row[1] for _, row in table]
    source_names = [row[0] for _, row in source]
    matches = _matches(names, source_names)
    unmatched = Counter(source_names)
    unmatched.subtract(names[i] for i in matches)
    result = []
    for i, (line, (parent, name, type_, description)) in enumerate(table):
        if i in matches:
            source_line, (_, cell) = source[matches[i]]
            result.append(
                ReferenceRow(
                    parent, name, type_, description, line, "populated" if cell.strip() else "blank", cell, source_line
                )
            )
        else:
            result.append(
                ReferenceRow(
                    parent, name, type_, description, line, "ambiguous" if unmatched[name] else "missing", None, None
                )
            )
    known = set(names)
    return result, [(line, name, cell) for line, (name, cell) in source if name not in known]
