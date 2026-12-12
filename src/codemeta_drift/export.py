"""Build a mapping export (docs/mapping-export.md) from CodeMeta's crosswalks and curated rows.

A row reads its crosswalk cell when the cell is a path in the export's grammar. Every other row
(a prose cell, an empty one, a wrong one, or a format with no crosswalk) comes from
``curated.json``, which gives the path and the reason; the citation rows every tag shares
come from ``citation-crosswalks.json``. A cell that is not a path and has no curated row is refused,
never guessed.
"""

import json
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from codemeta_drift.checks import (
    CLASS_PARENTS,
    Finding,
    context_class_findings,
    context_terms,
    context_types,
    csv_rows,
    table_rows,
    term_ranges,
)
from codemeta_drift.paths import PATH, PIECES

PACKAGE = Path(__file__).parent
"""The installed package directory, which holds the schema and curated files: a plain path, cheaper than
importlib.resources, which this wheel-only package does not need."""

SCHEMA_VERSION = "1.12"

TERMS = {
    "name": ("schema:Thing", "name"),
    "version": ("schema:CreativeWork", "version"),
    "author": ("schema:CreativeWork", "author"),
    # After author: a person sub-term's path starts with author's path.
    "author.givenName": ("schema:Person", "givenName"),
    "author.familyName": ("schema:Person", "familyName"),
    "author.@id": ("schema:Person", "identifier"),
    "contributor": ("schema:CreativeWork", "contributor"),
    "contributor.givenName": ("schema:Person", "givenName"),
    "contributor.familyName": ("schema:Person", "familyName"),
    "contributor.@id": ("schema:Person", "identifier"),
    "license": ("schema:CreativeWork", "license"),
    "identifier": ("schema:Thing", "identifier"),
    # The Software Heritage identifier: CodeMeta has no term for it and holds it in identifier, beside the DOI.
    "swhid": ("schema:Thing", "identifier"),
    "codeRepository": ("schema:SoftwareSourceCode", "codeRepository"),
    "description": ("schema:Thing", "description"),
    "keywords": ("schema:CreativeWork", "keywords"),
    "datePublished": ("schema:CreativeWork", "datePublished"),
    "publisher": ("schema:CreativeWork", "publisher"),
    "resourceType": ("schema:Thing", "@type"),
}
"""Each exported term and the property table row (parent type, property) its crosswalk cell sits on."""
NO_PROPERTY = frozenset({"resourceType"})
"""Terms with no property table row (resourceType): their key in ``TERMS`` is a placeholder no cell joins to."""

CITATION_TERMS: dict[str, tuple[str, str] | None] = {
    "author.name": ("schema:Person", "name"),
    # CodeMeta has no term for these name parts: schema:honorificSuffix is a title such as PhD, not Jr.
    "author.nameParticle": None,
    "author.nameSuffix": None,
    "author.resourceType": None,
    # The property table's Person rows describe creators (see hub.crosswalk), so a contributor's name joins no cell.
    "contributor.name": None,
    "contributor.resourceType": None,
    "url": ("schema:Thing", "url"),
    "containerTitle": None,
    "volume": None,
    "issue": None,
    "pagination": None,
    "preferredCitation": ("codemeta:SoftwareSourceCode", "referencePublication"),
    "arxivId": None,
    "primaryCategory": None,
    "relatedDoi": None,
    "isVersionOf": None,
    "hasVersion": None,
}
"""Citation terms, exported only where a curated row reviews them, and the property table row of their cell, if any."""
DISPLAY_ONLY = {"contributor.name": ("schema:Person", "name")}
"""Property labels the page shows for a citation term ``CITATION_TERMS`` leaves unjoined: contributor.name is a
Person name, but joining it would pair it with DataCite's creatorName cell, which names the creator only."""
ALL_TERMS = TERMS | CITATION_TERMS
"""Every term an export row may have, and its property table row (None for a citation term with none)."""
PEOPLE = ("author", "contributor")
"""The terms that hold people; each has the person sub-terms ``<term>.givenName``, ``.familyName`` and ``.@id``."""


