"""scripts/ci-timing.py, the timing summary in `ci` (decision 0009, section 5), against a fake jobs
API: the table, the 70% warning on both sides, every page, and every way it can fail, each exiting 0."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from stacking import ROOT

SCRIPT = ROOT / "template/scripts/ci-timing.py"
T0 = "2026-12-01T10:00:00Z"


def at(seconds: int) -> str:
    return f"2026-12-01T{10 + seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}Z"


def job(name: str, ran: int, queued: int = 5, conclusion: str = "success", steps: list | None = None) -> dict:
    """A completed job, queued at T0, started `queued` seconds later and running `ran` seconds."""
    return {"name": name, "status": "completed", "conclusion": conclusion, "created_at": T0,
            "started_at": at(queued), "completed_at": at(queued + ran),
            "steps": steps if steps is not None else [
                {"name": "Set up job", "started_at": at(queued), "completed_at": at(queued + 1)},
                {"name": f"{name} work", "started_at": at(queued + 1), "completed_at": at(queued + ran)}]}  # fmt: skip


class Api:
    """What the fake server answers: the jobs, a page size, or a forced status or body."""

    def __init__(self) -> None:
        self.jobs: list[dict] = []
        self.per_page = 100
        self.status = 200
        self.body: bytes | None = None
        self.requests: list[str] = []
        self.auth: list[str | None] = []


@pytest.fixture
def api() -> Iterator[tuple[Api, str]]:
    state = Api()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - http.server's name
            state.requests.append(self.path)
            state.auth.append(self.headers.get("Authorization"))
            url = urlparse(self.path)
            page = int(parse_qs(url.query).get("page", ["1"])[0])
            size = min(state.per_page, int(parse_qs(url.query).get("per_page", ["30"])[0]))
            body = state.body
            if body is None:
                chunk = state.jobs[(page - 1) * size : page * size]
                body = json.dumps({"total_count": len(state.jobs), "jobs": chunk}).encode()
            self.send_response(state.status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield state, f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def run(url: str, tmp_path: Path, **env: str) -> tuple[subprocess.CompletedProcess[str], str]:
    summary = tmp_path / "summary.md"
    base = {"PATH": "/usr/bin:/bin", "GH_TOKEN": "t0ken", "GITHUB_API_URL": url, "GITHUB_REPOSITORY": "o/r",
            "GITHUB_RUN_ID": "42", "GITHUB_RUN_ATTEMPT": "2", "GITHUB_STEP_SUMMARY": str(summary)}  # fmt: skip
    result = subprocess.run([sys.executable, "-I", str(SCRIPT)], capture_output=True, text=True,
                            env={**base, **env}, timeout=60)  # fmt: skip
    assert result.returncode == 0, result.stdout + result.stderr
    return result, summary.read_text() if summary.exists() else ""


def test_the_table(api: tuple[Api, str], tmp_path: Path) -> None:
    state, url = api
    state.jobs = [job("Secret scan", 30, queued=4), job("Checks", 125, conclusion="failure"),
                  {"name": "ci", "status": "in_progress", "created_at": T0, "started_at": at(200)}]  # fmt: skip
    result, summary = run(url, tmp_path)
    assert state.requests == ["/repos/o/r/actions/runs/42/attempts/2/jobs?per_page=100&page=1"]
    assert state.auth == ["Bearer t0ken"]
    assert "| Job | Result | Queued | Ran | Of limit | Slowest step |" in summary
    assert "| Secret scan | success | 4s | 30s | 3% | Secret scan work (29s) |" in summary
    assert "| Checks | failure | 5s | 2m 05s | 14% | Checks work (2m 04s) |" in summary
    assert "| ci |" not in summary  # still running: not a completed job
    assert "limit 15 minutes" in summary
    assert "Wall time, first job queued to last job finished: 2m 10s" in summary
    assert "::warning::" not in result.stdout


@pytest.mark.parametrize(("limit", "ran", "warned"), [
    ("15", 629, False), ("15", 630, True),  # 70% of 15 minutes is 630 seconds
    ("", 630, True), ("10", 419, False), ("10", 420, True),  # unset is 15
    ("30", 1259, False), ("30", 1260, True),
])  # fmt: skip
def test_warns_at_70_percent(api: tuple[Api, str], tmp_path: Path, limit: str, ran: int, warned: bool) -> None:
    state, url = api
    state.jobs = [job("Test (3.13)", ran)]
    result, summary = run(url, tmp_path, CI_TIMEOUT_MINUTES=limit)
    assert ("::warning::Test (3.13) ran" in result.stdout) == warned, result.stdout
    assert "| Test (3.13) | success |" in summary


def test_reads_every_page(api: tuple[Api, str], tmp_path: Path) -> None:
    state, url = api
    state.jobs = [job(f"job {i}", 10) for i in range(230)]
    _, summary = run(url, tmp_path)
    assert [r.rsplit("page=", 1)[1] for r in state.requests] == ["1", "2", "3"]
    assert all(f"| job {i} | success |" in summary for i in range(230))


def test_a_short_page_ends_it(api: tuple[Api, str], tmp_path: Path) -> None:
    """A server that pages smaller than asked: the total, not the page size, says when to stop."""
    state, url = api
    state.per_page = 30
    state.jobs = [job(f"job {i}", 10) for i in range(65)]
    _, summary = run(url, tmp_path)
    assert len(state.requests) == 3 and "| job 64 |" in summary


@pytest.mark.parametrize(("status", "body"), [(500, b"{}"), (404, b'{"message": "Not Found"}'), (200, b"not json"),
                                              (200, b'{"jobs": 3}'), (200, b"{}")])  # fmt: skip
def test_an_unreadable_api_is_a_notice(api: tuple[Api, str], tmp_path: Path, status: int, body: bytes) -> None:
    state, url = api
    state.status, state.body = status, body
    result, summary = run(url, tmp_path)
    assert result.stdout.count("::notice::") == 1 and "couldn't read this run's jobs" in result.stdout
    assert summary == ""


def test_an_unreachable_api_is_a_notice(tmp_path: Path) -> None:
    result, summary = run("http://127.0.0.1:9", tmp_path)
    assert result.stdout.count("::notice::") == 1 and summary == ""


def test_missing_inputs_are_a_notice(tmp_path: Path) -> None:
    result = subprocess.run([sys.executable, "-I", str(SCRIPT)], capture_output=True, text=True,
                            env={"PATH": "/usr/bin:/bin"}, timeout=60)  # fmt: skip
    assert result.returncode == 0 and result.stdout.count("::notice::") == 1, result.stdout + result.stderr


def test_missing_data(api: tuple[Api, str], tmp_path: Path) -> None:
    """A job with no completed time, no start, no steps or a malformed time: no row, or dashes, never a crash."""
    state, url = api
    state.jobs = [
        {"name": "queued", "status": "queued", "created_at": T0},
        {"name": "no end", "status": "completed", "conclusion": "cancelled", "created_at": T0, "started_at": at(3)},
        {"name": "skipped", "status": "completed", "conclusion": "skipped", "created_at": T0,
         "started_at": None, "completed_at": at(1), "steps": []},
        {"name": "bad | time", "status": "completed", "conclusion": None, "created_at": "yesterday",
         "started_at": at(2), "completed_at": at(9), "steps": [{"name": "x"}, "junk"]},
        "not a job",
    ]  # fmt: skip
    result, summary = run(url, tmp_path)
    assert "| queued |" not in summary
    assert "| no end | cancelled | 3s | - | - | - |" in summary
    assert "| skipped | skipped | - | - | - | - |" in summary
    assert "| bad \\| time | ? | - | 7s | 1% | - |" in summary
    assert "::warning::" not in result.stdout


def test_no_completed_job(api: tuple[Api, str], tmp_path: Path) -> None:
    _, url = api
    _, summary = run(url, tmp_path)
    assert "(no completed job)" in summary and "finished: -" in summary


@pytest.mark.parametrize("limit", ["abc", "0", "-3", "nan"])
def test_a_bad_limit_falls_back_to_15(api: tuple[Api, str], tmp_path: Path, limit: str) -> None:
    state, url = api
    state.jobs = [job("slow", 630)]
    result, summary = run(url, tmp_path, CI_TIMEOUT_MINUTES=limit)
    assert "limit 15 minutes" in summary and "::warning::slow ran 10m 30s, 70%" in result.stdout


def test_no_summary_file_prints_the_table(api: tuple[Api, str], tmp_path: Path) -> None:
    state, url = api
    state.jobs = [job("Checks", 30)]
    result, _ = run(url, tmp_path, GITHUB_STEP_SUMMARY="")
    assert "::notice::couldn't write the run summary" in result.stdout and "| Checks | success |" in result.stdout
    result, _ = run(url, tmp_path, GITHUB_STEP_SUMMARY=str(tmp_path / "missing-dir/summary.md"))
    assert "| Checks | success |" in result.stdout
