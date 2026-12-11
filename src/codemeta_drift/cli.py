"""Command line: ``codemeta-drift <checkout> [--ref REF] [--json]``.

Every command exits 0 when done, 1 on findings (SKIPPED ones do not count), 2 on a usage
error, 3 when it could not run (an unreadable or malformed checkout, one without the context
and the property table, a file that can't be read or written, an unexpected error) and 130 when
interrupted. With ``--json``, every exit prints one JSON report with the command's keys.

``codemeta-drift export [checkout] --tag TAG [--out FILE] [--schemas DIR]`` writes the
mapping export from the commit of tag TAG, never the working tree, since every row says
it was read from that tag. Its findings are rows it can't make (such as a crosswalk cell
with no path and no curated row, or a path not in its format's schema), printed on standard
error so standard output is never a partial file. A TAG with no curated rows is a usage error.
``--json`` makes standard output one JSON report instead (docs/checks.md, "Read JSON output").

``codemeta-drift export diff OLD NEW [--json]`` lists the rows, context terms and term ranges that differ
between two mapping exports. It exits 0 whatever it finds: the changes are its output, not findings.

``codemeta-drift hub {pair,sssom,crosswalk,coverage} MAPPING`` joins a mapping export into a pair's
field correspondences, a CodeMeta-layout crosswalk, SSSOM or coverage (``hub --help`` lists the options).
It never exits 1: the joins are its output.

``codemeta-drift watch CHECKOUT --tag TAG --before DIR --after DIR --citesync-source FILE --latest TAG
--existing FILE`` compares two schema snapshots and prints issue drafts as a JSON report, errors
included. It opens no issue.
"""

import argparse
import contextlib
import csv
import fnmatch
import json
import os
import re
import signal
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any, NoReturn

from codemeta_drift.checks import CONTEXT, TABLE, Finding, check
from codemeta_drift.conformance import SCHEMA_FILES, conform
from codemeta_drift.export import curated_tags, export, formats, generator

JSON_VERSION = 1
"""Every ``--json`` report's ``schema_version``: a release may add keys; removing or retyping one bumps it."""

EXIT_FINDINGS, EXIT_USAGE, EXIT_CANNOT_RUN, EXIT_INTERRUPTED = 1, 2, 3, 130

READ_ERRORS = (
    OSError,
    ValueError,
    KeyError,
    IndexError,
    TypeError,
    AttributeError,
    RecursionError,
    csv.Error,
    re.error,
)
"""What a missing, unreadable or malformed input raises: the command could not run (exit 3), never exit 1."""

INPUTS = (
    "codemeta.jsonld",
    "codemeta_all.jsonld",
    "properties_description.csv",
    "crosswalk.csv",
    "codemeta.json",
    "examples/*.json",
    "crosswalks/*.csv",
)
"""Glob patterns, relative to the repository root, of every file a check reads."""


def json_report(fields: Mapping[str, object], errors: Sequence[dict[str, str | None]] = ()) -> str:
    """A ``--json`` report: ``schema_version``, the command's fields, and ``errors`` as {message, help} objects."""
    return (
        json.dumps({"schema_version": JSON_VERSION, **fields, "errors": list(errors)}, indent=2, ensure_ascii=False)
        + "\n"
    )


EXIT_CODES = "exit codes: 0 done, 1 findings, 2 usage error, 3 could not run, 130 interrupted"

FINDS = ("check", "export", "watch")
"""The commands that exit 1 on findings; the others' changes or joins are their output."""

EXAMPLES = {
    "check": "codemeta-drift ../codemeta --json",
    "export": "codemeta-drift export ../codemeta --tag 4.0 --out mapping-4.0.json",
    "diff": "codemeta-drift export diff old/mapping-4.0.json mapping-4.0.json",
    "watch": (
        "codemeta-drift watch ../codemeta --tag 4.0 --before old --after new "
        "--citesync-source MAPPING_SOURCE --latest v0.11.0 --existing issue-titles.json"
    ),
    "pair": "codemeta-drift hub pair mapping-4.0.json --from pep621 --to cargo",
    "sssom": "codemeta-drift hub sssom mapping-4.0.json --out spokes.sssom.tsv",
    "crosswalk": "codemeta-drift hub crosswalk mapping-4.0.json ../codemeta --format cargo",
    "coverage": "codemeta-drift hub coverage mapping-4.0.json --codemeta ../codemeta --json",
}
"""One example per command, shown in its ``--help``."""

