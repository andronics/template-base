"""`copier update` of a stacked project: base's own, and the stack overlay's (issue #10).

Copier replays the old and new template versions into empty directories, without
`.copier-answers.base.yml`, so an overlay reads base's answers from the `base_answers` copy it
records in its own answers file (decision 0001). The stub stack overlay follows that pattern;
these tests break if a contract change stops it working.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from conftest import BASE, STUB
from stacking import GIT, ROOT, checks, commit, copy, project_env, sh, stage

EDIT = "A line the project added.\n"
# Read from the source, so a pin bump (decision 0002) changes no test.
SETUP_UV = re.search(
    r"astral-sh/setup-uv@[0-9a-f]{40} # v[0-9.]+",
    (ROOT / "template/.github/workflows/base-ci.yml.jinja").read_text(),
)[0]


def release(src: Path, tag: str, path: str, old: str, new: str) -> None:
    """Change one template file in a staged copy, commit it and tag `tag`."""
    file = src / path
    text = file.read_text()
    assert old in text, f"{path} lacks {old!r}"
    file.write_text(text.replace(old, new))
    sh(*GIT, "commit", "-qam", tag, cwd=src)
    sh("git", "tag", tag, cwd=src)


def update(project: Path, answers: str, *args: str) -> None:
    """As template-update.yml runs it."""
    sh(sys.executable, "-m", "copier", "update", "-a", answers, "--trust", "--skip-tasks", "--defaults",
       "--conflict", "inline", *args, cwd=project)  # fmt: skip


def stacked(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Base and the stub overlay at v1.0.0, copied, committed, then a project edit committed."""
    base = stage(ROOT, tmp_path / "template-base")
    stub = stage(STUB, tmp_path / "template-stub")
    project = tmp_path / "demo"
    copy(base, project, BASE)
    copy(stub, project, {})
    commit(project)
    with (project / "README.md").open("a") as f:
        f.write(f"\n{EDIT}")
    commit(project)
    return base, stub, project


def assert_clean(project: Path) -> None:
    tracked = sh("git", "ls-files", "--others", "--cached", "--exclude-standard", cwd=project).splitlines()
    marker = re.compile(r"^(<{7}|>{7}) ", re.M)
    marked = [n for n in tracked if (project / n).is_file() and marker.search((project / n).read_text(errors="ignore"))]
    assert marked == [], f"conflict markers in {marked}"
    assert not list(project.rglob("*.rej"))
    result = checks(commit(project))
    assert result.returncode == 0, result.stdout + result.stderr


def answers(project: Path, name: str) -> dict[str, object]:
    return yaml.safe_load((project / f".copier-answers.{name}.yml").read_text())  # type: ignore[no-any-return]


def test_overlay_update_keeps_base_answers(tmp_path: Path) -> None:
    """Stub v1.0.0 -> v1.1.0: base's values stay, the project's edit survives, no conflicts."""
    _, stub, project = stacked(tmp_path)
    release(stub, "v1.1.0", "template/.github/ISSUE_TEMPLATE/config.yml.jinja", "never in a public issue",
            "never in a public issue of [[ base_answers.project_name ]]")  # fmt: skip
    update(project, ".copier-answers.stack-stub.yml")

    config = (project / ".github/ISSUE_TEMPLATE/config.yml").read_text()
    assert "https://github.com/metalayerlab/demo/security/advisories/new" in config
    assert "never in a public issue of demo" in config
    readme = (project / "README.md").read_text()
    assert readme.startswith("# demo\n\nA demo project\n"), readme
    assert EDIT in readme
    stub_answers = answers(project, "stack-stub")
    assert stub_answers["_commit"] == "v1.1.0"
    assert stub_answers["base_answers"]["project_name"] == "demo"  # type: ignore[index]
    assert_clean(project)


