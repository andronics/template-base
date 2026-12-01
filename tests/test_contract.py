"""The stack contract that scripts/checks.d/00-base.sh enforces (decision 0001): each case
breaks a rendered base + stub project in one way, and the checks must fail saying why."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import STUB
from stacking import checks, commit, copy


def edit(name: str, old: str, new: str) -> Callable[[Path], None]:
    def change(p: Path) -> None:
        path = p / name
        text = path.read_text()
        assert old in text, (name, old)
        path.write_text(text.replace(old, new))

    return change


def write(name: str, text: str) -> Callable[[Path], None]:
    def change(p: Path) -> None:
        (p / name).parent.mkdir(parents=True, exist_ok=True)
        (p / name).write_text(text)

    return change


def remove(name: str) -> Callable[[Path], None]:
    return lambda p: (p / name).unlink()


def drop_permission(kind: str, entry: str) -> Callable[[Path], None]:
    def change(p: Path) -> None:
        path = p / ".claude/settings.json"
        settings = json.loads(path.read_text())
        settings["permissions"][kind].remove(entry)
        path.write_text(json.dumps(settings))

    return change


def second_stack(p: Path) -> None:
    """A second stack overlay applied on top: the copy itself succeeds; the check catches it."""
    copy(STUB, p, {"stub_name": "other"}, overwrite=True)


GUARD = "${{ github.event.repository.private && vars.CI_RUNNER || 'ubuntu-latest' }}"
UNGUARDED = "${{ vars.CI_RUNNER || 'ubuntu-latest' }}"
BASE_MARK = "# Template-owned: template-base.\n"  # base-x.yml: no stack name, which overlays retarget


LIMIT = "${{ fromJSON(vars.CI_TIMEOUT_MINUTES || '15') }}"


def workflow(name: str, runs_on: str, marker: str = "", jobs: str = "") -> Callable[[Path], None]:
    """A workflow with one job on `runs_on`, with a time limit, or with `jobs` as written."""
    body = jobs or (f"jobs:\n  build:\n    runs-on: {runs_on}\n    timeout-minutes: {LIMIT}\n"
                    "    steps:\n      - run: echo hi\n")  # fmt: skip
    return write(f".github/workflows/{name}", f"{marker}name: x\non: push\n{body}")


CALLING = "jobs:\n  call:\n    uses: ./.github/workflows/stack-ci.yml\n    runs-on: ${{ vars.CI_RUNNER }}\n"
FLOW = "jobs: {build: {runs-on: ubuntu-latest, steps: [{run: echo}]}}\n"
TABS = "jobs:\n\tbuild:\n\t\truns-on: ubuntu-latest\n"
NO_LIMIT = "jobs:\n  build:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo hi\n"
STEP_LIMIT = "jobs:\n  build:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo hi\n        timeout-minutes: 2\n"
FIXED_LIMIT = "jobs:\n  build:\n    runs-on: ubuntu-latest\n    timeout-minutes: 30  # scheduled\n    steps:\n      - run: echo\n"


def not_utf8(p: Path) -> None:
    (p / ".github/workflows/mine.yml").write_bytes(b"name: \xff\xfe\n")


FEATURE = "# Template-owned: template-docker. A feature overlay's workflow.\nname: x\non: push\njobs: {}\n"
BREAKS = {
    "a second stack overlay": (second_stack, "exactly one stack overlay"),
    "no stack overlay": (remove(".copier-answers.stack-stub.yml"), "exactly one stack overlay"),
    "no base answers": (remove(".copier-answers.base.yml"), ".copier-answers.base.yml is missing"),
    "slot stack-ci.yml": (remove(".github/workflows/stack-ci.yml"), ".github/workflows/stack-ci.yml is missing"),
    "slot .agents/stack.md": (remove(".agents/stack.md"), ".agents/stack.md is missing"),
    "slot README.md": (remove("README.md"), "README.md is missing"),
    "slot .gitignore": (remove(".gitignore"), ".gitignore is missing"),
    "slot .pre-commit-config.yaml": (remove(".pre-commit-config.yaml"), ".pre-commit-config.yaml is missing"),
    "slot .claude/settings.json": (remove(".claude/settings.json"), ".claude/settings.json is missing"),
    "slot dependabot.yml": (remove(".github/dependabot.yml"), ".github/dependabot.yml is missing"),
    "slot pull_request_template.md": (remove(".github/pull_request_template.md"), ".github/pull_request_template.md is missing"),
    "slot ISSUE_TEMPLATE/config.yml": (remove(".github/ISSUE_TEMPLATE/config.yml"), ".github/ISSUE_TEMPLATE/config.yml is missing"),
    "no template problem item": (edit(".github/pull_request_template.md", "Template problem found?", "Other?"),
                                 "lacks 'Template problem found?'"),
    "no security contact link": (edit(".github/ISSUE_TEMPLATE/config.yml", "/security/advisories/new", "/issues"),
                                 "lacks '/security/advisories/new'"),
    "stack-ci not reusable": (edit(".github/workflows/stack-ci.yml", "workflow_call", "push"), "lacks 'on:\\n  workflow_call'"),
    "an orphan prefixed file": (write(".github/workflows/docker-build.yml", FEATURE), "template-docker, which has no answers file"),
    "an unprefixed overlay workflow": (write(".github/workflows/build.yml", FEATURE.replace("docker", "stub")),
                                       "template-stub's file must be named stub-*"),
    "an unprefixed drop-in": (write("scripts/checks.d/30-lint.sh", "# Template-owned: template-stub.\n"),
                              "template-stub's file must be named stub-*"),
    "a marked drop-in in the project's range": (write("scripts/post-update.d/90-stub-x.sh", "# Template-owned: template-stub.\n"),
                                                "takes a project's name"),
    "a marked project drop-in": (write("scripts/checks.d/30-project-x.sh", "# Template-owned: template-stub.\n"),
                                 "takes a project's name"),
    "base marking a project step": (write("scripts/bootstrap.d/95-base.sh", "# Template-owned: template-base.\n"),
                                    "takes a project's name"),
    "no private/ ignore": (edit(".gitignore", "private/\n", ""), "lacks base's entries: private/"),
    "no gitleaks hook": (edit(".pre-commit-config.yaml", "id: gitleaks", "id: other"), "lacks the id: gitleaks hook"),
    "no gh allow": (drop_permission("allow", "Bash(gh:*)"), "allow lacks: Bash(gh:*)"),
    "no gh release deny": (drop_permission("deny", "Bash(gh release:*)"), "deny lacks: Bash(gh release:*)"),
    "no gh api releases deny": (drop_permission("deny", "Bash(gh api *releases*)"), "deny lacks: Bash(gh api *releases*)"),
    "no repo delete deny": (drop_permission("deny", "Bash(gh repo delete:*)"), "deny lacks: Bash(gh repo delete:*)"),
    "no repo archive deny": (drop_permission("deny", "Bash(gh repo archive:*)"), "deny lacks: Bash(gh repo archive:*)"),
    "no git tag deny": (drop_permission("deny", "Bash(git tag:*)"), "deny lacks: Bash(git tag:*)"),
    "no answers edit deny": (drop_permission("deny", "Edit(.copier-answers.*.yml)"), "deny lacks: Edit(.copier-answers.*.yml)"),
    "no boundary hook": (edit(".claude/settings.json", "scripts/repo-boundary.py", "x.py"), "PreToolUse hook"),
    "AGENTS.md over budget": (edit("AGENTS.md", "## Never", "x" * 9000 + "\n## Never"), "over the context budget"),
    "stack.md shares the budget": (write(".agents/stack.md", "x" * 7000), "AGENTS.md + .agents/stack.md"),
    "invalid repository.toml": (write(".github/repository.toml", "topics = 3\n"), ""),
    "gitleaks without base": (edit(".gitleaks.toml", 'path = ".gitleaks.base.toml"', "useDefault = true"),
                              'path = ".gitleaks.base.toml"'),
    "no .gitleaks.toml": (remove(".gitleaks.toml"), "error: .gitleaks.toml:"),
    "invalid .gitleaks.toml": (write(".gitleaks.toml", "[extend\n"), "error: .gitleaks.toml:"),
    # Decision 0009: a template-owned job reads CI_RUNNER only through the guard.
    "an unguarded base job": (edit(".github/workflows/base-ci.yml", GUARD, UNGUARDED),
                              "error: .github/workflows/base-ci.yml: job secrets reads CI_RUNNER without the guard"),
    "an unguarded template job": (workflow("base-x.yml", "${{ vars.CI_RUNNER }}", BASE_MARK),
                                 "error: .github/workflows/base-x.yml: job build reads CI_RUNNER without the guard"),
    "a guard in a list": (workflow("base-x.yml", f"[{GUARD}]", BASE_MARK), "job build reads CI_RUNNER without the guard"),
    "unreadable template jobs": (workflow("base-x.yml", "", BASE_MARK, FLOW), "error: .github/workflows/base-x.yml: can't read its jobs"),
    "tab-indented template jobs": (workflow("base-x.yml", "", BASE_MARK, TABS), "error: .github/workflows/base-x.yml: can't read its jobs"),
    # Decision 0009, rollout step 4: the limit rule only warns, so the guard rule's error is what fails here.
    "unreadable template jobs, limits": (workflow("base-x.yml", "", BASE_MARK, FLOW),
                                         "warning: .github/workflows/base-x.yml: can't read its jobs to check their time limits"),
}  # fmt: skip


@pytest.mark.parametrize("case", BREAKS)
def test_contract_fails(case: str, project: Path, tmp_path: Path) -> None:
    dst = tmp_path / "p"
    shutil.copytree(project, dst)
    change, message = BREAKS[case]
    change(dst)
    result = checks(commit(dst))
    assert result.returncode != 0, result.stdout
    assert message in result.stdout + result.stderr, result.stdout + result.stderr


ALLOWED = {
    "a project workflow": write(".github/workflows/brain-commit.yml", "name: mine\non: push\njobs: {}\n"),
    "a project drop-in": write("scripts/checks.d/50-mine.sh", "echo mine\n"),
    "a project post-update step": write("scripts/post-update.d/90-project-x.sh", "echo mine\n"),
    "a project check": write("scripts/checks.d/90-project-x.sh", "echo mine\n"),
    "a guarded project job": workflow("mine.yml", GUARD),
    "a guarded template job": workflow("base-x.yml", f'"{GUARD}"  # quoted, with a comment', BASE_MARK),
    "a calling job": workflow("base-x.yml", "", BASE_MARK, CALLING),
    "a fixed limit": workflow("base-x.yml", "", BASE_MARK, FIXED_LIMIT),
    "a project job with no runner": workflow("mine.yml", "", jobs="jobs:\n  later:\n    if: false\n    steps: []\n"),
    "a project gitleaks entry": edit(".gitleaks.toml", "\n# [[allowlists]]", '\n[[allowlists]]\nstopwords = ["x"]\n#'),
    "a feature overlay": lambda p: (
        write(".copier-answers.docker.yml", "_src_path: gh:andronics/template-docker\n")(p),
        write(".github/workflows/docker-build.yml", FEATURE)(p),
        write("scripts/checks.d/40-docker.sh", "# Template-owned: template-docker.\necho docker\n")(p),
    ),
}


@pytest.mark.parametrize("case", ALLOWED)
def test_contract_allows(case: str, project: Path, tmp_path: Path) -> None:
    """Project files need no prefix; a feature overlay with an answers file may add its own files."""
    dst = tmp_path / "p"
    shutil.copytree(project, dst)
    ALLOWED[case](dst)
    result = checks(commit(dst))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "warning" not in result.stderr, result.stderr


# A project's own workflow, or `self-hosted` anywhere: a warning, never a failure (decision 0009).
WARNS = {
    "an unguarded project job": (workflow("mine.yml", UNGUARDED), "mine.yml: job build reads CI_RUNNER without the guard"),
    "a self-hosted project job": (workflow("mine.yml", "[self-hosted, linux]"), "mine.yml: job build names self-hosted"),
    "a self-hosted list": (workflow("mine.yml", "\n      - self-hosted\n      - linux"), "mine.yml: job build names self-hosted"),
    "a self-hosted template job": (edit(".github/workflows/pr-title.yml", GUARD, "[self-hosted]"),
                                   "pr-title.yml: job conventional-commit names self-hosted"),
    "unreadable project jobs": (workflow("mine.yml", "", jobs=FLOW), "warning: .github/workflows/mine.yml: can't read its jobs"),
    "a project workflow that isn't UTF-8": (not_utf8, "warning: .github/workflows/mine.yml: can't read it"),
    # Decision 0009, rollout step 4: a missing time limit warns, whoever owns the file.
    "a project job with no limit": (workflow("mine.yml", "", jobs=NO_LIMIT), "warning: .github/workflows/mine.yml: job build has no timeout-minutes"),
    "a template job with no limit": (workflow("base-x.yml", "", BASE_MARK, NO_LIMIT),
                                     "warning: .github/workflows/base-x.yml: job build has no timeout-minutes"),
    "a base job's limit removed": (edit(".github/workflows/base-ci.yml", f"    runs-on: {GUARD}\n    timeout-minutes: {LIMIT}\n",
                                        f"    runs-on: {GUARD}\n"),
                                   "warning: .github/workflows/base-ci.yml: job secrets has no timeout-minutes"),
    "a limit only on a step": (workflow("mine.yml", "", jobs=STEP_LIMIT), "mine.yml: job build has no timeout-minutes"),
    "unreadable project jobs, limits": (workflow("mine.yml", "", jobs=FLOW),
                                        "warning: .github/workflows/mine.yml: can't read its jobs to check their time limits"),
    "a project workflow that isn't UTF-8, limits": (not_utf8, "mine.yml: can't read it to check its runners and limits"),
}  # fmt: skip


@pytest.mark.parametrize("case", WARNS)
def test_contract_warns(case: str, project: Path, tmp_path: Path) -> None:
    """Warnings go to standard error, and as annotations under GitHub Actions: the overlays' tests
    hold checks.sh's standard output to `00-base OK` first."""
    dst = tmp_path / "p"
    shutil.copytree(project, dst)
    change, message = WARNS[case]
    change(dst)
    commit(dst)
    for env, annotated in (({}, False), ({"GITHUB_ACTIONS": "true"}, True)):
        result = checks(dst, env=env)
        assert result.returncode == 0, result.stdout + result.stderr
        assert result.stdout.splitlines()[0] == "00-base OK", result.stdout
        assert message in result.stderr and "warning" not in result.stdout, result.stderr
        assert ("::warning::" in result.stderr) == annotated, result.stderr