@dataclass(frozen=True)
class Spoke:
    """How one format's crosswalk cells turn into paths.

    Attributes:
        crosswalk: The crosswalk file, or None when CodeMeta has none for the format.
        person_list: The format keeps authors in a list, so author's path ends in ``[]``.
        person_prefix: How a person sub-term cell starts when it is relative to one author
            (``person.`` in CFF, nothing in Zenodo); it is replaced by author's path. None means
            the cell is already absolute.
        since: The first CodeMeta tag whose export has the format, the tag its crosswalk arrived
            in; None means every tag.
    """

    crosswalk: str | None
    person_list: bool = False
    person_prefix: str | None = None
    since: str | None = None


FORMATS = {
    "cff-1.2.0": Spoke("crosswalks/Citation File Format 1.2.0.csv", person_list=True, person_prefix="person."),
    "codemeta": Spoke(None),
    "crossref": Spoke(None, person_list=True),
    "arxiv": Spoke(None, person_list=True),
    "cff-preferred": Spoke(None, person_list=True),
    "zenodo": Spoke("crosswalks/Zenodo.csv", person_list=True, person_prefix=""),
    "pep621": Spoke(None),
    "cargo": Spoke("crosswalks/Cargo.csv", person_list=True),
    "npm": Spoke("crosswalks/NodeJS.csv"),
    "composer": Spoke(None),
    "pkg-info": Spoke("crosswalks/Python PKG-INFO.csv"),
    "r-description": Spoke("crosswalks/R Package Description.csv"),
    "julia": Spoke("crosswalks/Julia Project.csv", person_list=True),
    "bibtex": Spoke("crosswalks/BibTeX.csv"),
    "datacite": Spoke("crosswalks/DataCite.csv", person_list=True, person_prefix=""),
    "setup-py": Spoke("crosswalks/Python Distutils (PyPI).csv"),
    "ruby-gem": Spoke("crosswalks/Ruby Gem.csv", person_list=True),
    "maven": Spoke("crosswalks/Java (Maven).csv", person_list=True),
    "cpan-meta-2": Spoke("crosswalks/Perl Module Description (CPAN::Meta).csv", person_list=True),
    "nuget": Spoke("crosswalks/NuGet.csv"),
    "pubspec": Spoke("crosswalks/Pubspec.csv", person_list=True),
    "cabal": Spoke("crosswalks/Cabal.csv"),
    "typst": Spoke(None),
    "quarto": Spoke(None),
    "github": Spoke("crosswalks/GitHub.csv"),
    "figshare": Spoke("crosswalks/Figshare.csv", person_list=True),
    "bio-tools": Spoke("crosswalks/bio.tools.csv", person_list=True),
    "leiningen": Spoke("crosswalks/Leiningen.csv"),
    "octave": Spoke("crosswalks/Octave.csv"),
    "publiccode-0.8": Spoke("crosswalks/publiccode.csv"),
    "swmath": Spoke("crosswalks/swMATH.csv", person_list=True),
    "spdx-2.3": Spoke("crosswalks/SPDX_2_3.csv"),
    "codemeta-2": Spoke("crosswalks/codemeta-V2.csv", person_list=True, person_prefix=""),
    "dcat-3": Spoke("crosswalks/DCAT-3.csv", person_list=True),
    "doap": Spoke("crosswalks/DOAP.csv", person_list=True),
    "wikidata": Spoke("crosswalks/Wikidata.csv", person_list=True),
    "ris": Spoke(None),
    "endnote": Spoke(None),
    "gitlab": Spoke("crosswalks/GitLab.csv", since="4.0"),
    "code-json-2.0": Spoke("crosswalks/code-json.csv", since="4.0"),
    "ro-crate": Spoke(None),
    "croissant": Spoke(None),
    "dublin-core": Spoke("crosswalks/Dublin Core.csv", person_list=True),
    "debian": Spoke("crosswalks/Debian Package.csv"),
    "mods": Spoke("crosswalks/MODS.csv", person_list=True),
    "vivo-1.8": Spoke("crosswalks/VIVO.csv", person_list=True),
    "spase-2.6.1": Spoke("crosswalks/spase-v2.6.1.csv"),
    "iso-19115-1-2014": Spoke("crosswalks/ISO_19115-1.csv", person_list=True, person_prefix="party."),
}