HUB_HELP = {
    "pair": "List the fields two formats map to the same term, as CSV.",
    "sssom": "Write every format's fields as SSSOM mappings to the terms, as TSV.",
    "crosswalk": "Write one format's paths in the layout of CodeMeta's crosswalk CSV.",
    "coverage": "Write each term and format with its review status, as Markdown or JSON.",
}
"""Each hub command's one line in ``hub --help`` and the description in its own ``--help``."""


JSON_ERRORS = False
"""Set by ``main`` when the command line asks for JSON: a parse error is then a report on standard output."""

HUB_COMMANDS = ("pair", "sssom", "crosswalk", "coverage")

EMPTY: dict[str, dict[str, object]] = {
    "check": {"findings": []},  # and "tool", read only when a report is printed
    "export": {"mapping": None, "findings": []},
    "diff": {
        "added": [],
        "removed": [],
        "changed": [],
        "context_terms": {"added": [], "removed": []},
        "term_ranges": {},
    },
    "watch": {"issues": [], "findings": []},
    "pair": {"rows": []},
    "sssom": {"text": None},
    "crosswalk": {"text": None},
    "coverage": {"codemeta_tag": None, "generator": None, "formats": [], "terms": [], "statuses": {}, "cells": []},
    "hub": {},  # no subcommand yet
}
"""Each command's JSON report keys with no results, so an error report carries them too (docs/checks.md)."""

COMMAND = "check"
"""Set by ``main``: the command running, a key of EMPTY."""


def empty_fields() -> dict[str, object]:
    """The running command's report fields when it has no results."""
    return {"tool": generator(), **EMPTY[COMMAND]} if COMMAND == "check" else EMPTY[COMMAND]


class JsonParser(argparse.ArgumentParser):
    """An ArgumentParser whose usage errors are ``json_report`` errors when the run asked for JSON."""

    def __init__(self, **kwargs: Any) -> None:  # noqa: ANN401 - argparse's own
        """Refuse abbreviated options: a prefix that works today breaks when a longer option is added."""
        kwargs.setdefault("allow_abbrev", False)
        super().__init__(**kwargs)

    def error(self, message: str) -> NoReturn:
        """Exit 2 with the message, as a JSON error carrying the usage line as its help when JSON was asked for."""
        if not JSON_ERRORS:
            super().error(message)
        print(json_report(empty_fields(), [{"message": message, "help": self.format_usage().strip()}]), end="")
        self.exit(EXIT_USAGE)


def help_ending(text: str, *, finds: bool) -> dict[str, Any]:
    """Parser keywords for a help that ends with ``text`` and the exit codes, line breaks kept.

    ``finds``: the command exits 1 on findings, so the codes list it.
    """
    codes = EXIT_CODES if finds else EXIT_CODES.replace(" 1 findings,", "")
    return {"epilog": f"{text}\n\n{codes}", "formatter_class": argparse.RawDescriptionHelpFormatter}


def example(name: str) -> dict[str, Any]:
    """Parser keywords for a help that ends with the command's example and the exit codes it uses."""
    return help_ending(f"example:\n  {EXAMPLES[name]}", finds=name in FINDS)


def command_parser(name: str, prog: str, description: str) -> JsonParser:
    """A parser whose help ends with the command's example and the exit codes."""
    return JsonParser(prog=prog, description=description, **example(name))


def read_text(path: Path) -> str:
    """A file's text, or standard input for ``-``."""
    if str(path) != "-":
        return path.read_text("utf-8")
    if sys.stdin is None:
        msg = "standard input is closed"
        raise OSError(msg)
    if not (text := sys.stdin.read()):
        msg = "standard input is empty"
        raise OSError(msg)
    return text


