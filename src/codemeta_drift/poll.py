"""Poll public schema sources; publish deduplicated issue drafts only with an explicit flag."""

import argparse
import base64
import hashlib
import json
import re
import subprocess
import sys
import time
from collections.abc import Callable
from functools import cache
from http.client import HTTPException, HTTPMessage
from pathlib import Path
from typing import IO, Any
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

from codemeta_drift.checks import code_span
from codemeta_drift.conformance import SCHEMA_FILES
from codemeta_drift.export import curated_tags, latest_tag, tag_key
from codemeta_drift.watcher import DESCRIBE_LABEL, pin_plans, pin_ref, schema_changes, schema_plans

API = "https://api.github.com/repos/"
SCHEMA_URLS = {
    "pep621": "https://json.schemastore.org/pyproject.json",
    "npm": "https://json.schemastore.org/package.json",
    "cargo": "https://json.schemastore.org/cargo.json",
}
RELEASED_SCHEMAS = {
    "cff-1.2.0": ("citation-file-format/citation-file-format", "schema.json"),
    "composer": ("composer/composer", "res/composer-schema.json"),
}
"""Schemas read at their repository's latest release: the repo and the schema's path in it."""


class HTTPSOnlyRedirects(HTTPRedirectHandler):
    """Follow a redirect only to HTTPS, refusing before the plain request goes out."""

    def redirect_request(
        self, req: Request, fp: IO[bytes], code: int, msg: str, headers: HTTPMessage, newurl: str
    ) -> Request | None:
        """Refuse a non-HTTPS target, else redirect as urllib does."""
        if not newurl.startswith("https://"):
            error = "schema and API sources must use HTTPS, also after a redirect"
            raise ValueError(error)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


urlopen = build_opener(HTTPSOnlyRedirects()).open
RETRY_SECONDS = 10


def fetch_json(url: str) -> Any:  # noqa: ANN401
    """Read a public HTTPS document with a timeout; never attach credentials.

    A server error, network error or timeout is retried once after RETRY_SECONDS; a 4xx is not.
    """
    if not url.startswith("https://"):
        msg = "schema and API sources must use HTTPS"
        raise ValueError(msg)
    try:
        with urlopen(url, timeout=30) as response:
            return json.load(response)
    except HTTPError as err:
        if err.code < 500:
            raise
        err.close()
    # URLError and TimeoutError are OSErrors; a dropped connection after the request raises an HTTPException or
    # ConnectionResetError unwrapped.
    except (OSError, HTTPException):
        pass
    time.sleep(RETRY_SECONDS)
    with urlopen(url, timeout=30) as response:
        return json.load(response)


def stale_pin_hashes(source: str, tag: str, fetch: Callable[[str], Any]) -> list[dict[str, str]]:
    """Draft one citesync issue per `sha256 <hex> <local> <path>` line that is malformed, stale or missing at tag."""
    plans = []
    for line in source.splitlines():
        if not line.startswith("sha256 "):
            continue
        if len(fields := line.split()) != 4:
            # A draft, not an exception: one bad line must not stop the rest of the weekly poll.
            plans.append(
                {
                    "repo": "simonvanlierde/citesync",
                    "title": f"Malformed MAPPING_SOURCE line in citesync: {' '.join(fields)}",
                    "body": f"{code_span(line)} is not `sha256 <hex> <local> <path>`, so its pin was not checked. "
                    "Fix the line.",
                }
            )
            continue
        _, digest, local, path = fields
        try:
            published = fetch(
                API + f"simonvanlierde/codemeta-drift/contents/{quote(path, safe='/')}?ref={quote(tag, safe='')}"
            )
        except HTTPError as err:
            if err.code != 404:
                raise
            err.close()
            # citesync can pin a file from main before a release ships it.
            plans.append(
                {
                    "repo": "simonvanlierde/citesync",
                    "title": f"Pinned {local} is not in codemeta-drift {tag}",
                    "body": f"MAPPING_SOURCE pins {code_span(local)} from {code_span(path)}, but codemeta-drift {tag} "
                    "has no such file. Pin a release that ships it.",
                }
            )
            continue
        # For a file over 1 MB the contents API sends encoding "none" and no content; an empty file is base64 "".
        if published.get("encoding") == "none":
            plans.append(
                {
                    "repo": "simonvanlierde/citesync",
                    "title": f"Pinned {local} could not be checked at {tag}",
                    "body": f"The contents API sent no content for {code_span(path)} at {tag}, as it does for a file "
                    f"over 1 MB, so the pin of {code_span(local)} was not checked. Compare its hash by hand.",
                }
            )
            continue
        current = hashlib.sha256(base64.b64decode(published["content"])).hexdigest()
        if current != digest:
            plans.append(
                {
                    "repo": "simonvanlierde/citesync",
                    "title": f"Update mapping pin hash for {local} at {tag}",
                    "body": f"The sha256 of {code_span(local)} in MAPPING_SOURCE is {code_span(digest)}, but "
                    f"{code_span(path)} at {tag} hashes to {code_span(current)}. Re-vendor the file and fix that line.",
                }
            )
    return plans


