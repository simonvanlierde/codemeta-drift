import base64
import hashlib
import io
import json
import os
import socket
import subprocess
from collections.abc import Callable
from email.message import Message
from http.client import HTTPMessage, IncompleteRead, RemoteDisconnected
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request

import pytest

from codemeta_drift import poll as runner
from codemeta_drift.conformance import SCHEMA_FILES
from codemeta_drift.export import latest_tag
from codemeta_drift.poll import API, RELEASED_SCHEMAS, SCHEMA_URLS, fetch_json, poll, publish


@pytest.mark.parametrize("upstream", ["changed", "deleted", "rate-limited"])
def test_poll_uses_current_schemas_and_only_latest_codemeta_tag(upstream: str):
    schema = {"properties": {"title": {"type": "string"}}}
    before = {fmt: {"properties": {"name": {}}} for fmt in SCHEMA_FILES}
    before["zenodo"] = json.loads((Path(__file__).parents[1] / "schemas/zenodo.json").read_text())
    responses = {
        API + "citation-file-format/citation-file-format/releases/latest": {"tag_name": "1.2.0"},
        API + "composer/composer/releases/latest": {"tag_name": "2.11.2"},
        API + "simonvanlierde/codemeta-drift/releases/latest": {"tag_name": "v0.4.0"},
        API + "simonvanlierde/citesync/contents/src/citesync/MAPPING_SOURCE": {
            "content": base64.b64encode(b"tag v0.3.0\n").decode()
        },
        API + "codemeta/codemeta/tags?per_page=100": [{"name": "99.0"}, {"name": "4.0"}, {"name": "old"}],
        **dict.fromkeys(SCHEMA_URLS.values(), schema),
        "https://raw.githubusercontent.com/citation-file-format/citation-file-format/1.2.0/schema.json": schema,
        "https://raw.githubusercontent.com/composer/composer/2.11.2/res/composer-schema.json": schema,
    }
    source = before["zenodo"]["x-source"]
    responses.update(
        {API + source["repo"] + "/contents/" + path: {"sha": digest} for path, digest in source["files"].items()}
    )
    plans = poll({"rows": [{"format": "pep621", "term": "name", "path": "name"}]}, before, responses.__getitem__)
    assert len(plans) == 3
    assert "name" in plans[0]["body"]
    assert plans[1]["title"] == "Update mapping pin to v0.4.0"
    assert plans[2]["title"] == "Review CodeMeta tag 99.0"
    changed = next(iter(source["files"]))
    changed_url = API + source["repo"] + "/contents/" + changed

    def fetch(url: str) -> dict[str, Any] | list[dict[str, str]]:
        if url == changed_url:
            if upstream == "rate-limited":
                raise HTTPError(url, 429, "Too Many Requests", Message(), None)
            if upstream == "deleted":
                raise HTTPError(url, 404, "Not Found", Message(), None)
            return {"sha": "b" * 40}
        return responses[url]

    if upstream == "rate-limited":
        assert [plan["title"] for plan in poll({"rows": []}, before, fetch)] == [
            "Review schema changes a7f1fb0e73af",
            "Update mapping pin to v0.4.0",
            "Schema watcher could not run Zenodo importer",
            "Review CodeMeta tag 99.0",
        ]
        return
    plans = poll({"rows": []}, before, fetch)
    importer = [plan for plan in plans if plan["title"].startswith("Review Zenodo importer")]
    assert len(importer) == 1
    assert all(set(plan) == {"repo", "title", "body"} for plan in plans)
    assert importer[0]["repo"] == "simonvanlierde/codemeta-drift"
    sha = "missing" if upstream == "deleted" else "b" * 40
    assert importer[0]["body"] == (
        f"`{changed}` changed from blob `{source['files'][changed]}` to `{sha}`. "
        "Review the Zenodo structural subset before refreshing its source hashes. "
        "A source change does not automatically change the mapping."
    )
    assert importer[0]["title"].endswith("missing" if upstream == "deleted" else "b" * 40)
    assert any(plan["title"] == "Update mapping pin to v0.4.0" for plan in plans)
    created = []
    titles = {plan["repo"]: set() for plan in plans}

    def create(plan: dict[str, str]) -> None:
        created.append(plan)
        titles[plan["repo"]].add(plan["title"])

    publish(plans, titles.__getitem__, create)
    publish(plans, titles.__getitem__, create)
    assert created == plans