def classify(cell: str) -> str:
    """``path`` when a crosswalk cell is a path in the export grammar, else ``empty`` or ``prose``."""
    cell = cell.strip()
    if not cell:
        return "empty"
    return "path" if PATH.fullmatch(cell) else "prose"


def crosswalk_cells(files: Mapping[str, str], crosswalk: str) -> dict[tuple[str, str], str]:
    """Maps (parent type, property) of the property table to the crosswalk's cell for it."""
    return {key: cell for key, (_, cell) in crosswalk_rows(files, crosswalk).items()}


def crosswalk_rows(files: Mapping[str, str], crosswalk: str) -> dict[tuple[str, str], tuple[int, str]]:
    """Maps (parent type, property) of the property table to the crosswalk's line and cell for it.

    The line is 1-based: the first physical line of the cell's record, as a quoted cell may span several.

    The crosswalk has no type column, so a property listed under two types (``identifier`` under
    Thing and Person) is matched by its n-th occurrence in each file, never by line number. A
    property whose count differs between the files gets no cell, since the match would be a guess,
    with one exception: an occurrence joins a table row when the names just before and after it
    (none missing) match those of exactly one of the property's table rows, and of no other of its
    occurrences in the crosswalk. On CodeMeta's main branch the table has a third ``name`` row
    (``schema:ContactPoint``) that the crosswalks lack, and the software's and a person's ``name`` still join.
    """
    table = [(row[0], row[1]) for _, row in table_rows(files)]
    parents: dict[str, list[str]] = {}
    for parent, name in table:
        parents.setdefault(name, []).append(parent)
    rows = [(line, row[0], row[1] if len(row) > 1 else "") for line, row in csv_rows(files[crosswalk])[1:]]
    counts = Counter(name for _, name, _ in rows)
    names, table_names = [n for _, n, _ in rows], [n for _, n in table]
    pairs = Counter((n, neighbours(names, i)) for i, n in enumerate(names))
    table_pairs = {(n, neighbours(table_names, k)): table[k][0] for k, n in enumerate(table_names)}
    table_counts = Counter((n, neighbours(table_names, k)) for k, n in enumerate(table_names))
    seen: Counter[str] = Counter()
    cells = {}
    for i, (line, name, cell) in enumerate(rows):
        if counts[name] == len(parents.get(name, ())):
            cells[(parents[name][seen[name]], name)] = (line, cell)
        elif name in parents:
            key = (name, neighbours(names, i))
            if None not in key[1] and pairs[key] == 1 and table_counts[key] == 1:
                cells[(table_pairs[key], name)] = (line, cell)
        seen[name] += 1
    return cells


def neighbours(names: list[str], k: int) -> tuple[str | None, str | None]:
    """The names just before and after position ``k``."""
    return (names[k - 1] if k > 0 else None, names[k + 1] if k + 1 < len(names) else None)


def identity(term: str) -> str:
    """codemeta.json's own path for a term: author and contributor are lists, their sub-terms sit in each element."""
    parent, dot, rest = term.partition(".")
    return f"{parent}[]{dot}{rest}" if parent in PEOPLE else term


CURATED_FILE = "curated.json"
"""The curated rows of every CodeMeta tag; a row's optional ``since`` and ``until`` bound the tags it is for."""


def curated_tags() -> list[str]:
    """The CodeMeta tags with an export, from the curated file's ``codemeta_tags``, oldest first by version number."""
    return sorted(json.loads((PACKAGE / CURATED_FILE).read_text("utf-8"))["codemeta_tags"], key=tag_key)


def tag_key(tag: str) -> tuple[int, ...]:
    """A CodeMeta tag as a version number that sorts: ``4.0`` after ``3.1``."""
    return tuple(map(int, tag.split(".")))


def formats(tag: str) -> dict[str, Spoke]:
    """The formats an export for ``tag`` has rows for: those whose ``since`` is not after it."""
    return {fmt: spoke for fmt, spoke in FORMATS.items() if not spoke.since or tag_key(spoke.since) <= tag_key(tag)}


