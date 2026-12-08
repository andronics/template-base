# 0011: Update-friendly workflows: the template's side wins in its own files

<!-- Add a line for this record to the index in docs/decisions/README.md (CI checks). -->

Status: Implemented
Date: 2026-12-08
Authors: Stephen Cox

## Context

Projects get template changes by `copier update --conflict inline`, weekly through `template-update.yml`,
one PR per template (0001). Copier replays the project's edits onto the new render; where the project and
the template changed the same lines, it leaves `<<<<<<< before updating` / `=======` /
`>>>>>>> after updating` markers, `scripts/stage-conflicts.sh` stages them, and `00-base.sh` fails CI until
someone resolves them by hand. The approval of the idea (2026-12-08) asks that this stop being a weekly
chore in template-owned workflows.

**What conflicted.** Four update PRs in three projects, opened 2026-11-09 to 2026-12-07, taking base v2.2.1
or v2.4.0 to v2.6.0 and template-python v2.4.6 to v2.8.0. The evidence is kept outside this public
repository. They hold ten conflicted hunks, nine of them in template-owned files under
`.github/workflows/` and `scripts/`:

| Cause | Hunks | Project's side | Template's side | How a person resolved it |
|---|---|---|---|---|
| A hand edit to `runs-on` | 4 (`base-ci.yml`'s `ci` and `metadata`, `pr-title.yml`, `template-update.yml`'s `plan`) | `runs-on: ${{ vars.CI_RUNNER \|\| 'ubuntu-latest' }}`, the unguarded switch, made before base released it | the guard and the limit (0009); `plan` hosted with a 5-minute limit | The template's side, every time |
| A Dependabot pin bump | 3 (`base-ci.yml`'s `checks` in two projects, `stack-ci.yml`'s Test in one) | `astral-sh/setup-uv@… # v10.4.0` | `setup-uv@… # v10.3.3` plus new `env:`/`with:` lines around it | The template's lines with **the project's newer pin**, every time |
| A hand edit to a tool step | 2 (`base-ci.yml`'s actionlint step, `scripts/check-docs-secrets.sh`) | a local binary-first version of the step | base's own binary-first version (`check-workflows.sh`, `find_tool`) | The template's side, every time |
| release-please's version in `pyproject.toml` (template-python, project-owned content) | 1 | the released version | `0.0.0` | The project's side. **Not in this record** |

No project had hand-edited `timeout-minutes`: the limits arrived from the template (0009) and conflicted
only because they sat next to an edited `runs-on`.

What follows from it:

- **Every hunk in a template-owned file was resolved the same way:** the template's lines, except that an
  action pin the project had already moved further kept the project's ref. A rule a person applies the same
  way nine times out of nine can be applied by a script.
- **The `runs-on` cause is mostly gone already.** Since 0009 a project chooses its runner with `CI_RUNNER`
  and its limit with `CI_TIMEOUT_MINUTES`, so it has no reason left to edit those lines. Projects that edited
  them before 0009 still meet one conflict each. The contract requires the guard's exact text in a
  template-owned job (0009, `GUARD` in `base-contract.py`), so the project's side could never have stayed.
- **The pin cause recurs.** Every stack overlay's `dependabot.yml` (a slot base requires to hold
  `github-actions`, 0001) bumps action pins in every workflow, template-owned ones included, and the
  templates' own pins move later, by Renovate (0002). The next template change on or next to a pinned line
  conflicts whenever the two pins differ. When Dependabot and the template make the identical bump, Copier
  merges it cleanly (`tests/test_update.py::test_a_pin_the_project_bumped_first`); when they differ, it is a
  conflict (`test_a_conflict_is_staged_for_the_pr`).

Constraints:

- **No live dependency on template-base** (0009 section 1): no reusable workflow and no composite action
  called from it. New logic is a copied, template-owned script called by thin YAML.
- **One owner per file** (0001). A template-owned file carries `Template-owned: template-<name>` in its first
  12 lines; the contract reads that marker in `.github/workflows/*` and `scripts/**` (`owned_files`).
  Projects' `AGENTS.md` already says of these files: "never edit; fixes come by update PR".
