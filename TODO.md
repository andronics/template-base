# TODO

template-base's own outstanding work. Bugs and features with discussion belong in GitHub issues; this file is
for what maintainers (and their AI assistants) should know at a glance. An Approved design record with work
left gets a line here or an issue.

## Open

- Remove the legacy App secret names (`PIN_BUMP_APP_*`, `SCOUT_APP_*`) and the shim (`legacy-*` inputs of `.github/actions/app-token`, the `legacy` argument of `includes/github/app-token.yml.jinja`, `PIN_BUMP_APP_PRIVATE_KEY` in `pin-bumps.yml`'s `workflow_call`) in template-base's next major, once every template repository and project has set `UPDATE_APP_*` / `BRAIN_PULL_APP_*`, deleted the old names and taken a base release with the shim; the action's "legacy secret names" warning finds the stragglers ([0004](docs/decisions/0004-app-token-minting.md)).
- Renovate for the template repos' own `uv.lock` in the `chore(deps)` group, after pins have run for a few weeks ([0002](docs/decisions/0002-template-pin-bumps.md), open question 5).
- Revisit Dependabot `exclude-paths` for template-owned workflows only if the pin rule in `scripts/owned-conflicts.py` proves noisy, after a test repository shows it excludes single workflow files for `github-actions` ([0011](docs/decisions/0011-update-friendly-workflows.md), open question 4).

## Decided against (don't re-propose without reading this first)

<!-- One line each: the idea, why not, and a link to the issue, PR or design record. -->

- Denying every `git push` to agents: the `main` ruleset already guards `main`, so agents push feature branches (project-template's [0011](https://github.com/metalayerlab/project-template/blob/main/docs/design/0011-agent-git-permissions.md), kept by [0001](docs/decisions/0001-stacked-templates.md))
- Claude Code's sandbox on by default, to confine Bash to the project: it also blocks the `uv` cache, Docker and `gh` login (project-template's [0013](https://github.com/metalayerlab/project-template/blob/main/docs/design/0013-repository-boundary.md), kept by [0001](docs/decisions/0001-stacked-templates.md))
- Setting "Allow GitHub Actions to create and approve pull requests" from `repo-metadata.py`: CI's `GITHUB_TOKEN` can't read it, and it is a security choice for the maintainer (project-template's [0018](https://github.com/metalayerlab/project-template/blob/main/docs/design/0018-brain-pull.md))
- A meta-template that generates each stack's template repository: two update hops per change, and Jinja that renders Jinja ([0001](docs/decisions/0001-stacked-templates.md))
- One template with tidier layers: every change still ships everywhere ([0001](docs/decisions/0001-stacked-templates.md))
- Renaming project-template to template-base: drags the single-template history along, and old projects depend on GitHub's redirect ([0001](docs/decisions/0001-stacked-templates.md))
- A required check per overlay job: the list changes whenever an overlay adds a job; one aggregate `ci` instead ([0001](docs/decisions/0001-stacked-templates.md))
- A free-text `stack` answer in base that renders `uses:`: `uses:` takes a fixed path, and the overlay's identity would live in two places; the `stack-ci.yml` slot instead ([0001](docs/decisions/0001-stacked-templates.md))
- Owners from a list of prefixes in base: base would name overlays; the `Template-owned:` marker instead ([0001](docs/decisions/0001-stacked-templates.md))
- The context budget in each stack's checker: two copies of one number, guarding files base owns ([0001](docs/decisions/0001-stacked-templates.md))
- `dependabot.yml` owned by base: a code overlay couldn't add its ecosystem; a slot instead ([0001](docs/decisions/0001-stacked-templates.md))
- Rendering the templates to bump their pins: a rendered line maps back to its `.jinja` source only by search, per variant; Renovate reads the sources directly ([0002](docs/decisions/0002-template-pin-bumps.md))
- gitleaks over the full history on every PR: an old finding blocks every PR, by authors who can't fix it there ([0007](docs/decisions/0007-gitleaks-scan-scope.md))
- gitleaks over a PR's commits only, with no full-history scan: a finding in history is never seen again ([0007](docs/decisions/0007-gitleaks-scan-scope.md))
- Pins in one data file the templates read: hides them from actionlint and every bot, and overlays share no Jinja ([0002](docs/decisions/0002-template-pin-bumps.md))
- Bumping template pins by hand on release: v10.3.2 sat in five repos while a project was on v10.3.3; Renovate weekly instead ([0002](docs/decisions/0002-template-pin-bumps.md))
- Actor-keyed App secret names (`COURIER_APP_*`): the actor filling a role differs by owner, so every rendered workflow would need a per-owner answer; role-keyed instead ([0004](docs/decisions/0004-app-token-minting.md))
- Calling the token action remotely from base's own `template/`: base would pin itself, and Renovate would bump that pin after every release, a `fix(deps)` cutting the next one; a rendered macro instead ([0004](docs/decisions/0004-app-token-minting.md))
- Pin-bump PRs from `GITHUB_TOKEN` when no App is configured: its PRs run no CI, so they can't merge; the workflow skips with a notice ([0002](docs/decisions/0002-template-pin-bumps.md))
- A project's post-update steps in one hook, `scripts/post-update.local.sh` (seeded, `_skip_if_exists`): a second mechanism for what the drop-in folders already do, one file of unrelated steps, and an empty file in every project ([0008](docs/decisions/0008-project-post-update-steps.md))
- A project-owned folder per drop-in folder (`scripts/post-update.project.d/`): doubles the folders, each runner globs twice, and contradicts the project drop-ins `checks.d/` already takes ([0008](docs/decisions/0008-project-post-update-steps.md))
- Project drop-ins as `project-*.sh` with no number: outside the `NN-` scheme, and a project couldn't order two of its own steps ([0008](docs/decisions/0008-project-post-update-steps.md))
- Failing any unmarked drop-in outside `9N-project-*`: breaks projects' existing drop-ins (`50-mine.sh`), and the marker already tells template files from project ones; revisit if a project step runs before a template's by accident ([0008](docs/decisions/0008-project-post-update-steps.md))
- Base shipping an example project step (`90-project-example.sh.off`): a template-owned file in the project's range ([0008](docs/decisions/0008-project-post-update-steps.md))
- The PR template and issue-form config owned by base, the code checklist in `.agents/stack.md`: reviewers read the PR template, and the Documentation link has nowhere else to go; two slots instead ([0001](docs/decisions/0001-stacked-templates.md), #1)
- CI logic as reusable workflows or composite actions in template-base: every project's CI takes a live dependency on it and a pin that drifts, and one outage or moved ref breaks them all ([0009](docs/decisions/0009-ci-speed-and-safety-defaults.md))
- The CI time limit as a Copier answer: raising it in a hurry means a re-render, and the rendered number conflicts on update ([0009](docs/decisions/0009-ci-speed-and-safety-defaults.md))
- Reporting and warning only, with no CI time limit: a hung job holds a runner for six hours, and a self-hosted runner runs one job at a time ([0009](docs/decisions/0009-ci-speed-and-safety-defaults.md))
- CI path skipping now, opt-in or on by default (rejected for now): template jobs are small, and the traps in the record's section 7 are real ([0009](docs/decisions/0009-ci-speed-and-safety-defaults.md))
- Only the runner guard, or only documentation, against public repositories on self-hosted runners: neither looks for the real exposure, a public repository with a runner ([0009](docs/decisions/0009-ci-speed-and-safety-defaults.md))
- The guard plus approval for all outside contributors on the seven template repositories: they have no runner, so it protects nothing ([0009](docs/decisions/0009-ci-speed-and-safety-defaults.md))
- Releasing the runner switch without the guard: a public project that set `CI_RUNNER` would send fork PRs' code to a runner ([0009](docs/decisions/0009-ci-speed-and-safety-defaults.md))
- Holding the runner switch until cluster runners exist: projects that already set the variable wait for nothing, and the guard is needed either way ([0009](docs/decisions/0009-ci-speed-and-safety-defaults.md))
- A title check that requires `feat:` or `fix:`: `docs`, `refactor`, `perf` and `revert` release too, so it would refuse releasable titles; the four hidden types are forbidden instead ([0009](docs/decisions/0009-ci-speed-and-safety-defaults.md))
- The hidden-type title check in Template CI: it doesn't re-run when only the title changes ([0009](docs/decisions/0009-ci-speed-and-safety-defaults.md))
- Parsing workflows with a YAML library in the contract: it is stdlib-only and runs before anything is installed ([0009](docs/decisions/0009-ci-speed-and-safety-defaults.md))
- Translating Debian package names to pacman names for the runner check: names differ without a rule, and a wrong guess would pass a missing package ([0009](docs/decisions/0009-ci-speed-and-safety-defaults.md))
- Installing missing packages with `pacman -S` on a self-hosted runner: needs `sudo`, which the runner must not have ([0009](docs/decisions/0009-ci-speed-and-safety-defaults.md))
- `pacman -Q` instead of `-T` for the package check: it exits 1 both for a missing package and for a bad configuration; `-T` gives missing names their own code, 127 ([0009](docs/decisions/0009-ci-speed-and-safety-defaults.md))
- Reading the pacman database's files directly: reimplements libalpm's format, and its version changes ([0009](docs/decisions/0009-ci-speed-and-safety-defaults.md))
- One `pacman:` key for every job: the Test job would check runtime packages it doesn't need, and the Integration job couldn't tell which apt list a pacman name stands for ([0009](docs/decisions/0009-ci-speed-and-safety-defaults.md))
- No pacman check, or a runner with `apt-get` for projects that list packages: each leaves them held until a different runner exists ([0009](docs/decisions/0009-ci-speed-and-safety-defaults.md))
- A "Don't let process get in the way" section in projects' `AGENTS.md` ("cut steps, questions and checks"): reads as leave to drop a safeguard; How to work rule 4 and the "Weaken a check" line instead (#75, [0010](docs/decisions/0010-agent-working-rules.md))
- Agents opening PRs or changing code in another repository, even one the user owns: the code lands outside its owners' review; an issue instead, which the agent files itself when the user owns the repository ([0010](docs/decisions/0010-agent-working-rules.md))
- Agents filing issues without the user's confirmation in repositories the user doesn't own: there the agent speaks for the user ([0010](docs/decisions/0010-agent-working-rules.md))
- Agents reviewing their own change until a round finds nothing: a thorough review always finds something; one round, a third only with the user's yes (#74, [0010](docs/decisions/0010-agent-working-rules.md))
- Raising the context budget or the skeleton's 75% share to fit 0010's agent rules: takes the room from projects' own rules; base's existing `AGENTS.md` text is tightened instead ([0010](docs/decisions/0010-agent-working-rules.md))
- Template-owned workflows made project-owned (`_skip_if_exists`) to avoid update conflicts: projects stop getting fixes, the runner guard included ([0011](docs/decisions/0011-update-friendly-workflows.md))
- `copier recopy --overwrite` on every update: drops every project edit in every file, and pins go back to the template's ([0011](docs/decisions/0011-update-friendly-workflows.md))
- The template's side in every conflicted file: drops project entries in files projects are meant to edit ([0011](docs/decisions/0011-update-friendly-workflows.md))
- The template's side for action pins too: the project goes back to an older pin and Dependabot reopens the bump weekly ([0011](docs/decisions/0011-update-friendly-workflows.md))
- Dependabot `exclude-paths` for template-owned workflows (for now): a new entry in every stack overlay's slot, undocumented for `github-actions` single files, and routine bumps wait for a template release ([0011](docs/decisions/0011-update-friendly-workflows.md))
- A looser contract match for the runner guard: lets a guard that looks right through, and still conflicts ([0011](docs/decisions/0011-update-friendly-workflows.md))
- Per-job runner variables (`CI_RUNNER_<JOB>`): no project needs one ([0011](docs/decisions/0011-update-friendly-workflows.md))
- Resolving template-owned conflicts from `template-update.yml` only: one update late, and never locally ([0011](docs/decisions/0011-update-friendly-workflows.md))
- Proposing the resolution as a PR comment instead of applying it: a person still edits every week ([0011](docs/decisions/0011-update-friendly-workflows.md))
