import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path

import jsonschema
import pytest

from codemeta_drift.checks import Finding
from codemeta_drift.cli import EMPTY, HUB_COMMANDS, found, is_input, json_report, main, read_dir, read_ref
from codemeta_drift.conformance import SCHEMA_FILES
from codemeta_drift.export import curated_tags, formats

FIXTURES = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).resolve().parents[1]


def test_ref_reads_the_commit_not_the_working_tree(repo: Path, capsys: pytest.CaptureFixture[str]):
    assert main([str(repo), "--ref", "3.1"]) == 1
    assert capsys.readouterr().out.splitlines() == (FIXTURES / "3.1.expected").read_text("utf-8").splitlines()


def test_working_tree_and_json_output(repo: Path, capsys: pytest.CaptureFixture[str]):
    assert main([str(repo), "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert set(report) == {"schema_version", "tool", "findings", "errors"}
    assert report["schema_version"] == 1
    assert report["tool"]["name"] == "codemeta-drift"
    findings = report["findings"]
    assert all(set(f) == {"code", "file", "term", "detail"} for f in findings)
    assert any(f["code"] == "AGGREGATE_FORMAT" and f["term"] == "GitLab" for f in findings)


def test_ref_and_working_tree_read_the_same_files(
    repo: Path, git: Callable[..., None], capsys: pytest.CaptureFixture[str]
):
    """Includes a non-ASCII name, which git quotes unless asked not to, and a file no check reads."""
    shutil.copy(repo / "crosswalks/GitLab.csv", repo / "crosswalks/Gitläb.csv")
    (repo / "examples/notes.txt").write_text("not an input")
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "extra")
    main([str(repo)])
    tree = capsys.readouterr().out
    main([str(repo), "--ref", "HEAD"])
    assert capsys.readouterr().out == tree
    assert "crosswalks/Gitläb.csv" in tree


def test_a_directory_named_like_an_input_is_skipped(repo: Path, capsys: pytest.CaptureFixture[str]):
    """As --ref skips it, since git lists only files."""
    (repo / "examples/dir.json").mkdir()
    code = main([str(repo)])
    tree = capsys.readouterr().out
    assert (main([str(repo), "--ref", "HEAD"]), capsys.readouterr().out) == (code, tree)
    assert code != 2


@pytest.mark.parametrize("args", [["--ref", "no-such-ref"], ["--ref=--output=x"]])
def test_bad_ref_exits_3(repo: Path, args: list[str], capsys: pytest.CaptureFixture[str]):
    assert main([str(repo), *args]) == 3
    err = capsys.readouterr().err
    assert "fatal:" in err
    assert "b'" not in err  # git's message, decoded


def test_directory_without_codemeta_files_exits_3(tmp_path: Path):
    assert main([str(tmp_path)]) == 3


def test_project_with_only_a_codemeta_json_exits_3(tmp_path: Path):
    """A software project's own metadata is not a codemeta checkout: nothing would be compared."""
    (tmp_path / "codemeta.json").write_text('{"name": "x"}')
    assert main([str(tmp_path)]) == 3


@pytest.mark.parametrize(
    ("path", "content"),
    [
        ("codemeta.jsonld", b"{bad"),
        ("codemeta.jsonld", b'{"@context": [{"name": "schema:name"}]}'),
        ("properties_description.csv", b"Parent Type,Property\nschema:Thing,n\xefme\n"),
        ("crosswalk.csv", b""),
        # Past csv.field_size_limit() (128 KiB), the csv module raises csv.Error.
        ("properties_description.csv", b"Parent Type,Property,Type\nschema:Thing,name," + b"x" * 200_000 + b"\n"),
    ],
)
def test_malformed_file_exits_3_not_1(repo: Path, path: str, content: bytes):
    (repo / path).write_bytes(content)
    assert main([str(repo)]) == 3


DEEP = "[" * 200_000 + "]" * 200_000


def test_deeply_nested_json_exits_3_not_a_traceback(repo: Path, tmp_path: Path):
    (repo / "codemeta.jsonld").write_text(DEEP)
    assert main([str(repo)]) == 3
    (tmp_path / "deep.json").write_text(DEEP)
    assert main(["hub", "sssom", str(tmp_path / "deep.json")]) == 3


def test_an_input_that_is_a_symlink_is_skipped_in_both_readers(repo: Path, tmp_path: Path, git: Callable[..., None]):
    """A hostile checkout cannot make the tool read a file outside it, and both readers agree."""
    outside = tmp_path.parent / "outside.json"
    outside.write_text('{"secret": true}')
    (repo / "examples").mkdir(exist_ok=True)
    (repo / "examples" / "linked.json").symlink_to(outside)
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "link")
    assert "examples/linked.json" not in read_dir(repo)
    assert "examples/linked.json" not in read_ref(repo, "HEAD")[1]