def test_base_update_then_overlay_update(tmp_path: Path) -> None:
    """Base v1.0.0 -> v1.0.1 with a changed answer, then the overlay: the new answer reaches both."""
    base, stub, project = stacked(tmp_path)
    release(base, "v1.0.1", "template/CLAUDE.md.jinja", "@AGENTS.md", "@AGENTS.md\n")
    update(project, ".copier-answers.base.yml", "-d", "description=A changed description")
    assert answers(project, "base")["_commit"] == "v1.0.1"
    assert answers(project, "base")["description"] == "A changed description"
    assert_clean(project)

    release(stub, "v1.1.0", "template/scripts/checks.d/20-[[ stub_name ]].sh.jinja", "only check", "one check")
    update(project, ".copier-answers.stack-stub.yml")
    readme = (project / "README.md").read_text()
    assert readme.startswith("# demo\n\nA changed description\n"), readme
    assert EDIT in readme
    assert answers(project, "stack-stub")["base_answers"]["description"] == "A changed description"  # type: ignore[index]
    assert_clean(project)


def test_recopy_migrates_a_project_from_before_base_answers(tmp_path: Path) -> None:
    """Stub v1.0.0 reads _external_data directly: update fails, recopy once, then updates work."""
    base = stage(ROOT, tmp_path / "template-base")
    stub = stage(STUB, tmp_path / "template-stub", tag="v1.1.0")
    sh("git", "switch", "-qc", "before-fix", cwd=stub)
    config = stub / "copier.yml"
    old = re.sub(r"\nbase_answers:\n(  .*\n)+", "\n", config.read_text())
    config.write_text(old.replace("(_external_data.base or base_answers | default({}))", "_external_data.base"))
    for name in ("README.md.jinja", ".github/ISSUE_TEMPLATE/config.yml.jinja"):
        file = stub / "template" / name
        file.write_text(file.read_text().replace("base_answers.", "_external_data.base."))
    sh(*GIT, "commit", "-qam", "v1.0.0", cwd=stub)
    sh("git", "tag", "v1.0.0", cwd=stub)
    sh("git", "switch", "-q", "main", cwd=stub)
    project = tmp_path / "demo"
    copy(base, project, BASE)
    copy(stub, project, {}, vcs_ref="v1.0.0")
    commit(project)
    assert "base_answers" not in answers(project, "stack-stub")

    failed = subprocess.run([sys.executable, "-m", "copier", "update", "-a", ".copier-answers.stack-stub.yml",
                             "--trust", "--skip-tasks", "--defaults", "--conflict", "inline"],
                            cwd=project, capture_output=True, text=True, check=False, env=project_env())  # fmt: skip
    assert failed.returncode != 0 and "needs template-base first" in failed.stderr, failed.stderr
    sh("git", "reset", "-q", "--hard", cwd=project)
    sh("git", "clean", "-qfd", cwd=project)
    sh(sys.executable, "-m", "copier", "recopy", "-a", ".copier-answers.stack-stub.yml", "--trust",
       "--skip-tasks", "--defaults", "--overwrite", cwd=project)  # fmt: skip
    assert answers(project, "stack-stub")["_commit"] == "v1.1.0"
    assert answers(project, "stack-stub")["base_answers"]["project_name"] == "demo"  # type: ignore[index]
    commit(project)

    release(stub, "v1.2.0", "template/scripts/checks.d/20-[[ stub_name ]].sh.jinja", "only check", "one check")
    update(project, ".copier-answers.stack-stub.yml")
    assert answers(project, "stack-stub")["_commit"] == "v1.2.0"
    assert (project / "README.md").read_text().startswith("# demo\n\nA demo project\n")
    assert_clean(project)


def test_recopy_message(tmp_path: Path) -> None:
    """A recopy prints the copy message (issue #26): it must not tell an existing project to copy its overlay."""
    _, _, project = stacked(tmp_path)
    recopy = subprocess.run([sys.executable, "-m", "copier", "recopy", "-a", ".copier-answers.base.yml", "--trust",
                             "--skip-tasks", "--defaults", "--overwrite"],
                            cwd=project, capture_output=True, text=True, check=True, env=project_env())  # fmt: skip
    lines = recopy.stderr.splitlines()
    assert any(line.strip().startswith("A recopy: run sh scripts/post-update.sh") for line in lines), recopy.stderr
    assert all(line.strip().startswith("A new project:") for line in lines if "copier copy" in line), recopy.stderr


