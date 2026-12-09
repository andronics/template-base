# 0009: CI speed and safety defaults

<!-- Add a line for this record to the index in docs/decisions/README.md (CI checks). -->

Status: Approved (2026-12-01)
Date: 2026-12-01
Authors: Stephen Cox

## Context

Every project made from these templates should get bounded, visible and safe CI without choosing it. What
the seven template repositories do on `main` (checked 2026-12-01):

- **No time limits.** No CI job sets `timeout-minutes`, so GitHub's default of 360 minutes applies. The one
  exception is template-obsidian's scheduled `obsidian-brain-pull.yml` (30 and 10 minutes).
- **A merged runner switch is unreleased.** `c9f9b53` here (after v2.4.0) and `f68f1c9` in template-python
  (after v2.6.5) run the checks binary-first and send jobs to `runs-on: ${{ vars.CI_RUNNER || 'ubuntu-latest' }}`.
  Both are titled `ci:`, which release-please hides, so neither was released and no project reads
  `CI_RUNNER` yet. Here the switch covers every `base-ci.yml` job, `pr-title.yml` and the Dependabot
  auto-merge workflow; in template-python, `stack-ci.yml`'s Test, Breaking API, Integration and Markdown lint
  jobs and `python-wiki.yml`'s Docs-touched and Labels jobs. template-go, -typescript, -obsidian, -container
  and -actors hard-code `ubuntu-latest`.
- **The switch has no visibility guard.** A public repository that set `CI_RUNNER` would send its jobs,
  fork PRs included, to a self-hosted runner. Self-hosted runners serve private repositories only: that is
  the standing condition under which they were allowed. The runner itself is to have no `sudo` and no access
  to a Docker socket.
- **Hidden commit types.** release-please here hides `build`, `ci`, `test` and `chore`; `docs`, `refactor`,
  `perf` and `revert` cut a release too. `AGENTS.md` asks for `feat:`/`fix:` on template changes, but
  nothing enforces it in any template repository, which is how the switch went unreleased.
- **`ci` accepts every skip** (`success|skipped`), so a wrong skip condition would pass unnoticed.

Constraints:

- **Delivery.** Projects get changes by `copier update`, weekly through `template-update.yml`, one PR per
  template, base first. That workflow stays on a hosted runner by design: its App key must not reach a
  self-hosted one. Only the update App with the `workflows` permission can push a change to
  `.github/workflows/`; otherwise the workflow opens an issue asking for a local `copier update`.
- **A calling job can't carry a limit.** A job that calls a reusable workflow (`base-ci.yml`'s `stack`) takes
  only `name`, `uses`, `with`, `secrets`, `strategy`, `needs`, `if`, `concurrency` and `permissions`, so the
  limit goes on the jobs inside `stack-ci.yml` (actionlint 1.7.12 rejects `timeout-minutes` on a calling
  job).
- **Variables in job keys.** `jobs.<id>.timeout-minutes` and `runs-on` may read `vars`; an unset variable is
  an empty string, and a property missing from the event payload is an empty string too.
- **The contract is stdlib-only** (`base-contract.py`) and runs in `checks` and pre-commit, before anything
  is installed.

Five design choices were decided on 2026-12-01 by the arbiter, who decides design questions for the
maintainer: where the logic lives, the time limit, path skipping, keeping public repositories off
self-hosted runners, and when to release the switch. This record states them with every condition attached,
for approval. Nothing is built or released before it is approved.

## Decision

### 1. Where the logic lives: copied scripts with thin workflow YAML

New CI logic is a template-owned script in `scripts/`, called by a few lines of workflow YAML, as
`checks.d/` already is (0001). Projects have no live dependency on template-base: no reusable workflow and
no composite action is called from it. A change reaches a project by `copier update`.

- **No App gains a permission.** Where a project's update App lacks `workflows`, the project is updated
  locally, or gets the existing issue asking for it. Adding a permission to an App is a hands-on step for the
  maintainer and a question of its own.

### 2. Public repositories stay off self-hosted runners

**The guard.** Every template-owned job that may run on a self-hosted runner writes exactly:

```yaml
runs-on: ${{ github.event.repository.private && vars.CI_RUNNER || 'ubuntu-latest' }}
```

It is the runner label in `CI_RUNNER` only when the event says the repository is private and the variable
is set; otherwise `ubuntu-latest`. An unknown visibility goes hosted.

| Event | `github.event.repository.private` | The guard gives |
|---|---|---|
| `pull_request` (same-repository or fork) | the base repository's visibility | runner if private and set, else hosted |
| `push`, `workflow_dispatch` | present | the same |
| `schedule` | GitHub documents no payload, but scheduled runs have been seen carrying the repository object | the same; hosted if it is ever absent |
| `workflow_run` | the webhook payload carries `repository`; not yet seen in a run of these templates | the same; hosted if absent |
| `workflow_call` | the caller's event (a called workflow's `github` context is the caller's) | whatever the caller's event gives |

Where it applies:

- **Base, now:** `base-ci.yml`'s `secrets`, `personal-data`, `checks`, `workflows`, `ci` and `metadata`;
  `pr-title.yml`'s `conventional-commit`; the Dependabot auto-merge workflow's `automerge`. `base-ci.yml`'s
  `stack` is a calling job and takes no `runs-on`. `template-update.yml`'s `plan` and `update` stay
  `ubuntu-latest`.
- **template-python, in its own `fix:` PR that follows this record:** `stack-ci.yml`'s `test`,
  `api-breaking`, `integration` and `markdown`; `python-wiki.yml`'s `docs-touched` and `labels`. `manifests`,
  `publish`, the release workflow and tag check stay `ubuntu-latest`.
