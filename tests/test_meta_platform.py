"""meta/platform, the platform centre's module for `meta` (the brain's design record 0019).

No network: a fake `gh` on PATH answers from the recorded fixtures in tests/fixtures/meta_platform/,
and a small fake core runs each verb the way record 0019 §3 says the real one will.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "meta/platform"
FIXTURES = ROOT / "tests/fixtures/meta_platform"
NOW = "2026-11-04T05:00:00Z"  # the fixtures were recorded at 04:14
# Built here, never stored in a fixture: the secret fixture holds a placeholder the fake gh fills in.
TOKEN = "ghp_" + "Zx9" * 12
STATES = {"ok", "warn", "fail", "unknown"}

FAKE_GH = """\
import json, os, sys
with open(os.environ["FAKE_GH_LOG"], "a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
if os.environ.get("FAKE_GH_FAIL"):
    print("error connecting to api.github.com (auth " + os.environ["FAKE_GH_TOKEN"] + ")", file=sys.stderr)
    sys.exit(1)
if sys.argv[2] != "graphql":  # REST: answer the path (the last argument) from the REST fixture
    with open(os.environ["FAKE_GH_REST"]) as fixture:
        answer = json.load(fixture).get(sys.argv[-1], {"status": 404})
    if answer["status"] != 200:
        print(f"gh: Refused (HTTP {answer['status']})", file=sys.stderr)
        sys.exit(1)
    body = [answer["body"]] if "--slurp" in sys.argv else answer["body"]
    sys.stdout.write(json.dumps(body))
    sys.exit(0)
with open(os.environ["FAKE_GH_FIXTURE"]) as body:
    sys.stdout.write(body.read().replace("@@TOKEN@@", os.environ["FAKE_GH_TOKEN"]))
"""

# Every verb with arguments the fixtures can answer.
CALLS = [
    ["status"],
    ["list", "templates"],
    ["list", "updates"],
    ["list", "releases"],
    ["show", "template-base"],
    ["show", "go"],
    ["releases"],
    ["releases", "--since", "2026-11-01"],
]


@pytest.fixture
def gh(tmp_path: Path) -> dict[str, str]:
    """A fake `gh` first on PATH; returns the environment that points it at a fixture."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "gh"
    fake.write_text(f"#!{sys.executable}\n{FAKE_GH}")
    fake.chmod(0o755)
    return {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "FAKE_GH_LOG": str(tmp_path / "gh.log"),
        "FAKE_GH_FIXTURE": str(FIXTURES / "ok.json"),
        "FAKE_GH_TOKEN": TOKEN,
        "META_PLATFORM_NOW": NOW,
        "TZ": "UTC",
        "META_CACHE_DIR": str(tmp_path / "cache"),
    }


def manifest() -> dict:
    run = subprocess.run([str(MODULE), "--meta-manifest"], capture_output=True, text=True, check=True)
    return json.loads(run.stdout)


def core(verb: str, args: list[str], env: dict[str, str], as_json: bool = False) -> subprocess.CompletedProcess[str]:
    """Run one verb as record 0019 §3's core does: its environment, `--json` passed on, stdin closed."""
    argv = [str(MODULE), verb, *args, *(["--json"] if as_json else [])]
    full = {k: v for k, v in os.environ.items() if not k.startswith(("META", "NO_COLOR"))}
    full.update(env)
    full.update({"META": "1", "META_CENTRE": "platform", "META_VERB": verb, "META_TIMEOUT": "20"})
    if as_json:
        full["META_JSON"] = "1"
    Path(full["META_CACHE_DIR"]).mkdir(mode=0o700, exist_ok=True)
    return subprocess.run(
        argv, check=False, env=full, capture_output=True, text=True, timeout=30, preexec_fn=lambda: os.close(0)
    )


def check_plain(run: subprocess.CompletedProcess[str]) -> None:
    for line in run.stdout.splitlines():
        assert len(line) <= 100, line
        assert "\033" not in line, "colour without a terminal"
    for line in run.stderr.splitlines():
        assert line.startswith("meta platform: "), line


# ---------------------------------------------------------------- the manifest


def test_module_is_an_executable_outside_template() -> None:
    assert MODULE.is_file()
    assert stat.S_IMODE(MODULE.stat().st_mode) == 0o755
    assert MODULE.read_text().startswith("#!/usr/bin/env python3\n")
    assert not (ROOT / "template/meta").exists()


def test_manifest_follows_record_0019() -> None:
    m = manifest()
    assert m["meta"] == 1
    assert m["centre"] == "platform"
    assert m["owner"] == "platform-coordinator"
    assert isinstance(m["summary"], str) and m["summary"]
    assert isinstance(m["results"], list) and all(isinstance(r, int) for r in m["results"])
    assert m["results"] == [1, 5]
    assert set(m["verbs"]) == {"status", "list", "show", "releases", "runners", "durations"}
    for name, verb in m["verbs"].items():
        assert isinstance(verb["summary"], str) and verb["summary"], name
        assert isinstance(verb["cache"], int) and not isinstance(verb["cache"], bool), name
        assert 60 <= verb["cache"] <= 900, name
        assert 1 <= verb.get("timeout", 20) <= 60, name
        assert verb.get("writes", False) is False, name
        assert not verb.get("interactive", False), name
        complete = verb.get("complete")
        if isinstance(complete, str):
            assert complete.split()[0] in m["verbs"], name
        else:
            assert complete is None or isinstance(complete, list), name
    assert m["verbs"]["list"]["complete"] == ["templates", "updates", "releases"]


# ---------------------------------------------------------------- every verb through the fake core


@pytest.mark.parametrize("call", CALLS, ids=" ".join)
def test_verb_plain(call: list[str], gh: dict[str, str]) -> None:
    run = core(call[0], call[1:], gh)
    assert run.returncode == 0, run.stderr
    check_plain(run)


@pytest.mark.parametrize("call", CALLS, ids=" ".join)
def test_verb_json_is_one_value(call: list[str], gh: dict[str, str]) -> None:
    run = core(call[0], call[1:], gh, as_json=True)
    assert run.returncode == 0, run.stderr
    data = json.loads(run.stdout)  # exactly one value: trailing text fails to parse
    if call[0] == "status":
        assert set(data) == {"summary", "state", "checks"}
        assert data["state"] in STATES
        for check in data["checks"]:
            assert {"name", "state", "detail"} <= set(check) <= {"name", "state", "detail", "since"}
            assert check["state"] in STATES
    elif call[0] in ("list", "releases"):
        assert isinstance(data, list)
        assert all(isinstance(row, dict) and "name" in row for row in data)
        if call[0] == "list":
            assert [row["name"] for row in data] == sorted(row["name"] for row in data)
    else:
        assert isinstance(data, dict) and data["name"].startswith("template-")


def test_status_all_ok(gh: dict[str, str]) -> None:
    run = core("status", [], gh)
    assert run.returncode == 0
    first, *checks = run.stdout.splitlines()
    assert first.startswith("ok ") and "platform:" in first
    assert len(checks) == 8  # seven templates and the repos behind
    assert "release 1.0.3 open" in run.stdout


def test_lists(gh: dict[str, str]) -> None:
    names = core("list", ["templates"], gh).stdout.split()
    assert names == sorted(
        f"template-{t}" for t in ("base", "obsidian", "python", "typescript", "container", "actors", "go")
    )
    assert core("list", ["updates"], gh).stdout.split() == ["andronics/example-project#150"]
    assert core("list", ["releases"], gh).stdout.split() == ["andronics/template-go#31"]


def test_show_gives_key_value_lines(gh: dict[str, str]) -> None:
    lines = core("show", ["go"], gh).stdout.splitlines()
    head = dict(line.split(": ", 1) for line in lines[: lines.index("")])
    assert head["name"] == "template-go"
    assert head["latest release"] == "v1.0.2"
    assert head["ci on main"].startswith("passing")
    assert head["release pr"] == "#31"
    assert head["release version"] == "1.0.3"


def test_releases_newest_first(gh: dict[str, str]) -> None:
    rows = json.loads(core("releases", ["--since", "2026-11-01"], gh, as_json=True).stdout)
    published = [row["published"] for row in rows]
    assert published and published == sorted(published, reverse=True)
    assert all(p >= "2026-11-01" for p in published)


def test_help(gh: dict[str, str]) -> None:
    for argv in (["--help"], ["status", "--help"]):
        run = subprocess.run([str(MODULE), *argv], check=False, capture_output=True, text=True)
        assert run.returncode == 0
        assert all(verb in run.stdout for verb in ("status", "list", "show", "releases", "runners", "durations"))


def test_reads_only_through_one_graphql_query(gh: dict[str, str]) -> None:
    for call in CALLS:
        core(call[0], call[1:], gh)
    calls = [json.loads(line) for line in Path(gh["FAKE_GH_LOG"]).read_text().splitlines()]
    assert calls
    for argv in calls:
        assert argv[:2] == ["api", "graphql"]
        query = next(a for a in argv if a.startswith("query="))
        assert "mutation" not in query


# ---------------------------------------------------------------- planted defects


def test_failing_ci_fails_status(gh: dict[str, str]) -> None:
    gh["FAKE_GH_FIXTURE"] = str(FIXTURES / "failing.json")
    run = core("status", [], gh, as_json=True)
    assert run.returncode == 1
    data = json.loads(run.stdout)
    assert data["state"] == "fail"
    failed = [c for c in data["checks"] if c["state"] == "fail"]
    assert [c["name"] for c in failed] == ["template-python"]
    assert "since" in failed[0]
    plain = core("status", [], gh)
    assert plain.returncode == 1
    assert plain.stdout.startswith("fail ")


def test_repos_long_behind_warn(gh: dict[str, str]) -> None:
    gh["FAKE_GH_FIXTURE"] = str(FIXTURES / "behind.json")
    run = core("status", [], gh, as_json=True)
    assert run.returncode == 1
    updates = next(c for c in json.loads(run.stdout)["checks"] if c["name"] == "updates")
    assert updates["state"] == "warn"
    assert "example-project" in updates["detail"]


@pytest.mark.parametrize("call", [c for c in CALLS if c != ["list", "templates"]], ids=" ".join)
def test_gh_failing_exits_4(call: list[str], gh: dict[str, str]) -> None:
    gh["FAKE_GH_FAIL"] = "1"
    for as_json in (False, True):
        run = core(call[0], call[1:], gh, as_json=as_json)
        assert run.returncode == 4, run.stderr
        assert run.stdout == ""
        assert run.stderr.startswith("meta platform: ")
        assert TOKEN not in run.stderr


def test_gh_missing_exits_4(gh: dict[str, str], tmp_path: Path) -> None:
    no_gh = tmp_path / "no-gh"  # python3 for the shebang, and no gh
    no_gh.mkdir()
    (no_gh / "python3").symlink_to(sys.executable)
    gh["PATH"] = str(no_gh)
    run = core("status", [], gh)
    assert run.returncode == 4
    assert "gh" in run.stderr


@pytest.mark.parametrize(
    ("args", "code"),
    [
        (["show", "nosuch"], 5),
        (["list", "nosuch"], 2),
        (["list"], 2),
        (["shwo", "base"], 2),
        (["status", "extra"], 2),
        (["status", "--bogus"], 2),
        (["releases", "--since", "last tuesday"], 2),
        (["releases", "--since"], 2),
    ],
    ids=lambda v: " ".join(v) if isinstance(v, list) else str(v),
)
def test_usage_and_not_found(args: list[str], code: int, gh: dict[str, str]) -> None:
    run = core(args[0], args[1:], gh)
    assert run.returncode == code
    assert run.stdout == ""
    check_plain(run)


def test_no_verb_is_usage() -> None:
    assert subprocess.run([str(MODULE)], check=False, capture_output=True, text=True).returncode == 2


def test_token_never_reaches_output(gh: dict[str, str]) -> None:
    gh["FAKE_GH_FIXTURE"] = str(FIXTURES / "secret.json")
    seen = ""
    for call in CALLS:
        for as_json in (False, True):
            run = core(call[0], call[1:], gh, as_json=as_json)
            assert run.returncode in (0, 1), run.stderr
            seen += run.stdout + run.stderr
    assert TOKEN not in seen
    assert TOKEN[:12] not in seen
    assert "[redacted]" in seen  # the planted token was there to find


# ---------------------------------------------------------------- record 0009: runners and durations
#
# A REST fixture built here, with invented owners and repositories: each path gh is asked for maps to
# {"status", "body"}; a path it holds no answer for is a 404, as gh reports one. Each test copies it and
# plants the defect it checks.

USER, ORG = "andronics", "example-org"
CONFIG = {
    "owners": [USER, ORG],
    "releases": {
        "base": {
            "workflows": {
                "base-ci.yml": ["Checks", "Secret scan", "Workflow lint", "ci"],
                "pr-title.yml": ["conventional-commit"],
            }
        }
    },
}
HOSTED = {"labels": ["ubuntu-latest"], "runner_name": "GitHub Actions 7", "runner_group_name": "GitHub Actions"}
SELF = {"labels": ["example-runner"], "runner_name": "example-runner-1", "runner_group_name": "Default"}


def ok(body: object) -> dict:
    return {"status": 200, "body": body}


def repo(full: str, visibility: str, archived: bool = False) -> dict:
    return {"full_name": full, "visibility": visibility, "private": visibility != "public", "archived": archived}


def job(name: str, conclusion: str, start: str, mins: float, on: dict) -> dict:
    begin = datetime.fromisoformat(start)
    end = begin + timedelta(minutes=mins)
    return {"name": name, "conclusion": conclusion, "started_at": start, "completed_at": end.isoformat(), **on}


def runs_path(full: str, workflow: str) -> str:
    return f"repos/{full}/actions/workflows/{workflow}/runs?status=completed&per_page=100&page=1"


def jobs_path(full: str, run_id: int) -> str:
    return f"repos/{full}/actions/runs/{run_id}/jobs?filter=all&per_page=100"


def rest_fixture() -> dict:
    project, tool, site, app = f"{USER}/example-project", f"{USER}/example-tool", f"{ORG}/org-site", f"{ORG}/org-app"
    fx = {
        "user": ok({"login": USER}),
        f"users/{USER}": ok({"type": "User"}),
        f"users/{ORG}": ok({"type": "Organization"}),
        "user/repos?affiliation=owner&per_page=100": ok(
            [repo(project, "private"), repo(tool, "public"), repo(f"{USER}/example-old", "public", archived=True)]
        ),
        f"orgs/{ORG}/repos?type=all&per_page=100": ok([repo(site, "public"), repo(app, "private")]),
        f"orgs/{ORG}/actions/runner-groups?per_page=100": ok(
            {
                "total_count": 2,
                "runner_groups": [
                    {"id": 1, "name": "Default", "allows_public_repositories": False},
                    {"id": 2, "name": "Open", "allows_public_repositories": True},
                ],
            }
        ),
        f"orgs/{ORG}/actions/runner-groups/2/runners?per_page=1": ok({"total_count": 0, "runners": []}),
        # The archived repository has a runner, and no answer here: reading it would make it unknown.
        **{
            f"repos/{full}/actions/runners?per_page=100": ok({"total_count": n, "runners": []})
            for full, n in ((project, 1), (tool, 0), (site, 0), (app, 0))
        },
        # durations: three projects (org-app has no answers file)
        **{f"repos/{full}/contents/.copier-answers.base.yml": ok({}) for full in (project, tool, site)},
        f"repos/{project}/actions/variables?per_page=30": ok(
            {"variables": [{"name": "CI_RUNNER", "value": "example-runner"}]}
        ),
        f"repos/{tool}/actions/variables?per_page=30": ok(
            {"variables": [{"name": "CI_TIMEOUT_MINUTES", "value": "30"}]}
        ),
        f"repos/{site}/actions/variables?per_page=30": ok({"variables": []}),
        f"orgs/{ORG}/actions/variables?per_page=30": ok({"variables": []}),
        # example-project: private, moving to its self-hosted runner, limit 15
        runs_path(project, "base-ci.yml"): ok(
            {
                "workflow_runs": [
                    {"id": 101, "created_at": "2026-11-01T10:00:00Z"},
                    {"id": 102, "created_at": "2026-10-20T10:00:00Z"},
                    {"id": 103, "created_at": "2026-09-01T10:00:00Z"},
                ]
            }
        ),
        jobs_path(project, 101): ok(
            {
                "jobs": [
                    job("Checks", "success", "2026-11-01T10:01:00+00:00", 12, SELF),
                    job("Secret scan", "success", "2026-11-01T10:01:00+00:00", 1, SELF),
                    job("Workflow lint", "success", "2026-11-01T10:01:00+00:00", 2, HOSTED),
                    job("ci", "success", "2026-11-01T10:20:00+00:00", 0.2, SELF),
                ]
            }
        ),
        jobs_path(project, 102): ok(
            {
                "jobs": [
                    job("Checks", "cancelled", "2026-10-20T10:01:00+00:00", 3, SELF),
                    job("ci", "cancelled", "2026-10-20T10:01:00+00:00", 340, SELF),
                    # queued with no runner and cancelled a day later: it never ran, so it hit no limit
                    job(
                        "Workflow lint", "cancelled", "2026-10-20T10:01:00+00:00", 1440, {"labels": ["example-runner"]}
                    ),
                ]
            }
        ),
        jobs_path(project, 103): ok({"jobs": [job("Workflow lint", "success", "2026-09-01T10:01:00+00:00", 4, SELF)]}),
        runs_path(project, "pr-title.yml"): {"status": 403},
        # example-tool: public, so hosted; CI_TIMEOUT_MINUTES raises its limit to 30
        runs_path(tool, "base-ci.yml"): ok({"workflow_runs": [{"id": 201, "created_at": "2026-11-02T10:00:00Z"}]}),
        jobs_path(tool, 201): ok(
            {
                "jobs": [
                    job(name, "failure" if name == "ci" else "success", "2026-11-02T10:01:00+00:00", mins, HOSTED)
                    for name, mins in (("Checks", 12), ("Secret scan", 1), ("Workflow lint", 1), ("ci", 0.1))
                ]
            }
        ),
        runs_path(tool, "pr-title.yml"): ok({"workflow_runs": [{"id": 202, "created_at": "2026-11-03T10:00:00Z"}]}),
        jobs_path(tool, 202): ok(
            {"jobs": [job("conventional-commit", "timed_out", "2026-11-03T10:00:00+00:00", 30, HOSTED)]}
        ),
        # org-site: the jobs of its one recent run can't be read, and it has no PR title workflow
        runs_path(site, "base-ci.yml"): ok({"workflow_runs": [{"id": 301, "created_at": "2026-11-03T10:00:00Z"}]}),
        jobs_path(site, 301): {"status": 403},
    }
    return fx


@pytest.fixture
def rest(gh: dict[str, str], tmp_path: Path):
    """The fake gh with the REST fixture and a configuration; returns a function that rewrites either."""
    gh["FAKE_GH_REST"] = str(tmp_path / "rest.json")
    gh["META_PLATFORM_CONFIG"] = str(tmp_path / "platform.json")

    def write(fixture: dict | None = None, config: object = CONFIG) -> dict[str, str]:
        Path(gh["FAKE_GH_REST"]).write_text(json.dumps(rest_fixture() if fixture is None else fixture))
        if config is None:
            Path(gh["META_PLATFORM_CONFIG"]).unlink(missing_ok=True)
        else:
            Path(gh["META_PLATFORM_CONFIG"]).write_text(config if isinstance(config, str) else json.dumps(config))
        return gh

    write()
    return write


def by_name(run: subprocess.CompletedProcess[str], key: str = "checks") -> dict[str, dict]:
    return {row["name"]: row for row in json.loads(run.stdout)[key]}


def gets_only(gh: dict[str, str]) -> None:
    for argv in (json.loads(line) for line in Path(gh["FAKE_GH_LOG"]).read_text().splitlines()):
        assert argv[:3] == ["api", "--method", "GET"], argv
        assert not {"-f", "-F", "--field", "--raw-field", "--input"} & set(argv), argv


def test_runners_all_well(rest) -> None:
    gh = rest()
    run = core("runners", [], gh, as_json=True)
    assert run.returncode == 0, run.stderr
    checks = by_name(run)
    assert set(checks) == {
        USER,
        ORG,
        f"{USER}/example-project",
        f"{USER}/example-tool",
        f"{ORG}/org-site",
        f"{ORG}/org-app",
    }
    assert all(c["state"] == "ok" for c in checks.values())
    assert checks[f"{USER}/example-project"]["runners"] == 1  # private with a runner is allowed
    assert f"{USER}/example-old" not in checks  # archived
    plain = core("runners", [], gh)
    assert plain.returncode == 0
    assert plain.stdout.startswith("ok ") and "no public repository has a runner" in plain.stdout
    check_plain(plain)
    gets_only(gh)


def test_runners_owner_of_the_templates_always_swept(rest) -> None:
    gh = rest(config={"owners": [ORG]})
    assert USER in by_name(core("runners", [], gh, as_json=True))


def test_runners_public_repo_with_runner_fails(rest) -> None:
    fx = rest_fixture()
    fx[f"repos/{USER}/example-tool/actions/runners?per_page=100"] = ok({"total_count": 2, "runners": []})
    gh = rest(fx)
    run = core("runners", [], gh, as_json=True)
    assert run.returncode == 1
    data = json.loads(run.stdout)
    assert data["state"] == "fail"
    assert by_name(run)[f"{USER}/example-tool"]["state"] == "fail"
    assert core("runners", [], gh).stdout.startswith("fail ")


def test_runners_org_group_open_to_public_repos_fails_each_public_repo(rest) -> None:
    fx = rest_fixture()
    fx[f"orgs/{ORG}/actions/runner-groups/2/runners?per_page=1"] = ok({"total_count": 3, "runners": []})
    run = core("runners", [], rest(fx), as_json=True)
    assert run.returncode == 1
    checks = by_name(run)
    assert checks[ORG]["state"] == "fail"
    assert checks[f"{ORG}/org-site"]["state"] == "fail"
    assert checks[f"{ORG}/org-app"]["state"] == "ok"  # private
    assert checks[f"{USER}/example-tool"]["state"] == "ok"  # another owner


@pytest.mark.parametrize(
    ("path", "unknown"),
    [
        (f"repos/{USER}/example-tool/actions/runners?per_page=100", [f"{USER}/example-tool"]),
        (f"repos/{ORG}/org-app/actions/runners?per_page=100", [f"{ORG}/org-app"]),
        (f"orgs/{ORG}/actions/runner-groups?per_page=100", [ORG, f"{ORG}/org-site"]),
        (f"orgs/{ORG}/actions/runner-groups/2/runners?per_page=1", [ORG, f"{ORG}/org-site"]),
        (f"orgs/{ORG}/repos?type=all&per_page=100", [ORG]),
        (f"users/{ORG}", [ORG]),
    ],
    ids=["repo runners", "private repo runners", "runner groups", "group runners", "org repos", "owner"],
)
def test_runners_unreadable_is_unknown_never_a_pass(path: str, unknown: list[str], rest) -> None:
    fx = rest_fixture()
    fx[path] = {"status": 403}
    run = core("runners", [], rest(fx), as_json=True)
    assert run.returncode == 1, run.stderr
    data = json.loads(run.stdout)
    assert data["state"] == "unknown"
    assert sorted(n for n, c in by_name(run).items() if c["state"] != "ok") == sorted(unknown)


@pytest.mark.parametrize(
    "config",
    [None, {}, {"owners": []}, "not json", {"owners": ["not a name!"]}],
    ids=["missing", "no owners key", "empty owners", "not json", "bad owner"],
)
def test_runners_missing_or_empty_config_is_unknown(config: object, rest) -> None:
    run = core("runners", [], rest(config=config), as_json=True)
    assert run.returncode == 1
    data = json.loads(run.stdout)
    assert data["state"] == "unknown"
    assert by_name(run)["configuration"]["state"] == "unknown"


def test_durations_names_what_record_0009_names(rest) -> None:
    gh = rest()
    run = core("durations", ["base"], gh, as_json=True)
    assert run.returncode == 1, run.stderr
    data = json.loads(run.stdout)
    assert data["state"] == "warn"
    jobs = by_name(run, "jobs")
    project, tool, site = f"{USER}/example-project", f"{USER}/example-tool", f"{ORG}/org-site"
    states = {name: row["state"] for name, row in jobs.items()}
    assert states == {
        # private, moving to its runner: 12m of 15 is past 70%; a 340-minute cancel hit the old limit
        f"{project} base-ci.yml Checks": "near-limit",
        f"{project} base-ci.yml Secret scan": "ok",
        f"{project} base-ci.yml Workflow lint": "unmeasured",
        f"{project} base-ci.yml ci": "hit-limit",
        f"{project} pr-title.yml conventional-commit": "unknown",
        # public, so hosted; CI_TIMEOUT_MINUTES=30 makes 12m fine
        f"{tool} base-ci.yml Checks": "ok",
        f"{tool} base-ci.yml Secret scan": "ok",
        f"{tool} base-ci.yml Workflow lint": "ok",
        f"{tool} base-ci.yml ci": "ok",
        f"{tool} pr-title.yml conventional-commit": "hit-limit",
        # a recent run's jobs unreadable; no PR title workflow at all
        f"{site} base-ci.yml Checks": "unknown",
        f"{site} base-ci.yml Secret scan": "unknown",
        f"{site} base-ci.yml Workflow lint": "unknown",
        f"{site} base-ci.yml ci": "unknown",
        f"{site} pr-title.yml conventional-commit": "absent",
    }
    near = jobs[f"{project} base-ci.yml Checks"]
    assert near["limit_minutes"] == 15 and near["runner"] == "self-hosted example-runner" and near["longest_s"] == 720
    # The hosted 2m run doesn't measure it on its new runner; the old self-hosted one is given, with its date.
    lint = jobs[f"{project} base-ci.yml Workflow lint"]
    assert lint["longest_s"] is None
    assert lint["hit_limit"] == [] and lint["never_ran"] == 1
    assert "1 queued run never got a runner" in lint["detail"]
    assert lint["latest_longest"] == {"seconds": 240.0, "runner": "example-runner-1", "at": "2026-09-01T10:01:00+00:00"}
    assert "at least 340m 00s (cancelled)" in jobs[f"{project} base-ci.yml ci"]["detail"]
    assert jobs[f"{tool} base-ci.yml Checks"]["limit_minutes"] == 30
    assert jobs[f"{tool} base-ci.yml Checks"]["runner"] == "hosted ubuntu-latest"
    assert jobs[f"{tool} pr-title.yml conventional-commit"]["hit_limit"][0]["conclusion"] == "timed_out"
    plain = core("durations", ["template-base"], gh)
    assert plain.returncode == 1
    check_plain(plain)
    assert (
        "near-limit" in plain.stdout
        and "unmeasured" in plain.stdout
        and "example-project  base-ci.yml / Secret scan" not in plain.stdout
    )
    gets_only(gh)


def test_durations_short_cancel_is_left_out(rest) -> None:
    jobs = by_name(core("durations", ["base"], rest(), as_json=True), "jobs")
    # example-project's Checks was also cancelled after 3 minutes (a superseded push): not a limit hit
    assert jobs[f"{USER}/example-project base-ci.yml Checks"]["hit_limit"] == []


def test_durations_unreadable_variables_make_the_runner_unknown(rest) -> None:
    fx = rest_fixture()
    fx[f"repos/{USER}/example-project/actions/variables?per_page=30"] = {"status": 403}
    jobs = by_name(core("durations", ["base"], rest(fx), as_json=True), "jobs")
    row = jobs[f"{USER}/example-project base-ci.yml Secret scan"]
    assert row["state"] == "unknown" and "CI_RUNNER not readable" in row["detail"]


def test_durations_org_variable_reaches_selected_repos(rest) -> None:
    fx = rest_fixture()
    fx[f"orgs/{ORG}/actions/variables?per_page=30"] = ok(
        {"variables": [{"name": "CI_TIMEOUT_MINUTES", "value": "45", "visibility": "selected"}]}
    )
    fx[f"orgs/{ORG}/actions/variables/CI_TIMEOUT_MINUTES/repositories?per_page=100"] = ok(
        {"repositories": [{"full_name": f"{ORG}/org-site"}]}
    )
    fx[f"repos/{ORG}/org-site/actions/runs/301/jobs?filter=all&per_page=100"] = ok(
        {"jobs": [job("Checks", "success", "2026-11-03T10:01:00+00:00", 20, HOSTED)]}
    )
    row = by_name(core("durations", ["base"], rest(fx), as_json=True), "jobs")[f"{ORG}/org-site base-ci.yml Checks"]
    assert row["limit_minutes"] == 45 and row["state"] == "ok"


def test_durations_bad_timeout_variable_is_unknown(rest) -> None:
    fx = rest_fixture()
    fx[f"repos/{USER}/example-tool/actions/variables?per_page=30"] = ok(
        {"variables": [{"name": "CI_TIMEOUT_MINUTES", "value": "soon"}]}
    )
    row = by_name(core("durations", ["base"], rest(fx), as_json=True), "jobs")[f"{USER}/example-tool base-ci.yml ci"]
    assert row["state"] == "unknown" and "not a number" in row["detail"]


def test_durations_unreadable_answers_file_is_unknown(rest) -> None:
    fx = rest_fixture()
    fx[f"repos/{ORG}/org-app/contents/.copier-answers.base.yml"] = {"status": 403}
    run = core("durations", ["base"], rest(fx), as_json=True)
    assert run.returncode == 1
    assert by_name(run)[f"{ORG}/org-app"]["state"] == "unknown"


def test_durations_all_well_exits_0(rest) -> None:
    fx = {k: v for k, v in rest_fixture().items() if "contents/" not in k}  # no projects at all
    run = core("durations", ["base"], rest(fx), as_json=True)
    assert run.returncode == 0, run.stdout
    assert json.loads(run.stdout)["jobs"] == []


@pytest.mark.parametrize(
    "config",
    [None, {"owners": [USER]}, {"owners": [USER], "releases": {"base": {"workflows": {"x": ["a"]}}}}],
    ids=["missing", "no release", "bad workflow"],
)
def test_durations_without_config_is_unknown(config: object, rest) -> None:
    run = core("durations", ["base"], rest(config=config), as_json=True)
    assert run.returncode == 1
    assert json.loads(run.stdout)["state"] == "unknown"


@pytest.mark.parametrize(
    ("args", "code"),
    [(["durations"], 2), (["durations", "nosuch"], 5), (["durations", "base", "extra"], 2), (["runners", "x"], 2)],
    ids=lambda v: " ".join(v) if isinstance(v, list) else str(v),
)
def test_new_verbs_usage(args: list[str], code: int, rest) -> None:
    run = core(args[0], args[1:], rest())
    assert run.returncode == code
    assert run.stdout == ""


@pytest.mark.parametrize("verb", [["runners"], ["durations", "base"]], ids=" ".join)
def test_new_verbs_gh_down_exits_4(verb: list[str], rest) -> None:
    gh = rest()
    gh["FAKE_GH_FAIL"] = "1"
    run = core(verb[0], verb[1:], gh, as_json=True)
    assert run.returncode == 4
    assert run.stdout == "" and TOKEN not in run.stderr