def fail(code: int, message: str, *, as_json: bool, help_: str | None = None, **fields: object) -> int:
    """Report why a command could not run or was misused: a JSON error on stdout, or a line on standard error."""
    if as_json:
        print(json_report({**empty_fields(), **fields}, [{"message": message, "help": help_}]), end="")
    else:
        print(f"codemeta-drift: {message}", file=sys.stderr)
    return code


def found(findings: Sequence[Finding], *, as_json: bool, **empty: object) -> int:
    """Report the rows a command can't make; ``empty`` is what the JSON report holds besides ``findings``."""
    if as_json:
        print(json_report({**empty, "findings": [asdict(f) for f in findings]}), end="")
    else:
        print("\n".join(map(str, findings)), file=sys.stderr)
    return EXIT_FINDINGS


def is_input(path: str) -> bool:
    """Whether a repository-relative path matches INPUTS, with ``*`` stopping at ``/`` as in Path.glob."""
    return any(fnmatch.fnmatchcase(path, g) and path.count("/") == g.count("/") for g in INPUTS)


def read_dir(root: Path) -> dict[str, str]:
    """The input files of a working tree, as path -> text."""

    def linked(path: Path) -> bool:  # the file or a folder on its way: read_ref reads no link, so neither does this
        relative = path.relative_to(root)
        return any((root / part).is_symlink() for part in [relative, *relative.parents[:-1]])

    return {
        p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
        for g in INPUTS
        for p in root.glob(g)
        if p.is_file() and not linked(p)
    }


def read_ref(root: Path, ref: str) -> tuple[str, dict[str, str]]:
    """The commit ``ref`` names and its input files, read with git without touching the working tree."""

    def git(*args: str, stdin: bytes = b"") -> bytes:
        return subprocess.run(["git", "-C", str(root), *args], input=stdin, check=True, capture_output=True).stdout

    commit = git("rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").strip().decode()

    # Each entry is "<mode> <type> <object>\t<path>". -z keeps git from quoting
    # non-ASCII names, which would then not match INPUTS.
    blobs = {}
    for entry in git("ls-tree", "-r", "-z", commit).decode("utf-8").split("\0"):
        if entry:
            meta, path = entry.split("\t", 1)
            mode, kind, oid = meta.split()
            if kind == "blob" and mode != "120000" and is_input(path):  # 120000: a symlink's target text
                blobs[path] = oid

    # One cat-file process reads every file; one git process per file doubles the run time.
    # Its output is "<object> blob <size>\n<content>\n" per file, in the order asked.
    out = git("cat-file", "--batch", stdin="".join(f"{oid}\n" for oid in blobs.values()).encode())
    files, pos = {}, 0
    for path in blobs:
        header_end = out.index(b"\n", pos)
        start = header_end + 1
        end = start + int(out[pos:header_end].split()[2])
        files[path] = out[start:end].decode("utf-8")
        pos = end + 1
    return commit, files


