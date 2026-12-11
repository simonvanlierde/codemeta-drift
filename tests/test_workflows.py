import hashlib
import os
import re
import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml

from codemeta_drift.export import curated_tags

ROOT = Path(__file__).resolve().parents[1]


def _run_copier_publisher(tmp_path: Path, fake_commands: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    runner_temp = tmp_path / "copier-update"
    runner_temp.mkdir()
    (runner_temp / "body.md").write_text("Template update\n", encoding="utf-8")
    shell_env = tmp_path / "fake-commands.bash"
    shell_env.write_text(
        'git() { echo "unexpected git command: $*" >&2; return 98; }\n'
        'gh() { echo "unexpected gh command: $*" >&2; return 98; }\n' + fake_commands,
        encoding="utf-8",
    )
    return subprocess.run(
        ["bash", ROOT / ".github/scripts/publish-copier-update.sh"],
        cwd=tmp_path,
        env={
            "PATH": os.defpath,
            "BASH_ENV": str(shell_env),
            "REPO": "example/tool",
            "BASE": "main",
            "LATEST": "v1.2.3",
            "HAS_TOKEN": "true",
            "WORKFLOWS": "false",
            "CONFLICTS": "false",
            "RUNNER_TEMP": str(tmp_path),
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
            **env,
        },
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    ("case", "pushed"),
    [
        ("api-failure", False),
        ("later-page-failure", False),
        ("later-page-human", False),
        ("base-advances", False),
        ("unknown-author", False),
        ("human-committer", False),
        ("remote-failure", False),
        ("human", False),
        ("advanced", False),
        ("bot", True),
        ("missing", True),
    ],
)
def test_copier_update_preserves_unverified_or_changed_remote_commits(tmp_path: Path, case: str, *, pushed: bool):
    fake = r"""
    gh() {
      case "$1 $2" in
        "auth setup-git"|"pr create") return 0 ;;
        "pr list")
          if [[ " $* " == *" --state closed "* ]]; then echo '[]'; fi
          return 0 ;;
      esac
      if [ "$1" = api ]; then
        if [ "$CASE" = api-failure ]; then return 1; fi
        if [ "$CASE" = human ]; then echo maintainer@example.org; return; fi
        if [ "$CASE" = human-committer ]; then
          jq -r "$5" <<'JSON'
    {"commits":[{"commit":{
      "author":{"email":"41898282+github-actions[bot]@users.noreply.github.com"},
      "committer":{"email":"maintainer@example.org"}
    }}]}
JSON
          return
        fi
        echo '41898282+github-actions[bot]@users.noreply.github.com'
        if [[ " $* " == *" --paginate repos/example/tool/compare/"*"...abc123?per_page=100 "* ]]; then
          case "$CASE" in
            later-page-failure) return 1 ;;
            later-page-human) echo maintainer@example.org ;;
            base-advances)
              # The mutable name can move between pages and change the list being paged.
              if [ "$3" = repos/example/tool/compare/fed456...abc123?per_page=100 ]; then
                echo maintainer@example.org
              fi ;;
          esac
        fi
        if [[ "$CASE" = unknown-author && "$*" == *'then "unknown"'* ]]; then echo unknown; fi
        return 0
      fi
      echo "unexpected gh command: $*" >&2
      return 98
    }
    git() {
      if [ "$1 $2" = 'rev-parse HEAD^' ]; then
        echo fed456
      elif [ "$1" = ls-remote ]; then
        if [ "$CASE" = remote-failure ]; then return 1; fi
        if [ "$CASE" != missing ]; then printf '%s\t%s\n' abc123 refs/heads/chore/copier-update; fi
      else
        if [ "$CASE" = missing ]; then expected=''; else expected=abc123; fi
        case " $* " in
          *" --force-with-lease=refs/heads/chore/copier-update:$expected "*)
            if [ "$CASE" = advanced ]; then return 1; fi ;;
          *) return 98 ;;
        esac
        touch "$PUSHED"
      fi
    }
    """
    marker = tmp_path / "pushed"
    result = _run_copier_publisher(tmp_path, fake, {"CASE": case, "PUSHED": str(marker)})
    assert marker.exists() is pushed, result.stdout + result.stderr
    expected_exit = 1 if case in {"api-failure", "later-page-failure", "remote-failure", "advanced"} else 0
    assert result.returncode == expected_exit, result.stdout + result.stderr


@pytest.mark.parametrize("lookup", ["existing", "missing", "failure"])
def test_copier_update_reminder_keeps_older_pull_request(tmp_path: Path, lookup: str):
    fake = r"""
    gh() {
      case "$1 $2" in
        "issue list")
          case "$LOOKUP" in
            existing) echo 12 ;;
            failure) echo "issue lookup failed" >&2; return 1 ;;
          esac ;;
        "issue create") touch "$CREATED" ;;
        "pr list")
          if [[ " $* " == *" --state closed "* ]]; then echo '[]'; else echo 34; fi ;;
        *) echo "unexpected gh command: $1 $2" >&2; return 98 ;;
      esac
    }
    """
    marker = tmp_path / "issue-created"
    result = _run_copier_publisher(
        tmp_path, fake, {"HAS_TOKEN": "false", "WORKFLOWS": "true", "LOOKUP": lookup, "CREATED": str(marker)}
    )
    assert marker.exists() is (lookup == "missing"), result.stdout + result.stderr
    if lookup == "failure":
        assert result.returncode == 1
        assert "issue lookup failed" in result.stderr
    else:
        assert result.returncode == 0, result.stderr
        assert "Pull request #34 is still open" in result.stdout


def _workflow(name: str) -> dict:
    return yaml.safe_load((ROOT / ".github/workflows" / name).read_text("utf-8"))


# The template's own scheduled workflows (fair, links, scorecard) are its to change.
@pytest.mark.parametrize(
    "name", ["advisories.yml", "copier-update.yml", "mutation.yml", "pages.yml", "schema-watch.yml"]
)
def test_a_scheduled_workflow_reports_its_failure(name: str):
    workflow = _workflow(name)
    assert "schedule" in workflow[True]  # YAML reads the bare key on as True
    notify = workflow["jobs"]["notify"]
    assert notify["uses"].endswith("/.github/workflows/report-failure.yml")
    # A pull-request-only job, such as mutation's advisory diff run, never notifies.
    scheduled = {
        key
        for key, job in workflow["jobs"].items()
        if key != "notify" and "github.event_name == 'pull_request'" not in job.get("if", "")
    }
    assert set(notify["needs"]) == scheduled
    # A job left out as pull-request-only must not also run on the schedule.
    assert not any(
        "schedule" in workflow["jobs"][key].get("if", "") for key in set(workflow["jobs"]) - scheduled - {"notify"}
    )
    assert "github.event_name == 'schedule'" in notify["if"]
    # A job past its timeout-minutes ends cancelled, not failed.
    assert "contains(needs.*.result, 'failure')" in notify["if"]
    assert "contains(needs.*.result, 'cancelled')" in notify["if"]
    assert notify["permissions"] == {"issues": "write"}


def test_the_job_with_the_watch_token_runs_no_dev_packages():
    jobs = _workflow("schema-watch.yml")["jobs"]
    [holder] = [job for job in jobs.values() if job.get("environment") == "schema-watch"]
    runs = [step["run"] for step in holder["steps"] if "run" in step]
    assert "uv sync --locked --no-dev" in runs
    assert all("pytest" not in run for run in runs)
    assert all("uv run --no-dev " in line for run in runs for line in run.splitlines() if "uv run" in line)


def test_only_the_combined_pages_workflow_deploys_the_site():
    workflows = ROOT / ".github/workflows"
    deployments = {
        file.name for file in workflows.glob("*.yml") if "uses: actions/deploy-pages@" in file.read_text("utf-8")
    }
    assert deployments == {"pages.yml"}


def test_the_pypi_check_retries_and_times_out():
    workflow = (ROOT / ".github/workflows/python-release.yml").read_text("utf-8")
    [line] = [line for line in workflow.splitlines() if "https://pypi.org/pypi/" in line]
    assert "--retry 3 --retry-all-errors --max-time 30" in line


def test_each_attestation_verify_retries_and_then_fails():
    workflow = (ROOT / ".github/workflows/python-release.yml").read_text("utf-8")
    loops = re.findall(r"for attempt in 1 2 3; do\n(.*?)\n\s*done", workflow, re.DOTALL)
    verifies = [loop for loop in loops if "gh attestation verify" in loop]
    assert len(verifies) == len(re.findall(r"^\s*gh attestation verify", workflow, re.MULTILINE)) == 2
    assert all(loop.rstrip().endswith("|| exit 1") for loop in verifies)
    assert all('--source-ref "$GITHUB_REF"' in loop for loop in verifies)


def test_the_release_assets_are_the_committed_files_with_their_checksums(tmp_path: Path):
    out = tmp_path / "export"
    subprocess.run(["bash", ".github/scripts/collect-mapping-exports.sh", str(out)], cwd=ROOT, check=True)
    examples = [f"mapping-{tag}.json" for tag in curated_tags()] + [
        "datacite-xml-write-4.7.json",
        "bibliography-write-1.json",
    ]
    package = [
        "mapping.schema.json",
        "mapping-vectors.json",
        "datacite-xml-write.schema.json",
        "bibliography-write.schema.json",
    ]
    sources = {name: f"examples/{name}" for name in examples} | {name: f"src/codemeta_drift/{name}" for name in package}
    assert sorted(p.name for p in out.iterdir()) == sorted([*sources, "SHA256SUMS"])
    for name, source in sources.items():
        assert (out / name).read_bytes() == (ROOT / source).read_bytes()
    sums = {f"{hashlib.sha256((out / name).read_bytes()).hexdigest()}  {name}" for name in sources}
    assert set((out / "SHA256SUMS").read_text("utf-8").splitlines()) == sums
    subprocess.run(["sha256sum", "--check", "--strict", "--quiet", "SHA256SUMS"], cwd=out, check=True)


def test_the_release_digest_requires_intact_mapping_exports(tmp_path: Path):
    jobs = _workflow("python-release.yml")["jobs"]
    [build_digest] = [step["run"] for step in jobs["build"]["steps"] if step.get("id") == "digest"]
    [verify_digest] = [
        step["run"]
        for step in jobs["publish"]["steps"]
        if step.get("name") == "refuse artifacts that changed after the build"
    ]
    for folder, name in [("dist", "package.tar.gz"), ("sbom", "package.cdx.json"), ("export", "mapping.json")]:
        target = tmp_path / folder / name
        target.parent.mkdir()
        target.write_text("original\n", encoding="utf-8")
    output = tmp_path / "github-output"
    build_env = {"PATH": os.defpath, "GITHUB_OUTPUT": str(output)}
    subprocess.run(["bash", "-c", build_digest], cwd=tmp_path, env=build_env, check=True)
    key, digest = output.read_text(encoding="utf-8").strip().split("=", 1)
    assert key == "value"
    verify_env = {"PATH": os.defpath, "EXPECTED": digest}
    subprocess.run(["bash", "-c", verify_digest], cwd=tmp_path, env=verify_env, check=True)

    export = tmp_path / "export/mapping.json"
    export.write_text("changed\n", encoding="utf-8")
    assert subprocess.run(["bash", "-c", verify_digest], cwd=tmp_path, env=verify_env, check=False).returncode == 1

    export.unlink()
    for command, env in [(build_digest, build_env), (verify_digest, verify_env)]:
        result = subprocess.run(["bash", "-c", command], cwd=tmp_path, env=env, capture_output=True, check=False)
        assert result.returncode == 1
        assert b"export/*" in result.stderr


# Top-level paths no test reads, so `just mutation` need not copy them into mutants/.
NOT_COPIED = {
    ".copier-answers.yml",
    ".editorconfig",
    ".gitattributes",
    ".gitignore",
    ".lycheeignore",
    ".node-version",
    ".pre-commit-config.yaml",
    ".python-version",
    ".rumdl.toml",
    ".tombi.toml",
    ".vscode",
    ".yamlfmt",
    ".yamllint.yml",
    "CHANGELOG.md",
    "CITATION.cff",
    "LICENSE",
    "LICENSES",
    "NOTICE",
    "REUSE.toml",
    "_typos.toml",
    "codecov.yml",
    "codemeta.json",
    "committed.toml",
    "docs-site",
    "justfile",
    "package.json",
    "pnpm-lock.yaml",
    "pnpm-workspace.yaml",
}


def test_mutmut_copies_every_top_level_path_the_tests_may_read():
    """A test that reads a path mutmut did not copy fails only in the weekly mutation run."""
    config = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["tool"]["mutmut"]
    # mutmut copies the source paths, tests/ and the lock and config files itself.
    copied = {*config["also_copy"], "src", "tests", "pyproject.toml", "uv.lock"}
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=False, capture_output=True, encoding="utf-8")
    if listed.returncode:
        pytest.skip("not a git checkout (an sdist or git archive): no tracked paths to compare")
    top = {name.split("/", 1)[0] for name in listed.stdout.split("\0") if name}
    # Inside mutants/, which git ignores, ls-files lists nothing.
    assert top - copied - NOT_COPIED == set()