def latest_tag() -> str:
    """The newest CodeMeta tag with an export, by version number."""
    return curated_tags()[-1]


CITATION_FILE = "citation-crosswalks.json"
"""The curated rows every tag shares; ``read_curated`` marks each with this name under ``file``."""


def read_curated(tag: str) -> list[dict[str, Any]]:
    """The curated rows for a CodeMeta tag, then the shared citation rows. Raises KeyError for a tag with no export.

    A row is for ``tag`` when ``tag`` is within its ``since`` and ``until`` and its format is in ``formats(tag)``.
    Each keeps its 1-based position in the curated file under ``row``, so messages name the row to edit.
    Raises ValueError for any row of the file that lacks a required key, names an unknown format or tag, has
    ``since`` after ``until``, or has ``until`` before its format's ``since``: such a row would drop out of every
    export without a finding.
    """
    data = json.loads((PACKAGE / CURATED_FILE).read_text("utf-8"))
    tags = data["codemeta_tags"]
    if tag not in tags:
        raise KeyError(tag)
    for i, row in enumerate(data["rows"], 1):
        check_keys(CURATED_FILE, i, row)
        if row["format"] not in FORMATS:
            msg = f"{CURATED_FILE}: row {i} has format {row['format']!r}, not a format id"
            raise ValueError(msg)
        for bound in ("since", "until"):
            if bound in row and row[bound] not in tags:
                msg = f"{CURATED_FILE}: row {i} has {bound} {row[bound]!r}, not one of codemeta_tags"
                raise ValueError(msg)
        if "since" in row and "until" in row and tag_key(row["since"]) > tag_key(row["until"]):
            msg = f"{CURATED_FILE}: row {i} has since {row['since']!r} after until {row['until']!r}"
            raise ValueError(msg)
        start = FORMATS[row["format"]].since
        if start and "until" in row and tag_key(row["until"]) < tag_key(start):
            msg = f"{CURATED_FILE}: row {i} ends before format {row['format']!r} starts at {start}"
            raise ValueError(msg)
    gated, at = formats(tag), tag_key(tag)
    tagged = [
        row | {"row": i}
        for i, row in enumerate(data["rows"], 1)
        if row["format"] in gated and tag_key(row.get("since", tag)) <= at <= tag_key(row.get("until", tag))
    ]
    citation = json.loads((PACKAGE / CITATION_FILE).read_text("utf-8"))["rows"]
    return [*tagged, *(row | {"file": CITATION_FILE} for row in citation)]


KINDS = ("notation", "scope")
"""A curated row's optional ``kind``: why a cell that is not wrong still needs the row. The export copies it."""


def build_rows(
    files: Mapping[str, str], tag: str, curated: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[Finding]]:
    """Export rows for every format and term, and a finding for each row it cannot make.

    Rows that can be made are returned even when there are findings, so the raw crosswalk can be
    checked on its own (``curated=[]``). Raises ValueError for a curated row without a required key, or
    one ``make_row`` refuses.
    """
    overrides, findings = index_curated(tag, curated)
    rows = []
    for fmt, spoke in formats(tag).items():
        cells = crosswalk_cells(files, spoke.crosswalk) if spoke.crosswalk and spoke.crosswalk in files else {}
        made: dict[str, str | None] = {}
        for term, key in ALL_TERMS.items():
            if term in CITATION_TERMS and (fmt, term) not in overrides:
                continue
            override = overrides.get((fmt, term))
            if fmt == "codemeta" and not override:
                override = {"path": identity(term), "reason": "codemeta's own term"}
            row, finding = make_row(fmt, spoke, term, cells.get(key), made, override, tag)
            if finding:
                findings.append(finding)
            if row:
                row["crosswalk_cell"] = cells.get(key)
                made[term] = row["path"]
                rows.append(row)
        findings += shared_paths(spoke.crosswalk or fmt, fmt, [r for r in rows if r["format"] == fmt])
    return rows, findings


def curated_file(row: Mapping[str, Any]) -> str:
    """The file a curated row came from, for messages: ``read_curated`` marks the shared citation rows."""
    return row.get("file", CURATED_FILE)