COULD_NOT_RUN = "Schema watcher could not run "
type Section = Callable[[dict[str, Any], dict[str, Any], Callable[[str], Any]], list[dict[str, str]]]


def schema_section(
    mapping: dict[str, Any], before: dict[str, Any], fetch: Callable[[str], Any]
) -> list[dict[str, str]]:
    """Draft one issue for the mapped paths the current schemas break and their new unmapped fields."""
    after = {fmt: fetch(url) for fmt, url in SCHEMA_URLS.items()}
    for fmt, (repo, path) in RELEASED_SCHEMAS.items():
        tag = fetch(API + repo + "/releases/latest")["tag_name"]
        after[fmt] = fetch(f"https://raw.githubusercontent.com/{repo}/{quote(tag, safe='')}/{path}")
    after["zenodo"] = before["zenodo"]
    return schema_plans(schema_changes(mapping["rows"], before, after))


def pin_source(fetch: Callable[[str], Any]) -> str:
    """The text of citesync's MAPPING_SOURCE."""
    pin = fetch(API + "simonvanlierde/citesync/contents/src/citesync/MAPPING_SOURCE")
    # The contents endpoint returns base64 so every source still uses the same JSON fetch contract.
    return base64.b64decode(pin["content"]).decode("utf-8")


def pin_version_section(_mapping: object, _before: object, fetch: Callable[[str], Any]) -> list[dict[str, str]]:
    """Draft a citesync issue when its pin is behind the latest codemeta-drift release."""
    tag, _ = pin_ref(pin_source(fetch))
    return pin_plans(tag, fetch(API + "simonvanlierde/codemeta-drift/releases/latest")["tag_name"])


def pin_hash_section(_mapping: object, _before: object, fetch: Callable[[str], Any]) -> list[dict[str, str]]:
    """Check the pinned hashes at the commit line when there is one, else at the tag."""
    source = pin_source(fetch)
    tag, commit = pin_ref(source)
    # A describe-label tag is no ref in codemeta-drift; the commit line names what was vendored.
    if commit is None and DESCRIBE_LABEL.search(tag):
        msg = f"MAPPING_SOURCE tag {tag} is a git describe label and needs a commit line"
        raise ValueError(msg)
    return stale_pin_hashes(source, commit or tag, fetch)


def zenodo_section(_mapping: object, before: dict[str, Any], fetch: Callable[[str], Any]) -> list[dict[str, str]]:
    """Draft a review for each changed Zenodo importer source file."""
    # Zenodo has no current public JSON Schema: source changes need a fresh manual path review.
    plans = []
    zenodo_source = before["zenodo"]["x-source"]
    for path, digest in sorted(zenodo_source["files"].items()):
        try:
            current_sha = fetch(API + zenodo_source["repo"] + "/contents/" + path)["sha"]
        except HTTPError as err:
            if err.code != 404:
                raise
            err.close()
            current_sha = "missing"
        if current_sha != digest:
            plans.append(
                {
                    "repo": "simonvanlierde/codemeta-drift",
                    "title": f"Review Zenodo importer {path} {current_sha}",
                    "body": f"{code_span(path)} changed from blob {code_span(digest)} to {code_span(current_sha)}. "
                    "Review the Zenodo structural subset before refreshing its source hashes. "
                    "A source change does not automatically change the mapping.",
                }
            )
    return plans


def codemeta_tag_section(_mapping: object, _before: object, fetch: Callable[[str], Any]) -> list[dict[str, str]]:
    """Draft a review when the newest numeric CodeMeta tag has no curated export."""
    tags = [tag["name"] for tag in fetch(API + "codemeta/codemeta/tags?per_page=100")]
    stable = [tag for tag in tags if re.fullmatch(r"v?[0-9]+(?:\.[0-9]+){1,2}", tag)]
    if not stable:
        return []
    name = max(stable, key=lambda tag: tag_key(tag.removeprefix("v")))
    if name in curated_tags():
        return []
    return [
        {
            "repo": "simonvanlierde/codemeta-drift",
            "title": f"Review CodeMeta tag {name}",
            "body": f"CodeMeta tag `{name}` has no curated export. Review its terms and crosswalks.",
        }
    ]


