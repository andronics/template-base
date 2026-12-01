"""pr-title.yml's hidden-type job (decision 0009, section 6).

release-please hides build, ci, test and chore, so a template change under one of them is never released.
The job's script runs here as the runner runs it, against a fake API on localhost. None of this is
rendered: it is this repository's own workflow.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/pr-title.yml"
HIDDEN = ["build", "ci", "test", "chore"]
RELEASED = ["feat", "fix", "docs", "refactor", "perf", "revert"]
DELIVERED = ["template/AGENTS.md.jinja", "copier.yml", "includes/layer.jinja"]
OTHER = [
    ".github/workflows/pr-title.yml", "tests/test_pr_title.py", "README.md", "CHANGELOG.md",
    "docs/template/notes.md", "docs/copier.yml", "template-notes.md", "includes.md", "copier.yml.bak",
]  # fmt: skip
PULL = "/repos/owner/repo/pulls/7"


def workflow() -> dict[Any, Any]:
    return yaml.safe_load(WORKFLOW.read_text())  # type: ignore[no-any-return]


def step() -> dict[str, Any]:
    (only,) = workflow()["jobs"]["hidden-type"]["steps"]
    return only  # type: ignore[no-any-return]


class Api:
    """The two endpoints the job reads: the PR, and its files in pages of 100."""

    def __init__(self) -> None:
        self.files: list[dict[str, str]] = []
        self.reported: int | None = None  # the PR's changed_files; None: as many as `files`
        self.broken: dict[str, tuple[int, str]] = {}  # "pull" or "files" -> (status, body)
        self.requests: list[str] = []
        self.url = ""

    def changed(self, *names: str) -> None:
        self.files = [{"filename": name, "status": "modified"} for name in names]

    def answer(self, target: str) -> tuple[int, str]:
        url = urlsplit(target)
        if url.path == PULL:
            reported = len(self.files) if self.reported is None else self.reported
            return self.broken.get("pull", (200, json.dumps({"changed_files": reported})))
        if url.path == f"{PULL}/files":
            query = parse_qs(url.query)
            size, page = int(query["per_page"][0]), int(query["page"][0])
            return self.broken.get("files", (200, json.dumps(self.files[(page - 1) * size : page * size])))
        return 404, "{}"


@pytest.fixture
def api() -> Iterator[Api]:
    fake = Api()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            fake.requests.append(self.path)
            status, body = fake.answer(self.path)
            if self.headers["Authorization"] != "Bearer the-token":
                status, body = 401, "{}"
            self.send_response(status)
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    fake.url = f"http://127.0.0.1:{server.server_port}"
    yield fake
    server.shutdown()
    server.server_close()
    thread.join()


def run(api: Api, title: str) -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": os.environ["PATH"],
        "GITHUB_API_URL": api.url,
        "GITHUB_REPOSITORY": "owner/repo",
        "GH_TOKEN": "the-token",
        "PR_TITLE": title,
        "PR_NUMBER": "7",
    }
    command = [sys.executable, "-c", step()["run"]]
    return subprocess.run(command, check=False, capture_output=True, text=True, env=env, timeout=60)


def passes(api: Api, title: str) -> None:
    result = run(api, title)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "::error::" not in result.stdout


def fails(api: Api, title: str, why: str) -> str:
    result = run(api, title)
    assert result.returncode == 1, result.stdout + result.stderr
    assert not result.stderr, result.stderr  # a refusal the job words itself, not a crash
    assert why in result.stdout.splitlines()[-1] and result.stdout.splitlines()[-1].startswith("::error::")
    return result.stdout


@pytest.mark.parametrize("form", ["{}: x", "{}(deps): x", "{}!: x", "{}(deps)!: x"])
@pytest.mark.parametrize("kind", HIDDEN)
def test_a_hidden_type_on_a_delivered_path_fails(api: Api, kind: str, form: str) -> None:
    api.changed("README.md", "template/AGENTS.md.jinja")
    assert "delivered: 'template/AGENTS.md.jinja'" in fails(api, form.format(kind), f"'{kind}:' releases nothing")


@pytest.mark.parametrize("path", DELIVERED)
def test_every_delivered_path_counts(api: Api, path: str) -> None:
    api.changed(path)
    fails(api, "ci: x", "releases nothing")


@pytest.mark.parametrize(("old", "new"), [("template/a.md", "docs/a.md"), ("docs/a.md", "template/a.md")])
def test_a_rename_counts_under_both_names(api: Api, old: str, new: str) -> None:
    api.files = [{"filename": new, "previous_filename": old, "status": "renamed"}]
    assert "delivered: 'template/a.md'" in fails(api, "chore: x", "releases nothing")


@pytest.mark.parametrize("kind", HIDDEN)
def test_a_hidden_type_on_other_paths_passes(api: Api, kind: str) -> None:
    api.changed(*OTHER)
    passes(api, f"{kind}(deps): x")


@pytest.mark.parametrize("form", ["{}: x", "{}(ci)!: x"])
@pytest.mark.parametrize("kind", RELEASED)
def test_a_released_type_on_delivered_paths_passes(api: Api, kind: str, form: str) -> None:
    api.changed(*DELIVERED)
    passes(api, form.format(kind))


@pytest.mark.parametrize("count", [100, 150, 200])
def test_every_page_is_read(api: Api, count: int) -> None:
    api.changed(*(f"docs/{n}.md" for n in range(count)))
    passes(api, "ci: x")
    assert api.requests[-1] == f"{PULL}/files?per_page=100&page={count // 100 + 1}"
    api.files[-1] = {"filename": "template/last.md", "status": "added"}
    fails(api, "ci: x", "releases nothing")


UNREADABLE = {
    "the PR is refused": ("pull", 403, "{}"),
    "the PR has no file count": ("pull", 200, "{}"),
    "the list is a server error": ("files", 500, "[]"),
    "the list isn't JSON": ("files", 200, "<html>"),
    "the list isn't a list": ("files", 200, "{}"),
    "an entry has no name": ("files", 200, '[{"status": "modified"}]'),
}


@pytest.mark.parametrize("title", ["ci: x", "feat: x"])
@pytest.mark.parametrize("case", UNREADABLE)
def test_an_unreadable_list_fails(api: Api, case: str, title: str) -> None:
    api.changed("README.md")
    endpoint, status, body = UNREADABLE[case]
    api.broken[endpoint] = (status, body)
    fails(api, title, "Can't read the PR's file list")


def test_an_unreachable_api_fails() -> None:
    down = Api()
    down.url = "http://127.0.0.1:1"
    fails(down, "ci: x", "Can't read the PR's file list")


@pytest.mark.parametrize("title", ["ci: x", "feat: x"])
@pytest.mark.parametrize(("listed", "reported"), [(0, 1), (2, 3), (100, 101), (3000, 3001)])
def test_a_short_list_fails(api: Api, listed: int, reported: int, title: str) -> None:
    api.changed(*(f"docs/{n}.md" for n in range(listed)))
    api.reported = reported
    fails(api, title, f"holds {listed} of the PR's {reported} files")


def test_a_file_name_cannot_write_a_workflow_command(api: Api) -> None:
    api.changed("template/a\n::notice::forged")
    out = fails(api, "ci: x", "releases nothing")
    assert [line for line in out.splitlines() if line.startswith("::")] == [out.splitlines()[-1]]


def test_the_job_is_inline_read_only_and_reruns_on_a_new_title() -> None:
    flow = workflow()
    assert "edited" in flow[True]["pull_request"]["types"]  # PyYAML reads the `on:` key as True
    assert flow["permissions"] == {"pull-requests": "read"}
    job = flow["jobs"]["hidden-type"]
    assert set(job) == {"runs-on", "steps"}, "no `if`, no permissions of its own, no continue-on-error"
    assert "uses" not in step() and "${{" not in step()["run"]
    assert step()["env"] == {
        "GH_TOKEN": "${{ github.token }}",
        "PR_TITLE": "${{ github.event.pull_request.title }}",
        "PR_NUMBER": "${{ github.event.pull_request.number }}",
    }