def check_keys(name: str, i: int, row: Mapping[str, Any]) -> None:
    """Raise ValueError, naming the file and 1-based row ``i``, for a curated row without a required key or kind."""
    if missing := sorted({"format", "term", "path", "reason"} - row.keys()):
        msg = f"{name}: row {i} has no {', '.join(missing)}"
        raise ValueError(msg)
    if row.get("kind") not in (None, *KINDS):
        msg = f"{name}: row {i} has kind {row['kind']!r}, not one of {', '.join(KINDS)}"
        raise ValueError(msg)


def index_curated(
    tag: str, curated: list[dict[str, Any]]
) -> tuple[dict[tuple[str, str], dict[str, Any]], list[Finding]]:
    """The curated rows by (format, term), and a finding for each duplicate or unused one.

    Raises ValueError for a row without a required key or with an unknown kind; its index is its ``row``, else
    it counts rows of its own file.
    """
    overrides: dict[tuple[str, str], dict[str, Any]] = {}
    findings = []
    counted: Counter[str] = Counter()
    for c in curated:
        name = curated_file(c)
        counted[name] += 1
        i = c.get("row", counted[name])
        check_keys(name, i, c)
        if (c["format"], c["term"]) in overrides:
            findings.append(Finding("CURATED_DUPLICATE", name, c["term"], f"second row for {c['format']}"))
        overrides[c["format"], c["term"]] = c
    findings += [
        Finding("CURATED_UNUSED", curated_file(c), term, f"no {fmt} row has this term")
        for (fmt, term), c in overrides.items()
        if fmt not in formats(tag) or term not in ALL_TERMS
    ]
    return overrides, findings


# Equal paths by design: CodeMeta keeps DOI and SWHID together, and DataCite may give a repository as its landing URL.
SHARED_ON_PURPOSE = {
    ("codemeta", frozenset({"identifier", "swhid"})),
    ("codemeta-2", frozenset({"identifier", "swhid"})),
    ("datacite", frozenset({"url", "codeRepository"})),
}


def shared_paths(label: str, fmt: str, rows: list[dict[str, Any]]) -> list[Finding]:
    """A ``PATH_SHARED`` finding for each two terms of ``fmt`` whose paths are equal or one holds the other.

    A wrong cell that still looks like a path (npm's identifier cell ``name``) mostly names another
    term's key. Person sub-terms are left out: they sit inside author's path on purpose. So are the
    pairs in ``SHARED_ON_PURPOSE``, whose consumers check what the shared value represents.
    """
    paths = [
        (row["term"], alternative)
        for row in rows
        if "." not in row["term"] and row["path"]
        for alternative in PIECES.split(row["path"])
    ]
    findings = []
    for i, (term, path) in enumerate(paths):
        for other, other_path in paths[:i]:
            if term == other or (fmt, frozenset({term, other})) in SHARED_ON_PURPOSE:
                continue
            a, b = path.replace("[]", ""), other_path.replace("[]", "")
            if a == b or a.startswith(f"{b}.") or b.startswith(f"{a}."):
                findings.append(Finding("PATH_SHARED", label, term, f"{path!r} overlaps {other}'s {other_path!r}"))
    return findings


def make_row(
    fmt: str,
    spoke: Spoke,
    term: str,
    cell: str | None,
    made: Mapping[str, str | None],
    override: dict[str, Any] | None,
    tag: str,
) -> tuple[dict[str, Any] | None, Finding | None]:
    """One export row, from the curated row if there is one, else from the cell.

    Raises ValueError for a curated row with a kind on a cell the crosswalk leaves empty.
    """
    label = spoke.crosswalk or fmt
    derived = None
    if cell is not None and classify(cell) == "path":
        derived = derive(spoke, term, cell.strip(), made)
    # A citation row is how a term is reviewed for a format; one whose path is its cell's says the cell is right.
    if override and not (term in CITATION_TERMS and derived is not None and derived == override["path"]):
        if finding := curated_finding(label, term, cell, derived, override):
            return None, finding
        # The coverage status reads a kind only off a cell the row corrects; elsewhere it would be lost.
        if "kind" in override and not (cell or "").strip():
            msg = f"{curated_file(override)}: the {fmt} {term} row has kind {override['kind']!r}"
            msg += ", but its cell is empty"
            raise ValueError(msg)
        row = {"format": fmt, "term": term, "path": override["path"], "source": f"curated:{override['reason']}"}
        return row | {k: override[k] for k in ("kind", "see_also", "comment") if k in override}, None
    if finding := cell_finding(spoke, label, term, cell, derived):
        return None, finding
    row = {"format": fmt, "term": term, "path": derived, "source": f"crosswalk:{spoke.crosswalk}@{tag}"}
    if note := CROSSWALK_COMMENTS.get((fmt, term)):
        row["comment"] = note
    return row, None