def export_main(argv: list[str]) -> int:
    """Write the mapping export for one CodeMeta tag, or list the cells that block it."""
    parser = command_parser("export", "codemeta-drift export", "Write a mapping export.")
    parser.epilog = f"{parser.epilog}\n\ncodemeta-drift export diff --help to compare two exports"
    parser.add_argument("checkout", type=Path, nargs="?", default=Path(), help="root of a codemeta clone (default: .)")
    parser.add_argument("--tag", required=True, help="the CodeMeta release tag to read; picks the curated rows")
    parser.add_argument("--out", type=Path, help="write here instead of standard output")
    parser.add_argument("--schemas", type=Path, help="check every path against the format schemas in this directory")
    parser.add_argument("--json", action="store_true", help="write a JSON report (mapping, findings, errors)")
    args = parser.parse_args(argv)

    if args.tag not in curated_tags():
        return fail(EXIT_USAGE, f"no curated rows for {args.tag}; have {', '.join(curated_tags())}", as_json=args.json)
    # Each step names what it failed on: the checkout, a schema file or the output file.
    target: object = f"{args.checkout} at tag {args.tag}"
    try:
        _, files = read_ref(args.checkout, f"refs/tags/{args.tag}")
        if missing := [p for p in (CONTEXT, TABLE) if p not in files]:
            return fail(EXIT_CANNOT_RUN, f"{target} has no {' or '.join(missing)}", as_json=args.json)
        mapping, findings = export(files, args.tag)
        if args.schemas:
            schemas = {}
            for fmt, name in SCHEMA_FILES.items():
                target = args.schemas / name
                schemas[fmt] = json.loads(target.read_text("utf-8"))
            findings += conform(mapping["rows"], schemas)
        if findings:
            return found(findings, mapping=None, as_json=args.json)
        text = (
            json_report({"mapping": mapping, "findings": []})
            if args.json
            else json.dumps(mapping, indent=2, ensure_ascii=False) + "\n"
        )
        if args.out:
            target = args.out
            args.out.write_text(text, encoding="utf-8", newline="\n")
    except subprocess.CalledProcessError as err:
        return fail(EXIT_CANNOT_RUN, f"cannot read {target}: {err.stderr.decode().strip()}", as_json=args.json)
    except READ_ERRORS as err:
        return fail(EXIT_CANNOT_RUN, f"cannot read or write {target}: {type(err).__name__}: {err}", as_json=args.json)
    # Outside the try, as in every subcommand: a stdout that fails is entry()'s to report, quietly for a closed pipe.
    if not args.out:
        print(text, end="")
    return 0


def diff_main(argv: list[str]) -> int:
    """Print what changed between two mapping exports."""
    from codemeta_drift.diff import diff, text, validate_terms  # noqa: PLC0415 - only export diff needs this
    from codemeta_drift.hub import validate_mapping  # noqa: PLC0415 - only export diff needs this

    parser = command_parser(
        "diff",
        "codemeta-drift export diff",
        "List the rows (by format and term), context terms and term ranges that differ between two mapping exports.",
    )
    parser.add_argument("old", type=Path, help="the earlier mapping JSON export, or - for standard input")
    parser.add_argument("new", type=Path, help="the later mapping JSON export, or - for standard input")
    parser.add_argument("--json", action="store_true", help="write a JSON report instead of one line per change")
    args = parser.parse_args(argv)
    if str(args.old) == str(args.new) == "-":
        parser.error("only one of OLD and NEW can be -")
    mappings = []
    try:
        for path in (args.old, args.new):
            target = path
            mappings.append(json.loads(read_text(path)))
            validate_mapping(mappings[-1])
            validate_terms(mappings[-1])
        result = diff(*mappings)
    except READ_ERRORS as err:
        return fail(EXIT_CANNOT_RUN, f"cannot read {target}: {type(err).__name__}: {err}", as_json=args.json)
    print(json_report(result) if args.json else text(result), end="")  # outside the try, as in export_main
    return 0


def coverage_text(mapping: dict, checkout: Path | None, *, as_json: bool) -> str:
    """``hub coverage`` output; a CodeMeta checkout adds the crosswalks nobody reviewed, read at the export's tag."""
    from codemeta_drift.coverage import coverage, markdown, unreviewed  # noqa: PLC0415 - only the hub command needs this
    from codemeta_drift.hub import validate_mapping  # noqa: PLC0415 - only the hub command needs this

    validate_mapping(mapping)  # before git sees its codemeta_tag
    try:
        files = read_ref(checkout, f"refs/tags/{mapping['codemeta_tag']}")[1] if checkout else None
    except subprocess.CalledProcessError as err:
        msg = f"cannot read {checkout}: {err.stderr.decode().strip()}"
        raise ValueError(msg) from err
    if not as_json:
        return markdown(mapping, files)
    data = coverage(mapping) | ({"unreviewed": unreviewed(files, mapping)} if files is not None else {})
    return json_report(data)