def test_poll_flags_stale_pinned_hash_at_the_right_tag():
    before = {fmt: {"properties": {}} for fmt in SCHEMA_FILES}
    before["zenodo"] = json.loads((Path(__file__).parents[1] / "schemas/zenodo.json").read_text())
    pinned = {"examples/mapping-3.1.json": b'{"rows": []}\n', "src/codemeta_drift/mapping.schema.json": b"{}\n"}
    stale = hashlib.sha256(b"old").hexdigest()
    fresh = hashlib.sha256(pinned["src/codemeta_drift/mapping.schema.json"]).hexdigest()
    source = f"tag v0.4.0\nsha256 {stale} mapping-local.json examples/mapping-3.1.json\n"
    source += f"sha256 {fresh} mapping.schema.json src/codemeta_drift/mapping.schema.json\n"
    schema = {"properties": {}}
    responses = {
        API + "citation-file-format/citation-file-format/releases/latest": {"tag_name": "1.2.0"},
        API + "composer/composer/releases/latest": {"tag_name": "2.11.2"},
        API + "simonvanlierde/codemeta-drift/releases/latest": {"tag_name": "v0.4.0"},
        API + "simonvanlierde/citesync/contents/src/citesync/MAPPING_SOURCE": {
            "content": base64.b64encode(source.encode()).decode()
        },
        API + "codemeta/codemeta/tags?per_page=100": [],
        **dict.fromkeys(SCHEMA_URLS.values(), schema),
        "https://raw.githubusercontent.com/citation-file-format/citation-file-format/1.2.0/schema.json": schema,
        "https://raw.githubusercontent.com/composer/composer/2.11.2/res/composer-schema.json": schema,
        **{
            # GitHub sends content as newline-wrapped base64.
            API + f"simonvanlierde/codemeta-drift/contents/{path}?ref=v0.4.0": {
                "content": base64.encodebytes(data).decode()
            }
            for path, data in pinned.items()
        },
    }
    zenodo = before["zenodo"]["x-source"]
    responses.update({API + zenodo["repo"] + "/contents/" + p: {"sha": d} for p, d in zenodo["files"].items()})
    plans = poll({"rows": []}, before, responses.__getitem__)
    assert [plan["title"] for plan in plans] == ["Update mapping pin hash for mapping-local.json at v0.4.0"]
    assert set(plans[0]) == {"repo", "title", "body"}
    assert plans[0]["repo"] == "simonvanlierde/citesync"
    assert "mapping-local.json" in plans[0]["body"]
    assert "mapping.schema.json" not in plans[0]["body"]


def test_a_pinned_file_missing_at_the_tag_is_an_issue_not_a_crash():
    """A citesync pin can name a file from main that the pinned release does not have yet."""
    schema = b"{}\n"
    source = f"sha256 {hashlib.sha256(b'v').hexdigest()} mapping-vectors.json src/codemeta_drift/mapping-vectors.json\n"
    source += (
        f"sha256 {hashlib.sha256(b'old').hexdigest()} mapping.schema.json src/codemeta_drift/mapping.schema.json\n"
    )
    url = API + "simonvanlierde/codemeta-drift/contents/src/codemeta_drift/{}?ref=v0.5.0"

    def fetch(target: str) -> Any:  # noqa: ANN401 - parsed JSON
        if target == url.format("mapping-vectors.json"):
            raise HTTPError(target, 404, "Not Found", Message(), None)
        assert target == url.format("mapping.schema.json")
        return {"content": base64.b64encode(schema).decode()}

    plans = runner.stale_pin_hashes(source, "v0.5.0", fetch)
    assert [plan["title"] for plan in plans] == [
        "Pinned mapping-vectors.json is not in codemeta-drift v0.5.0",
        "Update mapping pin hash for mapping.schema.json at v0.5.0",
    ]
    assert "src/codemeta_drift/mapping-vectors.json" in plans[0]["body"]
    assert all(set(plan) == {"repo", "title", "body"} for plan in plans)
    assert {plan["repo"] for plan in plans} == {"simonvanlierde/citesync"}