def test_a_pin_the_project_bumped_first(tmp_path: Path) -> None:
    """Dependabot bumps a pin in a template-owned workflow; then base carries the same bump (decision 0002).
    The update merges the two identical changes: no conflict, and the project's edit is gone."""
    old = SETUP_UV
    new = "astral-sh/setup-uv@0123456789abcdef0123456789abcdef01234567 # v10.3.4"
    base, _, project = stacked(tmp_path)
    workflow = project / ".github/workflows/base-ci.yml"
    assert old in workflow.read_text()
    workflow.write_text(workflow.read_text().replace(old, new))
    commit(project)
    release(base, "v1.0.1", "template/.github/workflows/base-ci.yml.jinja", old, new)
    update(project, ".copier-answers.base.yml")
    assert answers(project, "base")["_commit"] == "v1.0.1"
    text = workflow.read_text()
    assert new in text and old not in text
    assert_clean(project)
    fresh = tmp_path / "fresh"
    copy(base, fresh, BASE, vcs_ref="v1.0.1")
    assert text == (fresh / ".github/workflows/base-ci.yml").read_text(), "the project's edit should be gone"


def test_a_conflict_is_staged_for_the_pr(tmp_path: Path) -> None:
    """The project and base change the same line (issue #33): Copier leaves the file unmerged in git's
    index, which blocks create-pull-request's checkout. stage-conflicts.sh stages it, markers and all,
    and names it; the checks then fail until the markers are resolved."""
    old = SETUP_UV
    ours = "astral-sh/setup-uv@1111111111111111111111111111111111111111 # v10.3.4"
    theirs = "astral-sh/setup-uv@2222222222222222222222222222222222222222 # v10.4.0"
    base, _, project = stacked(tmp_path)
    path = ".github/workflows/base-ci.yml"
    workflow = project / path
    workflow.write_text(workflow.read_text().replace(old, ours))
    commit(project)
    release(base, "v1.0.1", f"template/{path}.jinja", old, theirs)
    update(project, ".copier-answers.base.yml")
    assert sh("git", "ls-files", "-u", cwd=project), "expected Copier to leave an unmerged entry"

    staged = sh("sh", "scripts/stage-conflicts.sh", cwd=project)

    assert staged.splitlines() == [path]
    assert sh("git", "ls-files", "-u", cwd=project) == ""
    sh(*GIT, "checkout", "-qB", "chore/template-base-update", "HEAD", "--", cwd=project)  # as create-pull-request does
    text = workflow.read_text()
    assert re.search(r"^<{7} .*\n(.*\n)*.*" + re.escape(ours) + r"(.*\n)*={7}\n(.*\n)*.*" + re.escape(theirs)
                     + r"(.*\n)*>{7} ", text, re.M), text  # fmt: skip
    assert sh("sh", "scripts/stage-conflicts.sh", cwd=project) == ""
    result = checks(commit(project))
    assert result.returncode != 0 and "unresolved conflict markers" in result.stdout, result.stdout + result.stderr
    assert path in result.stdout


def test_a_clean_update_stages_nothing(tmp_path: Path) -> None:
    base, _, project = stacked(tmp_path)
    release(base, "v1.0.1", "template/CLAUDE.md.jinja", "@AGENTS.md", "@AGENTS.md\n")
    update(project, ".copier-answers.base.yml")
    status = sh("git", "status", "--porcelain", cwd=project)
    assert sh("sh", "scripts/stage-conflicts.sh", cwd=project) == ""
    assert sh("git", "status", "--porcelain", cwd=project) == status
    assert_clean(project)


def set_answers(project: Path, name: str, **values: object) -> None:
    """Rewrite answers in a recorded answers file, a value of None dropping the key, then commit."""
    path = project / f".copier-answers.{name}.yml"
    data = answers(project, name)
    target = data["base_answers"] if name.startswith("stack-") else data
    for key, value in values.items():
        if value is None:
            target.pop(key, None)  # type: ignore[union-attr]
        else:
            target[key] = value  # type: ignore[index]
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    commit(project)


