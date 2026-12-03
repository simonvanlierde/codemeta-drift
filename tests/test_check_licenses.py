"""Check which wheel targets are used for the runtime license scan."""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/check_licenses.py"


@pytest.mark.parametrize(
    ("system", "architecture", "native"),
    [
        ("linux", "x86_64", "x86_64-unknown-linux-gnu"),
        ("darwin", "arm64", "aarch64-apple-darwin"),
        ("darwin", "x86_64", "x86_64-apple-darwin"),
        ("win32", "AMD64", "x86_64-pc-windows-msvc"),
    ],
)
def test_scan_installs_each_non_native_target(
    monkeypatch: pytest.MonkeyPatch, system: str, architecture: str, native: str
) -> None:
    spec = importlib.util.spec_from_file_location("check_licenses", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    targets = []

    def sync(args: list[str], **_kwargs: object) -> None:
        targets.append(args[args.index("--python-platform") + 1])

    monkeypatch.setattr(checker, "sys", SimpleNamespace(platform=system, path=[], executable=sys.executable))
    monkeypatch.setattr("platform.machine", lambda: architecture)
    monkeypatch.setattr(checker.subprocess, "run", sync)
    monkeypatch.setattr(checker.metadata, "distributions", lambda **_kwargs: ())
    assert checker.shipped() == set()
    assert set(targets) == {
        "x86_64-unknown-linux-gnu",
        "aarch64-apple-darwin",
        "x86_64-apple-darwin",
        "x86_64-pc-windows-msvc",
    } - {native}
