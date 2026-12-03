"""Render the DataCite reference as a page that needs no JavaScript."""

from __future__ import annotations

from collections import Counter
from html import escape
from typing import TYPE_CHECKING
from urllib.parse import quote

from codemeta_drift.checks import CONTEXT, TABLE

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from codemeta_drift.reference import ReferenceRow


def _source(commit: str, path: str, line: int | None = None) -> str:
    url = f"https://github.com/codemeta/codemeta/blob/{quote(commit, safe='')}/{quote(path)}"
    return escape(f"{url}?plain=1#L{line}" if line is not None else url)


def _row(row: ReferenceRow, commit: str, crosswalk: str, reviewed: Mapping[tuple[str, str], str | None]) -> str:
    if row.state == "populated":
        original = f"<code>{escape(row.cell or '')}</code>"
    else:
        original = {"blank": "Blank cell", "missing": "Missing row", "ambiguous": "Ambiguous row"}[row.state]
    if row.cell_line is not None:
        original = f'<a href="{_source(commit, crosswalk, row.cell_line)}">{original}</a>'
    key = (row.parent, row.property)
    checked = "Not reviewed"
    if key in reviewed:
        path = reviewed[key]
        checked = "No direct equivalent" if path is None else f"<code>{escape(path)}</code>"
    return (
        "  <tr>"
        f'<th scope="row"><a href="{_source(commit, TABLE, row.property_line)}"><code>{escape(row.property)}</code></a>'
        f"<br><small><code>{escape(row.parent)}</code></small></th>"
        f'<td data-source-state="{escape(row.state)}">{original}</td><td>{checked}</td>'
        "</tr>"
    )


def _context_note(commit: str, context_only: Sequence[str], table_only: Sequence[str]) -> str:
    if not (context_only or table_only):
        return ""
    differences = "\n".join(
        f"        <dt>{label}</dt><dd>{', '.join(f'<code>{escape(name)}</code>' for name in names)}</dd>"
        for label, names in (("Only in the context", context_only), ("Only in the property table", table_only))
        if names
    )
    return f"""    <details class="key">
      <summary>Property table and JSON-LD context differ</summary>
      <p>The reference follows the property table. Compare the
        <a href="{_source(commit, CONTEXT)}">JSON-LD context at the same commit</a>.</p>
      <dl>
{differences}
      </dl>
    </details>
"""


def render_reference(
    rows: Sequence[ReferenceRow],
    *,
    tag: str,
    commit: str,
    crosswalk: str,
    reviewed: Mapping[tuple[str, str], str | None],
    context_only: Sequence[str] = (),
    table_only: Sequence[str] = (),
) -> str:
    """Show every source row and a separate path where the prototype has checked one."""
    counts = Counter(row.state for row in rows)
    body = "\n".join(_row(row, commit, crosswalk, reviewed) for row in rows)
    tag = escape(tag)
    revision = escape(commit[:12])
    note = _context_note(commit, context_only, table_only)
    example = ""
    if ("schema:SoftwareSourceCode", "programmingLanguage") in reviewed:
        example = """
      <p>The CSV pairs <code>programmingLanguage</code> with <code>Format</code>.
        DataCite uses <a href="https://datacite-metadata-schema.readthedocs.io/en/4.7/properties/format/">Format</a>
        for technical formats such as MIME types. Its
        <a href="https://datacite-metadata-schema.readthedocs.io/en/4.7/guidance/software-citation/">
          software guidance</a> suggests describing the language in <code>TechnicalInfo</code> prose.
        That isn't a direct language field.</p>"""
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta http-equiv="Content-Security-Policy"
        content="default-src 'none'; style-src 'self'; font-src 'self'; img-src 'self'; base-uri 'none'">
  <title>DataCite crosswalk reference · CodeMeta {tag}</title>
  <link rel="icon" href="../../favicon.svg" type="image/svg+xml">
  <link rel="stylesheet" href="../../style.css">
</head>
<body>
  <header class="wrap slug">
    <p><b>codemeta-drift</b> · CodeMeta {tag}</p>
    <a href="../../">Crosswalk coverage</a>
  </header>
  <main class="wrap">
    <div class="hero">
      <div>
        <h1>DataCite crosswalk reference</h1>
        <p>Every row in the <a href="{_source(commit, TABLE)}">CodeMeta {tag} property table</a>,
          alongside its entry in the <a href="{_source(commit, crosswalk)}">DataCite crosswalk CSV</a>.
          Both files are from commit <code>{revision}</code>.</p>
      </div>
      <p class="score">{len(rows)} property rows · {counts["populated"]} populated · {counts["blank"]} blank ·
        {counts["missing"]} missing · {counts["ambiguous"]} ambiguous</p>
    </div>
    <p>Original entries are shown as published. Reviewed paths start inside <code>data.attributes</code>
      in a DataCite REST response.</p>
    <details class="key">
      <summary>How to read the table</summary>
      <p>A path locates values. It doesn't say which value to choose or how to convert it.
        Some CSV entries name XML elements. See
        <a href="https://support.datacite.org/docs/datacite-xml-to-json-mapping">DataCite's XML to JSON guide</a>.</p>
      <p>A blank cell exists in the CSV but has no value. A missing row has no entry.
        An ambiguous row can't be matched to a parent type without guessing.</p>{example}
    </details>
{note}    <table class="counts reference">
        <caption class="vh">CodeMeta {tag} properties and DataCite mappings by parent type</caption>
        <thead>
          <tr>
            <th scope="col">CodeMeta property and parent type</th>
            <th scope="col">Original DataCite CSV entry</th>
            <th scope="col">Reviewed DataCite REST JSON path</th>
          </tr>
        </thead>
        <tbody>
{body}
        </tbody>
    </table>
  </main>
</body>
</html>
"""