def test_a_malformed_pin_line_becomes_a_draft_and_the_other_lines_still_run():
    def fetch(target: str) -> Any:  # noqa: ANN401 - parsed JSON
        raise HTTPError(target, 404, "Not Found", Message(), None)

    source = "sha256 abc local.json\nsha256 def ok.json src/ok.json\nsha256 ghi\n"
    plans = runner.stale_pin_hashes(source, "v0.6.0", fetch)
    # Each bad line has its own title: the publisher skips any title an issue, even a closed one, already has.
    assert [plan["title"] for plan in plans] == [
        "Malformed MAPPING_SOURCE line in citesync: sha256 abc local.json",
        "Pinned ok.json is not in codemeta-drift v0.6.0",
        "Malformed MAPPING_SOURCE line in citesync: sha256 ghi",
    ]
    assert (
        plans[0]["body"]
        == "`sha256 abc local.json` is not `sha256 <hex> <local> <path>`, so its pin was not checked. Fix the line."
    )
    assert plans[1]["body"] == (
        "MAPPING_SOURCE pins `ok.json` from `src/ok.json`, but codemeta-drift v0.6.0 has no such file. "
        "Pin a release that ships it."
    )
    assert all(set(plan) == {"repo", "title", "body"} for plan in plans)
    assert {plan["repo"] for plan in plans} == {"simonvanlierde/citesync"}


def test_publisher_fetches_closed_titles_and_publishes_once():
    existing = {"simonvanlierde/codemeta-drift": {"closed"}}
    created = []

    def create(plan: dict[str, str]) -> None:
        created.append(plan)  # not added to existing: publish itself must remember a title within one run

    plans = [
        {"repo": "simonvanlierde/codemeta-drift", "title": title, "body": "review"}
        for title in ("closed", "new", "new")
    ]
    publish(plans, lambda repo: set(existing[repo]), create)
    assert [plan["title"] for plan in created] == ["new"]


@pytest.mark.parametrize(
    "fetch",
    [
        lambda _: {"$schema": "http://json-schema.org/draft-07/schema#"},
        pytest.param(fetch_json, marks=pytest.mark.live),
    ],
)
def test_fetch_schema_contract(fetch: Callable[[str], Any]):
    try:
        schema = fetch("https://raw.githubusercontent.com/citation-file-format/citation-file-format/1.2.0/schema.json")
    except HTTPError as err:
        if err.code == 429:
            pytest.skip("schema source rate limited the live contract check")
        raise
    assert isinstance(schema, dict)
    assert isinstance(schema["$schema"], str)


def test_failed_poll_never_publishes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    def fail(*_args: object) -> None:
        msg = "schema fetch failed"
        raise OSError(msg)

    monkeypatch.setattr(runner, "poll", fail)
    monkeypatch.setattr(runner, "publish", lambda *_args: pytest.fail("must not publish after a failed fetch"))
    root = Path(__file__).resolve().parents[1]
    out = tmp_path / "drafts.json"
    monkeypatch.setattr("sys.argv", ["poll", "--root", str(root), "--out", str(out), "--publish"])
    with pytest.raises(OSError, match="schema fetch failed"):
        runner.main()
    assert not out.exists()


@pytest.mark.parametrize("live", [False, pytest.param(True, marks=pytest.mark.live)])
def test_zenodo_importer_source_contract(*, live: bool):
    source = json.loads((Path(__file__).parents[1] / "schemas/zenodo.json").read_text())["x-source"]
    for path in source["files"]:
        try:
            result = fetch_json(API + source["repo"] + "/contents/" + path) if live else {"sha": "a" * 40}
        except HTTPError as err:
            if err.code == 429:
                pytest.skip("Zenodo source contract check was rate limited")
            raise
        assert isinstance(result["sha"], str)
        assert len(result["sha"]) == 40


def _sources(pin: str, tags: list[str], cff_tag: str = "1.2.0") -> tuple[dict[str, Any], Callable[[str], Any]]:
    """The `before` snapshots and a fetch that serves unchanged schemas, the given pin file and CodeMeta tags.

    A `cff_tag` with a slash is only served at its quoted raw URL, since the tag is one path segment.
    """
    before = {fmt: {"properties": {}} for fmt in SCHEMA_FILES}
    before["zenodo"] = json.loads((Path(__file__).parents[1] / "schemas/zenodo.json").read_text())
    zenodo = before["zenodo"]["x-source"]
    cff_raw = "https://raw.githubusercontent.com/citation-file-format/citation-file-format/" + quote(cff_tag, safe="")
    responses = {
        API + "citation-file-format/citation-file-format/releases/latest": {"tag_name": cff_tag},
        API + "composer/composer/releases/latest": {"tag_name": "2.11.2"},
        API + "simonvanlierde/codemeta-drift/releases/latest": {"tag_name": "v0.4.0"},
        API + "simonvanlierde/citesync/contents/src/citesync/MAPPING_SOURCE": {
            "content": base64.b64encode(pin.encode()).decode()
        },
        API + "codemeta/codemeta/tags?per_page=100": [{"name": tag} for tag in tags],
        **{url: {"properties": {}} for url in SCHEMA_URLS.values()},
        cff_raw + "/schema.json": {"properties": {}},
        "https://raw.githubusercontent.com/composer/composer/2.11.2/res/composer-schema.json": {"properties": {}},
        **{API + zenodo["repo"] + "/contents/" + p: {"sha": d} for p, d in zenodo["files"].items()},
    }
    return before, responses.__getitem__