@pytest.mark.parametrize("folder", ["examples", "crosswalks"])
def test_a_symlinked_input_folder_is_not_followed(folder: str, repo: Path, tmp_path: Path):
    outside = tmp_path.parent / f"outside-{folder}"
    outside.mkdir(exist_ok=True)
    (outside / "leak.json").write_text('{"secret": true}')
    (outside / "leak.csv").write_text("secret\n")
    shutil.rmtree(repo / folder, ignore_errors=True)
    (repo / folder).symlink_to(outside, target_is_directory=True)
    assert not [path for path in read_dir(repo) if path.startswith(f"{folder}/")]


@pytest.mark.skipif(not Path("/dev/full").exists(), reason="needs /dev/full")
@pytest.mark.parametrize("command", ["export", "hub"])
def test_a_subcommand_whose_output_cannot_be_written_blames_the_output(command: str, repo: Path):
    args = {
        "export": f"export {repo} --tag 3.1",
        "hub": f"hub sssom {FIXTURES.parent.parent / 'examples/mapping-4.0.json'}",
    }
    result = _shell("from codemeta_drift import cli; cli.entry()", f"{args[command]} >/dev/full")
    assert result.returncode == 3
    assert result.stderr.startswith("codemeta-drift: cannot write the output:")
    assert str(repo) not in result.stderr


def test_no_drift_exits_0(tmp_path: Path):
    (tmp_path / "codemeta.jsonld").write_text('{"@context": {"name": "schema:name"}}')
    (tmp_path / "properties_description.csv").write_text("Parent Type,Property,Type\nschema:Thing,name,Text\n")
    assert main([str(tmp_path)]) == 0


def test_no_findings_prints_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    (tmp_path / "codemeta.jsonld").write_text("{}")
    (tmp_path / "properties_description.csv").write_text("")
    monkeypatch.setattr("codemeta_drift.cli.check", lambda _: [])
    assert main([str(tmp_path)]) == 0
    assert capsys.readouterr().out == ""


def test_star_does_not_cross_directories():
    assert is_input("crosswalks/Zenodo.csv")
    assert is_input("codemeta.json")
    assert not is_input("crosswalks/old/Zenodo.csv")
    assert not is_input("scripts/data.csv")


