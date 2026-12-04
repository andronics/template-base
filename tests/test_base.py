"""Render template-base with a stub stack overlay, and with each real overlay, and check the results.

    uv run pytest                 # every test
    uv run pytest -m docker       # also the secret scan through Docker

Each render is a project as `copier copy` of base and then one stack overlay (and any feature
overlay) would create it, and it must pass its own Definition of done (`sh scripts/checks.sh`) unchanged.
The real overlays are sibling checkouts (../template-<name> or $TEMPLATE_<NAME>), skipped when missing.
"""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

import pytest
import yaml
from conftest import BASE, STUB
from stacking import ROOT, checks, commit, copy, project_env, sh, sibling, stage


def test_base_names_no_overlay() -> None:
    """Base never names an overlay: no stack, language or kind switch anywhere (decision 0001).
    This replaces project-template's tests/test_layers.py."""
    names = re.compile(r"\b(obsidian|typescript|python|vault|brain|layers?)\b|language ==|kind ==|\blanguage\b")
    files = [ROOT / "copier.yml", *(p for p in (ROOT / "template").rglob("*") if p.is_file())]
    # setup-uv's own folder name for its Pythons on a hosted runner, which base pins on CI_RUNNER (0009).
    tool_path = "${{ runner.temp }}/uv-python-dir"
    hits = [f"{p.relative_to(ROOT)}:{n}: {line.strip()}" for p in files
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
            if names.search(line.replace(tool_path, "")) and "specific language governing" not in line]  # fmt: skip
    assert hits == []


def test_base_asks_only_identity_questions() -> None:
    questions = {k for k, v in yaml.safe_load((ROOT / "copier.yml").read_text()).items()
                 if not k.startswith("_") and v.get("when") is not False and v.get("ask") is not False}  # fmt: skip
    assert questions == {"project_name", "description", "github_owner", "owner_is_org", "code_owners", "copyright_holder",
                         "license", "dependabot_automerge", "personal_data_guard"}  # fmt: skip


def test_checks_pass(project: Path) -> None:
    result = checks(project)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines() == ["00-base OK", "20-stub OK"]


def test_any_unicode_description_gives_valid_toml(base_src: Path, tmp_path: Path) -> None:
    """`tojson` escapes 💡 as a surrogate pair, which TOML rejects; the description must read back exactly."""
    description = 'Ideas 💡 in 漢字, with a "quote" and a back\\slash'
    dst = tmp_path / "demo"
    copy(base_src, dst, {**BASE, "description": description})
    copy(STUB, dst, {})
    commit(dst)
    validate = subprocess.run([sys.executable, "scripts/repo-metadata.py", "--validate"], cwd=dst,
                              capture_output=True, text=True)  # fmt: skip
    assert validate.returncode == 0, validate.stdout + validate.stderr
    assert tomllib.loads((dst / ".github/repository.toml").read_text(encoding="utf-8"))["description"] == description
    result = checks(dst)
    assert result.returncode == 0, result.stdout + result.stderr


def test_answers_files(project: Path) -> None:
    assert (project / ".copier-answers.base.yml").is_file()
    assert (project / ".copier-answers.stack-stub.yml").is_file()
    assert not (project / ".copier-answers.yml").exists()
    base = yaml.safe_load((project / ".copier-answers.base.yml").read_text())
    assert base["_commit"] == "v1.0.0" and base["project_name"] == "demo"


def test_no_unrendered_jinja(project: Path) -> None:
    leftovers = []
    for path in project.rglob("*"):
        if ".git" in path.parts or not path.is_file():
            continue
        if re.search(r"\[\[|\[%|\.jinja$", path.name) or re.search(r"\[\[ |\[% ", path.read_text(errors="ignore")):
            leftovers.append(str(path))
    assert not leftovers


HEADROOM = 0.75  # the skeleton may use at most 75% of each budget, leaving room for the project