def test_a_pin_file_without_exactly_one_tag_fails_both_pin_sections():
    before, fetch = _sources("tag v0.3.0\ntag v0.4.0\n", [])
    body = "ValueError: MAPPING_SOURCE must contain exactly one tag line"
    assert poll({"rows": []}, before, fetch) == [
        {"repo": "simonvanlierde/codemeta-drift", "title": f"Schema watcher could not run {section}", "body": body}
        for section in ("pin version", "pin hashes")
    ]


def test_poll_is_quiet_when_the_newest_codemeta_tag_has_an_export():
    before, fetch = _sources("tag v0.4.0\n", ["4.0", "3.1"])
    assert poll({"rows": []}, before, fetch) == []


def test_a_pin_hash_lookup_that_fails_for_another_reason_than_404_propagates():
    def fetch(target: str) -> Any:  # noqa: ANN401 - parsed JSON
        raise HTTPError(target, 500, "Server Error", Message(), None)

    with pytest.raises(HTTPError) as caught:
        runner.stale_pin_hashes("sha256 abc local.json path.json\n", "v0.5.0", fetch)
    assert caught.value.code == 500
    caught.value.close()


def test_fetch_json_refuses_plain_http_before_any_request(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(runner, "urlopen", lambda *_a, **_k: pytest.fail("must not open a plain-HTTP URL"))
    with pytest.raises(ValueError, match=r"^schema and API sources must use HTTPS$"):
        fetch_json("http://example.org/schema.json")


def test_tests_run_without_a_github_login_or_network():
    assert not {"GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN"} & os.environ.keys()
    assert not any(Path(os.environ["GH_CONFIG_DIR"]).iterdir())
    with pytest.raises(RuntimeError, match="only tests marked live"):
        fetch_json("https://example.org/x")
    # A socket given an IP address skips the name lookup, so these reach connect and connect_ex.
    with socket.socket() as sock:
        for connect in (sock.connect, sock.connect_ex):
            with pytest.raises(RuntimeError, match="only tests marked live"):
                connect(("127.0.0.1", 9))


def test_fetch_json_parses_the_response_with_a_timeout(monkeypatch: pytest.MonkeyPatch):
    seen = {}

    class Response(io.BytesIO):
        def geturl(self) -> str:
            return seen["url"]

    def urlopen(url: str, *, timeout: int) -> io.BytesIO:
        seen.update(url=url, timeout=timeout)
        return Response(b'{"tag_name": "v1"}')

    monkeypatch.setattr(runner, "urlopen", urlopen)
    assert fetch_json("https://example.org/x") == {"tag_name": "v1"}
    assert seen == {"url": "https://example.org/x", "timeout": 30}


def test_main_writes_the_drafts_and_publishes_only_missing_issues(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    plans = [{"repo": "o/r", "title": title, "body": f"body of {title}"} for title in ("closed", "new")]
    polled = []
    monkeypatch.setattr(runner, "poll", lambda *args: polled.append(args) or plans)
    sleeps = []
    monkeypatch.setattr(runner.time, "sleep", sleeps.append)
    calls: list[list[str]] = []
    options: list[dict[str, object]] = []

    def run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        options.append(kwargs)
        return subprocess.CompletedProcess(command, 0, stdout='[[{"title": "closed"}]]')

    monkeypatch.setattr(runner.subprocess, "run", run)
    out = tmp_path / "drafts.json"
    root = Path(__file__).resolve().parents[1]
    monkeypatch.setattr("sys.argv", ["poll", "--root", str(root), "--out", str(out), "--publish"])
    runner.main()
    assert json.loads(out.read_text()) == plans
    [(mapping, before)] = polled
    assert mapping == json.loads((root / f"examples/mapping-{latest_tag()}.json").read_text("utf-8"))
    assert before.keys() == SCHEMA_FILES.keys()
    assert before["zenodo"] == json.loads((root / "schemas/zenodo.json").read_text("utf-8"))
    # Only the issue list is read back; the rate-limit JSON stays out of the job log, and no call can hang it.
    assert list(zip(calls, options, strict=True)) == [
        (["gh", "api", "rate_limit"], {"check": True, "stdout": subprocess.DEVNULL, "timeout": 30}),
        (
            ["gh", "api", "--paginate", "--slurp", "repos/o/r/issues?state=all&per_page=100"],
            {"check": True, "stdout": subprocess.PIPE, "text": True, "timeout": 30},
        ),
        (
            ["gh", "issue", "create", "--repo", "o/r", "--title", "new", "--body", "body of new"],
            {"check": True, "timeout": 30},
        ),
    ]
    assert sleeps == [1]


def test_main_without_publish_never_calls_gh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(runner, "poll", lambda *_: [])
    monkeypatch.setattr(runner.subprocess, "run", lambda *_a, **_k: pytest.fail("gh must not run without --publish"))
    out = tmp_path / "drafts.json"
    root = Path(__file__).resolve().parents[1]
    monkeypatch.setattr("sys.argv", ["poll", "--root", str(root), "--out", str(out)])
    runner.main()
    assert json.loads(out.read_text()) == []


@pytest.mark.parametrize("failing", ["api rate_limit", "api --paginate", "issue create"])
def test_a_failing_gh_call_shows_gh_s_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], failing: str
):
    gh = tmp_path / "bin/gh"
    gh.parent.mkdir()
    gh.write_text(
        f'#!/bin/sh\ncase "$1 $2" in\n"{failing}") echo "HTTP 401: Bad credentials" >&2; exit 1 ;;\n'
        '"api --paginate") echo "[[]]" ;;\nesac\n'
    )
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{gh.parent}:/usr/bin:/bin")
    monkeypatch.setattr(runner.time, "sleep", lambda _: None)
    plans = [{"repo": "o/r", "title": "t", "body": "b"}]
    monkeypatch.setattr(runner, "poll", lambda *_: plans)
    root = Path(__file__).resolve().parents[1]
    monkeypatch.setattr("sys.argv", ["poll", "--root", str(root), "--out", str(tmp_path / "d.json"), "--publish"])
    with pytest.raises(subprocess.CalledProcessError):
        runner.main()
    # The job log is the only place a weekly run's failure is read: CalledProcessError itself omits stderr.
    assert "Bad credentials" in capfd.readouterr().err
    # The drafts are the artifact a failed publish leaves to read.
    assert json.loads((tmp_path / "d.json").read_text()) == plans


