"""Join a CodeMeta property table to the original cells of one crosswalk."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from codemeta_drift.checks import TABLE, csv_rows
from codemeta_drift.export import crosswalk_rows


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


def reference_rows(files: Mapping[str, str], crosswalk: str) -> tuple[list[ReferenceRow], list[tuple[int, str, str]]]:
    """Read each property-table row, preserving exact cell text and 1-based physical source lines.

    Cells are tied to rows by the export's join, ``crosswalk_rows``. An empty cell has a source line.
    A missing row has none. An ambiguous row has one or more crosswalk occurrences that the join
    could not tie to a parent type. A row without a property is skipped. Return unknown crosswalk keys
    separately as (line, key, cell). Invalid headers, malformed keyed rows or repeated property-table
    keys raise ValueError. Invalid CSV quoting raises csv.Error. Missing files raise KeyError.
    """
    table = csv_rows(files[TABLE], key=1)
    if not table or table[0][1] != ["Parent Type", "Property", "Type", "Description"]:
        msg = f"{TABLE}: expected a property table header"
        raise ValueError(msg)
    source = csv_rows(files[crosswalk])
    if not source or len(source[0][1]) != 2 or source[0][1][0] != "Property":
        msg = f"{crosswalk}: expected a two-column crosswalk header"
        raise ValueError(msg)

    table, source = table[1:], source[1:]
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

    # The export's join, so the reference view and the export never tie a cell to different rows.
    joined = crosswalk_rows(files, crosswalk)
    # An occurrence the join tied to no row makes its name's untied rows ambiguous rather than missing.
    untied = Counter(row[0] for _, row in source)
    untied.subtract(name for _, name in joined)
    result = []
    for line, (parent, name, type_, description) in table:
        if (found := joined.get((parent, name))) is not None:
            source_line, cell = found
            state = "populated" if cell.strip() else "blank"
            result.append(ReferenceRow(parent, name, type_, description, line, state, cell, source_line))
        else:
            state = "ambiguous" if untied[name] > 0 else "missing"
            result.append(ReferenceRow(parent, name, type_, description, line, state, None, None))
    known = {row[1] for _, row in table}
    return result, [(line, name, cell) for line, (name, cell) in source if name not in known]