DATACITE_NAME = (
    "DataCite's givenName and familyName are optional. Without them, name holds the whole name,"
    " written 'Family, Given' for a Personal nameType, and the consumer splits it."
)

# Guidance for a row that reads its cell as it is, so it has no curated row to hold a comment.
CROSSWALK_COMMENTS = {
    ("cff-1.2.0", "author.familyName"): (
        "CFF keeps a name particle and suffix apart: the family name is name-particle, family-names and"
        " name-suffix joined by spaces, so Antonie van Leeuwenhoek has family-names Leeuwenhoek and"
        " name-particle van, and a family name of van Leeuwenhoek."
    ),
    ("datacite", "author.givenName"): DATACITE_NAME,
    ("datacite", "author.familyName"): DATACITE_NAME,
    ("datacite", "contributor.givenName"): DATACITE_NAME,
    ("datacite", "contributor.familyName"): DATACITE_NAME,
    ("code-json-2.0", "codeRepository"): (
        "repositoryURL may be the word 'private' for a closed repository; the consumer skips a value that is not a URL."
    ),
    ("code-json-2.0", "publisher"): (
        "organization is the agency or component that owns the release ('18F', 'Navy'); the crosswalk also"
        " maps copyrightHolder, producer and provider to it."
    ),
    ("cpan-meta-2", "license"): (
        "license is a list of CPAN::Meta licence strings (perl_5, mit, apache_2_0), not SPDX ids; the"
        " consumer maps them with the spec's table. A single string is a list of one."
    ),
    ("nuget", "author"): (
        "authors is one string; the consumer splits it on commas and trims each name, as swh-indexer does."
    ),
    ("cabal", "author"): (
        "author is free text: often one name, 'Name <email>', or several names joined by commas. The"
        " consumer splits it."
    ),
    ("cabal", "keywords"): (
        "category is free text for Hackage's catalogue ('Data, Text'), not a keyword list; the consumer"
        " splits it on commas."
    ),
    ("codemeta-2", "license"): (
        "The 2.0 context types license as @id, and the example writes a URL (https://spdx.org/licenses/MIT),"
        " not a bare SPDX id."
    ),
    ("codemeta-2", "swhid"): (
        "CodeMeta has no SWHID term; a SWHID sits in identifier, beside the DOI, as a swh:1: string or a"
        " PropertyValue (propertyID SWHID) whose value is one."
    ),
    ("dcat-3", "author"): (
        "The spec recommends a foaf:Agent as the value, so an element is an object or an IRI. A creator"
        " with only an IRI has no name sub-fields."
    ),
    ("dcat-3", "contributor"): (
        "DCAT lists dcterms:contributor, dcterms:creator and dcterms:publisher as the standard properties"
        " for basic agent associations (section 13.1); prov:qualifiedAttribution with dcat:hadRole is for"
        " other roles, which a path cannot express."
    ),
    ("dcat-3", "identifier"): (
        "dcterms:identifier is repeatable and untyped; a DOI is told from a SWHID by its spelling."
    ),
    ("dcat-3", "keywords"): "Repeatable: a single keyword may be a string rather than an array.",
    ("dcat-3", "datePublished"): (
        "A date typed xsd:gYear, xsd:gYearMonth, xsd:date or xsd:dateTime; a record may give several"
        " (Zenodo gives a year and a date), so take the most precise. A typed literal may arrive as"
        ' {"@value", "@type"}.'
    ),
}