def test_the_pin_path_is_quoted_in_the_contents_url():
    seen = []

    def fetch(target: str) -> Any:  # noqa: ANN401 - parsed JSON
        seen.append(target)
        raise HTTPError(target, 404, "Not Found", Message(), None)

    runner.stale_pin_hashes("sha256 abc local.json src/a?ref=main.json\n", "v0.5.0", fetch)
    assert seen == [API + "simonvanlierde/codemeta-drift/contents/src/a%3Fref%3Dmain.json?ref=v0.5.0"]


def test_a_redirect_to_plain_http_is_refused_before_it_is_followed():
    """The plain request must never be sent: a 404 on it would draft a false "missing" issue."""
    handler = runner.HTTPSOnlyRedirects()
    request = Request("https://example.org/x")
    with pytest.raises(ValueError, match=r"^schema and API sources must use HTTPS, also after a redirect$"):
        handler.redirect_request(request, io.BytesIO(), 302, "Found", HTTPMessage(), "http://example.org/x")
    assert handler.redirect_request(request, io.BytesIO(), 302, "Found", HTTPMessage(), "https://example.org/y")


def test_an_https_redirect_urllib_refuses_keeps_the_response_in_its_error():
    body, headers = io.BytesIO(b"moved"), HTTPMessage()
    request = Request("https://example.org/x", method="PUT")
    with pytest.raises(HTTPError) as caught:
        runner.HTTPSOnlyRedirects().redirect_request(request, body, 302, "Found", headers, "https://example.org/y")
    assert (caught.value.code, caught.value.msg, caught.value.hdrs, caught.value.fp) == (302, "Found", headers, body)
    caught.value.close()