def hub_parser() -> argparse.ArgumentParser:
    """The ``hub`` command's options."""
    from codemeta_drift.hub import HUB_ONLY  # noqa: PLC0415 - only the hub command needs this

    ids = sorted({*(fmt for tag in curated_tags() for fmt in formats(tag)), HUB_ONLY})
    parser = JsonParser(
        prog="codemeta-drift hub",
        description="Join curated field correspondences.",
        **help_ending(f"formats for --format, --from and --to: {', '.join(ids)}", finds=False),
    )
    commands = parser.add_subparsers(dest="command", required=True, parser_class=JsonParser)
    for name in HUB_COMMANDS:
        command = commands.add_parser(name, help=HUB_HELP[name], description=HUB_HELP[name], **example(name))
        command.add_argument("mapping", type=Path, help="a mapping JSON export, or - for standard input")
        command.add_argument("--out", type=Path, help="write here instead of standard output")
        if name == "crosswalk":
            command.add_argument("checkout", type=Path, help="checkout with the property table to preserve")
            command.add_argument(
                "--format", required=True, help="format id for the crosswalk column", choices=ids, metavar="FORMAT"
            )
        if name == "coverage":
            command.add_argument("--json", action="store_true", help="write the cells as JSON instead of Markdown")
            command.add_argument(
                "--codemeta", type=Path, help="CodeMeta checkout: also list the crosswalks nobody has reviewed"
            )
        else:
            command.add_argument("--json", action="store_true", help="write a JSON report instead of the text output")
        if name == "pair":
            command.add_argument(
                "--from", dest="source", required=True, help="source format id", choices=ids, metavar="FORMAT"
            )
            command.add_argument(
                "--to", dest="target", required=True, help="target format id", choices=ids, metavar="FORMAT"
            )
    return parser


def hub_main(argv: list[str]) -> int:
    """Write SSSOM spokes or field correspondences between two formats."""
    from codemeta_drift.hub import UsageError, crosswalk, pair_rows, sssom, table  # noqa: PLC0415 - only hub needs this

    args = hub_parser().parse_args(argv)
    try:
        mapping = json.loads(read_text(args.mapping))
        rows = None
        if args.command == "crosswalk":
            text = crosswalk(mapping, {TABLE: (args.checkout / TABLE).read_text("utf-8")}, args.format)
        elif args.command == "coverage":
            text = coverage_text(mapping, args.codemeta, as_json=args.json)
        elif args.command == "sssom":
            text = sssom(mapping)
        else:
            rows = pair_rows(mapping, args.source, args.target)
            text = table(rows, ["term", "source", "target"])
        if args.json and args.command != "coverage":
            text = json_report({"rows": rows} if rows is not None else {"text": text})
        if args.out:
            args.out.write_text(text, encoding="utf-8", newline="\n")
            return 0
    except UsageError as err:
        return fail(EXIT_USAGE, str(err), as_json=args.json)
    except (OSError, ValueError, RecursionError) as err:
        return fail(EXIT_CANNOT_RUN, str(err), as_json=args.json)
    except READ_ERRORS as err:
        return fail(EXIT_CANNOT_RUN, f"{type(err).__name__}: {err}", as_json=args.json)
    print(text, end="")  # outside the try, as in export_main
    return 0