- **What an overlay must do:** use the guard, never `vars.CI_RUNNER` on its own, in every job that may run
  self-hosted, from the first commit that reads `CI_RUNNER`. A job that must stay hosted (it holds an App key,
  needs Docker, or pushes) writes `ubuntu-latest` with a comment saying why. The overlays without the switch
  adopt it later, each in its own PR with its jobs' tool list (section 9).

**The contract** (`base-contract.py`) checks it in every `.github/workflows/*.yml`, with the scan described
in section 4: a template-owned job whose `runs-on` mentions `CI_RUNNER` other than as the guard is an error;
in a project's own workflow, a warning. A `runs-on` naming `self-hosted` directly is a warning in either: a
hand edit, or a project's choice the guard can't protect.

**What the guard does not do.** It stops accidents, not attacks. A fork PR's run uses the workflow files
from the PR, so a fork can write `runs-on: [self-hosted]` itself. The controls are that no public repository
has a runner, and approval of outside contributors' runs:

- **The sweep check.** The platform's regular sweep covers every owner (user or organisation) that holds a
  project made from these templates (a repository with `.copier-answers.base.yml` at its root), and the
  owner of the template repositories. The owners are a list in the sweep's own configuration, kept outside
  this repository; an owner is added when its first project is made, and a listed owner the sweep can't read
  is reported as unknown. Within each owner it checks every non-archived repository, not only the projects,
  since a runner on any public repository is the exposure. It lists each one's visibility and its registered
  runners (`GET /repos/{owner}/{repo}/actions/runners`); for an
  organisation, also its runner groups (`GET /orgs/{org}/actions/runner-groups`), where a group that allows
  public repositories and has runners counts as a runner on each public repository. A public repository with
  a runner is a failure. An endpoint it can't read is reported as unknown, never as a pass. It is read-only
  and built as a check in the platform coordinator's local `meta platform` module (`/pool/local/actors/platform/meta-module/platform`, outside any repository). It runs on the access that exists: no
  token gains a scope for it. Adding `admin:org` is the maintainer's hands-on step and a question of its
  own. What it can't read stays unknown.
- **A public repository found with a runner** is reported to whoever keeps that repository and to the
  arbiter, and the runner comes off. Until it does, the repository requires approval for all outside
  contributors' workflow runs (`approval_policy: all_external_contributors`). That setting is a stopgap, not
  a way to keep the runner: a public repository with a runner stays a failure until the runner is gone.
- Approval on the seven template repositories is left as it is: they have no runner, so tightening it
  protects no machine.

### 3. The runner switch is released with its guard

- The guard lands here as one `fix:` PR: the guard in every job listed in section 2, the contract's guard
  rule, and tests that render base and assert both. Merged after this record is approved, it is the
  releasable commit that ships the switch (`c9f9b53`) and its guard together. template-python does the same
  in its own `fix:` PR for its jobs.
- **Before each release,** every project whose jobs will move (a private repository with `CI_RUNNER` set
  and a runner) has the tools its jobs need on that runner (the table below), or its keeper holds that
  project's update PR until they are.
- **The runner gets no `sudo` and no access to a Docker socket.** Either would undo the sandbox the runner
  was allowed on. So the scripts' Docker fallbacks are not available there: each pinned tool is installed in
  the runner's tools folder (`$CI_TOOLS_BIN`) or on its `PATH`.
- This record sets no variable and registers no runner.

The jobs the switch moves, and what each needs on the runner. Every job also needs `git` 2.18 or later
(older, `actions/checkout` downloads a tarball with no history) and network access to GitHub; JavaScript
actions run on the runner's own Node.

| Repository | Job | Needs on the runner | Runs with no `sudo` and no Docker socket? |
|---|---|---|---|
| base | Secret scan (`secrets`) | `bash`; gitleaks 8.30.1 | Yes, once gitleaks is installed |
| base | Personal data guard | `python3` | Yes |
| base | Checks | `python3`, `sh`; uv (`setup-uv` installs it into the runner's tool cache); each stack's `checks.d/` drop-in, which today needs only `python3` and `uv` | Yes |
| base | Workflow lint (`workflows`) | actionlint 1.7.12; shellcheck on `PATH`, which hosted runners have and without which actionlint silently skips the `run:` blocks | Yes, once both are installed; shellcheck belongs in the "tools in place" condition |
| base | `ci` | `sh` (and `python3` once section 5 is built) | Yes |
| base | GitHub's About box (`metadata`, `main` only) | `python3`, `gh` | Yes |
| base | PR title | nothing beyond the runner (a JavaScript action) | Yes |
| base | Dependabot auto-merge | `gh` | Yes |
| python | Test (each matrix Python) | uv (installs the matrix Python itself); `apt-get` with `sudo` for any `build:` package in `contrib/system-packages.txt` | **Only when the project lists no `build:` package**, or the runner has `apt-get` and the step can verify each one is there: see resolved question 1 |
| python | Breaking API changes (services) | `curl`, `tar`, `sha256sum`; downloads oasdiff 1.35.0 into `$HOME/.local/bin` | Yes, but today it writes into the runner's home: see resolved question 3 |
| python | Integration tests (`integration_ci`) | as Test, plus `runtime:` packages and whatever the project's integration tests use | **Not when it lists packages, unless the runner has `apt-get` and the step can verify each one is there (resolved question 1), or when its tests need Docker or a device (resolved question 2)** |
| python | Markdown lint | markdownlint-cli2 0.24.0 in the tools folder, and `node` on `PATH` to run it | Yes, once installed |
| python | Docs updated with the code | `python3` | Yes |
| python | The no-docs-needed label exists (`main` only) | `gh` | Yes |

A job that fails for a missing tool fails loudly: the scripts exit with an error naming the tool and Docker
when `CI=true`. Today the `System packages` step is the exception: without `sudo` it skips silently.
template-python's guard PR ends that on a self-hosted runner (resolved question 1):

- **A runner with `apt-get`:** the step checks each listed package, and fails naming the missing ones when it
  can't install them. Only here can a project have its packages on its runner (installed by the runner's
  admin).