def pre_0005_base(dst: Path) -> Path:
    """Base as v1.0.0 with v2.1.0's owner_is_org (default true, no validators), and as it is now at v1.0.1."""
    base = stage(ROOT, dst, tag="v1.0.1")
    sh("git", "switch", "-qc", "before-fix", cwd=base)
    config = base / "copier.yml"
    old = re.sub(r"(?ms)^owner_is_org:\n.*?^code_owners:\n.*?\n\n",
                 "owner_is_org:\n  type: bool\n  default: true\n\ncode_owners:\n  type: str\n"
                 "  default: \"@[[ github_owner ]][% if owner_is_org %]/maintainers[% endif %]\"\n\n",
                 config.read_text())  # fmt: skip
    assert "validator" not in old.split("code_owners:")[0].split("owner_is_org:")[1], "owner_is_org not rewritten"
    config.write_text(old)
    sh(*GIT, "commit", "-qam", "v1.0.0", cwd=base)
    sh("git", "tag", "v1.0.0", cwd=base)
    sh("git", "switch", "-q", "main", cwd=base)
    return base


OWNERS = {"andronics": ("@andronics", False), "metalayerlab": ("@metalayerlab/maintainers", True)}


@pytest.mark.parametrize("owner", sorted(OWNERS))
@pytest.mark.parametrize("recorded", [None, True], ids=["before-0003", "recorded-true"])
def test_owner_is_org_follows_code_owners_on_update(tmp_path: Path, owner: str, recorded: bool | None) -> None:
    """A project from before owner_is_org (0003), or one an update gave base's default `true`, as the brain.

    The overlay mirrors base's file as it is, and base records whether code_owners names the owner as
    a user: a personal account gets `false` on its next base update, and the overlay copies that.
    """
    code_owners, is_org = OWNERS[owner]
    base = pre_0005_base(tmp_path / "template-base")
    stub = stage(STUB, tmp_path / "template-stub")
    project = tmp_path / "demo"
    copy(base, project, {**BASE, "github_owner": owner, "code_owners": code_owners}, vcs_ref="v1.0.0")
    copy(stub, project, {})
    commit(project)
    set_answers(project, "base", owner_is_org=recorded)
    set_answers(project, "stack-stub", owner_is_org=recorded)

    release(stub, "v1.1.0", "template/scripts/checks.d/20-[[ stub_name ]].sh.jinja", "only check", "one check")
    update(project, ".copier-answers.stack-stub.yml")
    mirrored = answers(project, "stack-stub")["base_answers"]
    assert mirrored == {k: v for k, v in answers(project, "base").items() if not k.startswith("_")}
    assert mirrored.get("owner_is_org") == recorded  # type: ignore[union-attr]
    commit(project)

    update(project, ".copier-answers.base.yml")
    assert answers(project, "base")["_commit"] == "v1.0.1"
    assert answers(project, "base")["owner_is_org"] is is_org
    assert answers(project, "base")["code_owners"] == code_owners
    commit(project)

    release(stub, "v1.2.0", "template/scripts/checks.d/20-[[ stub_name ]].sh.jinja", "one check", "a check")
    update(project, ".copier-answers.stack-stub.yml")
    assert answers(project, "stack-stub")["base_answers"]["owner_is_org"] is is_org  # type: ignore[index]
    assert_clean(project)


PRE_0006_GITLEAKS = """\
# gitleaks: the default rules, plus allow-listed false positives. Add an entry
# with a comment saying why, never a blanket path.
[extend]
useDefault = true

[allowlist]
description = "Known non-secrets"
paths = [
  # lock files: integrity hashes look like secrets
  '''(^|/)(uv\\.lock|pnpm-lock\\.yaml|package-lock\\.json)$''',
]
"""
# The brain's addition to the single file, before decision 0006.
BRAIN_REGEX = """\
regexes = [
  # RFC 6455's sample Sec-WebSocket-Key: base64 of "the sample nonce", quoted in an engineering note
  '''dGhlIHNhbXBsZSBub25jZQ==''',
]
"""


