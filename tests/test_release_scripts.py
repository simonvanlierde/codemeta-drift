import os
import re
import subprocess
from importlib.metadata import version as installed_version
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / ".github/scripts"

CHANGELOG = """# Changelog

## [Unreleased]

- pending

## [1.2.3] - 2026-01-02

### Added

- the thing

[1.2.3]: https://example.org/1.2.3

## [1.2.30] - 2026-01-01

- other

## [1.2.0] - 2025-12-31

- older

[Unreleased]: https://example.org/unreleased
[1.2.0]: https://example.org/1.2.0
"""


def _notes(tmp_path: Path, version: str) -> subprocess.CompletedProcess[str]:
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text(CHANGELOG, encoding="utf-8")
    return subprocess.run(
        ["bash", SCRIPTS / "release-notes.sh", version, changelog], capture_output=True, text=True, check=False
    )


@pytest.mark.parametrize("version", ["1.2.3", "v1.2.3"])
def test_release_notes_stop_at_the_next_heading_and_drop_link_lines(tmp_path: Path, version: str):
    result = _notes(tmp_path, version)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "\n### Added\n\n- the thing\n"


def test_release_notes_keep_the_last_sections_body_without_trailing_links(tmp_path: Path):
    result = _notes(tmp_path, "1.2.0")
    assert result.stdout == "\n- older\n"


@pytest.mark.parametrize("version", ["1.2", "1.2.4", "1x2x3"])
def test_release_notes_fail_on_a_missing_section(tmp_path: Path, version: str):
    result = _notes(tmp_path, version)
    assert result.returncode == 1
    assert "no '## [" in result.stderr


