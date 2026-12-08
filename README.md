# template-base

The base every metalayerlab project starts from: AI-assistant instructions, the guard rails (agent
permissions, the repository-boundary hook, the secret scan), CI with one required check, and weekly template
updates. A **stack overlay** goes on top and says what the project is.

```sh
uvx copier copy --trust gh:andronics/template-base my-project
uvx copier copy --trust gh:andronics/template-obsidian my-project   # or another stack overlay
```

Base always goes first: the overlay reads its answers from `.copier-answers.base.yml` and never asks them again.

## How the stack fits together

| Mechanism | What it is |
|---|---|
| Answers files | Base writes `.copier-answers.base.yml`; the stack overlay `.copier-answers.stack-<name>.yml`; a feature overlay `.copier-answers.<name>.yml`. Each updates on its own schedule |
| Slots | Fixed names base expects and the stack overlay fills: `.github/workflows/stack-ci.yml`, `.agents/stack.md`, `.gitignore`, `.pre-commit-config.yaml`, `.claude/settings.json`, `README.md`, `.github/dependabot.yml`, `.github/pull_request_template.md`, `.github/ISSUE_TEMPLATE/config.yml` |
| Drop-ins | `scripts/checks.d/`, `post-update.d/`, `bootstrap.d/`: `scripts/checks.sh` and friends run every file in name order. Templates number theirs `00`–`89`; a project adds its own steps as `9N-project-<what>.sh` (`90`–`99`), so they run last ([0008](docs/decisions/0008-project-post-update-steps.md)) |
| Ownership by name | `base-*` is base's; `<overlay>-*` and `NN-<overlay>*.sh` an overlay's, marked `Template-owned: template-<name>`; anything else the project's, `9N-project-*.sh` drop-ins among them, which no template may use ([0008](docs/decisions/0008-project-post-update-steps.md)) |
| One required check | `base-ci.yml`'s `ci` job gathers the secret scan, `scripts/checks.sh`, actionlint and the stack's `stack-ci.yml` |
| The contract | `scripts/checks.d/00-base.sh` fails without exactly one stack overlay, a slot, a base entry in a composite file (the gitleaks hook, `private/`, the PR template's "Template problem found?" item, the issue-form security link, the `gh` allow and the release/repo-delete/repo-archive denies), an owner's answers file, a template-marked drop-in kept out of the project's `9N-project-*` names, or inside the context budget |
| Project-owned files | Seeded once, never updated (`_skip_if_exists`): `.github/repository.toml`, and `.gitleaks.toml`, the project's secret-scan allow-list, which extends base's `.gitleaks.base.toml` ([0006](docs/decisions/0006-project-gitleaks-allow-list.md)); `scripts/post-update.sh` migrates a file from before it, and `00-base.sh` fails if it doesn't extend it |
| Updates | `template-update.yml` updates base, then the stack overlay, then feature overlays by name: one PR per template, then `scripts/post-update.sh`. Conflicts in template-owned workflows and scripts resolve to the template's side ([0011](docs/decisions/0011-update-friendly-workflows.md)); any other stays inline, is listed in the PR, and fails `00-base.sh` until resolved. A change to `.github/workflows/` needs the update role's App (`UPDATE_APP_CLIENT_ID` and `UPDATE_APP_PRIVATE_KEY`, with `workflows`; the legacy `PIN_BUMP_APP_*` still work until the next major, [0004](docs/decisions/0004-app-token-minting.md)); with the release App or `GITHUB_TOKEN` it opens a "run locally" issue instead |

The Definition of done in every project is `sh scripts/checks.sh` plus the Docker secret scan.

## Self-hosted runners

Base's CI jobs run on `ubuntu-latest` unless a **private** repository sets the repository variable
`CI_RUNNER` to one runner label; then they run on that runner. A public repository always runs hosted,
whatever the variable says, so a fork's PR never reaches a self-hosted runner
([0009](docs/decisions/0009-ci-speed-and-safety-defaults.md)). Every job that may move reads it only as

```yaml
runs-on: ${{ github.event.repository.private && vars.CI_RUNNER || 'ubuntu-latest' }}
```

and the contract (`00-base.sh`) fails a template-owned job that reads `CI_RUNNER` any other way; in a
project's own workflow, or for a `runs-on` naming `self-hosted`, it warns. `template-update.yml` always runs
hosted: it holds the update App's key. The runner needs each job's pinned tools on its `PATH` or in
`$CI_TOOLS_BIN`, with no `sudo` and no Docker. Unset `CI_RUNNER` to go back to hosted at once.

## Time limits

Every base job stops after 15 minutes unless the project sets the repository variable
`CI_TIMEOUT_MINUTES` to a higher whole number of minutes; no template-owned file changes
([0009](docs/decisions/0009-ci-speed-and-safety-defaults.md)). Each job that runs on a pull request reads it as

```yaml
timeout-minutes: ${{ fromJSON(vars.CI_TIMEOUT_MINUTES || '15') }}
```

and a value that isn't a number fails the run before it starts. The scheduled template update has fixed
limits instead. `ci` writes every job's queued time, run time, share of the limit and slowest step to the
run summary (`scripts/ci-timing.py`), and warns on a job that reached 70% of its limit; it never changes
the result. The contract (`00-base.sh`) warns, for now, on any job with `runs-on` and no `timeout-minutes`.

## Updates and conflicts

`copier update` replays a project's edits onto the new render and leaves `<<<<<<< before updating` markers where
both changed the same lines. In a **template-owned** workflow or script (the `Template-owned:` marker in the first
12 lines, under `.github/workflows/` or `scripts/`) the template's side wins: `scripts/owned-conflicts.py`, the
first step of `scripts/post-update.sh`, takes it, except that an action pin the project had already moved to a
higher version keeps the project's SHA and version. The update PR's "Taken from the template" section lists the
project's lines it dropped and the pins it kept. A deliberate change to such a file belongs in a variable
(`CI_RUNNER`, `CI_TIMEOUT_MINUTES`), a drop-in or the project's own workflow. Any other file, and any conflict it
can't read with certainty, is left inline for a person
([0011](docs/decisions/0011-update-friendly-workflows.md)).

## Versions

Releases start at `v1.0.0` (release-please), so this line is never mistaken for project-template's `v0.1.x`.
An overlay checks base's `_commit` against the version it needs, and fails the copy or update if base is older.

## Where this came from

This repository was built from the files of
[metalayerlab/project-template](https://github.com/metalayerlab/project-template) at `v0.1.23`, as a new
repository with no history, tags or releases (the idea note *🥞 Stacked Copier Templates*). Its design records
(0001–0020) are not imported: [`docs/decisions/0001`](docs/decisions/0001-stacked-templates.md) rebuilds the
ones that still govern base, and names the ones left for the code overlays. The originals stay in
[project-template's `docs/design/`](https://github.com/metalayerlab/project-template/tree/main/docs/design).

## License

[Unlicense](LICENSE).