def test_a_backtick_in_a_pin_line_keeps_the_code_span_closed():
    def fetch(target: str) -> Any:  # noqa: ANN401 - parsed JSON
        raise HTTPError(target, 404, "Not Found", Message(), None)

    plans = runner.stale_pin_hashes("sha256 abc a`@x b`@y\nsha256 `@z\n", "v0.5.0", fetch)
    assert "MAPPING_SOURCE pins ``a`@x`` from ``b`@y``," in plans[0]["body"]
    assert plans[1]["body"].startswith("``sha256 `@z`` is not")


def test_a_backtick_in_a_stale_pin_keeps_every_code_span_closed():
    plans = runner.stale_pin_hashes("sha256 d`@x a`@y b`@z\n", "v0.5.0", lambda _: {"content": "eA=="})
    assert plans[0]["body"].startswith("The sha256 of ``a`@y`` in MAPPING_SOURCE is ``d`@x``, but ``b`@z`` at v0.5.0")


def test_a_pinned_file_the_contents_api_sends_without_content_is_a_draft_and_the_rest_still_run():
    """For a file over 1 MB the API sends empty content; hashing it would report a false stale pin."""

    def fetch(target: str) -> Any:  # noqa: ANN401 - parsed JSON
        return {"content": "", "encoding": "none"} if "/big.json?" in target else {"content": "eA=="}

    plans = runner.stale_pin_hashes(f"sha256 {'0' * 64} a big.json\nsha256 {'0' * 64} c small.json\n", "v0.5.0", fetch)
    assert [plan["title"] for plan in plans] == [
        "Pinned a could not be checked at v0.5.0",
        "Update mapping pin hash for c at v0.5.0",
    ]
    assert plans[0] == {
        "repo": "simonvanlierde/citesync",
        "title": "Pinned a could not be checked at v0.5.0",
        "body": "The contents API sent no content for `big.json` at v0.5.0, as it does for a file over 1 MB, "
        "so the pin of `a` was not checked. Compare its hash by hand.",
    }


def test_an_empty_pinned_file_is_hashed_not_reported_as_too_large():
    """The contents API sends `"content": ""` for a 0-byte file too, but with base64 encoding."""
    empty = hashlib.sha256(b"").hexdigest()

    def fetch(_target: str) -> Any:  # noqa: ANN401 - parsed JSON
        return {"content": "", "encoding": "base64", "size": 0}

    assert runner.stale_pin_hashes(f"sha256 {empty} a empty.json\n", "v0.5.0", fetch) == []
    [plan] = runner.stale_pin_hashes(f"sha256 {'0' * 64} a empty.json\n", "v0.5.0", fetch)
    assert plan["title"] == "Update mapping pin hash for a at v0.5.0"


def test_poll_fetches_every_tracked_schema():
    """Each schema snapshot has an upstream source, so poll's before and after cover the same formats."""
    assert {*SCHEMA_URLS, *RELEASED_SCHEMAS, "zenodo"} == SCHEMA_FILES.keys()


def test_a_tag_with_a_slash_is_quoted_in_every_url_that_carries_it():
    seen = []

    def fetch(target: str) -> Any:  # noqa: ANN401 - parsed JSON
        seen.append(target)
        raise HTTPError(target, 404, "Not Found", Message(), None)

    runner.stale_pin_hashes("sha256 abc local.json a.json\n", "release/1", fetch)
    assert seen == [API + "simonvanlierde/codemeta-drift/contents/a.json?ref=release%2F1"]


def _poll_with_codemeta_tags(tags: list[str]) -> list[dict[str, str]]:
    before, fetch = _sources("tag v0.4.0\n", tags, cff_tag="release/1")
    return poll({"rows": []}, before, fetch)


def test_the_newest_codemeta_tag_is_the_highest_number_with_an_optional_v():
    plans = _poll_with_codemeta_tags(["v3.9", "v3.10", "V99.0", "99", "4.0.0.1", "v3.2-rc1"])
    assert plans == [
        {
            "repo": "simonvanlierde/codemeta-drift",
            "title": "Review CodeMeta tag v3.10",
            "body": "CodeMeta tag `v3.10` has no curated export. Review its terms and crosswalks.",
        }
    ]
    assert [p["title"] for p in _poll_with_codemeta_tags(["99.0", "v3.10"])] == ["Review CodeMeta tag 99.0"]
    assert _poll_with_codemeta_tags(["not-a-tag"]) == []