def budget(project: Path) -> dict[tuple[str, ...], int]:
    spec = importlib.util.spec_from_file_location("base_contract", project / "scripts/base-contract.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.BUDGET  # type: ignore[no-any-return]


def test_always_loaded_files_leave_headroom(project: Path) -> None:
    over = {}
    for names, limit in budget(project).items():
        size = sum(len((project / n).read_text()) for n in names if (project / n).is_file())
        if size > limit * HEADROOM:
            over[names] = (size, int(limit * HEADROOM))
    assert not over, f"skeleton uses too much of the context budget (chars, allowed): {over}"


def test_template_problems_are_reported(project: Path) -> None:
    """A project that finds a template bug reports it to the template that owns the file."""
    agents = (project / "AGENTS.md").read_text()
    assert "`_src_path` in its `.copier-answers.*.yml`" in agents
    assert "gh issue list -R <owner/repo> --state all" in agents
    assert "Template problem found?" in (project / ".github/pull_request_template.md").read_text()


AGENT_RULES = [  # decision 0010, one phrase per point, and How to work rules 1 and 2 word for word
    "## Briefing another agent", "The brief stands alone: it has none of this session.",
    "Name each principle, standard or decision in full", "Separate decided from open",
    "use its issues, never a PR", "the user owns the repo? File it, give the link. If not, draft it for their yes.",
    "Say an agent filed it, as a request, not approval", "in a public repo, nothing private",
    "7. Review your own change once", "always security and data loss", "known limits",
    "a third round needs the user's yes", "Stop and say so.", "Others' reviews aren't limited.",
    "4. Choose what can be undone and say so.", "when the answer is the user's and changes what follows, or can't be undone",
    "or bypass a permission denial, hook or rule; if one seems wrong, say so.",
    "1. Changing a convention is the user's call: propose it, don't apply it.",
    "gets a design record where `.agents/stack.md` says: **stop for approval**.",
]  # fmt: skip


def test_agent_rules(project: Path) -> None:
    """Briefing, acting through issues, review loops and choosing reach every project (decision 0010)."""
    agents = (project / "AGENTS.md").read_text()
    assert [rule for rule in AGENT_RULES if rule not in agents] == []
    assert "Asking the user something?" not in agents


def test_edit_hook_advice_files_issues(project: Path) -> None:
    """The boundary hook's advice agrees with AGENTS.md: not every issue is drafted (decision 0010)."""
    denied = edit_hook(project, str(Path.home() / "elsewhere/repo/file.txt"))
    assert denied.returncode == 2
    assert "file it if the user owns the repository, else draft it for the user to confirm" in denied.stderr
    assert "search first, then draft it" not in denied.stderr


def test_agents_point_at_the_stack(project: Path) -> None:
    assert "@.agents/stack.md" in (project / "CLAUDE.md").read_text()
    assert "@./.agents/stack.md" in (project / "GEMINI.md").read_text()
    assert ".agents/stack.md" in (project / ".cursor/rules/project.mdc").read_text()
    assert ".agents/stack.md" in (project / "AGENTS.md").read_text()
    assert "Every other `gh` command is allowed." in (project / "AGENTS.md").read_text()


def test_ci_has_one_required_check(project: Path) -> None:
    """`ci` gathers every job, the stack's included: the one required check (decision 0001)."""
    jobs = yaml.safe_load((project / ".github/workflows/base-ci.yml").read_text())["jobs"]
    assert jobs["stack"]["uses"] == "./.github/workflows/stack-ci.yml"
    assert jobs["ci"]["name"] == "ci" and jobs["ci"]["if"] == "always()"
    assert set(jobs["ci"]["needs"]) == set(jobs) - {"ci", "metadata"}
    assert "sh scripts/checks.sh" in json.dumps(jobs["checks"])


GUARD = "${{ github.event.repository.private && vars.CI_RUNNER || 'ubuntu-latest' }}"
# Decision 0009: the jobs that may run self-hosted, by rendered file; template-update.yml's stay hosted.
GUARDED = {"base-ci.yml": {"secrets", "personal-data", "checks", "workflows", "ci", "metadata"},
           "pr-title.yml": {"conventional-commit"}, "base-dependabot-automerge.yml": {"automerge"}}  # fmt: skip
HOSTED = {"template-update.yml": {"plan", "update"}}


def test_public_repositories_stay_hosted(base_src: Path, tmp_path: Path) -> None:
    """Every base job reads CI_RUNNER only through the guard, so a public repository never runs
    on a self-hosted runner; the template update holds an App key and never leaves the hosted runner."""
    copy(base_src, tmp_path, {**BASE, "personal_data_guard": True, "dependabot_automerge": "patch"})
    workflows = tmp_path / ".github/workflows"
    assert {p.name for p in workflows.glob("*.yml")} == set(GUARDED) | set(HOSTED)
    for name, jobs in {**GUARDED, **HOSTED}.items():
        parsed = yaml.safe_load((workflows / name).read_text())["jobs"]
        runners = {job: spec["runs-on"] for job, spec in parsed.items() if "uses" not in spec}
        assert runners == dict.fromkeys(jobs, GUARD if name in GUARDED else "ubuntu-latest"), name
    reads = [line for p in workflows.glob("*.yml") for line in p.read_text().splitlines() if "vars.CI_RUNNER" in line]
    assert len(reads) == 8 and all(line.strip() == f"runs-on: {GUARD}" for line in reads), reads
    header = (workflows / "base-ci.yml").read_text().split("\nname:")[0]
    assert "CI_RUNNER" in header and "public repository always runs hosted" in header


LIMIT = "${{ fromJSON(vars.CI_TIMEOUT_MINUTES || '15') }}"
# Decision 0009, section 4: the scheduled template update never runs on a pull request: fixed limits.
FIXED = {"template-update.yml": {"plan": 5, "update": 30}}


def test_every_job_has_a_time_limit(base_src: Path, tmp_path: Path) -> None:
    """Every rendered base job with runs-on carries timeout-minutes: the variable form in every job that
    runs on a pull request (GUARDED), a fitted literal with a comment in the scheduled ones."""
    copy(base_src, tmp_path, {**BASE, "personal_data_guard": True, "dependabot_automerge": "patch"})
    workflows = tmp_path / ".github/workflows"
    for name, jobs in GUARDED.items():
        parsed = yaml.safe_load((workflows / name).read_text())["jobs"]
        limits = {job: spec.get("timeout-minutes") for job, spec in parsed.items() if "uses" not in spec}
        assert limits == dict.fromkeys(jobs, LIMIT), name
    for name, limits in FIXED.items():
        text = (workflows / name).read_text()
        parsed = yaml.safe_load(text)["jobs"]
        assert {job: spec.get("timeout-minutes") for job, spec in parsed.items()} == limits, name
        for minutes in limits.values():
            assert re.search(rf"\n    # [^\n]+\n(    #[^\n]*\n)*    timeout-minutes: {minutes}\n", text), name
    reads = [line.strip() for p in workflows.glob("*.yml") for line in p.read_text().splitlines()
             if "vars.CI_TIMEOUT_MINUTES" in line]  # fmt: skip
    # Eight job limits, and the timing step's input: nothing else reads the variable.
    assert sorted(reads) == sorted([f"timeout-minutes: {LIMIT}"] * 8 + ["CI_TIMEOUT_MINUTES: ${{ vars.CI_TIMEOUT_MINUTES || '15' }}"])
    header = (workflows / "base-ci.yml").read_text().split("\nname:")[0]
    assert "CI_TIMEOUT_MINUTES" in header and "15 when unset" in header


def ci_steps(project: Path) -> tuple[dict, list[dict]]:
    ci = yaml.safe_load((project / ".github/workflows/base-ci.yml").read_text())["jobs"]["ci"]
    return ci, ci["steps"]


def test_ci_reports_timings_without_deciding(project: Path) -> None:
    """Decision 0009, section 5: a sparse checkout of the script and the timing step, both allowed to fail
    with 2-minute limits, before the step that alone decides `ci`; job-level actions: read."""
    ci, steps = ci_steps(project)
    assert ci["permissions"] == {"contents": "read", "actions": "read"}
    fetch, timing, decide = steps
    assert decide["name"] == "Every job passed" and "continue-on-error" not in decide
    for step in (fetch, timing):
        assert step["continue-on-error"] is True and step["timeout-minutes"] == 2, step
    assert fetch["uses"].startswith("actions/checkout@")
    assert fetch["with"] == {"sparse-checkout": "scripts/ci-timing.py", "sparse-checkout-cone-mode": False,
                             "persist-credentials": False}  # fmt: skip
    assert timing["env"] == {"GH_TOKEN": "${{ github.token }}",
                             "CI_TIMEOUT_MINUTES": "${{ vars.CI_TIMEOUT_MINUTES || '15' }}"}  # fmt: skip
    assert (project / "scripts/ci-timing.py").is_file()


@pytest.mark.parametrize("missing", ["script", "python3"])
def test_ci_timing_step_without_its_script_or_python(project: Path, tmp_path: Path, missing: str) -> None:
    """No script (a failed checkout) or no python3 on PATH: one notice, exit 0."""
    _, steps = ci_steps(project)
    work = tmp_path / "w"
    (work / "scripts").mkdir(parents=True)
    if missing == "python3":
        shutil.copy(project / "scripts/ci-timing.py", work / "scripts")
    bare = tmp_path / "bin"
    bare.mkdir()
    for tool in ("sh", "echo", "["):
        if found := shutil.which(tool):
            (bare / tool).symlink_to(found)
    path = str(bare) if missing == "python3" else f"{bare}:/usr/bin:/bin"
    result = subprocess.run([shutil.which("sh") or "/bin/sh", "-c", steps[1]["run"]], cwd=work, capture_output=True,
                            text=True, env={"PATH": path})  # fmt: skip
    assert result.returncode == 0 and result.stdout.count("::notice::") == 1, result.stdout + result.stderr


def test_guarded_jobs_install_only_under_runner_temp(base_src: Path, tmp_path: Path) -> None:
    """Decision 0009, resolved question 3: a job on CI_RUNNER installs nothing outside $RUNNER_TEMP, the
    workspace and the runner's tool cache. setup-uv's self-hosted defaults are under $HOME, so its cache
    and Python installs are pinned under the runner's temp folder (its GitHub-hosted defaults)."""
    copy(base_src, tmp_path, {**BASE, "personal_data_guard": True, "dependabot_automerge": "patch"})
    uv = 0
    for name, jobs in GUARDED.items():
        spec = yaml.safe_load((tmp_path / ".github/workflows" / name).read_text())["jobs"]
        for job in jobs:
            for step in spec[job]["steps"]:
                assert not re.search(r"\$HOME|~/|\.local/|\.cache/", json.dumps(step)), (name, job, step)
                if step.get("uses", "").startswith("astral-sh/setup-uv@"):
                    assert step["with"]["cache-local-path"] == "${{ runner.temp }}/setup-uv-cache", job
                    assert step["env"]["UV_PYTHON_INSTALL_DIR"] == "${{ runner.temp }}/uv-python-dir", job
                    uv += 1
    assert uv == 1


def test_guarded_scripts_write_nothing_outside_the_workspace(base_src: Path, tmp_path: Path) -> None:
    """What the guarded jobs run (checks.sh with 00-base.sh, the secret scan, the workflow lint, the
    personal-data guard) leaves $HOME and the temp folder as they were: on CI_RUNNER both outlive the job."""
    dst = tmp_path / "demo"
    copy(base_src, dst, {**BASE, "personal_data_guard": True})
    copy(STUB, dst, {})
    commit(dst)
    home, temp, tools = tmp_path / "home", tmp_path / "temp", tmp_path / "tools"
    for d in (home, temp, tools):
        d.mkdir()
    for tool, flag, version in (("gitleaks", "version", "8.30.1"), ("actionlint", "-version", "1.7.12")):
        fake = tools / tool
        fake.write_text(f'#!/bin/sh\nif [ "$1" = "{flag}" ]; then echo "{version}"; fi\nexit 0\n')
        fake.chmod(0o755)
    env = {k: v for k, v in project_env().items() if not k.startswith("XDG_")}
    env |= {"CI": "true", "HOME": str(home), "TMPDIR": str(temp), "CI_TOOLS_BIN": str(tools)}
    for cmd in (["sh", "scripts/checks.sh"], ["scripts/check-docs-secrets.sh"], ["scripts/check-workflows.sh"],
                ["python3", "scripts/check-personal-data.py"]):  # fmt: skip
        result = subprocess.run(cmd, cwd=dst, capture_output=True, text=True, env=env, check=False)
        assert result.returncode == 0, f"{cmd}:\n{result.stdout}\n{result.stderr}"
    assert [*home.rglob("*"), *temp.rglob("*")] == []


@pytest.mark.parametrize(("owner", "is_org", "owners"), [("metalayerlab", True, "@metalayerlab/maintainers"),
                                                          ("andronics", False, "@andronics")])  # fmt: skip
def test_code_owners_default(base_src: Path, tmp_path: Path, owner: str, is_org: bool, owners: str) -> None:
    """An organisation's CODEOWNERS names its maintainers team; a personal account has no teams (0003)."""
    copy(base_src, tmp_path, {**BASE, "github_owner": owner, "owner_is_org": is_org})
    rules = [line.split() for line in (tmp_path / ".github/CODEOWNERS").read_text().splitlines()
             if line and not line.startswith("#")]  # fmt: skip
    assert rules == [["*", owners], ["/.github/workflows/", owners]]


@pytest.mark.parametrize(("owner", "owners", "is_org"), [("andronics", "@andronics", False),
                                                          ("Andronics", "@andronics @someone", False),
                                                          ("metalayerlab", "@metalayerlab/maintainers", True),
                                                          ("metalayerlab", "@alice @bob", True)])  # fmt: skip
def test_owner_is_org_follows_a_given_code_owners(base_src: Path, tmp_path: Path, owner: str, owners: str,
                                                  is_org: bool) -> None:  # fmt: skip
    """`-d code_owners=@owner` means a personal account: an organisation can't be a code owner (0005)."""
    copy(base_src, tmp_path, {**BASE, "github_owner": owner, "code_owners": owners})
    recorded = yaml.safe_load((tmp_path / ".copier-answers.base.yml").read_text())
    assert recorded["owner_is_org"] is is_org


@pytest.mark.parametrize("data", [{"owner_is_org": True, "code_owners": "@andronics"},
                                  {"owner_is_org": True, "code_owners": "@andronics/maintainers @Andronics"}])  # fmt: skip
def test_owner_is_org_contradicting_code_owners_fails(base_src: Path, tmp_path: Path, data: dict[str, object]) -> None:
    """Never recorded, so a later update's replay of this version can't fail on it (0005)."""
    with pytest.raises(ValueError, match="personal account, not an organisation"):
        copy(base_src, tmp_path, {**BASE, "github_owner": "andronics", **data})


def test_dependabot_automerge_is_opt_in(base_src: Path, tmp_path: Path) -> None:
    for answer, present in (("off", False), ("patch", True)):
        dst = tmp_path / answer
        copy(base_src, dst, {**BASE, "dependabot_automerge": answer})
        assert (dst / ".github/workflows/base-dependabot-automerge.yml").exists() == present


def test_actions_are_pinned(project: Path) -> None:
    uses = [line.strip() for f in (project / ".github/workflows").glob("*.yml")
            for line in f.read_text().splitlines() if re.match(r"\s*(- )?uses: ", line)]  # fmt: skip
    pin = re.compile(r"^(- )?uses: (\./\S+|[\w.-]+/[\w./-]+@[0-9a-f]{40} # v\d\S*)$")
    assert uses and [u for u in uses if not pin.match(u)] == []


def test_labels_are_created(project: Path) -> None:
    text = "\n".join(f.read_text() for f in (project / ".github/workflows").glob("*.yml"))
    used = {n for g in re.findall(r"--label ([\w-]+)|^\s+labels: ([\w-]+)", text, re.M) for n in g if n}
    assert "template-update" in used and used <= set(re.findall(r"gh label create ([\w-]+)", text))


def plan_order(project: Path, names: list[str]) -> list[str]:
    run = yaml.safe_load((project / ".github/workflows/template-update.yml").read_text())
    script = next(s["run"] for s in run["jobs"]["plan"]["steps"] if s.get("id") == "order")
    with tempfile.TemporaryDirectory() as tmp:
        for name in names:
            (Path(tmp) / name).write_text("x\n")
        out = Path(tmp) / "out"
        subprocess.run(["bash", "-c", script], cwd=tmp, check=True, env={"GITHUB_OUTPUT": str(out), "PATH": "/usr/bin:/bin"})
        return json.loads(out.read_text().removeprefix("templates="))


def test_template_update_order(project: Path) -> None:
    """Base first, then the stack overlay, then feature overlays by name; one PR each."""
    names = [".copier-answers.zeta.yml", ".copier-answers.stack-x.yml", ".copier-answers.alpha.yml",
             ".copier-answers.base.yml"]  # fmt: skip
    assert plan_order(project, names) == [".copier-answers.base.yml", ".copier-answers.stack-x.yml",
                                          ".copier-answers.alpha.yml", ".copier-answers.zeta.yml"]  # fmt: skip
    flow = yaml.safe_load((project / ".github/workflows/template-update.yml").read_text())
    update = flow["jobs"]["update"]
    assert update["strategy"]["max-parallel"] == 1
    steps = "\n".join(json.dumps(s) for s in update["steps"])
    assert "--skip-tasks" in steps and "sh scripts/post-update.sh" in steps
    assert steps.index("copier update -a") < steps.index("sh scripts/post-update.sh")
    # Unmerged paths block create-pull-request's checkout (issue #33).
    assert steps.index("sh scripts/post-update.sh") < steps.index("sh scripts/stage-conflicts.sh")
    assert steps.index("sh scripts/stage-conflicts.sh") < steps.index("create-pull-request")
    pr = next(s for s in update["steps"] if "create-pull-request" in s.get("uses", ""))
    assert pr["with"]["branch"] == "chore/${{ env.TEMPLATE }}-update"


TOKEN = "${{ steps.workflows-app.outputs.token || steps.release-app.outputs.token || github.token }}"


def update_steps(project: Path) -> list[dict]:
    return yaml.safe_load((project / ".github/workflows/template-update.yml").read_text())["jobs"]["update"]["steps"]


def minted(steps: list[dict], variables: dict[str, str]) -> set[str]:
    """The App-token steps that run with these repository variables set.

    An `if:` is `&&` of terms, each `vars.X == ''`, `vars.X != ''` or `(vars.X != '' || vars.Y != '')`.
    """

    def term(text: str) -> bool:
        alts = re.findall(r"vars\.(\w+) (==|!=) ''", text)
        assert alts and len(alts) == text.count("vars."), text
        return any((variables.get(name, "") != "") == (op == "!=") for name, op in alts)

    def holds(cond: str) -> bool:
        return all(term(t) for t in cond.split(" && "))

    return {s["id"] for s in steps if "create-github-app-token" in s.get("uses", "") and holds(s["if"])}


def pusher(steps: list[dict], ran: set[str]) -> str:
    """Evaluate the PUSHER expression: `steps.X.outcome == 'success' && 'x' || ... || 'fallback'`."""
    step = next(s for s in steps if s.get("name") == "Can the token push this update?")
    expr = step["env"]["PUSHER"]
    for sid, value in re.findall(r"steps\.([\w-]+)\.outcome == 'success' && '([\w-]+)'", expr):
        if sid in ran:
            return value
    return re.search(r"\|\| '([\w-]+)' }}$", expr).group(1)


def test_template_update_token_order(project: Path) -> None:
    """The update role's App (with workflows) first, else the release role's, else GITHUB_TOKEN (#36, 0004).

    The update role reads UPDATE_APP_* and, for one release cycle, the legacy PIN_BUMP_APP_* (TODO.md).
    """
    steps = update_steps(project)
    apps = {s["id"]: s for s in steps if "create-github-app-token" in s.get("uses", "")}
    assert list(apps) == ["workflows-app", "release-app"]
    update, release = apps["workflows-app"]["with"], apps["release-app"]["with"]
    assert update["client-id"] == "${{ vars.UPDATE_APP_CLIENT_ID || vars.PIN_BUMP_APP_CLIENT_ID }}"
    assert update["private-key"] == ("${{ vars.UPDATE_APP_CLIENT_ID != '' && secrets.UPDATE_APP_PRIVATE_KEY"
                                     " || secrets.PIN_BUMP_APP_PRIVATE_KEY }}")  # fmt: skip
    assert release["client-id"] == "${{ vars.RELEASE_APP_CLIENT_ID }}"
    assert release["private-key"] == "${{ secrets.RELEASE_APP_PRIVATE_KEY }}"
    # Least privilege (0004): owner and permissions always; the release role never gets workflows (0002).
    def permissions(given: dict[str, str]) -> set[str]:
        assert all(v == "write" for k, v in given.items() if k.startswith("permission-"))
        return {k.removeprefix("permission-") for k in given if k.startswith("permission-")}

    assert permissions(update) == {"contents", "pull-requests", "workflows"}
    assert permissions(release) == {"contents", "pull-requests"}
    assert update["owner"] == release["owner"] == "${{ github.repository_owner }}"
    # Every token the job pushes or reads templates with is the same preference chain.
    tokens = [v for s in steps for k, v in {**s.get("with", {}), **s.get("env", {})}.items() if k.lower() == "token"]
    assert len(tokens) == 3 and set(tokens) == {TOKEN}
    cases = [({"UPDATE_APP_CLIENT_ID": "1", "PIN_BUMP_APP_CLIENT_ID": "0", "RELEASE_APP_CLIENT_ID": "2"},
              {"workflows-app"}, "workflows-app"),
             ({"UPDATE_APP_CLIENT_ID": "1"}, {"workflows-app"}, "workflows-app"),
             ({"PIN_BUMP_APP_CLIENT_ID": "0", "RELEASE_APP_CLIENT_ID": "2"}, {"workflows-app"}, "workflows-app"),
             ({"RELEASE_APP_CLIENT_ID": "2"}, {"release-app"}, "release-app"),
             ({}, set(), "github-token")]  # fmt: skip
    for variables, apps_run, who in cases:
        assert minted(steps, variables) == apps_run, variables
        assert pusher(steps, apps_run) == who, variables


def run_push_check(project: Path, tmp_path: Path, who: str, touch: str) -> dict[str, str]:
    """Run the 'Can the token push' step in a copy of the project with one file changed; return what it set."""
    step = next(s for s in update_steps(project) if s.get("name") == "Can the token push this update?")
    dst = tmp_path / f"{who}-{touch.replace('/', '_')}"
    shutil.copytree(project, dst)
    (dst / touch).parent.mkdir(parents=True, exist_ok=True)
    (dst / touch).write_text("changed\n")
    env_file = tmp_path / f"{dst.name}.env"
    env_file.write_text("")
    subprocess.run(["bash", "-e", "-c", step["run"]], cwd=dst, check=True, capture_output=True,
                   env=project_env({"PUSHER": who, "GITHUB_ENV": str(env_file)}))  # fmt: skip
    return dict(line.split("=", 1) for line in env_file.read_text().splitlines())


def test_template_update_routes_workflow_changes(project: Path, tmp_path: Path) -> None:
    """A workflow change goes to the 'run locally' issue unless the token is the App with workflows (issue #36)."""
    workflow, other = ".github/workflows/template-update.yml", "scripts/new.sh"
    for who in ("release-app", "github-token"):
        found = run_push_check(project, tmp_path, who, workflow)
        assert found.get("NEEDS_LOCAL") == "1" and ".github/workflows/" in found["WHY_LOCAL"], who
        assert run_push_check(project, tmp_path, who, ".github/workflows/new.yml").get("NEEDS_LOCAL") == "1", who
        assert run_push_check(project, tmp_path, who, other) == {}, who
    assert run_push_check(project, tmp_path, "workflows-app", workflow) == {}
    steps = update_steps(project)
    pr = next(s for s in steps if s.get("id") == "pr")
    assert pr["if"] == "env.NEEDS_LOCAL != '1'" and pr["continue-on-error"] is True
    # A refused push all the same leads to the same issue, not a red job.
    issue = next(s for s in steps if s.get("name") == "Ask for a local update")
    assert "UPDATE_APP_CLIENT_ID" in issue["run"] and "UPDATE_APP_PRIVATE_KEY" in issue["run"]
    assert issue["if"] == "env.NEEDS_LOCAL == '1' || steps.pr.outcome == 'failure'"
    assert steps.index(pr) < steps.index(issue) and "gh issue create" in issue["run"]
    names = [s.get("name") for s in steps]
    assert names.index("scripts/stage-conflicts.sh") < names.index("Can the token push this update?") < steps.index(pr)


def test_bootstrap_runs_on_copy_only() -> None:
    tasks = yaml.safe_load((ROOT / "copier.yml").read_text())["_tasks"]
    assert tasks and all(t.get("when") == "[[ _copier_operation == 'copy' ]]" for t in tasks)


def test_runners_run_drop_ins_in_order(project: Path, tmp_path: Path) -> None:
    dst = tmp_path / "p"
    shutil.copytree(project, dst)
    for folder, runner in (("post-update.d", "post-update.sh"), ("bootstrap.d", "bootstrap.sh")):
        (dst / "scripts" / folder).mkdir()
        for name in ("20-b.sh", "10-a.sh"):
            (dst / "scripts" / folder / name).write_text(f"echo {folder}/{name}\n")
        out = sh("sh", f"scripts/{runner}", cwd=dst).splitlines()
        assert out[:2] == [f"{folder}/10-a.sh", f"{folder}/20-b.sh"], out


def test_project_steps_run_after_the_templates(project: Path, tmp_path: Path) -> None:
    """A project's 9N-project-* post-update step runs after every template's, and fails the run (0008)."""
    dst = tmp_path / "p"
    shutil.copytree(project, dst)
    steps = dst / "scripts/post-update.d"
    steps.mkdir()
    (steps / "90-project-x.sh").write_text("echo project\n")
    (steps / "20-stub-lock.sh").write_text("# Template-owned: template-stub.\necho stub\n")
    out = sh("sh", "scripts/post-update.sh", cwd=dst).splitlines()
    assert out == ["stub", "project", "post-update done"], out
    (steps / "91-project-fail.sh").write_text("echo failing; exit 3\n")
    result = subprocess.run(["sh", "scripts/post-update.sh"], cwd=dst, capture_output=True, text=True,
                            env=project_env())  # fmt: skip
    assert result.returncode != 0, result.stdout
    assert result.stdout.splitlines() == ["stub", "project", "failing"], result.stdout


def test_docs_secrets_without_docker(project: Path, tmp_path: Path) -> None:
    """Optional locally, never skipped in CI."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("bash", "dirname"):
        (bin_dir / tool).symlink_to(shutil.which(tool) or tool)
    for ci, code in (("", 0), ("true", 1)):
        result = subprocess.run([str(project / "scripts/check-docs-secrets.sh")], cwd=project, capture_output=True,
                                text=True, env={"PATH": str(bin_dir), "CI": ci})  # fmt: skip
        assert result.returncode == code, result.stdout + result.stderr


# A fake tool that reports a version and records its arguments: A42's binary-first lookup, offline.
@pytest.mark.parametrize(("script", "tool", "flag", "version"), [
    ("scripts/check-docs-secrets.sh", "gitleaks", "version", "8.30.1"),
    ("scripts/check-workflows.sh", "actionlint", "-version", "1.7.12"),
])  # fmt: skip
def test_scripts_binary_first(project: Path, tmp_path: Path, script: str, tool: str, flag: str, version: str) -> None:
    """The pinned tool on PATH or in $CI_TOOLS_BIN runs first, a wrong version is not used, and with
    neither it nor Docker, CI fails and a local run skips."""
    tools = tmp_path / "tools"
    tools.mkdir()
    out = tmp_path / "args"
    fake = tools / tool
    fake.write_text(f'#!/bin/sh\nif [ "$1" = "{flag}" ]; then echo "{version}"; exit 0; fi\necho "$@" > "{out}"\n')
    fake.chmod(0o755)
    path = tmp_path / "path"
    path.mkdir()
    for name in ("bash", "dirname", "head", "grep", "sh"):
        (path / name).symlink_to(shutil.which(name) or name)

    def run(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
        out.unlink(missing_ok=True)
        return subprocess.run([str(project / script)], cwd=project, capture_output=True, text=True, check=False,
                              env={"CI": "true", **env})  # fmt: skip

    # On PATH, and in the tools folder (the PATH has no docker, so only the tool can have run).
    for env in ({"PATH": f"{tools}:{path}"}, {"PATH": str(path), "CI_TOOLS_BIN": str(tools)}):
        result = run(env)
        assert result.returncode == 0 and out.exists(), result.stdout + result.stderr
    # The wrong version is not used, and without Docker CI fails naming both.
    fake.write_text(fake.read_text().replace(version, "0.0.1"))
    result = run({"PATH": str(path), "CI_TOOLS_BIN": str(tools)})
    assert result.returncode == 1 and not out.exists() and "docker" in result.stdout, result.stdout
    assert subprocess.run([str(project / script)], cwd=project, env={"PATH": str(path), "CI_TOOLS_BIN": str(tools)},
                          capture_output=True, check=False).returncode == 0  # a local run skips  # fmt: skip


@pytest.mark.docker
def test_docs_secrets_with_docker(project: Path) -> None:
    assert sh("scripts/check-docs-secrets.sh", cwd=project).splitlines() == ["check-docs-secrets OK: gitleaks"]


@pytest.mark.docker
def test_docs_secrets_reads_the_projects_allow_list(project: Path, tmp_path: Path) -> None:
    """.gitleaks.toml extends .gitleaks.base.toml (decision 0006): the default rules, base's
    lock-file entry and the project's own entries all apply."""
    dst = tmp_path / "p"
    shutil.copytree(project, dst)
    token = "ghp_" + "aBcDeFgHiJkLmNoPqRsTuVwXyZ01234567"[::-1] + "89"
    (dst / "notes.md").write_text(f'token = "{token}"\n')
    (dst / "sub").mkdir()
    (dst / "sub/uv.lock").write_text(f'token = "{token[:-1]}0"\n')
    commit(dst)
    failed = subprocess.run(["scripts/check-docs-secrets.sh"], cwd=dst, capture_output=True, text=True, check=False)
    assert failed.returncode == 1 and "notes.md" in failed.stdout and "uv.lock" not in failed.stdout, failed.stdout
    with (dst / ".gitleaks.toml").open("a") as f:
        f.write(f'\n[[allowlists]]\ndescription = "a test token"\nregexes = ["{token}"]\n')
    commit(dst)
    assert sh("scripts/check-docs-secrets.sh", cwd=dst).splitlines() == ["check-docs-secrets OK: gitleaks"]


def edit_hook(project: Path, file_path: str) -> subprocess.CompletedProcess[str]:
    event = json.dumps({"cwd": str(project), "tool_input": {"file_path": file_path}})
    return subprocess.run(["python3", "scripts/repo-boundary.py"], cwd=project, input=event, capture_output=True,
                          text=True, env={"PATH": "/usr/bin:/bin", "CLAUDE_PROJECT_DIR": str(project)})  # fmt: skip


def test_edits_stay_in_the_repository(project: Path) -> None:
    cases = {"src/new.txt": 0, str(project / "README.md"): 0, f"{tempfile.gettempdir()}/scratch.txt": 0,
             str(Path.home() / "elsewhere/repo/file.txt"): 2}  # fmt: skip
    assert {p: edit_hook(project, p).returncode for p in cases} == cases


@pytest.mark.parametrize("target", ["py312", "py313", "py314"])
def test_scripts_pass_a_stacks_ruff(target: str) -> None:
    """Base's Python scripts pass a code project's ruff at 100 columns (issue #6), for every Python
    target a stack sets: py314 formats `except (A, B):` without its brackets (PEP 758). None is a
    .jinja file, so the source is what projects get; a conditional name is matched without its `[% %]`."""
    scripts = [str(p) for p in (ROOT / "template/scripts").iterdir()
               if re.sub(r"\[%.*?%\]", "", p.name).endswith(".py")]  # fmt: skip
    assert len(scripts) >= 4
    ruff = (sys.executable, "-m", "ruff")
    fixed = ("--isolated", "--no-cache", "--target-version", target, "--line-length", "100")
    sh(*ruff, "check", *fixed, "--select", "E501", *scripts, cwd=ROOT)
    sh(*ruff, "format", *fixed, "--check", *scripts, cwd=ROOT)


def test_workflows_lint(project: Path) -> None:
    if shutil.which("actionlint"):
        sh("actionlint", cwd=project)
    elif shutil.which("docker"):
        sh("docker", "run", "--rm", "-v", f"{project}:/repo", "-w", "/repo", "rhysd/actionlint:1.7.12", cwd=project)
    else:
        pytest.skip("neither actionlint nor docker available")


def test_base_plus_obsidian(base_release: Path, tmp_path: Path) -> None:
    """Base with the latest template-obsidian (../template-obsidian or $TEMPLATE_OBSIDIAN) passes its checks."""
    obsidian = sibling("template-obsidian", "TEMPLATE_OBSIDIAN")
    if obsidian is None:
        pytest.skip("template-obsidian is not checked out next to this repository")
    dst = tmp_path / "brain"
    copy(base_release, dst, BASE)
    copy(stage(obsidian, tmp_path / "template-obsidian"), dst, {"vault_dir": "knowledge", "brain_pull": True})
    result = checks(commit(dst))
    assert result.returncode == 0, result.stdout + result.stderr


def test_projects_run_without_the_runners_github_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Base's own CI env never reaches a rendered project: on its release PR, GITHUB_HEAD_REF made
    the code overlays' checks run check-wiki.py --strict on a fresh render."""
    monkeypatch.setenv("GITHUB_HEAD_REF", "release-please--x")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("CI", "true")
    env = project_env({"UV_LINK_MODE": "symlink"})
    assert not [k for k in env if k.startswith("GITHUB_")]
    assert env["CI"] == "true" and env["UV_LINK_MODE"] == "symlink" and "PATH" in env


# The code overlays: a stack with these answers, then template-container with its own when they're
# given. A stack's defaults build an image and name docker and k8s, so they take template-container.
CODE: dict[str, tuple[str, dict[str, object], dict[str, object] | None]] = {
    "python": ("python", {}, {}),
    "python-cli": ("python", {"kind": "cli", "container_image": False}, None),
    "typescript": ("typescript", {}, {}),
    "typescript-cli": ("typescript", {"kind": "cli", "container_image": False}, None),
}  # fmt: skip
# Each stack's Definition of done after checks.sh, as its stack-ci.yml runs it: its linters read base's files.
DOD = {
    "python": [("uv", "sync", "--locked", "--quiet"), ("uv", "run", "ruff", "check"),
               ("uv", "run", "ruff", "format", "--check"), ("uv", "run", "mypy"),
               ("uv", "run", "pytest", "-p", "no:cacheprovider")],
    "typescript": [("npm", "ci", "--no-audit", "--no-fund", "--loglevel=error"), ("npm", "run", "lint"),
                   ("npm", "run", "format:check"), ("npm", "run", "typecheck"), ("npm", "test")],
}  # fmt: skip
# As in the overlays' own tests: venvs link uv's cache.
CODE_ENV = {"UV_LINK_MODE": "symlink"}


@pytest.mark.parametrize("render", list(CODE))
def test_base_plus_code_overlay(render: str, base_release: Path, tmp_path: Path) -> None:
    """Base with the latest code overlays passes their checks, manifest check and stack Definition of done."""
    stack, answers, container = CODE[render]
    overlays = [(f"template-{stack}", answers), *([("template-container", container)] if container is not None else [])]
    found = {name: sibling(name, f"TEMPLATE_{name.removeprefix('template-').upper()}") for name, _ in overlays}
    if missing := [name for name, path in found.items() if path is None]:
        pytest.skip(f"{', '.join(missing)} not checked out next to this repository")
    dst = tmp_path / "demo"
    copy(base_release, dst, BASE)
    for name, data in overlays:
        copy(stage(found[name], tmp_path / name), dst, data)  # type: ignore[arg-type]
    sh("sh", "scripts/bootstrap.sh", cwd=dst, env=CODE_ENV)
    result = checks(commit(dst), env=CODE_ENV)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines()[-1] == f"20-{stack} OK", result.stdout
    manifests = [("bash", "scripts/check-manifests.sh")] if (dst / "scripts/check-manifests.sh").is_file() else []
    for cmd in [*DOD[stack], *manifests]:
        result = subprocess.run(cmd, cwd=dst, capture_output=True, text=True, env=project_env(CODE_ENV))
        assert result.returncode == 0, f"{' '.join(cmd)}:\n{result.stdout}\n{result.stderr}"