def pre_0006_base(dst: Path) -> Path:
    """Base as v1.0.0 with one template-owned .gitleaks.toml, and as it is now at v1.0.1."""
    base = stage(ROOT, dst, tag="v1.0.1")
    sh("git", "switch", "-qc", "before-0006", cwd=base)
    (base / "template/.gitleaks.toml").write_text(PRE_0006_GITLEAKS)
    (base / "template/.gitleaks.base.toml").unlink()
    config = base / "copier.yml"
    old = re.sub(r"\n  # The project's gitleaks allow-list.*\n.*\n  - \.gitleaks\.toml\n", "\n", config.read_text())
    assert ".gitleaks.toml" not in old, "copier.yml not rewritten"
    config.write_text(old)
    sh(*GIT, "commit", "-qam", "v1.0.0", cwd=base)
    sh("git", "tag", "v1.0.0", cwd=base)
    sh("git", "switch", "-q", "main", cwd=base)
    return base


# The brain's file after post-update.sh: base's lock-file entry goes, its regex stays.
BRAIN_MIGRATED = """\
# gitleaks: the default rules, plus allow-listed false positives. Add an entry
# with a comment saying why, never a blanket path.
[extend]
path = ".gitleaks.base.toml"

[allowlist]
description = "Known non-secrets"
"""


def pre_0006_project(tmp_path: Path, extra: str) -> Path:
    """A project rendered from base v1.0.0 (one template-owned .gitleaks.toml), `extra` appended to it."""
    base = pre_0006_base(tmp_path / "template-base")
    stub = stage(STUB, tmp_path / "template-stub")
    project = tmp_path / "demo"
    copy(base, project, BASE, vcs_ref="v1.0.0")
    copy(stub, project, {})
    commit(project)
    with (project / ".gitleaks.toml").open("a") as f:
        f.write(extra)
    commit(project)
    return project


def post_update(project: Path) -> list[str]:
    return sh("sh", "scripts/post-update.sh", cwd=project).splitlines()


def test_gitleaks_entries_survive_the_0006_update(tmp_path: Path) -> None:
    """The brain added a regex to the template-owned .gitleaks.toml. The update leaves the file as it
    is; post-update.sh points it at .gitleaks.base.toml and drops the duplicate lock-file entry, keeping
    the regex and everything else. A second run changes nothing."""
    project = pre_0006_project(tmp_path, BRAIN_REGEX)
    gitleaks = project / ".gitleaks.toml"
    edited = gitleaks.read_text()

    update(project, ".copier-answers.base.yml")
    assert answers(project, "base")["_commit"] == "v1.0.1"
    assert gitleaks.read_text() == edited, "Copier must leave the project's file as it was"
    assert (project / ".gitleaks.base.toml").read_text() == (ROOT / "template/.gitleaks.base.toml").read_text()

    assert post_update(project) == [
        "post-update: .gitleaks.toml now extends .gitleaks.base.toml (template-base decision 0006)",
        "post-update done",
    ]
    assert gitleaks.read_text() == BRAIN_MIGRATED + BRAIN_REGEX
    assert post_update(project) == ["post-update done"]
    assert gitleaks.read_text() == BRAIN_MIGRATED + BRAIN_REGEX
    assert_clean(project)


def test_gitleaks_unedited_0006_update(tmp_path: Path) -> None:
    """An allow-list with only base's lock-file entry keeps it: gitleaks rejects an empty allow-list."""
    project = pre_0006_project(tmp_path, "")
    update(project, ".copier-answers.base.yml")
    post_update(project)
    text = (project / ".gitleaks.toml").read_text()
    assert text == PRE_0006_GITLEAKS.replace("useDefault = true", 'path = ".gitleaks.base.toml"')
    assert_clean(project)


def test_gitleaks_hand_made_extend_still_fails(tmp_path: Path) -> None:
    """post-update.sh rewrites only an [extend] table's `useDefault = true` line; anything else
    is left for a human, and the contract check keeps failing until it extends base."""
    project = pre_0006_project(tmp_path, "")
    gitleaks = project / ".gitleaks.toml"
    hand_made = gitleaks.read_text().replace("[extend]\nuseDefault = true\n", "extend = { useDefault = true }\n")
    gitleaks.write_text(hand_made)
    commit(project)
    update(project, ".copier-answers.base.yml")
    assert post_update(project) == ["post-update done"]
    assert gitleaks.read_text() == hand_made
    result = checks(commit(project))
    assert result.returncode != 0 and 'path = ".gitleaks.base.toml"' in result.stdout, result.stdout + result.stderr