def cell_finding(spoke: Spoke, label: str, term: str, cell: str | None, derived: str | None) -> Finding | None:
    """Why a row with no curated row can't come from its cell: it has none, it isn't a path, or its path is wrong."""
    if cell is None:
        detail = "no cell joined to the property table" if spoke.crosswalk else "no crosswalk"
        return Finding("CELL_MISSING", label, term, f"{detail}, and no curated row")
    if derived is None:
        kind = classify(cell)
        if kind == "path":
            detail = f"cell {cell.strip()!r} is relative to {term.partition('.')[0]}, which has no single-chain path"
            return Finding("CELL_NO_AUTHOR", label, term, detail)
        detail = (
            f"{kind} cell {cell.strip()!r}, and no curated row" if kind == "prose" else "empty cell, no curated row"
        )
        return Finding(f"CELL_{kind.upper()}", label, term, detail)
    if not PATH.fullmatch(derived):  # such as authors[][] from a cell that already reads as a list
        return Finding("CELL_PATH", label, term, f"cell {cell.strip()!r} gives {derived!r}, which is not a path")
    return None


def curated_finding(
    label: str, term: str, cell: str | None, derived: str | None, override: dict[str, Any]
) -> Finding | None:
    """Why a curated row can't be used: its path is malformed, its cell changed, or it repeats the cell."""
    if override["path"] is not None and not PATH.fullmatch(override["path"]):
        return Finding("CURATED_PATH", label, term, f"{override['path']!r} is not a path")
    if (was := override.get("cell")) != (now := cell and cell.strip()):
        return Finding(
            "CURATED_STALE", label, term, f"the curated row is for the cell {was!r}, the cell is now {now!r}"
        )
    if derived is not None and derived == override["path"]:
        return Finding("CURATED_REPEATS", label, term, f"curated row repeats the cell {cell!r}")
    return None


def derive(spoke: Spoke, term: str, cell: str, made: Mapping[str, str | None]) -> str | None:
    """The path a cell means for a term, or None when it depends on an author or contributor path that is missing.

    A relative person sub-term is appended to the author or contributor path, so that path must be one chain:
    with `` | `` or `` + `` in it, the sub-key would land on the last piece only, so this gives None.
    """
    parent = term.partition(".")[0]
    if term in PEOPLE:
        return f"{cell}[]" if spoke.person_list else cell
    if parent in PEOPLE and spoke.person_prefix is not None and cell.startswith(spoke.person_prefix):
        people = made.get(parent)
        if not people or PIECES.search(people):
            return None
        return f"{people}.{cell.removeprefix(spoke.person_prefix)}"
    return cell


def generator() -> dict[str, str]:
    """This tool's name and installed version, for the export header."""
    from importlib import metadata  # noqa: PLC0415 - about 10 ms; only reports that name the version need it

    return {"name": "codemeta-drift", "version": metadata.version("codemeta-drift")}


def export(files: Mapping[str, str], tag: str) -> tuple[dict[str, Any], list[Finding]]:
    """The mapping export for one CodeMeta tag, and the findings that block it."""
    rows, findings = build_rows(files, tag, read_curated(tag))
    header = {"schema_version": SCHEMA_VERSION, "codemeta_tag": tag, "generator": generator()}
    ranges, range_findings = term_ranges(files)
    types = context_types(files)
    findings.extend(f for f in range_findings if f.code == "RANGE_UNKNOWN_TYPE")
    findings.extend(context_class_findings(types))
    return header | {
        "context_terms": sorted(context_terms(files)),
        "context_types": types,
        "term_ranges": ranges,
        "class_parents": class_parents({*types, *(t for r in ranges.values() for t in r)}),
        "rows": rows,
    }, findings


def class_parents(named: set[str]) -> dict[str, list[str]]:
    """The schema.org parents of each class in ``named`` and of every class up to Thing, by class name."""
    parents: dict[str, list[str]] = {}
    todo = [name for name in named if name in CLASS_PARENTS]
    while todo:
        if (name := todo.pop()) not in parents:
            parents[name] = list(CLASS_PARENTS[name])
            todo += parents[name]
    return dict(sorted(parents.items()))