- **Base never names an overlay** (0001). Whatever resolves conflicts must work on any template's files by
  their marker.
- **`template-update.yml` runs from the project's `main`,** so a change to it takes effect one update after
  the release that ships it. `scripts/post-update.sh` runs from the freshly updated tree, so a change to it
  takes effect in the very update that ships it (0008).
- **Copier leaves conflicted files unmerged in git's index** (`git ls-files -u`), which is how
  `stage-conflicts.sh` finds them.

## Decision

### 1. A template-owned file's conflicts resolve to the template's side

A new template-owned script, **`scripts/owned-conflicts.py`** (base, stdlib only), resolves inline
conflicts in template-owned workflows and scripts after an update. It never decides pass or fail: it exits 0
on every path, and anything it doesn't resolve is left exactly as Copier left it, for a person, as today.

**Which files.** All of these, or the file is left alone:

- git lists it as unmerged (`git diff --name-only --diff-filter=U -z`);
- it is under `.github/workflows/` and ends `.yml` or `.yaml`, or it is under `scripts/`: the folders the
  contract reads markers in;
- it is a regular file inside the repository, not a symbolic link;
- the `Template-owned: template-<name>` marker is in the first 12 lines of **both** sides: the project's
  version (outside text plus every "before" side) and the template's (outside text plus every "after"
  side). A project that removed the marker has made the file its own; a template that dropped it no longer
  owns it.

Everything else (a project's own workflow, `AGENTS.md`, `.gitignore`, a slot such as `dependabot.yml`,
`pyproject.toml`) is never touched: projects are expected to edit those, and a conflict there needs a
person.

**The marker grammar it accepts,** exactly what Copier writes with `--conflict inline`, LF line endings:

```text
<<<<<<< before updating
(the project's lines)
=======
(the template's lines)
>>>>>>> after updating
```

A file with anything else is left alone and named as "left for a person", with the reason: a marker line
with other text, a `|||||||` section, a hunk without its `=======` or its end, a second `<<<<<<<` or
`=======` inside a hunk, a `>>>>>>>` outside one, a CR before a marker's newline, or text that isn't UTF-8.
A `=======` line outside a hunk is ordinary text. The file is resolved whole or not at all.

**How a hunk resolves.** The template's lines, with one exception, the action pin:

- A pin line is `uses: <owner>/<repo>[/<path>]@<40 hex> # v<N>[.<N>[.<N>]]`, optionally after `- `: the form
  the templates' rule requires ("pin actions to commit SHAs, with the version in a trailing comment").
- For each pin line on the template's side, if the project's side of the same hunk has **exactly one** pin
  line for the same action, both versions parse, and the project's is **strictly higher** (compared as
  numbers, missing parts as 0), the template's line keeps its own text but takes the project's SHA and
  version comment.
- Otherwise the template's pin stands: same or lower version, a version that doesn't parse (`# main`,
  `# v1.2.3-rc1`, no comment), a ref that isn't a 40-character SHA, or the action twice on the project's side.

So the project never goes back to an older pin of an action it had already moved, and gains every other
line the template changed. The template's `env:`, `with:` and comments next to a pin are kept, as people
kept them.

**After resolving a file,** it writes the file (keeping its mode) and stages it with `git add -- <path>`, so
`stage-conflicts.sh` no longer lists it. A second run finds nothing unmerged and changes nothing.

**What it reports,** on standard output, and appended as Markdown to the file named by
`OWNED_CONFLICTS_REPORT` when that variable is set:

- each resolved file, and for each hunk the project's lines it dropped (up to 20 per hunk, then "and N more")
  in a fence longer than any backtick run in them;
- each pin it kept from the project: the action, the project's version and the template's;
- each file left for a person, with the reason.

Under GitHub Actions it also prints one `::notice::` per resolved file. It reads and writes nothing else
and calls nothing over the network.

### 2. Where it runs