def test_gitleaks_project_entries_never_conflict(tmp_path: Path) -> None:
    """Base changes its allow-list and the seed; the project's .gitleaks.toml is never touched."""
    base, _, project = stacked(tmp_path)
    gitleaks = project / ".gitleaks.toml"
    edited = gitleaks.read_text() + '\n[[allowlists]]\ndescription = "ours"\nstopwords = ["not-a-secret"]\n'
    gitleaks.write_text(edited)
    commit(project)
    release(base, "v1.0.1", "template/.gitleaks.base.toml", "package-lock\\.json", "package-lock\\.json|Cargo\\.lock")
    release(base, "v1.0.2", "template/.gitleaks.toml", "# [[allowlists]]", "# [[allowlists]]  # one per reason")
    update(project, ".copier-answers.base.yml")
    assert answers(project, "base")["_commit"] == "v1.0.2"
    assert gitleaks.read_text() == edited
    assert "Cargo\\.lock" in (project / ".gitleaks.base.toml").read_text()
    assert_clean(project)


# Decision 0011: a template-owned file's conflicts resolve to the template's side.

GUARDED = "runs-on: ${{ github.event.repository.private && vars.CI_RUNNER || 'ubuntu-latest' }}"
UNGUARDED = "runs-on: ${{ vars.CI_RUNNER || 'ubuntu-latest' }}"
LIMIT = "timeout-minutes: ${{ fromJSON(vars.CI_TIMEOUT_MINUTES || '15') }}"
CI_PATH = ".github/workflows/base-ci.yml"
TITLE_PATH = ".github/workflows/pr-title.yml"


def pin(version: str, sha: str = "0" * 40) -> str:
    return f"astral-sh/setup-uv@{sha} # v{version}"


def conflicted_update(tmp_path: Path, path: str, old: str, ours: str, theirs: str) -> tuple[Path, Path]:
    """The project changes `old` to `ours` in `path`, base v1.0.1 to `theirs`; the update is left unresolved."""
    base, _, project = stacked(tmp_path)
    file = project / path
    assert old in file.read_text()
    file.write_text(file.read_text().replace(old, ours))
    commit(project)
    release(base, "v1.0.1", f"template/{path}.jinja" if path.endswith("-ci.yml") else f"template/{path}", old, theirs)
    update(project, ".copier-answers.base.yml")
    assert sh("git", "ls-files", "-u", cwd=project), "expected Copier to leave an unmerged entry"
    return base, project


def test_a_hand_edited_runs_on_takes_the_templates_side(tmp_path: Path) -> None:
    """The unguarded switch against base's guard and a new limit: the template's lines, nothing unmerged,
    nothing left for stage-conflicts.sh, checks pass, and the report names the dropped line."""
    old = f"    {GUARDED}\n    {LIMIT}\n"
    new_limit = LIMIT.replace("'15'", "'20'")
    _, project = conflicted_update(tmp_path, TITLE_PATH, old, f"    {UNGUARDED}\n    {LIMIT}\n",
                                   f"    {GUARDED}\n    {new_limit}\n")  # fmt: skip
    assert "<<<<<<<" in (project / TITLE_PATH).read_text()
    report = tmp_path / "owned-conflicts.md"
    out = sh("sh", "scripts/post-update.sh", cwd=project, env={"OWNED_CONFLICTS_REPORT": str(report)})
    text = (project / TITLE_PATH).read_text()
    assert f"    {GUARDED}\n    {new_limit}\n" in text and UNGUARDED not in text
    assert sh("git", "ls-files", "-u", cwd=project) == ""
    assert sh("sh", "scripts/stage-conflicts.sh", cwd=project) == ""
    assert f"`{TITLE_PATH}`" in out and UNGUARDED in out and "the project's lines dropped" in out
    assert out.rstrip().endswith("post-update done") and report.read_text() == out.removesuffix("post-update done\n")
    assert_clean(project)
    # A second run changes nothing and says nothing.
    status = sh("git", "status", "--porcelain", cwd=project)
    assert post_update(project) == ["post-update done"]
    assert sh("git", "status", "--porcelain", cwd=project) == status