SECTIONS: dict[str, Section] = {
    "schemas": schema_section,
    "pin version": pin_version_section,
    "pin hashes": pin_hash_section,
    "Zenodo importer": zenodo_section,
    "CodeMeta tags": codemeta_tag_section,
}


def poll(
    mapping: dict[str, Any], before: dict[str, Any], fetch: Callable[[str], Any] = fetch_json
) -> list[dict[str, str]]:
    """Build drafts from current public schemas, release tags, and citesync's pin.

    Each section runs on its own: one that raises becomes a "Schema watcher could not run <section>" draft
    for codemeta-drift, and the other sections' drafts are kept. `main` never publishes that draft.
    """
    # Both pin sections read MAPPING_SOURCE; a failed fetch is not cached, so each section reports it.
    fetch = cache(fetch)
    plans = []
    for name, section in SECTIONS.items():
        try:
            plans += section(mapping, before, fetch)
        except Exception as err:  # noqa: BLE001 - one source's failure must not drop the other sections' drafts
            if isinstance(err, HTTPError):
                err.close()
            plans.append(
                {
                    "repo": "simonvanlierde/codemeta-drift",
                    "title": COULD_NOT_RUN + name,
                    "body": f"{type(err).__name__}: {err}",
                }
            )
    return plans


def publish(
    plans: list[dict[str, str]], titles: Callable[[str], set[str]], create: Callable[[dict[str, str]], None]
) -> None:
    """Fetch all issue titles before publishing, including closed ones; callers serialize runs."""
    existing = {repo: titles(repo) for repo in sorted({plan["repo"] for plan in plans})}
    for plan in plans:
        if plan["title"] not in existing[plan["repo"]]:
            create(plan)
            existing[plan["repo"]].add(plan["title"])


def main() -> None:
    """Poll using the tracked snapshots and export, writing drafts or explicitly publishing them."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(), help="codemeta-drift checkout")
    parser.add_argument("--out", type=Path, required=True, help="JSON draft artifact")
    parser.add_argument("--publish", action="store_true", help="open missing issues using gh's credentials")
    args = parser.parse_args()

    mapping = json.loads((args.root / f"examples/mapping-{latest_tag()}.json").read_text("utf-8"))
    before = {fmt: json.loads((args.root / "schemas" / name).read_text("utf-8")) for fmt, name in SCHEMA_FILES.items()}
    plans = poll(mapping, before)
    args.out.write_text(json.dumps(plans, indent=2) + "\n", encoding="utf-8")
    # A could-not-run draft goes to the job log, not an issue: the workflow's failure issue already reports the
    # red run, and a filed title would suppress the next, different error for that section.
    failed = [plan for plan in plans if plan["title"].startswith(COULD_NOT_RUN)]
    for plan in failed:
        sys.stderr.write(f"{plan['title']}: {plan['body']}\n")
    if args.publish:
        # Only stdout is captured: gh's reason for a refusal must reach the job log, which
        # CalledProcessError does not print.
        subprocess.run(["gh", "api", "rate_limit"], check=True, stdout=subprocess.DEVNULL, timeout=30)  # noqa: S607

        def titles(repo: str) -> set[str]:
            output = subprocess.run(  # noqa: S603 - fixed gh operation, no shell
                ["gh", "api", "--paginate", "--slurp", f"repos/{repo}/issues?state=all&per_page=100"],  # noqa: S607
                check=True,
                stdout=subprocess.PIPE,
                text=True,
                timeout=30,
            ).stdout
            return {issue["title"] for page in json.loads(output) for issue in page}

        def create(plan: dict[str, str]) -> None:
            time.sleep(1)
            subprocess.run(  # noqa: S603 - fixed gh operation, no shell
                [  # noqa: S607 - fixed gh operation, no shell
                    "gh",
                    "issue",
                    "create",
                    "--repo",
                    plan["repo"],
                    "--title",
                    plan["title"],
                    "--body",
                    plan["body"],
                ],
                check=True,
                timeout=30,
            )

        publish([plan for plan in plans if plan not in failed], titles, create)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