def test_release_notes_fail_on_an_empty_section(tmp_path: Path):
    (tmp_path / "CHANGELOG.md").write_text("## [Unreleased]\n\n## [1.0.0] - x\n\n- a\n", encoding="utf-8")
    result = subprocess.run(
        ["bash", SCRIPTS / "release-notes.sh", "Unreleased", tmp_path / "CHANGELOG.md"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1


def _git(repo: Path, *args: str | Path) -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(repo),
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
    }
    return subprocess.run(["git", *args], cwd=repo, env=env, capture_output=True, text=True, check=False)


def _verify(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {"PATH": os.environ["PATH"], "HOME": str(repo), "GIT_CONFIG_GLOBAL": "/dev/null"}
    return subprocess.run(
        ["bash", SCRIPTS / "verify-tag.sh", *args], cwd=repo, env=env, capture_output=True, text=True, check=False
    )


@pytest.fixture
def signed_repo(tmp_path: Path) -> Path:
    """A repo whose `origin/main` lists key `good` as the allowed signer; key `other` is not listed."""
    repo = tmp_path / "repo"
    repo.mkdir()
    for name in ("good", "other"):
        subprocess.run(
            ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "t@example.org", "-f", tmp_path / name], check=True
        )
    pub = (tmp_path / "good.pub").read_text("utf-8").strip()
    (repo / ".github").mkdir()
    (repo / ".github/allowed_signers").write_text(f't@example.org namespaces="git" {pub}\n', encoding="utf-8")
    for cmd in (
        ["init", "-q", "-b", "main"],
        ["config", "user.email", "t@example.org"],
        ["config", "user.name", "T"],
        ["config", "gpg.format", "ssh"],
        ["add", "."],
        ["commit", "-q", "-m", "init"],
        ["update-ref", "refs/remotes/origin/main", "HEAD"],
    ):
        assert _git(repo, *cmd).returncode == 0, cmd
    return repo


def _sign(repo: Path, tag: str, key: str, message_name: str | None = None) -> None:
    _git(repo, "config", "user.signingkey", repo.parent / f"{key}.pub")
    result = _git(repo, "tag", "--sign", message_name or tag, "-m", tag)
    assert result.returncode == 0, result.stderr
    if message_name:
        _git(repo, "update-ref", f"refs/tags/{tag}", f"refs/tags/{message_name}")


def test_verify_tag_accepts_a_tag_signed_by_an_allowed_key(signed_repo: Path):
    _sign(signed_repo, "v1.0.0", "good")
    assert _verify(signed_repo, "v1.0.0", "origin/main").returncode == 0


def test_verify_tag_refuses_a_key_missing_from_allowed_signers(signed_repo: Path):
    _sign(signed_repo, "v1.0.0", "other")
    result = _verify(signed_repo, "v1.0.0", "origin/main")
    assert result.returncode == 1
    assert "not signed with a key in .github/allowed_signers" in result.stderr


def test_verify_tag_refuses_a_lightweight_tag(signed_repo: Path):
    _git(signed_repo, "tag", "v1.0.0")
    result = _verify(signed_repo, "v1.0.0", "origin/main")
    assert result.returncode == 1
    assert "lightweight" in result.stderr


def test_verify_tag_refuses_an_unsigned_annotated_tag(signed_repo: Path):
    _git(signed_repo, "tag", "-a", "v1.0.0", "-m", "v1.0.0")
    result = _verify(signed_repo, "v1.0.0", "origin/main")
    assert result.returncode == 1
    assert "no SSH signature" in result.stderr


def test_verify_tag_refuses_a_signed_tag_renamed_to_another_version(signed_repo: Path):
    _sign(signed_repo, "v0.9.0", "good")
    _git(signed_repo, "update-ref", "refs/tags/v1.0.0", "refs/tags/v0.9.0")
    result = _verify(signed_repo, "v1.0.0", "origin/main")
    assert result.returncode == 1
    assert "another name" in result.stderr


def test_verify_tag_refuses_a_tag_that_moved_after_the_run_started(signed_repo: Path):
    _sign(signed_repo, "v1.0.0", "good")
    env = {"GITHUB_REF": "refs/tags/v1.0.0", "GITHUB_SHA": "0" * 40}
    result = subprocess.run(
        ["bash", SCRIPTS / "verify-tag.sh", "v1.0.0", "origin/main"],
        cwd=signed_repo,
        env={"PATH": os.environ["PATH"], "HOME": str(signed_repo), "GIT_CONFIG_GLOBAL": "/dev/null", **env},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "moved after this run started" in result.stderr


def test_verify_tag_refuses_a_missing_tag(signed_repo: Path):
    result = _verify(signed_repo, "v9.9.9", "origin/main")
    assert result.returncode == 1
    assert "does not exist" in result.stderr


def test_verify_tag_fetch_needs_an_origin_ref(signed_repo: Path):
    result = _verify(signed_repo, "--fetch", "v1.0.0", "main")
    assert result.returncode == 2
    assert "--fetch needs origin/BRANCH" in result.stderr


def test_verify_tag_fetch_reads_the_tag_from_origin(signed_repo: Path, tmp_path: Path):
    """A checkout without the annotated tag, as a workflow has, gets it and the branch from origin."""
    _sign(signed_repo, "v1.0.0", "good")
    clone = tmp_path / "clone"
    assert _git(tmp_path, "clone", "-q", "--no-tags", f"file://{signed_repo}", clone).returncode == 0
    _git(clone, "update-ref", "-d", "refs/remotes/origin/main")
    assert _verify(clone, "v1.0.0", "origin/main").returncode == 1
    result = _verify(clone, "--fetch", "v1.0.0", "origin/main")
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("version", ["1.2", "v1.2.3", "1.2.3-rc1", "1.2.3 "])
def test_tag_release_refuses_a_malformed_version(version: str):
    result = subprocess.run(["bash", SCRIPTS / "tag-release.sh", version], capture_output=True, text=True, check=False)
    assert result.returncode == 1
    assert "not a version" in result.stderr


# A reader copies these lines as they are, so they name the release this package is.
VERSION_PINS = {
    "docs/mapping-export.md": r"^v=(\S+)$",
    "docs/write-profiles.md": r"^v=(\S+)$",
    "docs/schema-watcher.md": r"--latest v(\S+)",
    "docs/crosswalk-hub.md": r"such as `(\d+\.\d+\.\d+)\+[0-9a-f]{12}`",
    "src/codemeta_drift/cli.py": r"--latest v(\S+)",
}


@pytest.mark.parametrize("path", sorted(VERSION_PINS))
def test_version_examples_name_this_release(path: str):
    """A release PR fails until the pin and `--latest` examples are bumped with pyproject.toml."""
    found = re.findall(VERSION_PINS[path], (ROOT / path).read_text(encoding="utf-8"), re.MULTILINE)
    assert found, f"{path} has no version example"
    assert set(found) == {installed_version("codemeta-drift")}