DESCRIBE_COMMIT = "90ad62e1e17546c1f577f4dbe4b18fe302e45db8"
SECTION_TITLES = {
    "schemas": "Review schema changes",
    "pin version": "Update mapping pin to v0.4.0",
    "pin hashes": "Update mapping pin hash for local.json at " + DESCRIBE_COMMIT,
    "Zenodo importer": "Review Zenodo importer",
    "CodeMeta tags": "Review CodeMeta tag 99.0",
}


def _every_section_drafts() -> tuple[dict[str, Any], dict[str, str], Callable[[str], Any]]:
    """Sources where each poll section drafts one issue, and one URL per section that a failure can target."""
    pin = f"tag v0.3.0-11-g90ad62e\ncommit {DESCRIBE_COMMIT}\nsha256 {'0' * 64} local.json a.json\n"
    before, served = _sources(pin, ["99.0", "4.0"])
    before["pep621"] = {"properties": {"name": {}}}
    zenodo = before["zenodo"]["x-source"]
    zenodo_url = API + zenodo["repo"] + "/contents/" + next(iter(zenodo["files"]))
    hash_url = API + f"simonvanlierde/codemeta-drift/contents/a.json?ref={DESCRIBE_COMMIT}"
    urls = {
        "schemas": SCHEMA_URLS["pep621"],
        "pin version": API + "simonvanlierde/codemeta-drift/releases/latest",
        "pin hashes": hash_url,
        "Zenodo importer": zenodo_url,
        "CodeMeta tags": API + "codemeta/codemeta/tags?per_page=100",
    }

    def fetch(url: str) -> Any:  # noqa: ANN401 - parsed JSON
        if url == hash_url:
            return {"content": base64.b64encode(b"{}\n").decode()}
        if url == zenodo_url:
            return {"sha": "b" * 40}
        return served(url)

    return before, urls, fetch


def test_a_describe_label_pin_checks_its_hashes_at_the_pinned_commit():
    before, _, fetch = _every_section_drafts()
    seen = []
    plans = poll(
        {"rows": [{"format": "pep621", "term": "name", "path": "name"}]}, before, lambda u: seen.append(u) or fetch(u)
    )
    assert [url for url in seen if "/codemeta-drift/contents/" in url] == [
        API + f"simonvanlierde/codemeta-drift/contents/a.json?ref={DESCRIBE_COMMIT}"
    ]
    assert all(plan["title"].startswith(title) for plan, title in zip(plans, SECTION_TITLES.values(), strict=True))


@pytest.mark.parametrize("section", list(SECTION_TITLES))
def test_a_failing_section_becomes_a_draft_and_keeps_the_other_sections(section: str):
    before, urls, fetch = _every_section_drafts()

    def failing(url: str) -> Any:  # noqa: ANN401 - parsed JSON
        if url == urls[section]:
            raise HTTPError(url, 500, "Server Error", Message(), None)
        return fetch(url)

    plans = poll({"rows": [{"format": "pep621", "term": "name", "path": "name"}]}, before, failing)
    expected = [f"Schema watcher could not run {section}" if s == section else t for s, t in SECTION_TITLES.items()]
    assert [plan["title"][: len(title)] for plan, title in zip(plans, expected, strict=True)] == expected
    failed = plans[list(SECTION_TITLES).index(section)]
    assert failed == {
        "repo": "simonvanlierde/codemeta-drift",
        "title": f"Schema watcher could not run {section}",
        "body": "HTTPError: HTTP Error 500: Server Error",
    }


def test_a_describe_label_pin_without_a_commit_line_fails_only_the_hash_check():
    """The version check reads the label's base release; only the hash check needs a ref GitHub resolves."""
    before, fetch = _sources(f"tag v0.3.0-11-g90ad62e\nsha256 {'0' * 64} local.json a.json\n", ["4.0"])
    assert [plan["title"] for plan in poll({"rows": []}, before, fetch)] == [
        "Update mapping pin to v0.4.0",
        "Schema watcher could not run pin hashes",
    ]
    assert poll({"rows": []}, before, fetch)[1]["body"] == (
        "ValueError: MAPPING_SOURCE tag v0.3.0-11-g90ad62e is a git describe label and needs a commit line"
    )