PINS = {
    "a newer project pin": (pin("10.4.0", "1" * 40), pin("10.3.4", "2" * 40), pin("10.4.0", "1" * 40), True),
    "an older project pin": (pin("10.3.0", "1" * 40), pin("10.3.4", "2" * 40), pin("10.3.4", "2" * 40), False),
    "the same version, another SHA": (pin("10.3.4", "1" * 40), pin("10.3.4", "2" * 40), pin("10.3.4", "2" * 40), False),
    "no version comment": (f"astral-sh/setup-uv@{'1' * 40}", pin("10.3.4", "2" * 40), pin("10.3.4", "2" * 40), False),
    "a ref that is not a SHA": (
        "astral-sh/setup-uv@v10.4.0 # v10.4.0",
        pin("10.3.4", "2" * 40),
        pin("10.3.4", "2" * 40),
        False,
    ),
    "the action twice on the project's side": (
        pin("10.4.0", "1" * 40) + "\n      - uses: " + pin("10.5.0", "3" * 40),
        pin("10.3.4", "2" * 40),
        pin("10.3.4", "2" * 40),
        False,
    ),
}


@pytest.mark.parametrize("case", sorted(PINS))
def test_pin_rule(tmp_path: Path, case: str) -> None:
    """The project's pin against the template's pin and its new env: line: the template's lines, and the
    project's SHA and comment only when its version is strictly higher."""
    ours, theirs, wanted, kept = PINS[case]
    old = f"      - uses: {SETUP_UV}\n        env:\n          UV_PYTHON_INSTALL_DIR"
    _, project = conflicted_update(
        tmp_path, CI_PATH, old, f"      - uses: {ours}\n        env:\n          UV_PYTHON_INSTALL_DIR",
        f"      - uses: {theirs}\n        env:\n          UV_NO_PROGRESS: '1'\n          UV_PYTHON_INSTALL_DIR",
    )  # fmt: skip
    out = sh("sh", "scripts/post-update.sh", cwd=project)
    text = (project / CI_PATH).read_text()
    assert f"      - uses: {wanted}\n        env:\n          UV_NO_PROGRESS: '1'\n" in text
    assert ("Kept the project's newer pin of `astral-sh/setup-uv`: v10.4.0 (the template has v10.3.4)" in out) is kept
    assert sh("git", "ls-files", "-u", cwd=project) == ""
    assert_clean(project)


def test_a_marker_the_project_removed_leaves_the_conflict(tmp_path: Path) -> None:
    """A file the project has made its own is never resolved: the markers stay, stage-conflicts.sh lists it."""
    base, _, project = stacked(tmp_path)
    file = project / TITLE_PATH
    first = file.read_text().splitlines()[0]
    assert "Template-owned: template-base" in first
    ours = file.read_text().replace(first, "# Ours now.").replace(GUARDED, UNGUARDED)
    file.write_text(ours)
    commit(project)
    release(
        base,
        "v1.0.1",
        f"template/{TITLE_PATH}",
        f"{GUARDED}\n    {LIMIT}",
        f"{GUARDED}\n    {LIMIT.replace('15', '20')}",
    )
    update(project, ".copier-answers.base.yml")
    out = sh("sh", "scripts/post-update.sh", cwd=project)
    assert "<<<<<<<" in file.read_text() and "# Ours now." in file.read_text()
    assert f"`{TITLE_PATH}`: no Template-owned marker" in out
    assert sh("sh", "scripts/stage-conflicts.sh", cwd=project).splitlines() == [TITLE_PATH]


def test_a_clean_update_reports_nothing(tmp_path: Path) -> None:
    base, _, project = stacked(tmp_path)
    release(base, "v1.0.1", "template/CLAUDE.md.jinja", "@AGENTS.md", "@AGENTS.md\n")
    update(project, ".copier-answers.base.yml")
    report = tmp_path / "owned-conflicts.md"
    assert sh("python3", "scripts/owned-conflicts.py", cwd=project, env={"OWNED_CONFLICTS_REPORT": str(report)}) == ""
    assert post_update(project) == ["post-update done"] and not report.exists()