- **A runner without `apt-get`:** `dpkg -s` is never treated as evidence there (such a runner can have
  `/usr/bin/dpkg` and report Debian packages missing whatever is installed). With any package listed for
  that job, the step fails, names the listed packages and says why. The project leaves `CI_RUNNER` unset or
  its keeper holds the update. *Amended (section 10, approved 2026-12-01):* where such a runner has
  `pacman`, a project may list pacman names under their own keys, checked with `pacman -T`.
- **A GitHub-hosted runner** behaves as today.

### 4. The time limit: 15 minutes, overridable

**Every template-owned job with `runs-on` carries a `timeout-minutes`**, in every template-owned workflow.
The one exception is a calling job (`base-ci.yml`'s `stack`, the only one today), which can't carry one; the
jobs inside `stack-ci.yml` carry theirs. The limit takes one of two forms:

- **The variable form**, in every job that runs on a pull request (the checks):

  ```yaml
  timeout-minutes: ${{ fromJSON(vars.CI_TIMEOUT_MINUTES || '15') }}
  ```

  Unset, it is 15. A project raises it with the repository variable `CI_TIMEOUT_MINUTES`, with no change to
  a template-owned file. A value that isn't a number fails the run before it starts: visible, never silent.
  `fromJSON` is used because GitHub documents it, not a numeric string, as the way to make a number.
- **A literal limit fitted to the job**, with a comment, or the variable form, in a job that never runs on a
  pull request (scheduled, release, publish and pull jobs). template-obsidian's 30 and 10 stay.

The workflows this covers today, by template (rendered names):

| Template | Variable form (runs on pull requests) | Literal or variable form |
|---|---|---|
| base | `base-ci.yml` (`secrets`, `personal-data`, `checks`, `workflows`, `ci`; also `metadata`, which shares the file), `pr-title.yml`, `base-dependabot-automerge.yml` | `template-update.yml` (`plan`, `update`) |
| python | `stack-ci.yml` (all its jobs), `python-wiki.yml`'s `docs-touched` | `python-wiki.yml`'s `labels` and `publish`, `python-release.yml` (`release-please`, `lock`), `python-tag-check.yml` |
| typescript | `stack-ci.yml` (all its jobs), `typescript-wiki.yml`'s `docs-touched` | `typescript-wiki.yml`'s `labels` and `publish`, `typescript-release.yml` |
| go | `stack-ci.yml` (all its jobs), `go-wiki.yml`'s `docs-touched` | `go-wiki.yml`'s `labels` and `publish`, `go-release.yml` (`release-please`, `binaries`) |
| obsidian | `stack-ci.yml` | `obsidian-brain-pull.yml` (already 30 and 10) |
| container | `container-build.yml` (`resolve`, `build`) | `container-cleanup.yml` |
| actors | `actors-automerge.yml` (runs on pull requests) | `actors-labels.yml` |

A timed-out job makes `ci` fail, as any job ending other than `success` or `skipped` does.

**The contract check** (`base-contract.py`, stdlib only) looks at every file in `.github/workflows/` ending
`.yml` or `.yaml`. It tells template-owned from the project's own as it does today: a `Template-owned:
template-<name>` marker in the first 12 lines makes the file that template's; a file without one is the
project's. It reads the top-level `jobs:` mapping by indentation (job keys at two spaces, their keys at
four):

- a job with `uses:` is a calling job and is skipped;
- a job with `runs-on:` and no `timeout-minutes:` is an **error** in a template-owned file and a **warning**
  in a project's own, so an update never turns a project red on a file the template doesn't own;
- a file whose jobs it can't read that way (flow style, tabs, no `jobs:`) is an error if template-owned and
  a warning if the project's;
- warnings print as `warning:` lines on **standard error** (and as `::warning::` annotations under GitHub
  Actions) and never change the exit code. Standard error, because the overlays' tests and base's stub
  test hold `scripts/checks.sh`'s standard output to an exact `00-base OK` first line; a warning there
  would turn their Template CI red.

It can't check the variable's value, and doesn't check which form a limit takes; base's tests assert the
variable form in base's CI jobs, and each overlay's tests in its own.

**The duration check, before every release that turns limits on:** base's (rollout step 4) and each
overlay's (step 5); the stack jobs are the slow ones. The platform checks recent job durations in the
projects that will take that release, for the jobs that release limits. It is a read-only verb in
the platform coordinator's local `meta platform` module (the jobs API, as in section 5), and its results are kept outside this public repository.

- **What it measures:** for each project and job, the longest run time over the job's runs of the last 30
  days that ended `success` or `failure`, on the runner the job will use after the update (the jobs API
  reports each run's runner name and labels).
- **What it names:** every job at or above 70% of the limit it will get (10.5 minutes at 15), so that
  project's `CI_TIMEOUT_MINUTES` is set first.
- **A job it can't measure on its new runner** (it hasn't run there yet, or has no such run in the last 30
  days, for example because its hosted jobs are blocked) is named as **unmeasured on its new runner**,
  never passed. The report gives the longest run time it does have, from that job's latest runs whatever
  their date, with the runner each ran on and its date; or says there is none.
- **Runs that ended `cancelled` or `timed_out`:** a run stopped at a limit hid its real length. One that
  ended `timed_out`, or `cancelled` after running at least 90% of the limit then in force (360 minutes
  before this record), is named as **hit a limit**, with "at least" its run time, and is never passed.
  Other cancelled runs (superseded by a newer push) are left out.

### 5. The timing summary

A new template-owned `scripts/ci-timing.py` (base, stdlib only) writes the run's timings to the run summary
and warns when a job nears its limit. It never decides pass or fail.

- **Where it runs:** two steps in `base-ci.yml`'s `ci` job, before the step that checks results. The job
  gets job-level `permissions: {contents: read, actions: read}`.
  - A sparse checkout of the script, with `continue-on-error: true` and `timeout-minutes: 2`.
  - The timing step, with `continue-on-error: true` and `timeout-minutes: 2`. Its command runs the script
    only if the file is there and `python3` is on `PATH`, and otherwise prints one `::notice::` and exits 0.
  - So a failed or slow checkout, a missing script or a missing `python3` costs the summary, never `ci`.
- **Inputs** (environment): `GH_TOKEN` (`github.token`), `GITHUB_API_URL`, `GITHUB_REPOSITORY`,
  `GITHUB_RUN_ID`, `GITHUB_RUN_ATTEMPT`, `GITHUB_STEP_SUMMARY`, and `CI_TIMEOUT_MINUTES` set to
  `${{ vars.CI_TIMEOUT_MINUTES || '15' }}`. It reads
  `GET /repos/{owner}/{repo}/actions/runs/{run_id}/attempts/{attempt}/jobs` (all pages, a 10-second timeout
  per request).
- **Output:** a Markdown table in the run summary, one row per completed job (the stack's included):
  result, queued time, run time, share of the limit, and its slowest step with that step's time; then the
  run's wall time. A `::warning::` annotation for each job whose run time reached 70% of the limit.
- **Never decides:** it exits 0 on every path. If the API can't be read it prints one `::notice::` and
  exits 0. The existing "Every job passed" step alone decides `ci`.

### 6. Hidden commit types on template changes

Each template repository's own `pr-title.yml` (repository tooling, never rendered) gets a second job,
written inline. It fails a PR whose title's type is `build`, `ci`, `test` or `chore` when the PR changes
what `copier update` delivers: here `template/`, `copier.yml` and `includes/`; in each overlay, `template/`,
`copier.yml` and whatever else its templates import. It lists the PR's files through the API, and fails when
the list can't be read or holds fewer files than the PR reports. It runs on `edited`, so fixing the title
re-runs it. `docs`, `refactor`, `perf` and `revert` pass: they release.

### 7. Path skipping: the rule, not built

No path skipping now. A future skip must follow this rule; building it is a new question.

- Never `paths:` or `paths-ignore:` on the required workflow.
- The skip proves itself from the PR's file list, and runs everything when that list is unknown, empty or
  truncated.
- The required `ci` check fails any skip it didn't authorise (today it accepts every skip).
- `main` runs everything.
- A fixture test proves both directions: a change that must run a job runs it, and one that may skip it skips.

The traps it must respect: base's `checks` job and each stack's Test job also check the wiki and generated
files, Markdown lint lives in `stack-ci.yml`, and a vault overlay's project is almost all Markdown.

### 8. Version matrices stay

Go, Python and TypeScript each test two versions (fewer when the project's minimum excludes one). No change.

### 9. The scoping report's other items

| Item | In this record? |
|---|---|
| The runner switch in go, typescript, obsidian, container and actors | **Proposed here as the rule only** (section 2's "what an overlay must do", and its tool list): each overlay adopts it later in its own PR |
| Version matrices kept | **Proposed here** (section 8) |
| template-container: cancelling superseded PR runs, and building `feat/**` and `dev/**` once | **Left out:** template-container's own change |
| template-container: cache rules, including its release build, which runs on `workflow_run` (read-only cache access) yet writes the layer cache, and may fail if that write is refused | **Left out:** template-container's own change; the release-build write is unobserved and is checked there first |
| Dropping template-go's separate `go vet` (golangci-lint's standard set includes govet) | **Left out:** template-go's own change, which must first show golangci-lint's govet covers the Go versions it tests |
| Printing the slowest tests | **Left out:** each stack overlay's own change |
| A database feature overlay | **Left out:** none until a second project needs one |

### 10. Amendment (approved 2026-12-01): a pacman package check

**Status: Approved (2026-12-01).** Sections 1 to 9 stay approved as written; this section takes effect only
once approved, and nothing in it is built before then.

**Why.** On a self-hosted runner without `apt-get`, section 3 fails a Test or Integration job with any listed
package, because nothing can show the package is installed. A self-hosted runner without `apt-get` that has
`pacman` can show it: `pacman -T` reads the local package database, needs no `sudo` and installs nothing.
Projects that list system packages and whose runner is such a machine hold template-python's 2.6.6 update
until then. The arbiter decided on 2026-12-01, for the maintainer, that this record gains the check, on six
conditions, stated here as given:

1. The pacman path applies only where `apt-get` is absent and `pacman` is present. Runners with `apt-get`,
   GitHub-hosted ones included, behave as the record says now.
2. It installs nothing and uses no `sudo`. A missing package fails the step and is named. Installing a
   package on a runner is a change to a live system by its own owner and go, not part of this.
3. It fails closed: a job with apt packages listed and no pacman list for them fails as today; so does
   `pacman -T` failing in any way, or the step not being able to tell. No name is translated, and build and
   runtime lists are each checked for the jobs that need them.
4. Names are passed to `pacman -T` as arguments after `--`, never run through a shell as text. The keeper of
   each project keeps its two lists matching.
5. Before building, the platform shows the package database is readable inside the runner's sandbox. The
   sandbox is not loosened for this: if it can't read it, the question comes back.
6. The amendment comes to the arbiter as a PR before any code, and the check ships as a releasable commit.

**Condition 5, shown (2026-12-01).** For every runner that will use this, the platform ran `pacman -T -- …`
read-only in a transient unit carrying exactly that runner's restricting properties (read-only system,
hidden home, private temporary folder, no new privileges, its inaccessible paths). Inside each, the database
was readable on a read-only mount; installed names gave exit 0 and no output; missing names gave exit 127
and printed only the missing ones; a name beginning with `-` and one holding `*`, after `--`, were reported
missing as literal text. In each, paths the sandbox hides were unreadable (controls), and the same paths were
readable outside it, so the restrictions were in force. Nothing was loosened or written. The evidence is kept
outside this public repository. Outside the sandbox, `pacman -T` gave exit 1 for a configuration file it
couldn't read or a bad path, 255 for a database it couldn't open, and 127 naming every name for an empty one.

**Where it lives.** template-python's `scripts/system-packages.sh` (template-owned), the only place the
`System packages` step's logic is today (section 1: a copied script, thin YAML). The workflow steps don't
change: Test runs `bash scripts/system-packages.sh build`, Integration `… build runtime`.

#### The list format

`contrib/system-packages.txt` stays project-owned (`_skip_if_exists`) and gains two optional keys:

```text
build: gcc libfoo-dev
runtime: fuse3
pacman-build: gcc libfoo
pacman-runtime: fuse3
```

- **`pacman-build:`** holds the pacman names for what `build:` lists; **`pacman-runtime:`** for `runtime:`.
  The key starts the line, in lower case, with the colon straight after it; names follow, separated by
  spaces or tabs; a key may repeat, and its lines add up, as `build:` and `runtime:` do. Lines starting `#`
  are comments. There is no trailing comment: a `#` after the key is read as a name and fails (below).
- **No translation.** The step never maps an apt name to a pacman name or back. The project's keeper keeps
  each pair of lists matching (condition 4).
- **Optional.** A file without the new keys means what it means today.

**Every reader of the file, and why none can misread the new keys.** Each matches a key anchored at the
start of the line, and a line starting `pacman-` matches none of `^build:`, `^runtime:` or
`^(build|runtime):`.

| Reader | Where (file:line) | What it matches |
|---|---|---|
| template-python, the System packages step | `template/scripts/system-packages.sh:19-20` (v2.6.6) | `sed -nE "s/^(build):…"` or `^(build\|runtime):`, built from the step's own fixed arguments |
| template-python, Dockerfile builder stage | `template/[% if container_image %]Dockerfile[% endif %].jinja:14-15` (v2.6.6) | `sed -n 's/^build://p'` |
| template-python, Dockerfile runtime stage | same file, `:44-45` | `sed -n 's/^runtime://p'` |
| template-python, the inline steps before 2.6.6 (still in projects not yet updated) | the rendered `stack-ci.yml` of those projects | `grep -q '^build:…'`, `sed -n 's/^build://p'`; `grep -qE '^(build\|runtime):…'`, `sed -nE 's/^(build\|runtime)://p'` |
| template-typescript, Test and Integration steps | `template/.github/workflows/stack-ci.yml.jinja:33,35` and `:94,96` (v2.1.7) | as the line above |
| template-typescript, Dockerfile | `template/[% if container_image %]Dockerfile[% endif %].jinja:13-14` and `:43-44` (v2.1.7) | `^build:`, `^runtime:` |
| template-go, Test and Integration steps | `template/.github/workflows/stack-ci.yml.jinja:40,42` and `:123,125` (v1.0.4) | `^build:`; `^(build\|runtime):` |
| template-go, Dockerfile builder stage | `template/[% if container_image %]Dockerfile[% endif %].jinja:15-16` (v1.0.4) | `^build:` (its runtime image installs nothing, `:52`) |
| template-python's tests | `tests/test_python.py:236` writes the file; `tests/test_interpose_config.py:37` asserts the Dockerfile's `sed` text | nothing read from a project |

template-base, template-container, template-obsidian and template-actors don't read the file. The other
mentions (`.agents/stack.md.jinja`, the testing wiki page, README, `copier.yml` help text and the overlays'
own records) are prose. So a project can add the pacman keys before it takes the update that reads them,
and an apt-get path, hosted or self-hosted, never sees them.

#### What the step does

The job's lists are the step's arguments: `build` for Test, `build runtime` for Integration. For those lists
only, A is the apt names (`build:`, `runtime:`) and P the pacman names (`pacman-build:`, `pacman-runtime:`).
"Self-hosted" is as today: `RUNNER_ENVIRONMENT` is not `github-hosted`. `apt-get` and `pacman` are present
when `command -v` finds them.

| Runner | `apt-get` | `pacman` | Lists for the job | Result |
|---|---|---|---|---|
| any | any | any | A and P empty | Pass: "none listed", on every runner, as today. `pacman` is never run |
| GitHub-hosted | any | any | A not empty | As today: installs A with `apt-get` and `sudo` where both run, else skips. P is never read |
| GitHub-hosted | any | any | A empty, P not empty | As today for an empty A: nothing to install. P is never read |
| self-hosted | yes | any | A or P not empty | As today: each name in A must be installed (`dpkg-query`), else fail naming the missing. P is never read, even where `pacman` is present too |
| self-hosted | no | no | A or P not empty | Fail, naming the listed packages: nothing on this runner can show them installed (today's message for A; for P, that the runner has no `pacman`) |
| self-hosted | no | yes | for one list, its A part not empty and its P part empty | Fail as today, naming that list's apt packages, and saying its `pacman-` key is empty |
| self-hosted | no | yes | every list with apt names has pacman names | Check each list's P part with `pacman -T` (below). Pass only if every call says satisfied |

Each list is judged on its own, so the Integration job fails if `runtime:` has names and `pacman-runtime:`
has none, whatever `pacman-build:` holds. The Test job judges `build` only, as today. A P part with names
whose A part is empty is still checked. All failures are collected and reported, one `::error::` line each,
and the step exits 1 if there is any; it writes nothing and installs nothing on any path.

#### The call, and how each result is read

For each list with names in its P part, in order, one call:

```sh
LC_ALL=C timeout 60 pacman -T -- "${names[@]}"
```

with the names checked as below and never fewer than one (`pacman -T` with no names exits 0, which would
prove nothing). Standard output is captured; standard error goes to the log as it is and decides nothing
(pacman can print warnings there, such as a missing sync database, whatever its exit code). No option other than `-T` is passed: the runner's
own configuration and database are what count.

| Exit code | Standard output | Read as |
|---|---|---|
| 0 | empty | All names satisfied: an installed package has that name or provides it |
| 127 | one or more lines, each exactly one of the names passed | Those names are missing: fail, naming them and the list's key |
| 0 | anything | Can't tell: fail |
| 127 | empty, or any line that isn't one of the names passed | Can't tell: fail (this is also what the shell or `timeout` returns when `pacman` can't be run) |
| any other (1 bad configuration or arguments, 255 database unreadable, 124 timed out, 126 not executable, 128 or more killed by a signal) | anything | Can't tell: fail, with the code |

**What "can't tell" covers,** each a failure that says the step couldn't tell and names the list: every row
above marked so; a name that fails the name rule; and the file not being readable. "Satisfied" is
`pacman -T`'s meaning: a package of that name is installed or an installed package provides it. An empty
database shows every name missing, so it fails too.

#### How names are read and passed

- The script reads `contrib/system-packages.txt` line by line with `read -r` and no `eval`, `xargs`,
  `sh -c` or unquoted command substitution. A line is a pacman line when it begins with the exact text
  `pacman-<list>:` for one of the step's lists; the rest of the line is split into words with `read -r -a`,
  which neither expands globs nor runs anything. The script also sets `set -f`, so no expansion anywhere can
  glob.
- **The name rule.** Each name must match `^[A-Za-z0-9@_+][A-Za-z0-9@._+-]*$`, tested with the C locale:
  pacman's own package-name characters, with no leading `-` or `.`. A name that doesn't (a leading `-`, a
  glob character such as `*`, `?` or `[`, a version constraint such as `>=`, a `#`, a `$`, a quote, a
  carriage return) fails the step, named, before `pacman` runs.
- **Passing.** The checked names go to `pacman` as separate quoted arguments, `"${names[@]}"`, after `--`.
  So a name could never become an option even without the rule: shown on the runners themselves, where
  `-foo` and `z*` after `--` came back as missing names.
- Error messages print names as data (`printf '%s'`), never as a format string.

#### Tests

In template-python, extending `tests/test_python.py`'s `PACKAGE_CASES`, offline, with a fake `pacman` that
logs its arguments and answers from the case (installed names, or a forced exit code and output):

- every existing case, unchanged;
- hosted, both kinds of keys: installs only A; `pacman` never called;
- self-hosted with `apt-get` and `pacman`: the `dpkg-query` path; `pacman` never called;
- self-hosted without either, P only: fails;
- self-hosted without `apt-get`, with `pacman`: all satisfied passes and the log holds `pacman -T -- <names>`;
  one missing fails naming only it; A with no P fails as today and `pacman` is never called; Integration
  with `pacman-build:` but no `pacman-runtime:` for a listed `runtime:` fails; Test with the same file passes
  (it judges `build` only); P empty everywhere passes and `pacman` is never called;
- names that break the rule (`-foo`, `z*` with a file `zsh` in the working folder, `$(touch x)`, `zsh>=1`)
  each fail, named literally, `pacman` never called, and no file appears;
- `pacman` answering 0 with output, 127 with no output, 127 with an unlisted name, 1, 124 and 255 each fail as
  "can't tell";
- every rendered reader's `sed` expression (the Dockerfile's two stages, and the hosted path) run over a file
  holding both kinds of keys yields only the apt names.

The overlay's render, contract and budget tests stay green: the one-line change to `.agents/stack.md.jinja`
counts against the AI-facing budget.

#### Commit, release and rollout

1. This amendment, approved by the arbiter, merges here as `docs(decisions):`. Its release here changes no
   template file.
2. template-python, one PR titled `feat: check pacman packages on self-hosted runners without apt-get`: the
   script, the tests, the comment in `template/contrib/system-packages.txt` describing the two keys (new
   projects only: the file is project-owned), the README paragraph on self-hosted runners, the testing wiki
   page and the `contrib/` row in `.agents/stack.md.jinja`. `feat:` because it adds keys a project can use;
   it releases as the next minor version. Reviewed, CI green, then its release PR merges. Nothing else is
   held for it: both guards are released.
3. **A project holding the 2.6.6 update** (its keeper's step, in that project):
   1. Adds `pacman-build:` and `pacman-runtime:` lines matching its apt lists, in an ordinary PR. Safe at
      once: no reader in any released template reads them (the table above).
   2. Lets the next weekly run refresh its held template-python update PR (it reuses one branch per
      template) to the release with the check, or runs `copier update` locally. 2.6.6 is never merged alone.
   3. The update PR runs its new step on the project's runner. It merges only when `System packages` passes
      there; if a package is missing, the runner's owner installs it under their own go (condition 2), or the
      keeper keeps holding.
4. template-go and template-typescript gain nothing now. When each adopts the runner switch (section 2), its
   `System packages` step adopts this behaviour with it.

**Rollback.** In a project: unset `CI_RUNNER` (its jobs go hosted, where P is never read), or empty its
`pacman-` keys (it fails closed as today). In template-python: revert as `fix:` and release; the projects'
`pacman-` lines stay harmless, as no other reader reads them.

**Alternatives considered for this section.**

- **Translating Debian names to pacman names:** names differ without a rule, and a wrong guess would pass a
  missing package. *Rejected* (condition 3).
- **Installing with `pacman -S`:** needs `sudo`, which the runner must not have. *Rejected* (condition 2).
- **`pacman -Q` instead of `-T`:** it exits 1 both for a missing package and for a bad configuration, so a
  failure can't be told from a missing package. `-T` gives missing names their own code, 127. *Rejected.*
- **Reading the package database's files directly:** reimplements libalpm's format, and its version changes.
  *Rejected.*
- **One `pacman:` key for every job:** the Test job would check runtime packages it doesn't need, and the
  Integration job couldn't tell which apt list a pacman name stands for. *Rejected* (condition 3).
- **No change, or a runner with `apt-get` for these projects:** the two other options the arbiter weighed;
  each leaves the projects held until a different runner exists. *Rejected* by the arbiter's decision.

These rejected options are in TODO.md's "Decided against" list.

## Alternatives considered

- **Logic as reusable workflows, or composite actions, in template-base:** one copy, but every project's CI
  takes a live dependency on template-base and a pin that drifts; an outage or a moved ref breaks every
  project at once. *Rejected.*
- **The limit as a Copier answer:** every raise is a reviewed commit, but raising it in a hurry means a
  re-render, and the rendered number conflicts on update. *Rejected.*
- **Report and warn only, no limit:** a hung job holds a runner for six hours, and a self-hosted runner runs
  one job at a time. *Rejected.*
- **Path skipping now, opt-in or on by default:** template jobs are small, and the traps in section 7 are
  real. *Rejected for now.*
- **The guard only, or documentation only:** neither looks for the real exposure, a public repository with a
  runner. *Rejected.*
- **The guard plus approval for all outside contributors on the seven template repositories:** they have no
  runner, so it protects nothing. *Rejected.*
- **Release the switch now, without the guard:** a public project that set `CI_RUNNER` would send fork PRs'
  code to a runner. *Rejected.*
- **Hold the switch until cluster runners exist:** projects that already set the variable wait for nothing;
  the guard is needed either way. *Rejected.*
- **A title check that requires `feat:` or `fix:`:** `docs`, `refactor`, `perf` and `revert` release too, so
  it would refuse releasable titles. Forbid the hidden four instead. *Rejected.*
- **The title check in Template CI:** it doesn't re-run when only the title changes. *Rejected.*
- **Parsing workflows with a YAML library in the contract:** the contract is stdlib-only and runs before
  anything is installed. *Rejected.*

The rejected options are in TODO.md's "Decided against" list.

## Consequences

**How a contract rule reaches the overlays' CI.** Each overlay's Template CI checks out template-base at
its default branch, renders it with that overlay and runs the project's `scripts/checks.sh`, which runs
`base-contract.py`. So a contract rule merged here applies to every overlay's CI at once, before any
release. In the other direction, this repository's Template CI renders the PR's base with template-obsidian,
-python, -typescript and -container at their default branches (not -go or -actors), so a base PR fails
here if one of those four breaks the new rule.

- **The guard rule (step 2).** Only template-python's `main` reads `CI_RUNNER`, and without the guard. If
  base's guard merged first, base's own PR would fail (it renders template-python), and once merged,
  template-python's CI would stay red until its guard merged. So template-python's guard merges to its
  `main` first: its CI renders base's `main`, which has no guard rule yet, and stays green. Then base's guard
  PR is green too. The releases keep base's order: base first, then template-python. The other five
  overlays don't read `CI_RUNNER` and aren't affected.
- **The limit rule as a warning (step 4).** Warnings go to standard error (section 4), so no overlay's tests
  see them. Base's stub overlay in `tests/fixtures/` gets its limits in the same PR.
- **The limit rule as an error (step 6).** Merged while any overlay's `main` still has a job with no limit,
  it turns that overlay's CI red. This repository's CI catches that for four overlays, but not for
  template-go or template-actors. So step 6 merges only after every overlay's step 5 has merged.

**Rollout order, base before overlays,** except where a rule here would turn an overlay's CI red first. Each
step is its own PR, reviewed with green CI:

1. The hidden-type title check (section 6) in each template repository's own workflow, here and in
   template-python first. `ci:`, so it releases nothing.
2. template-python's guard as `fix:`, merged to its `main` but not released. Then base's guard (section 2)
   as `fix:` here. Once the tool condition in section 3 holds, base's release PR merges and base releases
   the switch with its guard.
3. template-python's release, after base's, once the same tool condition holds for its jobs.
4. Here: the time limit on base's jobs, `ci-timing.py`, and the contract's limit rule reporting a missing
   limit as a **warning** for every owner. The duration check (section 4) runs before this release.
5. Each overlay: the limit on every one of its jobs (the table in section 4), released. The duration check
   runs again before each overlay's release, for that overlay's jobs.
6. Here: the contract's limit rule fails template-owned jobs (section 4), merged only after every overlay's
   step 5 has merged, and released no sooner than one weekly update after the last overlay's release.
   Until a project has taken an overlay's limits, a base update that fails jobs without them would turn
   that project's base update PR red. A project still behind takes that overlay's update first.

**How it reaches projects.** Through each project's weekly update PR, one per template, base first. Every
step changes `.github/workflows/`, so a project whose update App lacks `workflows` gets the existing issue
instead and updates locally. An update PR runs its own new workflows, so the jobs the switch moves run on
the project's runner in the update PR itself, and a missing tool shows there first.

**Projects that can't get the weekly update PR.** `template-update.yml` always runs hosted, so a private
repository whose hosted jobs are blocked gets no PR. It takes the release by a local `copier update` and
`scripts/post-update.sh`.

**Update conflicts.** A project that hand-edited `runs-on` or added `timeout-minutes` in a template-owned
file gets inline conflicts on those lines, which `00-base.sh` fails until resolved. Take the template's line
and set `CI_RUNNER` or `CI_TIMEOUT_MINUTES` instead. `CI_RUNNER` holds one label, so a project that used a
list picks one label its runner has.

**Other effects.** A repository made public later goes hosted on its next run, and the sweep then finds its
runner. A project's own workflows get warnings, never failures, from both contract rules. `ci` fails a
timed-out job, and the timing summary says which job was near its limit.

**Rollback.** In a project, at once: unset `CI_RUNNER` (every guarded job goes hosted) or raise
`CI_TIMEOUT_MINUTES`. In a template: revert the step as `fix:` and release; projects take the revert with
their next update. A contract rule can drop back to a warning the same way. The timing step can't fail a
run, so it needs no rollback.

**The release hold.** Merging any releasable commit (`feat`, `fix`, `docs`, `refactor`, `perf`, `revert`,
or anything marked breaking) to template-base or template-python makes release-please open or update a
release PR, and that PR carries everything on `main`, the unguarded switch included. **This record's own
`docs(decisions):` merge is such a commit, and so is any `fix(deps)` pin bump.** A release happens only when
its release PR merges. So no release PR in either repository is merged until that repository's guard is on
`main`. The release PR this record's merge opens stays open, picks up the guard's `fix:` commit, and merges
once the tool condition holds (step 2). The repositories' Template CI and the title check can't catch this:
`docs:` is meant to release.

**Docs.** The variables `CI_RUNNER` and `CI_TIMEOUT_MINUTES` are explained in `base-ci.yml`'s header
comment (rendered) and in this repository's README. No AI-facing file changes, so the context budget is
untouched.

## Resolved questions

Approved by the arbiter for the maintainer, 2026-12-01, with each open question answered as recommended,
question 1 as changed here:

1. **The Python Test and Integration jobs install system packages with `sudo`, which the runner lacks. What
   should the `System packages` step do?** Without `sudo` it skips silently, and the job fails later, or
   passes against what happens to be installed. In template-python's guard PR, on a runner with `apt-get`,
   the step checks each listed package is installed and fails naming the missing ones when it can't install
   them; a project that lists packages either has them on that runner (installed by the runner's admin) or
   doesn't set `CI_RUNNER`. On a runner without `apt-get`, `dpkg -s` is never treated as evidence (such a
   runner can have `/usr/bin/dpkg` and report Debian packages missing whatever is installed): with any
   package listed for that job, the step fails, names the listed packages and says why, and the project
   leaves `CI_RUNNER` unset or its keeper holds the update. A hosted runner behaves as today. Why: a loud
   failure in the update PR is what the "tools in place, or hold the update" condition needs.
   *Amended (section 10, approved 2026-12-01):* a pacman package check for a runner without
   `apt-get` that has `pacman`.
2. **Integration tests that need Docker or a device can't run on a runner with no Docker socket. Should the
   template change?** No: the template can't know which tests do. The job list in section 3 says so, and the
   keeper of such a project holds its update, or leaves `CI_RUNNER` unset, until it moves those tests. Why: a
   template-level split of jobs by runner would be an answer for a few projects in every project.
3. **The Breaking API job installs oasdiff into `$HOME/.local/bin`, which on a self-hosted runner persists
   into every later job. Where should it go?** In template-python's guard PR, it is installed under
   `$RUNNER_TEMP`, and the rule is that a template job on `CI_RUNNER` installs nothing outside
   `$RUNNER_TEMP` and the workspace (the runner's tool cache, which `setup-uv` uses, excepted). Why: one
   job's download shouldn't become another job's tool.
4. **Should the contract's limit rule start as a warning and become an error only after every overlay carries
   limits (rollout steps 4 and 6)?** Yes. Why: otherwise a base update turns projects red on an overlay's
   jobs, and so does every overlay's Template CI, which renders base's `main`. The decision to fail only
   template-owned jobs set out to avoid exactly that. The cost is one more base release.
5. **Should an unknown visibility go hosted?** Yes, keep it: visibly failing beats silently running on a
   runner. A private repository whose event lacked the field would run hosted, and fail if its hosted jobs
   are blocked. No current guarded job runs on `schedule` or `workflow_run`, the two events where the field
   is undocumented.
6. **How should this record's own merge be held?** It merges as `docs(decisions):` as usual, and the release
   PR it opens is held (the release hold above), rather than retitled as a hidden type. Why: the record is
   documentation, and the hold already covers every releasable commit.

## Resolved questions (section 10)

Approved by the arbiter for the maintainer, 2026-12-01, with each open question answered as recommended:

1. **Key names: `pacman-build:` and `pacman-runtime:`?** Yes. Why: they name the apt list each stands for,
   no reader matches them, and a future list (a `test:` list is in template-python's TODO) gets
   `pacman-test:` the same way.
2. **`feat:` for template-python's change?** Yes. Why: projects gain keys they can use; `fix:` would hide a
   new file format in a patch release. Either is releasable (condition 6).
3. **Names only: the name rule refuses version constraints (`zsh>=5`) and anything else `pacman -T` would
   accept as a dependency?** Yes. Why: the decision is about package names, and the narrower input is the
   one that can't be misread.
4. **"Satisfied" includes a name an installed package provides (for example `sh`, provided by `bash`)?**
   Yes. Why: it is what `pacman -T` means, and what a build or a test needs is the command or library, not a
   package of that exact name.
5. **A 60-second limit on each `pacman -T` call?** Yes. Why: the call reads a local database and takes well
   under a second; a hang fails the step at once ("can't tell") rather than holding the runner until the job
   limit.
