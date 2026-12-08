"""scripts/owned-conflicts.py (decision 0011) on hand-made conflicts: every grammar breaker and every
reason to leave a file alone, the report, and the step that carries it into the update PR.

The Copier end to end cases (an edited `runs-on`, the pin rules) are in test_update.py. Here a
repository gets real unmerged index entries from a real merge, then the working tree files are
overwritten with the text Copier would have left.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from stacking import GIT, ROOT, project_env, sh

SCRIPT = ROOT / "template/scripts/owned-conflicts.py"
STAGE = ROOT / "template/scripts/stage-conflicts.sh"
BEFORE, SEP, AFTER = "<" * 7 + " before updating", "=" * 7, ">" * 7 + " after updating"
HEAD = "# Template-owned: template-base\n"
PIN = "      - uses: astral-sh/setup-uv@{sha} # v{version}\n"
OLD = PIN.format(sha="a" * 40, version="10.3.3")
NEWER = PIN.format(sha="b" * 40, version="10.4.0")


def hunk(mine: str, theirs: str) -> str:
    return f"{BEFORE}\n{mine}{SEP}\n{theirs}{AFTER}\n"


def conflicted(tmp_path: Path, files: dict[str, str | bytes]) -> Path:
    """A repository where each path is unmerged, its working tree file then written as `files` says."""
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    (repo / "scripts").mkdir()
    shutil.copy(SCRIPT, repo / "scripts/owned-conflicts.py")
    shutil.copy(STAGE, repo / "scripts/stage-conflicts.sh")
    sh("git", "init", "-q", "-b", "main", cwd=repo)
    paths = [p for p in files if p != "link"]
    for p in paths:
        (repo / p).parent.mkdir(parents=True, exist_ok=True)
        (repo / p).write_text("one\n")
    sh("git", "add", *paths, cwd=repo)
    sh(*GIT, "commit", "-qm", "base", cwd=repo)
    sh("git", "switch", "-qc", "a", cwd=repo)
    for side in ("a", "b"):
        for p in paths:
            (repo / p).write_text(f"{side}\n")
        sh(*GIT, "commit", "-qam", side, cwd=repo)
        if side == "a":
            sh("git", "switch", "-q", "main", cwd=repo)
    merge = subprocess.run([*GIT, "merge", "a"], cwd=repo, capture_output=True, text=True, check=False)
    assert merge.returncode == 1, merge.stdout + merge.stderr
    for p, content in files.items():
        if p == "link":
            continue
        data = content.encode() if isinstance(content, str) else content
        (repo / p).write_bytes(data)
    return repo


def run(repo: Path, **env: str) -> subprocess.CompletedProcess[str]:
    result = subprocess.run([sys.executable, "scripts/owned-conflicts.py"], cwd=repo, capture_output=True,
                            text=True, env=project_env({"OWNED_CONFLICTS_REPORT": "", **env}), check=False)  # fmt: skip
    assert result.returncode == 0, result.stdout + result.stderr
    return result


def unmerged(repo: Path) -> list[str]:
    return sorted({line.split("\t")[1] for line in sh("git", "ls-files", "-u", cwd=repo).splitlines()})


OWNED = "scripts/x.sh"


def test_resolves_to_the_template_and_stages_it(tmp_path: Path) -> None:
    text = HEAD + "a\n" + hunk("mine 1\nshared\n", "theirs 1\nshared\ntheirs 2\n") + "b\n" + hunk("x\n", "")
    repo = conflicted(tmp_path, {OWNED: text, "scripts/other.sh": "plain\n"})
    (repo / OWNED).chmod(0o755)
    out = run(repo)
    assert (repo / OWNED).read_text() == HEAD + "a\ntheirs 1\nshared\ntheirs 2\nb\n"
    assert (repo / OWNED).stat().st_mode & 0o777 == 0o755
    assert unmerged(repo) == ["scripts/other.sh"], "the resolved file is staged, the other left"
    assert sh("sh", "scripts/stage-conflicts.sh", cwd=repo).splitlines() == ["scripts/other.sh"]
    assert "`scripts/x.sh`" in out.stdout and "mine 1" in out.stdout and "Hunk at line 3" in out.stdout
    assert "`scripts/other.sh`: git lists it as unmerged but it has no conflict markers" in out.stdout


def test_a_second_run_and_a_clean_tree_report_nothing(tmp_path: Path) -> None:
    repo = conflicted(tmp_path, {OWNED: HEAD + hunk("m\n", "t\n")})
    report = tmp_path / "report.md"
    assert run(repo, OWNED_CONFLICTS_REPORT=str(report)).stdout
    after, mode = (repo / OWNED).read_bytes(), (repo / OWNED).stat().st_mode
    report.unlink()
    second = run(repo, OWNED_CONFLICTS_REPORT=str(report))
    assert second.stdout == "" and second.stderr == "" and not report.exists()
    assert (repo / OWNED).read_bytes() == after and (repo / OWNED).stat().st_mode == mode
    clean = tmp_path / "clean"
    clean.mkdir()
    (clean / "scripts").mkdir()
    shutil.copy(SCRIPT, clean / "scripts/owned-conflicts.py")
    sh("git", "init", "-q", cwd=clean)
    assert run(clean, OWNED_CONFLICTS_REPORT=str(report)).stdout == "" and not report.exists()


def test_exits_zero_outside_a_repository(tmp_path: Path) -> None:
    (tmp_path / "scripts").mkdir()
    shutil.copy(SCRIPT, tmp_path / "scripts/owned-conflicts.py")
    done = run(tmp_path, GIT_CEILING_DIRECTORIES=str(tmp_path.parent))
    assert done.stdout == "" and "stopped" in done.stderr


BREAKERS = {
    "other text on the opening marker": (
        f"{BEFORE}\nm\n{SEP}\nt\n{AFTER}\n".replace("before updating", "HEAD"),
        "line with other text",
    ),
    "other text on the closing marker": (f"{BEFORE}\nm\n{SEP}\nt\n{AFTER} (x)\n", "line with other text"),
    "a diff3 section": (f"{BEFORE}\nm\n{'|' * 7} base\nb\n{SEP}\nt\n{AFTER}\n", "`|||||||` section"),
    "no separator": (f"{BEFORE}\nm\n{AFTER}\n", "without its `=======`"),
    "no end": (f"{BEFORE}\nm\n{SEP}\nt\n", "without its end"),
    "no separator and no end": (f"{BEFORE}\nm\n", "without its `=======`"),
    "a second opening marker": (f"{BEFORE}\nm\n{BEFORE}\nn\n{SEP}\nt\n{AFTER}\n", "second `<<<<<<<`"),
    "a second separator": (f"{BEFORE}\nm\n{SEP}\nt\n{SEP}\nu\n{AFTER}\n", "second `=======`"),
    "a closing marker outside a hunk": (f"x\n{AFTER}\n", "outside a hunk"),
    "a CR on the opening marker": (f"{BEFORE}\r\nm\n{SEP}\nt\n{AFTER}\n", "CR before"),
    "a CR on the separator": (f"{BEFORE}\nm\n{SEP}\r\nt\n{AFTER}\n", "CR before"),
    "a CR on the closing marker": (f"{BEFORE}\nm\n{SEP}\nt\n{AFTER}\r\n", "CR before"),
}


@pytest.mark.parametrize("name", sorted(BREAKERS))
def test_a_grammar_breaker_leaves_the_file_whole(tmp_path: Path, name: str) -> None:
    body, reason = BREAKERS[name]
    good = hunk("m\n", "t\n")
    text = (HEAD + good + "between\n" + body).encode()
    repo = conflicted(tmp_path, {OWNED: text.decode()} if "\r" not in body else {OWNED: text})
    out = run(repo)
    assert (repo / OWNED).read_bytes() == text, "one resolvable hunk and one not: the file stays whole"
    assert unmerged(repo) == [OWNED]
    assert sh("sh", "scripts/stage-conflicts.sh", cwd=repo).splitlines() == [OWNED]
    assert "Left for a person" in out.stdout and reason in out.stdout, out.stdout


def test_a_separator_outside_a_hunk_is_ordinary_text(tmp_path: Path) -> None:
    repo = conflicted(tmp_path, {OWNED: HEAD + f"{SEP}\n" + hunk("m\n", "t\n") + f"{SEP}\n"})
    run(repo)
    assert (repo / OWNED).read_text() == HEAD + f"{SEP}\nt\n{SEP}\n"


def test_text_that_is_not_utf8_is_left(tmp_path: Path) -> None:
    text = HEAD.encode() + hunk("m\n", "t\n").encode() + b"\xff\xfe\n"
    repo = conflicted(tmp_path, {OWNED: text})
    out = run(repo)
    assert (repo / OWNED).read_bytes() == text and "not UTF-8" in out.stdout


@pytest.mark.parametrize(
    ("path", "text", "named"),
    [
        ("scripts/y.sh", hunk("m\n", "t\n"), "no Template-owned marker"),  # the project's own file
        ("scripts/y.sh", HEAD + hunk("m\n", "t\n"), None),  # control: resolved
        ("scripts/y.sh", hunk(HEAD, "# edited\n"), "no Template-owned marker"),  # the project removed it
        ("scripts/y.sh", hunk("# edited\n", HEAD), "no Template-owned marker"),  # the template dropped it
        ("scripts/y.sh", "a\n" * 12 + HEAD + hunk("m\n", "t\n"), "no Template-owned marker"),  # past line 12
        (".github/workflows/z.txt", HEAD + hunk("m\n", "t\n"), ""),  # not .yml
        (".github/workflows/sub/z.yml", HEAD + hunk("m\n", "t\n"), ""),  # not directly in the folder
        ("docs/z.sh", HEAD + hunk("m\n", "t\n"), ""),  # a template-owned file outside the two folders
        ("AGENTS.md", HEAD + hunk("m\n", "t\n"), ""),
    ],
)
def test_files_it_does_not_own_are_left(tmp_path: Path, path: str, text: str, named: str | None) -> None:
    repo = conflicted(tmp_path, {path: text})
    out = run(repo)
    if named is None:
        assert unmerged(repo) == [] and (repo / path).read_text().endswith("t\n")
    else:
        assert unmerged(repo) == [path] and (repo / path).read_text() == text
        assert (named in out.stdout) if named else out.stdout == ""


def test_a_symbolic_link_is_left(tmp_path: Path) -> None:
    repo = conflicted(tmp_path, {OWNED: "x\n"})
    (repo / OWNED).unlink()
    (repo / "target.sh").write_text(HEAD + hunk("m\n", "t\n"))
    (repo / OWNED).symlink_to("../target.sh")
    out = run(repo)
    assert (repo / "target.sh").read_text() == HEAD + hunk("m\n", "t\n")
    assert unmerged(repo) == [OWNED] and "symbolic link" in out.stdout


def test_a_path_through_a_symbolic_link_is_left(tmp_path: Path) -> None:
    repo = conflicted(tmp_path, {"scripts/real/x.sh": HEAD + hunk("m\n", "t\n")})
    shutil.move(repo / "scripts/real", repo / "real")
    (repo / "scripts/real").symlink_to("../real")
    out = run(repo)
    assert (repo / "real/x.sh").read_text() == HEAD + hunk("m\n", "t\n") and "symbolic link" in out.stdout


def test_a_file_that_is_not_there_is_left(tmp_path: Path) -> None:
    repo = conflicted(tmp_path, {OWNED: "x\n"})
    (repo / OWNED).unlink()
    out = run(repo)
    assert unmerged(repo) == [OWNED] and "not a regular file" in out.stdout


def pin_case(tmp_path: Path, mine: str, theirs: str) -> tuple[str, str]:
    repo = conflicted(tmp_path, {OWNED: HEAD + hunk(mine, theirs)})
    out = run(repo)
    return (repo / OWNED).read_text().removeprefix(HEAD), out.stdout


def test_a_newer_project_pin_is_kept(tmp_path: Path) -> None:
    text, out = pin_case(tmp_path, NEWER, OLD + "        env:\n          A: b\n")
    assert text == NEWER + "        env:\n          A: b\n"
    assert "Kept the project's newer pin of `astral-sh/setup-uv`: v10.4.0 (the template has v10.3.3)" in out
    assert "no project line dropped" in out


@pytest.mark.parametrize(
    ("mine", "theirs"),
    [
        (PIN.format(sha="b" * 40, version="10.3.0"), OLD),  # older
        (PIN.format(sha="b" * 40, version="10.3.3"), OLD),  # equal version, another SHA
        (PIN.format(sha="b" * 40, version="10.3"), OLD),  # older once missing parts are 0
        (f"      - uses: astral-sh/setup-uv@{'b' * 40}\n", OLD),  # no version comment
        (f"      - uses: astral-sh/setup-uv@{'b' * 40} # main\n", OLD),
        (PIN.format(sha="b" * 40, version="10.4.0-rc1"), OLD),  # does not parse
        ("      - uses: astral-sh/setup-uv@v10.4.0 # v10.4.0\n", OLD),  # not a SHA
        (NEWER + NEWER.replace("b" * 40, "c" * 40), OLD),  # the action twice on the project's side
        (NEWER.replace("setup-uv", "other"), OLD),  # another action
    ],
)
def test_otherwise_the_templates_pin_stands(tmp_path: Path, mine: str, theirs: str) -> None:
    text, out = pin_case(tmp_path, mine, theirs)
    assert text == theirs and "Kept the project's" not in out


def test_pin_versions_compare_as_numbers(tmp_path: Path) -> None:
    older = PIN.format(sha="a" * 40, version="9.9.9")
    for project, template, kept in (("10.0", "9.9.9", True), ("1.10.0", "1.9.0", True), ("v1", "1.0.1", False)):
        mine = PIN.format(sha="b" * 40, version=project.removeprefix("v"))
        theirs = older.replace("9.9.9", template)
        text, _ = pin_case(tmp_path / template, mine, theirs)
        assert (text == mine) is kept, (project, template)


def test_each_template_pin_is_compared_on_its_own(tmp_path: Path) -> None:
    other = "      - uses: actions/checkout@{sha} # v{version}\n"
    mine = NEWER + other.format(sha="d" * 40, version="7.0.0")
    theirs = other.format(sha="e" * 40, version="7.0.1") + OLD + OLD.replace("setup-uv", "cache")
    text, _ = pin_case(tmp_path, mine, theirs)
    assert text == (other.format(sha="e" * 40, version="7.0.1") + NEWER + OLD.replace("setup-uv", "cache"))


def test_the_report(tmp_path: Path) -> None:
    mine = "````\nCONFLICTS_NOTE_EOF\n```\n" + "".join(f"old {n}\n" for n in range(25))
    repo = conflicted(tmp_path, {OWNED: HEAD + hunk(mine, "new\n"), "scripts/y.sh": HEAD + "x\n" + BEFORE + "\n"})
    report = tmp_path / "report.md"
    report.write_text("earlier\n")
    out = run(repo, OWNED_CONFLICTS_REPORT=str(report))
    assert report.read_text() == "earlier\n" + out.stdout, "appended, and the same Markdown"
    text = out.stdout
    assert "old 0\n" in text and "old 16\n" in text and "old 17\n" not in text
    assert "and 8 more" in text, "25 + 3 lines, 20 shown"
    assert re.search(r"^`{5}\n````\nCONFLICTS_NOTE_EOF\n```\nold 0\n(old \d+\n)+`{5}\nand 8 more$", text, re.M), text
    assert "- `scripts/y.sh`: a hunk without its `=======`" in text
    assert "::" not in text


def test_under_actions_commands_in_the_report_are_switched_off(tmp_path: Path) -> None:
    mine = "::error::injected\n##[add-mask]x\n"
    repo = conflicted(tmp_path, {OWNED: HEAD + hunk(mine, "t\n")})
    lines = run(repo, GITHUB_ACTIONS="true").stdout.splitlines()
    stop = next(i for i, line in enumerate(lines) if line.startswith("::stop-commands::"))
    token = lines[stop].removeprefix("::stop-commands::")
    resume = lines.index(f"::{token}::")
    assert stop < lines.index("::error::injected") < resume
    assert lines[resume + 1].startswith("::notice::scripts/x.sh") and len(lines) == resume + 2
    assert len(token) == 32


# The step that carries the report into the PR body.


def taken_step(project: Path) -> str:
    flow = yaml.safe_load((project / ".github/workflows/template-update.yml").read_text())
    steps = flow["jobs"]["update"]["steps"]
    step = next(s for s in steps if s.get("name") == "What was taken from the template")
    names = [s.get("name") for s in steps]
    assert names.index("scripts/post-update.sh") < names.index(step["name"]) < names.index("scripts/stage-conflicts.sh")
    post = next(s for s in steps if s.get("name") == "scripts/post-update.sh")
    assert post["env"]["OWNED_CONFLICTS_REPORT"] == step["env"]["OWNED_CONFLICTS_REPORT"]
    assert "${{ env.TAKEN_NOTE }}" in next(s for s in steps if s.get("id") == "pr")["with"]["body"]
    return step["run"]  # type: ignore[no-any-return]


def carry(project: Path, tmp_path: Path, report: str | None) -> str | None:
    """Run the step with a report; return the TAKEN_NOTE it wrote to GITHUB_ENV, or None."""
    env_file, path = tmp_path / "env", tmp_path / "owned-conflicts.md"
    env_file.write_text("")
    if report is not None:
        path.write_text(report)
    subprocess.run(["bash", "-e", "-c", taken_step(project)], cwd=tmp_path, check=True, capture_output=True,
                   env=project_env({"OWNED_CONFLICTS_REPORT": str(path), "GITHUB_ENV": str(env_file)}))  # fmt: skip
    written = env_file.read_text()
    if not written:
        return None
    match = re.fullmatch(r"TAKEN_NOTE<<(EOF_[0-9a-f]{32})\n(.*)\n\1\n", written, re.S)
    assert match, written
    return match.group(2)


def test_the_pr_note(project: Path, tmp_path: Path) -> None:
    assert carry(project, tmp_path, None) is None
    report = "#### `scripts/x.sh`\n\n````\nCONFLICTS_NOTE_EOF\n```\n````\n"
    note = carry(project, tmp_path, report)
    assert note is not None and note.startswith("### Taken from the template\n")
    assert note.endswith(report.rstrip("\n")) and "CONFLICTS_NOTE_EOF" in note


def test_the_pr_note_is_cut_inside_a_fence_and_closed(project: Path, tmp_path: Path) -> None:
    report = "#### `scripts/x.sh`\n\n````\n" + "".join(f"line {n:05d} " + "x" * 40 + "\n" for n in range(1000))
    report += "````\n#### after\n"
    note = carry(project, tmp_path, report)
    assert note is not None
    body = note.split("\n\n", 2)[2]
    assert 20000 - 200 < len(body) < 20000 + 300
    assert "line 00000" in body and "line 00999" not in body and "after" not in body
    cut = body.index("\n\n(Cut at 20,000 characters")
    assert body[:cut].endswith("\n````"), "the open fence is closed before the pointer to the log"


def test_the_delimiter_is_random(project: Path, tmp_path: Path) -> None:
    first, second = tmp_path / "a", tmp_path / "b"
    first.mkdir(), second.mkdir()
    env = []
    for where in (first, second):
        (where / "env").write_text("")
        (where / "r.md").write_text("x\n")
        subprocess.run(["bash", "-e", "-c", taken_step(project)], cwd=where, check=True, capture_output=True,
                       env=project_env({"OWNED_CONFLICTS_REPORT": str(where / "r.md"), "GITHUB_ENV": str(where / "env")}))  # fmt: skip
        env.append((where / "env").read_text().splitlines()[0])
    assert env[0] != env[1] and "CONFLICTS_NOTE_EOF" not in env[0]
    assert os.environ.get("GITHUB_ENV") != str(first / "env")