def watch_main(argv: list[str]) -> int:
    """Compare downloaded schemas and print issue drafts, without opening issues."""
    from codemeta_drift.watcher import issue_plans, pin_ref, schema_changes  # noqa: PLC0415 - only watch needs this

    parser = command_parser("watch", "codemeta-drift watch", "Preview schema and pin issues offline, as a JSON report.")
    parser.add_argument("checkout", type=Path, help="root of a codemeta clone")
    parser.add_argument("--tag", required=True, help="CodeMeta tag used for the curated export")
    parser.add_argument("--before", required=True, type=Path, help="previous schema directory")
    parser.add_argument("--after", required=True, type=Path, help="new schema directory")
    parser.add_argument("--citesync-source", required=True, type=Path, help="citesync's MAPPING_SOURCE file")
    parser.add_argument("--latest", required=True, help="latest stable codemeta-drift release tag")
    parser.add_argument(
        "--existing",
        required=True,
        type=Path,
        help="JSON list of all issue titles, including closed issues; - for standard input",
    )
    args = parser.parse_args(argv)
    # The output is a JSON report whatever happens, so an error is one too.
    if args.tag not in curated_tags():
        return fail(EXIT_USAGE, f"no curated rows for {args.tag}; have {', '.join(curated_tags())}", as_json=True)
    try:
        mapping, findings = export(read_ref(args.checkout, f"refs/tags/{args.tag}")[1], args.tag)
        if findings:
            return found(findings, as_json=True, issues=[])
        snapshots = [
            {fmt: json.loads((directory / name).read_text("utf-8")) for fmt, name in SCHEMA_FILES.items()}
            for directory in (args.before, args.after)
        ]
        pin, _ = pin_ref(args.citesync_source.read_text("utf-8"))
        existing = json.loads(read_text(args.existing))
        if not isinstance(existing, list) or any(not isinstance(title, str) for title in existing):
            msg = "existing issues must be a JSON list of titles"
            raise ValueError(msg)
        plans = issue_plans(schema_changes(mapping["rows"], *snapshots), pin, args.latest, set(existing))
    except subprocess.CalledProcessError as err:
        return fail(EXIT_CANNOT_RUN, err.stderr.decode().strip(), as_json=True)
    except READ_ERRORS as err:
        return fail(EXIT_CANNOT_RUN, f"{type(err).__name__}: {err}", as_json=True)
    print(json_report({"issues": plans, "findings": []}), end="")  # outside the try, as in export_main
    return 0


def main(argv: list[str] | None = None) -> int:
    """Run every check on one snapshot and print the findings, or run a subcommand."""
    global JSON_ERRORS, COMMAND  # noqa: PLW0603 - the parsers' error() has no other way to see the command line
    argv = sys.argv[1:] if argv is None else argv
    JSON_ERRORS = "--json" in argv or argv[:1] == ["watch"]
    commands = {"hub": hub_main, "watch": watch_main, "export": export_main}
    first, second = [*argv, "", ""][:2]
    COMMAND = second if first == "hub" and second in HUB_COMMANDS else first if first in commands else "check"
    # NOTE: so a checkout directory named diff needs ./diff after export.
    if first == "export" and second == "diff":
        COMMAND = "diff"
    try:
        if COMMAND == "diff":
            return diff_main(argv[2:])
        if first in commands:
            return commands[first](argv[1:])
        return check_main(argv)
    except KeyboardInterrupt:
        with contextlib.suppress(OSError):  # an unwritable stream must not turn Ctrl-C into exit 3
            if JSON_ERRORS:
                print(json_report(empty_fields(), [{"message": "interrupted", "help": None}]), end="")
            print("codemeta-drift: interrupted", file=sys.stderr)
        return EXIT_INTERRUPTED
    except OSError:  # the commands catch their own read and write errors, so this is standard output: entry()'s
        raise
    except Exception as err:  # noqa: BLE001 - a bug still exits 3 with a report, never a traceback with 1
        return fail(EXIT_CANNOT_RUN, f"{type(err).__name__}: {err}", as_json=JSON_ERRORS)


class VersionAction(argparse.Action):
    """``--version``, reading the installed version only when asked: importlib.metadata costs about 10 ms."""

    def __init__(self, option_strings: Sequence[str], dest: str, **kwargs: Any) -> None:  # noqa: ANN401 - argparse's own
        super().__init__(option_strings, dest, nargs=0, help="show the version and exit", **kwargs)

    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,  # noqa: ARG002 - argparse's signature
        values: str | Sequence[Any] | None,  # noqa: ARG002
        option_string: str | None = None,  # noqa: ARG002
    ) -> None:
        """Print ``codemeta-drift <version>`` and exit 0."""
        print(f"{parser.prog} {generator()['version']}")
        parser.exit()