@pytest.mark.parametrize("ref", ["90ad62e", "main", "v0.4.0-rc1"])
def test_a_pin_that_is_not_a_release_or_describe_label_is_a_could_not_run_draft(ref: str):
    before, fetch = _sources(f"tag {ref}\n", ["4.0"])
    assert poll({"rows": []}, before, fetch) == [
        {
            "repo": "simonvanlierde/codemeta-drift",
            "title": "Schema watcher could not run pin version",
            "body": f"ValueError: expected a stable release tag or its git describe label, got {ref!r}",
        }
    ]


def test_main_writes_the_drafts_and_exits_1_when_a_section_could_not_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    plans = [
        {"repo": "o/r", "title": "Review CodeMeta tag 99.0", "body": "b"},
        {"repo": "o/r", "title": "Schema watcher could not run Zenodo importer", "body": "HTTPError: 500"},
    ]
    monkeypatch.setattr(runner, "poll", lambda *_: plans)
    out = tmp_path / "drafts.json"
    root = Path(__file__).resolve().parents[1]
    monkeypatch.setattr("sys.argv", ["poll", "--root", str(root), "--out", str(out)])
    with pytest.raises(SystemExit) as caught:
        runner.main()
    assert caught.value.code == 1
    assert json.loads(out.read_text()) == plans


def test_main_publishes_no_could_not_run_draft_and_prints_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    """A could-not-run draft goes to the job log and the artifact; the failure issue is the workflow's notify job."""
    plans = [
        {"repo": "o/r", "title": "Review CodeMeta tag 99.0", "body": "b"},
        {"repo": "o/r", "title": "Schema watcher could not run Zenodo importer", "body": "HTTPError: 500"},
    ]
    monkeypatch.setattr(runner, "poll", lambda *_: plans)
    monkeypatch.setattr(runner.time, "sleep", lambda _: None)
    created = []

    def run(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if command[:3] == ["gh", "issue", "create"]:
            created.append(command[command.index("--title") + 1])
        return subprocess.CompletedProcess(command, 0, stdout="[[]]")

    monkeypatch.setattr(runner.subprocess, "run", run)
    out = tmp_path / "drafts.json"
    root = Path(__file__).resolve().parents[1]
    monkeypatch.setattr("sys.argv", ["poll", "--root", str(root), "--out", str(out), "--publish"])
    with pytest.raises(SystemExit) as caught:
        runner.main()
    assert caught.value.code == 1
    assert created == ["Review CodeMeta tag 99.0"]
    assert json.loads(out.read_text()) == plans
    assert capsys.readouterr().err == "Schema watcher could not run Zenodo importer: HTTPError: 500\n"


@pytest.mark.parametrize(
    ("first", "retried"),
    [
        (HTTPError("https://example.org/x", 500, "Internal Server Error", Message(), None), True),
        (URLError("timed out"), True),
        (TimeoutError("read timed out"), True),
        (RemoteDisconnected("Remote end closed connection without response"), True),
        (ConnectionResetError("reset by peer"), True),
        (IncompleteRead(b"{"), True),
        (HTTPError("https://example.org/x", 404, "Not Found", Message(), None), False),
        (HTTPError("https://example.org/x", 403, "Forbidden", Message(), None), False),
    ],
)
def test_fetch_json_retries_a_transient_failure_once(
    monkeypatch: pytest.MonkeyPatch, first: Exception, *, retried: bool
):
    calls, sleeps = [], []

    def urlopen(url: str, *, timeout: int) -> io.BytesIO:
        calls.append((url, timeout))
        if len(calls) == 1:
            raise first
        return io.BytesIO(b"{}")

    monkeypatch.setattr(runner, "urlopen", urlopen)
    monkeypatch.setattr(runner.time, "sleep", sleeps.append)
    if retried:
        assert fetch_json("https://example.org/x") == {}
        assert (calls, sleeps) == ([("https://example.org/x", 30)] * 2, [runner.RETRY_SECONDS])
    else:
        with pytest.raises(HTTPError):
            fetch_json("https://example.org/x")
        assert (len(calls), sleeps) == (1, [])
    if isinstance(first, HTTPError):
        first.close()


def test_fetch_json_raises_when_the_retry_fails_too(monkeypatch: pytest.MonkeyPatch):
    def urlopen(_url: str, *, timeout: int) -> io.BytesIO:  # noqa: ARG001 - urlopen's signature
        msg = "down"
        raise URLError(msg)

    monkeypatch.setattr(runner, "urlopen", urlopen)
    monkeypatch.setattr(runner.time, "sleep", lambda _: None)
    with pytest.raises(URLError, match="down"):
        fetch_json("https://example.org/x")