- **`scripts/post-update.sh`** runs it first, before base's migrations and the drop-ins:
  `python3 scripts/owned-conflicts.py`. post-update.sh runs after every template's update, in CI and locally,
  so every template's files are covered (an overlay's update is covered once the project has merged the base
  release that ships the script), and the release that ships it resolves its own update's conflicts.
  Resolving first also lets the drop-ins run on clean files: one of the four PRs had its post-update step
  fail on markers.
- **`template-update.yml`**: the `scripts/post-update.sh` step sets
  `OWNED_CONFLICTS_REPORT: ${{ runner.temp }}/owned-conflicts.md`, and the PR body gains a section,
  **"Taken from the template"**, with that report, cut at 20,000 characters with a pointer to the run log.
  The report holds the project's text, so the step writes it to `GITHUB_ENV` with a random delimiter, never
  a fixed one. The existing "Conflicts to resolve" list is unchanged and now holds only what is left.
- **`copier.yml`'s `_message_after_update`** becomes: "Next: run sh scripts/post-update.sh (it takes the
  template's side in conflicts in its own workflows and scripts), resolve any <<<<<<< markers left, review
  git diff and commit."

Every change it makes lands in the update PR, reviewed and run through CI like the rest of the update; none
reaches `main` any other way.

### 3. What stays as it is

- **The guard's exact text** in the contract (0009). A looser match would let a guard that looks right
  through, and an equivalent hand-written form would still conflict on the next update.
- **Dependabot keeps bumping pins in template-owned workflows.** Section 1's pin rule keeps a newer pin
  through an update, and security bumps reach projects without waiting for a template release.
- **No per-job runner or limit variables.** No project has needed one; `CI_RUNNER` unset sends every guarded
  job hosted.
- **No AI-facing file changes.** The budget is untouched; `AGENTS.md` already says template-owned files are
  never edited.

### 4. Tests

In `tests/test_update.py`, offline, with the staged templates the existing tests use; each runs
`copier update` as `template-update.yml` does, then `sh scripts/post-update.sh`:

- **A hand-edited `runs-on`** (the unguarded switch) against base adding the guard and the limit: the file
  holds the template's lines, no markers, nothing unmerged, `stage-conflicts.sh` prints nothing, checks pass,
  and the report names the dropped line.