def check_main(argv: list[str]) -> int:
    """Run every check on one snapshot and print the findings."""
    parser = command_parser("check", "codemeta-drift", "Report where CodeMeta's files disagree.")
    parser.epilog = (
        f"{parser.epilog}\n\n"
        "codemeta-drift export --help for mapping JSON\n"
        "codemeta-drift hub --help for crosswalks and SSSOM\n"
        "codemeta-drift watch --help for schema comparison"
    )
    parser.add_argument("--version", action=VersionAction)
    parser.add_argument("checkout", type=Path, help="root of a codemeta clone")
    parser.add_argument("--ref", help="read this commit, tag or branch instead of the working tree")
    parser.add_argument("--json", action="store_true", help="print the findings as one JSON document")
    args = parser.parse_args(argv)

    # A malformed file must not exit 1, which means drift.
    def cannot_run(message: str, help_: str | None = None) -> int:
        return fail(EXIT_CANNOT_RUN, message, as_json=args.json, help_=help_)

    try:
        files = read_ref(args.checkout, args.ref)[1] if args.ref else read_dir(args.checkout)
        if missing := [p for p in (CONTEXT, TABLE) if p not in files]:
            return cannot_run(f"{args.checkout} has no {' or '.join(missing)}", "pass the root of a codemeta clone")
        findings = check(files)
    except subprocess.CalledProcessError as err:
        return cannot_run(f"cannot read {args.checkout}: {err.stderr.decode().strip()}")
    except READ_ERRORS as err:
        return cannot_run(f"cannot read {args.checkout}: {type(err).__name__}: {err}")
    if args.json:
        print(json_report({"tool": generator(), "findings": [asdict(f) for f in findings]}), end="")
    elif findings:
        print("\n".join(map(str, findings)))
    return EXIT_FINDINGS if any(f.code != "SKIPPED" for f in findings) else 0


def entry() -> NoReturn:  # pragma: no mutate block - runs only in a child process, which mutmut does not trace
    """The ``codemeta-drift`` command: run ``main``, and after Ctrl-C die of SIGINT, as the shell expects.

    A shell loop stops on Ctrl-C only when the command was killed by the signal; exit code 130 alone
    does not stop it. ``main`` itself returns 130, for callers that run it in-process.
    """
    # A closed fd 2 makes sys.stderr None, and print(file=None) writes to stdout: messages would land in the output.
    if sys.stderr is None:
        sys.stderr = Path(os.devnull).open("w", encoding="utf-8")  # noqa: SIM115 - lives until exit
    code = EXIT_CANNOT_RUN
    try:
        try:
            code = main()
        except SystemExit as done:  # argparse's --help, --version and usage errors still have output to flush
            if not isinstance(done.code, int | None):
                raise
            code = done.code or 0
        if sys.stdout is not None:  # None when the caller closed fd 1
            sys.stdout.flush()
        sys.stderr.flush()  # a usage error's message is output too
    except OSError as err:  # a full disk or a closed pipe; Python itself would exit 120 or 1
        if not isinstance(err, BrokenPipeError):  # a reader that stops early, as head does, is no news
            with contextlib.suppress(OSError):
                print(f"codemeta-drift: cannot write the output: {err}", file=sys.stderr)
        # Point the streams at devnull, or the interpreter's exit flush fails again and exits 120.
        devnull = os.open(os.devnull, os.O_WRONLY)
        for stream in (sys.stdout, sys.stderr):
            with contextlib.suppress(OSError, ValueError, AttributeError):
                os.dup2(devnull, stream.fileno())
        if code != EXIT_INTERRUPTED:
            sys.exit(EXIT_CANNOT_RUN)
    if code == EXIT_INTERRUPTED and sys.platform != "win32":
        with contextlib.suppress(OSError):
            sys.stderr.flush()
        signal.signal(signal.SIGINT, signal.SIG_DFL)
        os.kill(os.getpid(), signal.SIGINT)
    sys.exit(code)


if __name__ == "__main__":
    entry()