def test_version(capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.startswith("codemeta-drift 0.")


def _watch_args(tmp_path: Path, repo: Path, *, tag: str = "3.1", source: str = "tag v0.3.0\n") -> list[str]:
    (tmp_path / "MAPPING_SOURCE").write_text(source)
    (tmp_path / "existing.json").write_text("[]")
    (tmp_path / "schemas").mkdir(exist_ok=True)
    for name in SCHEMA_FILES.values():
        (tmp_path / "schemas" / name).write_text("{}")
    schemas = str(tmp_path / "schemas")
    return [
        *("watch", str(repo), "--tag", tag, "--before", schemas, "--after", schemas),
        *("--citesync-source", str(tmp_path / "MAPPING_SOURCE"), "--latest", "v0.4.0"),
        *("--existing", str(tmp_path / "existing.json")),
    ]


def _watch_report(capsys: pytest.CaptureFixture[str]) -> dict:
    """Standard output of a watch run, which is one JSON report whatever the exit code; standard error stays empty."""
    captured = capsys.readouterr()
    assert captured.err == ""
    return json.loads(captured.out)


def test_watch_exits_1_and_lists_the_findings_when_the_export_is_blocked(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    finding = Finding("CURATED_DUPLICATE", "GitLab", "name", "second row for gitlab")
    monkeypatch.setattr("codemeta_drift.cli.export", lambda *_: ({"rows": []}, [finding]))
    assert main(_watch_args(tmp_path, repo)) == 1
    report = _watch_report(capsys)
    assert (report["issues"], report["findings"], report["errors"]) == ([], [asdict(finding)], [])


def test_watch_with_a_tag_without_curated_rows_exits_2(repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    assert main(_watch_args(tmp_path, repo, tag="3.0")) == 2
    [error] = _watch_report(capsys)["errors"]
    assert error["message"] == "no curated rows for 3.0; have 3.1, 4.0"


def test_watch_on_a_checkout_without_the_tag_exits_3_with_gits_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    (tmp_path / "empty").mkdir()
    assert main(_watch_args(tmp_path, tmp_path / "empty")) == 3
    [error] = _watch_report(capsys)["errors"]
    assert error["message"].startswith("fatal:")


def test_watch_with_two_pin_tags_exits_3(repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    assert main(_watch_args(tmp_path, repo, source="tag v0.3.0\ntag v0.4.0\n")) == 3
    [error] = _watch_report(capsys)["errors"]
    assert "exactly one tag line" in error["message"]


@pytest.mark.parametrize("commit", ["commit 90ad62e1e17546c1f577f4dbe4b18fe302e45db8\n", ""])
def test_watch_accepts_a_describe_label_pin(
    commit: str, repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    """Watch checks the pin version only, which the label gives without the commit line."""
    source = "tag v0.4.0-11-g90ad62e\n" + commit
    assert main(_watch_args(tmp_path, repo, source=source)) == 0
    report = _watch_report(capsys)
    assert report["errors"] == []
    assert not [issue for issue in report["issues"] if issue["repo"] == "simonvanlierde/citesync"]


def test_watch_reads_the_existing_titles_from_standard_input(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    args = _watch_args(tmp_path, repo)
    args[args.index("--existing") + 1] = "-"
    monkeypatch.setattr("sys.stdin", io.StringIO('["a title"]'))
    assert main(args) == 0
    assert _watch_report(capsys)["errors"] == []
    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))
    assert main(args) == 3
    assert "JSON list of titles" in _watch_report(capsys)["errors"][0]["message"]


def test_export_json_reports_the_mapping_findings_and_errors(
    repo: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    empty = tmp_path_factory.mktemp("empty")
    assert main(["export", str(repo), "--tag", "3.1", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert (report["schema_version"], report["findings"], report["errors"]) == (1, [], [])
    assert report["mapping"]["codemeta_tag"] == "3.1"
    assert main(["export", str(repo), "--tag", "9.9", "--json"]) == 2
    assert "no curated rows for 9.9" in json.loads(capsys.readouterr().out)["errors"][0]["message"]
    assert main(["export", str(empty), "--tag", "3.1", "--json"]) == 3
    assert json.loads(capsys.readouterr().out)["errors"]
    out = empty / "no-such-dir" / "x.json"
    assert main(["export", str(repo), "--tag", "3.1", "--json", "--out", str(out)]) == 3
    assert json.loads(capsys.readouterr().out)["errors"]
    finding = Finding("CURATED_DUPLICATE", "GitLab", "name", "second row for gitlab")
    monkeypatch.setattr("codemeta_drift.cli.export", lambda *_: ({"rows": []}, [finding]))
    assert main(["export", str(repo), "--tag", "3.1", "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["findings"] == [asdict(finding)]
    assert report["mapping"] is None


@pytest.mark.parametrize(
    "argv",
    [
        ["hub", "pair", "m.json", "--from", "nope", "--to", "cargo", "--json"],
        ["watch", "."],
        ["--json", "--bogus", "."],
        ["export", "--json"],
    ],
)
def test_a_parse_error_is_a_json_report_when_json_is_asked_for(argv: list[str], capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit) as exit_:
        main(argv)
    assert exit_.value.code == 2
    captured = capsys.readouterr()
    assert captured.err == ""
    [error] = json.loads(captured.out)["errors"]
    assert error["message"]
    assert error["help"].startswith("usage: codemeta-drift")


def test_a_parse_error_without_json_stays_a_line_on_standard_error(capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit) as exit_:
        main(["--bogus", "."])
    assert exit_.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "unrecognized arguments" in captured.err


@pytest.mark.parametrize(
    ("argv", "codes"),
    [
        ([], "0 done, 1 findings, 2 usage"),
        (["export"], "0 done, 1 findings, 2 usage"),
        (["watch"], "0 done, 1 findings, 2 usage"),
        (["export", "diff"], "0 done, 2 usage"),
        *((["hub", name], "0 done, 2 usage") for name in ("pair", "sssom", "crosswalk", "coverage")),
    ],
)
def test_help_ends_with_an_example_and_the_exit_codes_the_command_uses(
    argv: list[str], codes: str, capsys: pytest.CaptureFixture[str]
):
    """Only check, export and watch exit 1: diff's changes and hub's joins are output, not findings."""
    with pytest.raises(SystemExit):
        main([*argv, "--help"])
    out = capsys.readouterr().out
    assert f"example:\n  codemeta-drift {' '.join(argv)}".rstrip() in out
    assert f"exit codes: {codes} error, 3 could not run, 130 interrupted\n" in out
    assert "whatever it finds" not in out


def test_hub_help_describes_each_command(capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit):
        main(["hub", "--help"])
    listed = capsys.readouterr().out
    assert "exit codes: 0 done, 2 usage error" in listed
    for name in HUB_COMMANDS:
        with pytest.raises(SystemExit):
            main(["hub", name, "--help"])
        assert re.search(rf"^ +{name} +\w", listed, re.MULTILINE)  # a one-line help beside the name
        description = capsys.readouterr().out.split("\n\n")[1]  # the paragraph after the usage
        assert not description.startswith(("positional arguments", "options"))


def test_check_json_validates_against_the_committed_schema(
    repo: Path,
    tmp_path_factory: pytest.TempPathFactory,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
):
    schema = json.loads((ROOT / "src/codemeta_drift/report.schema.json").read_text("utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    validator = jsonschema.Draft202012Validator(schema)
    assert main([str(repo), "--json"]) == 1  # findings
    report = json.loads(capsys.readouterr().out)
    assert report["findings"]
    validator.validate(report)
    assert main([str(tmp_path_factory.mktemp("empty")), "--json"]) == 3  # could not run
    report = json.loads(capsys.readouterr().out)
    assert report["errors"]
    validator.validate(report)
    assert not validator.is_valid({**report, "schema_version": 2})
    assert not validator.is_valid({**report, "errors": [{"message": "x"}]})
    with pytest.raises(SystemExit) as exit_:
        main(["--json"])
    assert exit_.value.code == 2
    report = json.loads(capsys.readouterr().out)
    assert report["errors"]
    validator.validate(report)
    monkeypatch.setattr("codemeta_drift.cli.check", lambda _: [])
    assert main([str(repo), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert (report["findings"], report["errors"]) == ([], [])
    validator.validate(report)


# One test per exit code: 0 done, 1 findings, 2 usage error, 3 could not run, 130 interrupted.


def test_exit_0_done_with_a_json_report(capsys: pytest.CaptureFixture[str]):
    example = Path(__file__).parent.parent / "examples/mapping-4.0.json"
    assert main(["hub", "coverage", str(example), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert (report["schema_version"], report["errors"]) == (1, [])


def test_exit_1_findings_with_a_json_report(repo: Path, capsys: pytest.CaptureFixture[str]):
    assert main([str(repo), "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert (report["schema_version"], report["errors"]) == (1, [])
    assert report["findings"]


@pytest.mark.parametrize("argv", [[], ["--no-such-option", "."], ["export", "--tag", "9.9"], ["hub", "pair", "x.json"]])
def test_exit_2_usage_error(argv: list[str], capsys: pytest.CaptureFixture[str]):
    try:
        code = main(argv)
    except SystemExit as exit_:  # argparse
        code = exit_.code
    assert code == 2
    assert capsys.readouterr().out == ""


def test_exit_3_could_not_run_with_a_json_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    assert main([str(tmp_path), "--json"]) == 3
    report = json.loads(capsys.readouterr().out)
    assert report["schema_version"] == 1
    assert report["findings"] == []
    [error] = report["errors"]
    assert set(error) == {"message", "help"}
    assert "codemeta.jsonld" in error["message"]
    assert error["help"]


def test_hub_coverage_json_reports_why_it_could_not_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    assert main(["hub", "coverage", str(tmp_path / "missing.json"), "--json"]) == 3
    report = json.loads(capsys.readouterr().out)
    assert report["schema_version"] == 1
    assert "missing.json" in report["errors"][0]["message"]


def test_a_json_error_goes_to_stdout_and_leaves_out_alone(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    out = tmp_path / "coverage.json"
    out.write_text("kept")
    assert main(["hub", "coverage", str(tmp_path / "missing.json"), "--json", "--out", str(out)]) == 3
    assert "missing.json" in json.loads(capsys.readouterr().out)["errors"][0]["message"]
    assert out.read_text() == "kept"


def test_exit_130_interrupted(repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    def interrupt(_: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("codemeta_drift.cli.check", interrupt)
    assert main([str(repo)]) == 130
    assert "interrupted" in capsys.readouterr().err


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no death by signal")
def test_the_command_dies_of_sigint_after_ctrl_c():
    """A shell loop stops on Ctrl-C only when the command died of SIGINT, not when it exited 130."""
    code = "from codemeta_drift import cli; cli.main = lambda: 130; cli.entry()"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == -2  # SIGINT


@pytest.mark.skipif(not Path("/dev/full").exists(), reason="needs /dev/full")
@pytest.mark.parametrize("lines", [1, 100_000], ids=["at-exit", "mid-run"])
def test_output_that_cannot_be_written_exits_3(lines: int):
    code = f"from codemeta_drift import cli; cli.main = lambda: print('finding\\n' * {lines}) or 1; cli.entry()"
    with Path("/dev/full").open("w") as full:
        result = subprocess.run(
            [sys.executable, "-c", code], check=False, stdout=full, stderr=subprocess.PIPE, text=True
        )
    assert result.returncode == 3
    assert result.stderr.startswith("codemeta-drift: cannot write the output:")


def _shell(code: str, redirect: str) -> subprocess.CompletedProcess[str]:
    """Run ``code`` in a fresh interpreter under a shell redirection such as ``>&-``.

    exec makes the interpreter the shell's own process, so a death by SIGINT shows as -2, not as sh's 130.
    """
    return subprocess.run(
        ["/bin/sh", "-c", f'exec "$0" -c "$1" {redirect}', sys.executable, code],
        check=False,
        capture_output=True,
        text=True,
    )


@pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX file descriptor redirection")
def test_closed_standard_input_is_a_json_error():
    code = "from codemeta_drift.cli import entry; entry()"
    result = _shell(code, "hub sssom - --json <&-")
    assert result.returncode == 3
    assert result.stderr == ""
    assert "standard input" in json.loads(result.stdout)["errors"][0]["message"]


def test_empty_standard_input_is_an_input_error(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert main(["hub", "sssom", "-"]) == 3
    assert capsys.readouterr().err == "codemeta-drift: standard input is empty\n"


INTERRUPT = (
    "from codemeta_drift import cli\ndef stop(argv): raise KeyboardInterrupt\ncli.check_main = stop\ncli.entry()"
)


@pytest.mark.skipif(not Path("/dev/full").exists(), reason="needs /dev/full")
@pytest.mark.parametrize(
    ("code", "redirect", "expected"),
    [
        # A closed stdout makes sys.stdout None: print is a no-op, and main's code stands.
        ("from codemeta_drift import cli; cli.main = lambda: print('x') or 0; cli.entry()", ">&-", 0),
        (
            "from codemeta_drift import cli; cli.main = lambda: print('x') or 1; cli.entry()",
            ">/dev/full 2>/dev/full",
            3,
        ),
        ("from codemeta_drift import cli; cli.entry()", "--version >/dev/full", 3),
        ("from codemeta_drift import cli; cli.entry()", "--help >/dev/full", 3),
        # Ctrl-C still ends by SIGINT when the output cannot be flushed.
        ("from codemeta_drift import cli; cli.main = lambda: print('x') or 130; cli.entry()", ">/dev/full", -2),
        (INTERRUPT, "2>/dev/full", -2),
        (INTERRUPT, "2>&-", -2),
        # A usage error whose message cannot be written is output that cannot be written.
        ("from codemeta_drift import cli; cli.entry()", "--bogus 2>/dev/full", 3),
        ("from codemeta_drift import cli; cli.entry()", "export x 2>/dev/full", 3),
        # With standard error closed, its messages must not land in standard output.
        ("from codemeta_drift import cli; cli.entry()", "/nonexistent 2>&-", 3),
    ],
    ids=[
        "closed-stdout",
        "stderr-full-too",
        "version",
        "help",
        "interrupted",
        "interrupted-stderr-full",
        "interrupted-stderr-closed",
        "usage-stderr-full",
        "export-usage-stderr-full",
        "error-stderr-closed",
    ],
)
def test_unwritable_output_edge_cases(code: str, redirect: str, expected: int):
    result = _shell(code, redirect)
    assert result.returncode == expected
    assert "Traceback" not in result.stderr
    assert "codemeta-drift:" not in result.stdout


def test_a_reader_that_closes_the_pipe_early_gets_exit_3_and_no_noise():
    code = "from codemeta_drift import cli; cli.main = lambda: print('finding\\n' * 100_000) or 1; cli.entry()"
    with subprocess.Popen(
        [sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    ) as reader:
        assert reader.stdout is not None
        reader.stdout.read(1)
        reader.stdout.close()
        assert reader.wait(timeout=30) == 3
        assert reader.stderr is not None
        assert reader.stderr.read() == ""


@pytest.mark.parametrize("command", ["export", "hub", "watch"])
def test_a_closed_pipe_mid_command_is_left_to_entry(
    command: str, repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A subcommand's own error handler must not report a reader that stopped early: entry() keeps that quiet."""

    class Closed(io.StringIO):
        def write(self, _: str) -> int:
            raise BrokenPipeError(32, "Broken pipe")

    argv = {
        "export": ["export", str(repo), "--tag", "4.0"],
        "hub": ["hub", "sssom", str(FIXTURES.parent.parent / "examples/mapping-4.0.json")],
        "watch": _watch_args(tmp_path, repo),
    }[command]
    monkeypatch.setattr(sys, "stdout", Closed())
    with pytest.raises(BrokenPipeError):
        main(argv)


def test_the_command_exits_with_mains_code():
    code = "from codemeta_drift import cli; cli.main = lambda: 3; cli.entry()"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 3


def test_startup_loads_neither_importlib_metadata_nor_resources():
    """About 10 ms on every run; only --version and the reports that name the version need them."""
    code = "import sys, codemeta_drift.cli; print(sorted(m for m in sys.modules if m.startswith('importlib.')))"
    loaded = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True).stdout
    assert "importlib.metadata" not in loaded
    assert "importlib.resources" not in loaded


def test_json_report_layout():
    """Two-space indent and UTF-8 kept as is, the layout every --json report shares."""
    report = json_report({"name": "é"}, [{"message": "m", "help": None}])
    assert report == (
        '{\n  "schema_version": 1,\n  "name": "é",\n  "errors": [\n    {\n      "message": "m",\n'
        '      "help": null\n    }\n  ]\n}\n'
    )


def _one_line_end(text: str) -> bool:
    return text.endswith("}\n") and not text.endswith("\n\n")


def test_every_json_report_ends_in_one_newline(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    runs = [
        ([str(repo), "--json"], 1),  # check's findings
        (["export", str(repo), "--tag", "9.9", "--json"], 2),  # fail()
        (["hub", "pair", "--json"], 2),  # a usage error from a hub subcommand parser
        (_watch_args(tmp_path, repo), 0),
    ]
    for argv, code in runs:
        with contextlib.suppress(SystemExit):
            assert main(argv) == code
        assert _one_line_end(capsys.readouterr().out), argv
    finding = Finding("CURATED_DUPLICATE", "GitLab", "name", "second row for gitlab")
    monkeypatch.setattr("codemeta_drift.cli.export", lambda *_: ({"rows": []}, [finding, finding]))
    assert main(["export", str(repo), "--tag", "4.0", "--json"]) == 1
    assert _one_line_end(capsys.readouterr().out)


def test_text_findings_are_one_per_line(capsys: pytest.CaptureFixture[str]):
    first, second = Finding("A", "f", "t", "d"), Finding("B", "f", "t", "d")
    assert found([first, second], as_json=False) == 1
    assert capsys.readouterr().err == f"{first}\n{second}\n"


def test_check_names_the_files_a_checkout_lacks(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    assert main([str(tmp_path), "--json"]) == 3
    [error] = json.loads(capsys.readouterr().out)["errors"]
    assert error == {
        "message": f"{tmp_path} has no codemeta.jsonld or properties_description.csv",
        "help": "pass the root of a codemeta clone",
    }


def test_check_names_the_error_type_of_an_unreadable_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    (tmp_path / "codemeta.jsonld").write_text("not json", "utf-8")
    (tmp_path / "properties_description.csv").write_text("Parent Type,Property\n", "utf-8")
    assert main([str(tmp_path)]) == 3
    assert capsys.readouterr().err.startswith(f"codemeta-drift: cannot read {tmp_path}: JSONDecodeError: ")


def test_export_names_the_files_a_tag_lacks_in_the_json_report(
    tagged: Callable[[dict[str, str]], Path], capsys: pytest.CaptureFixture[str]
):
    root = tagged({"README": "x"})
    assert main(["export", str(root), "--tag", "3.1", "--json"]) == 3
    captured = capsys.readouterr()
    assert captured.err == ""
    [error] = json.loads(captured.out)["errors"]
    assert error["message"] == f"{root} at tag 3.1 has no codemeta.jsonld or properties_description.csv"


def test_hub_json_gives_text_for_commands_without_rows(capsys: pytest.CaptureFixture[str]):
    assert main(["hub", "sssom", str(ROOT / "examples/mapping-4.0.json"), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert set(report) == {"schema_version", "text", "errors"}
    assert report["text"].startswith("# ")


def test_hub_help_ends_with_every_format_id(capsys: pytest.CaptureFixture[str]):
    ids = sorted({*(fmt for tag in curated_tags() for fmt in formats(tag)), "gomod"})
    with pytest.raises(SystemExit):
        main(["hub", "--help"])
    assert f"formats for --format, --from and --to: {', '.join(ids)}\n" in capsys.readouterr().out


def test_hub_needs_a_subcommand_and_its_errors_are_json(capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit) as exit_:
        main(["hub"])
    assert exit_.value.code == 2
    assert "the following arguments are required: command" in capsys.readouterr().err
    with pytest.raises(SystemExit) as exit_:
        main(["hub", "pair", "--json"])
    assert exit_.value.code == 2
    report = json.loads(capsys.readouterr().out)
    assert set(report) == {"schema_version", "rows", "errors"}  # pair's keys, not check's
    assert "required" in report["errors"][0]["message"]


def test_coverage_markdown_with_a_checkout_lists_the_unreviewed_crosswalks(
    repo: Path, capsys: pytest.CaptureFixture[str]
):
    assert main(["hub", "coverage", str(ROOT / "examples/mapping-4.0.json"), "--codemeta", str(repo)]) == 0
    assert "\n## Not reviewed\n" in capsys.readouterr().out


def test_an_interrupt_with_an_unwritable_stderr_still_exits_130(monkeypatch: pytest.MonkeyPatch):
    class Full(io.StringIO):
        def write(self, _text: str) -> int:
            raise OSError(28, "No space left on device")

    def stop(_argv: list[str]) -> int:
        raise KeyboardInterrupt

    monkeypatch.setattr("codemeta_drift.cli.check_main", stop)
    monkeypatch.setattr("sys.stderr", Full())
    assert main([]) == 130


def test_an_interrupt_says_so(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    def stop(_argv: list[str]) -> int:
        raise KeyboardInterrupt

    monkeypatch.setattr("codemeta_drift.cli.check_main", stop)
    assert main([]) == 130
    assert capsys.readouterr().err == "codemeta-drift: interrupted\n"


def test_closed_standard_input_says_so(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    monkeypatch.setattr("sys.stdin", None)
    assert main(["hub", "sssom", "-"]) == 3
    assert capsys.readouterr().err == "codemeta-drift: standard input is closed\n"


def test_read_ref_keeps_a_tab_in_a_file_name(tagged: Callable[[dict[str, str]], Path]):
    root = tagged({"crosswalks/a\tb.csv": "x\n", "crosswalks/c.csv": "y\n"})
    commit, files = read_ref(root, "3.1")
    assert files == {"crosswalks/a\tb.csv": "x\n", "crosswalks/c.csv": "y\n"}
    tagged_commit = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "3.1^{commit}"], check=True, capture_output=True, text=True
    ).stdout.strip()
    assert commit == tagged_commit


def test_watch_needs_existing_and_names_a_bad_list(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    args = _watch_args(tmp_path, repo)
    with pytest.raises(SystemExit) as exit_:
        main(args[: args.index("--existing")])
    assert exit_.value.code == 2
    assert "--existing" in _watch_report(capsys)["errors"][0]["message"]
    args[args.index("--existing") + 1] = "-"
    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))
    assert main(args) == 3
    [error] = _watch_report(capsys)["errors"]
    assert error["message"] == "ValueError: existing issues must be a JSON list of titles"


EXAMPLE = str(ROOT / "examples/mapping-4.0.json")


def _documented_keys() -> dict[str, set[str]]:
    """The keys docs/checks.md ("Read JSON output") promises per command: its example's, then its table's.

    A table cell's keys are its backticked names outside parentheses, before any ``;``.
    """
    doc = (ROOT / "docs/checks.md").read_text("utf-8")
    example = json.loads(doc.partition("The output is one JSON document:\n\n```json\n")[2].partition("```")[0])
    keys = {"check": set(example) - {"schema_version", "errors"}}
    table = doc.partition("| Command | Keys besides `schema_version` and `errors` |\n| --- | --- |\n")[2]
    for line in table.partition("\n\n")[0].splitlines():
        commands, promised = line.strip("| ").split(" | ")
        top = set(re.findall(r"`(\w+)`", re.sub(r"\([^)]*\)", "", promised.partition(";")[0])))
        keys |= dict.fromkeys(re.findall(r"`(?:hub |export )?(\w+)", commands), top)
    return keys


DOCUMENTED_KEYS = _documented_keys()


def test_the_docs_promise_each_commands_empty_report_keys():
    """Every command with a JSON report has a docs row, and the row names the keys its empty report has."""
    empty = {command: set(keys) for command, keys in EMPTY.items() if command != "hub"}
    assert empty | {"check": {"tool", *empty["check"]}} == DOCUMENTED_KEYS


# The call each command makes to do its work, patched to fail.
CORE_CALLS = {
    "check": "codemeta_drift.cli.check",
    "export": "codemeta_drift.cli.export",
    "diff": "codemeta_drift.diff.diff",
    "watch": "codemeta_drift.cli.export",
    "pair": "codemeta_drift.hub.pair_rows",
    "sssom": "codemeta_drift.hub.sssom",
    "crosswalk": "codemeta_drift.hub.crosswalk",
    "coverage": "codemeta_drift.coverage.coverage",
}


def _json_argv(command: str, repo: Path, tmp_path: Path) -> list[str]:
    """A command line that runs ``command`` with a JSON report; watch always writes one."""
    return {
        "check": [str(repo), "--json"],
        "export": ["export", str(repo), "--tag", "4.0", "--json"],
        "diff": ["export", "diff", EXAMPLE, EXAMPLE, "--json"],
        "watch": _watch_args(tmp_path, repo, tag="4.0"),
        "pair": ["hub", "pair", EXAMPLE, "--from", "pep621", "--to", "cargo", "--json"],
        "sssom": ["hub", "sssom", EXAMPLE, "--json"],
        "crosswalk": ["hub", "crosswalk", EXAMPLE, str(repo), "--format", "cargo", "--json"],
        "coverage": ["hub", "coverage", EXAMPLE, "--json"],
    }[command]


def _raise(err: BaseException) -> Callable[..., None]:
    def fail(*_: object, **__: object) -> None:
        raise err

    return fail


@pytest.mark.parametrize("command", list(DOCUMENTED_KEYS))
@pytest.mark.parametrize(
    "case", ["IndexError", "re.error", "RuntimeError", "KeyboardInterrupt", "abbreviation", "bad-target"]
)
def test_every_json_exit_prints_one_report_with_the_commands_keys(
    command: str,
    case: str,
    repo: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    tmp_path = tmp_path_factory.mktemp("args")
    argv = _json_argv(command, repo, tmp_path)
    bad = ""
    expected = {"IndexError": 3, "re.error": 3, "RuntimeError": 3, "KeyboardInterrupt": 130, "abbreviation": 2}.get(
        case
    )
    errors = {
        "IndexError": IndexError("list index out of range"),
        "re.error": re.error("bad escape \\p"),
        "RuntimeError": RuntimeError("a bug"),  # no command catches it: main's catch-all does
        "KeyboardInterrupt": KeyboardInterrupt(),
    }
    if case in errors:
        monkeypatch.setattr(CORE_CALLS[command], _raise(errors[case]))
    elif case == "abbreviation":  # each a prefix of one of the command's options
        argv += {"check": ["--re", "HEAD"], "watch": ["--late", "v0.4.0"], "diff": ["--js"]}.get(
            command, ["--ou", str(tmp_path / "o")]
        )
    elif command in {"export", "watch"}:
        argv[argv.index("--tag") + 1] = "9.9"
        expected, bad = 2, "no curated rows for 9.9"
    else:
        argv[0 if command == "check" else 2] = bad = str(tmp_path / "missing")
        expected = 3
    try:
        code = main(argv)
    except SystemExit as exit_:  # argparse
        code = exit_.code
    out = capsys.readouterr().out
    report = json.loads(out)  # exactly one object: a second one is "Extra data"
    assert out.endswith("}\n")
    assert code == expected
    assert {"schema_version", "errors", *DOCUMENTED_KEYS[command]} <= set(report)
    [error] = report["errors"]
    message = {
        "IndexError": "IndexError: list index out of range",
        "re.error": "bad escape \\p",
        "RuntimeError": "RuntimeError: a bug",
        "KeyboardInterrupt": "interrupted",
        "abbreviation": f"unrecognized arguments: {argv[-1] if command == 'diff' else argv[-2]}",
    }.get(case) or bad
    assert message in error["message"]
    if case == "KeyboardInterrupt":
        assert error == {"message": "interrupted", "help": None}


def test_a_subcommand_name_as_an_argument_does_not_change_the_report_keys(capsys: pytest.CaptureFixture[str]):
    """Only ``hub`` takes pair, sssom, crosswalk or coverage as its command; elsewhere it is a value."""
    assert main(["export", "sssom", "--tag", "9.9", "--json"]) == 2
    assert {"mapping", "findings"} <= set(json.loads(capsys.readouterr().out))


def test_hub_coverage_reads_the_tag_not_a_branch_of_that_name(
    repo: Path, git: Callable[..., None], capsys: pytest.CaptureFixture[str]
):
    git(repo, "tag", "-d", "4.0")
    git(repo, "branch", "4.0")
    assert main(["hub", "coverage", EXAMPLE, "--codemeta", str(repo), "--json"]) == 3
    assert "Needed a single revision" in json.loads(capsys.readouterr().out)["errors"][0]["message"]


@pytest.mark.parametrize("command", ["export", "hub"])
def test_written_files_are_utf8_with_lf_on_every_os(
    command: str, repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """docs/mapping-export.md promises the same bytes from the same inputs, so no CRLF on Windows."""
    newlines = []
    write_text = Path.write_text

    def spy(self: Path, *args: object, **kwargs: object) -> int:
        newlines.append(kwargs.get("newline"))
        return write_text(self, *args, **kwargs)  # ty: ignore[invalid-argument-type]

    monkeypatch.setattr(Path, "write_text", spy)
    monkeypatch.setattr("codemeta_drift.cli.export", lambda *_: ({"rows": [], "note": "Fran\u00e7ois"}, []))
    out = tmp_path / "out"
    argv = ["export", str(repo), "--tag", "4.0"] if command == "export" else ["hub", "sssom", EXAMPLE]
    assert main([*argv, "--out", str(out)]) == 0
    assert newlines == ["\n"]
    if command == "export":
        assert "Fran\u00e7ois" in out.read_text("utf-8")  # written as is, not as an escape