- **A newer project pin** (v10.4.0 against the template's v10.3.3 plus new `env:` lines): the project's SHA
  and comment, the template's other lines.
- **An older project pin**, **an equal version with a different SHA**, **a pin without a version comment**,
  **a non-SHA ref** and **the action twice on the project's side**: the template's pin each time.
- **Left alone, markers and all, still listed by `stage-conflicts.sh`:** a conflict in a project's own
  (unmarked) workflow; in a template-owned file outside the two folders; in a file whose marker the project
  removed; in a symbolic link; and each grammar breaker in section 1.
- **A file with two hunks**, one resolvable and one not: left whole.
- **A second run** changes nothing; **a clean update** reports nothing.
- **The report** under `OWNED_CONFLICTS_REPORT`, with a dropped line containing triple backticks and a line
  equal to the old fixed `GITHUB_ENV` delimiter.
- `test_a_conflict_is_staged_for_the_pr` keeps testing `stage-conflicts.sh` alone; the existing contract,
  render and budget tests stay green; actionlint passes on the changed `template-update.yml`.

## Alternatives considered

- **Reusable workflows or composite actions in template-base,** so projects hold no copy to conflict:
  every project's CI takes a live dependency on template-base and a pin that drifts. *Rejected* in 0009;
  not re-proposed.
- **Template-owned workflows made project-owned (`_skip_if_exists`):** no conflicts, but projects stop
  getting fixes, the runner guard included. *Rejected.*
- **`copier recopy --overwrite` for every update:** drops every project edit in every file, slots and
  composite files included, and pins go back to the template's. *Rejected.*
- **The template's side in every conflicted file:** drops a project's entries in files it is meant to edit
  (`.gitignore`, `.pre-commit-config.yaml`, `dependabot.yml`, `pyproject.toml`). *Rejected* for the marker
  and folder rule.
- **The template's side for pins too:** the project goes back to an older pin, and Dependabot opens the same
  bump again next week; every person who resolved these kept the newer pin. *Rejected.*
- **Dependabot's `exclude-paths` for template-owned workflows,** so only the template moves their pins: a new
  entry base would need in every stack overlay's `dependabot.yml` slot; GitHub documents it for version
  updates without saying it works for `github-actions` or for single workflow files; and routine pin bumps
  in those files would reach projects only with a template release. *Rejected for now;* open question 4.
- **A looser contract match for the guard:** see section 3. *Rejected.*
- **Per-job runner variables (`CI_RUNNER_<JOB>`):** no project needs one. *Rejected.*
- **Running the script from `template-update.yml` only:** it would take effect one update late and never
  locally. *Rejected* for post-update.sh.
- **Proposing the resolution as a PR comment, not applying it:** a person still edits every week, and the
  applied change is reviewed in the PR anyway. *Rejected.*

These rejected options go into TODO.md's "Decided against" list.

## Consequences

- **Update PRs in template-owned files open green** where the only conflicts are hand edits the template
  supersedes or pin races; the "Taken from the template" section says what was dropped and kept.
- **A deliberate project edit in a template-owned file is dropped when it conflicts,** and named in the PR.
  It belongs in a variable (`CI_RUNNER`, `CI_TIMEOUT_MINUTES`), a drop-in (`checks.d/`, `post-update.d/`,
  `bootstrap.d/`, 0008), or the project's own workflow. An edit that doesn't conflict survives Copier's merge,
  as today. The dropped text stays in the project's history.
- **What a person still resolves:** conflicts in project-owned or composite files, and any file the script
  can't read with certainty.
- **Overlays change nothing.** The script works from markers; their files are covered once a project has
  base's release.

**Rollout,** each step its own PR, reviewed with green CI, after the hold on template repositories lifts:

1. This record, as `docs(decisions):`.
2. One `feat:` PR here: `scripts/owned-conflicts.py`, its call in `post-update.sh`, the `template-update.yml`
   report, the `_message_after_update` text, the tests, the README paragraph on updates, and the TODO lines.
   `feat:` because projects gain behaviour; it releases as the next minor version.
3. Projects take it with their next base update PR. That update's own conflicts in template-owned files are
   resolved by its new `post-update.sh`; its PR body gains the report section from the update after, when
   the project's `main` has the new `template-update.yml`. An update PR already open is refreshed by the
   next weekly run (one branch per template).

**Rollback.** In template-base: revert as `fix:` and release; projects take the revert with their next
update and resolve by hand again. In a project before then: the script's changes are in the update PR, so
they can be edited or undone there before it merges.

## Open questions

1. **Scripts as well as workflows?** The approval names workflows; two of the nine hunks were in
   `scripts/` (one script, one step calling a script). *Recommended: yes.* The contract already treats both
   folders as template-owned by marker, and the resolution was the same.
2. **Keep the project's newer pin, or always the template's?** *Recommended: keep the newer pin,* as
   section 1 says. Every person who resolved these did, and the alternative downgrades an action and
   reopens a Dependabot PR every week.
3. **Run in `post-update.sh` rather than only `template-update.yml`?** *Recommended: post-update.sh.* It takes
   effect in the release that ships it and works for a local `copier update` too.
4. **Dependabot `exclude-paths` for template-owned workflows later?** *Recommended: not now.* Revisit only if
   the pin rule proves noisy, after a test repository shows that `exclude-paths` excludes single workflow
   files for `github-actions`.
5. **A project opt-out (a variable that turns the script off)?** *Recommended: no.* Every change is in a
   reviewed PR, and a project that wants a different line in a template-owned file is already outside the
   ownership rule.
6. **The `pyproject.toml` version conflict** (template-python renders `version = "0.0.0"` in a line
   release-please owns). *Recommended: out of this record;* a question for template-python.

## Change log

| Date | Change |
|---|---|
| 2026-12-08 | Proposed. |
| 2026-12-08 | Implemented by PR 83 (merged 2026-12-08), released in template-base 2.7.0 (release PR 81, merged 2026-12-08). |
