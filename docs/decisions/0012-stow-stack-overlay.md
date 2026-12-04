# 0012: A stack overlay for GNU Stow repositories (template-stow)

<!-- Add a line for this record to the index in docs/decisions/README.md (CI checks). -->

Status: Proposed
Date: 2026-12-04
Authors: Stephen Cox

## Context

A dotfiles repository managed with GNU Stow is a different kind of project from the ones the stack overlays
serve today. It has no package manager, build or release. Its "code" is shell configuration and scripts,
laid out as **packages**: directories whose contents mirror `$HOME`, linked into it by `stow`. A mistake
doesn't fail a build; it shows up later on a live machine, as a shell that won't start or a missing link.

`andronics/dotfiles` (public) is the first such repository and the first user. What its public tree shows on
`main` (2026-12-04):

- Two packages at the repository root: `shell/` (every host, servers included, no X) and `desktop/`
  (desktops). A Bash driver script, `dotfiles`, at the root runs `stow` (install, uninstall, reinstall,
  completions, check-crypt). It stows with `--no-folding` unless a package holds a `.fold` file, passes
  its ignore regex on the command line (no `.stow-local-ignore`), and **sources** each package's hook
  files (`.preinstall`, `.install`, `.postinstall` and their `un` twins). With no arguments it stows
  every directory at the root except dot-directories, `docs` and `tests`.
- git-crypt (the official tool) encrypts `*.env`; the key comes from `pass` or a GPG key. Two **private**
  submodules hold key directories inside the `shell` package. `core.hooksPath` is `.githooks`, whose
  pre-commit gate refuses a git-crypt file staged in plaintext. gomplate renders theme templates.
- Tests are `tests/*.zsh`, each run as `zsh tests/<x>.zsh`, with no runner. Most stub what they touch;
  two only report measurements.
- Design records in `docs/design/`, indexed in its `README.md`; a long `CLAUDE.md`; a `REVIEW.md`.
- No CI on `main`. A held PR adds gitleaks and shellcheck.

Reported by the repository's owner and not visible on `main`: uncommitted work moves the packages under
`pkgs/` (not yet confirmed); one test needs tmux and hangs without a terminal.

What the owner wants from a template: a secret scan on PRs and pushes; a git-crypt plaintext check that
needs no key; shellcheck for sh and bash and `zsh -n` for zsh; the tests run; a `stow` dry run of each
package into an empty temporary home; one required `ci` check; the design-record template; the agent
rules; a dangling-link check. And what it must never do: install, stow or touch `$HOME` from CI or any
hook; need or hold the git-crypt key; fetch private submodules in CI; take over `core.hooksPath`,
`README.md` or `.gitattributes`; reformat existing files in bulk; run on a desktop runner; auto-merge
template updates.

The failure classes such a repository has met, which the template should guard against:

1. A new file in a package never linked, or a removed one leaving a dangling link in `$HOME`.
2. `stow` aborting because a real file already sits where a link should go.
3. A pull that auto-stashes uncommitted edits in the live checkout.
4. Tests reaching a live session service (the running tmux server, for one).
5. Files left group- or world-writable by a loose umask, then linked into `$HOME`.
6. A file meant to be encrypted committed in plaintext.

This record proposes the overlay, before its repository exists. template-base's 0001 governs it: where the
two disagree, 0001 wins. On the build, template-stow's own 0001 carries this record.

## Decision

### 1. The overlay

- **template-stow**, a stack overlay: base first, then this. It writes `.copier-answers.stack-stow.yml`,
  records `base_answers` and fails unless base is at the release that carries section 7's change (or
  later), as template-go's `base_check` does. Its marker is `Template-owned: template-stow`; its drop-ins
  are `NN-stow-*.sh`; it needs no workflow besides the `stack-ci.yml` slot.
- **No release machinery.** A stow repository has no version: no release-please, changelog or wiki.
  Base's `pr-title.yml` still runs, outside the required checks.

### 2. Questions it asks

Two, and both only **seed** `.stow-packages.toml` (section 3), which is the project's from then on. A later
change is an edit to that file, not to the answer.

| Question | Type | Default | What it seeds |
|---|---|---|---|
| `packages_dir` | str | `pkgs` | Where the packages live: a subdirectory, or `.` for the root. Validator: a relative path with no `..`, not `scripts`, `docs`, `tests` or a dot-directory |
| `profiles` | yaml map | `{all: [shell]}` | Host profiles: each a name and the packages installed together on that kind of host. Validator: a map of names to non-empty lists |

Everything else comes from base's answers. For dotfiles: `owner_is_org` false and `code_owners` `@andronics`
(base 0003, 0005), `dependabot_automerge` off, `personal_data_guard` on (section 6), and the licence is a
question for Stephen (open question 4).

### 3. The layout it assumes, and `.stow-packages.toml`

```text
<root>/
  <packages_dir>/<package>/...   mirrors $HOME; the package's own dot-files (hooks, .fold) are ignored by stow
  tests/                         standalone test scripts (*.sh, *.bash, *.zsh), each judged by its exit status
  docs/design/                   design records
  <the driver>                   the project's own script that runs stow (any name, or none)
  .stow-packages.toml            seeded once, then the project's: the facts the checks read
  AGENTS.md, CLAUDE.md, .agents/, .claude/, .github/, scripts/, ...   base and this overlay
```

`.stow-packages.toml` is seeded once (`_skip_if_exists`, as base's `.github/repository.toml`), read by
the overlay's scripts at run time with `tomllib`, never rendered from. A dot-name keeps it out of a driver
that globs the root. Seeded for dotfiles:

```toml
packages_dir = "pkgs"           # "." when the packages sit at the root
not_packages = []               # root layout only: top-level directories that aren't packages

[stow]                          # what the driver passes to stow, copied exactly; the dry run uses the same
ignore = ['\.((?:pre|post)?(?:un)?install|fold)|README\.md|LICENSE|\.gitignore|\.git|\.DS_Store']
no_folding = true               # --no-folding ...
fold_marker = ".fold"           # ... unless the package holds this file
hooks = [".preinstall", ".install", ".postinstall", ".preuninstall", ".uninstall", ".postuninstall"]

[profiles]                      # host kind -> packages installed together
server = ["shell"]
desktop = ["shell", "desktop"]

[tests]
glob = ["tests/*.zsh", "tests/*.sh", "tests/*.bash"]
exclude = ["tests/theme-contrast-*.zsh"]   # measurements that report and never fail
timeout = 120                   # seconds per test
apt = ["zsh"]                   # what CI installs for the tests: proved on a clean runner at adoption (step 6)
env = { TOOL_JOURNAL = "off" }  # set in every test's environment (section 5): keeps the tool journal quiet
pass = []                       # names passed through from the caller, each one a deliberate leak

[lint]
zsh = [                         # zsh files with no shebang: rc files, .d fragments, library, completions
  "pkgs/*/.zshenv", "pkgs/*/.config/zsh/.z*", "pkgs/*/.config/zsh/.z*.d/*",
  "pkgs/*/.config/zsh/completions/*", "pkgs/*/.local/share/dotlib/*",
]
exclude = ["**/*.md", "**/.gitkeep"]   # globs never linted
```

The seed copies the driver's ignore list as one regex, exactly as the driver passes it. `\.git` matters
beyond hygiene: a submodule inside a package carries a `.git` file, which must never be linked. The
`[lint] zsh` globs matter too: most of a zsh setup is sourced fragments with no shebang (about 76 of
dotfiles' rc, fragment and completion files), which a shebang test alone would never check.

- **The packages directory.** With `packages_dir` a subdirectory, only its directories are packages, and
  nothing base or this overlay adds can be one. With `.`, the packages are the root's non-dot directories
  minus `scripts`, `docs`, `tests` and `not_packages`, and the layout check (section 5) fails on any other
  root directory that isn't a listed package. **A driver that stows "every root directory" would link
  base's `scripts/` into `$HOME`**: dotfiles' driver does today. So a subdirectory is the default and the
  recommendation, and a root-layout project must make its driver skip `scripts` as well as `docs` and
  `tests`. The overlay can't check the driver.
- **Host profiles** are the overlay's only notion of hosts. The dry run stows each profile's packages
  together, so two packages claiming one target fail, and the seeded README lists them. A driver may
  read them or not.
- **The overlay never adds a file stow or the driver reads**: no `.stowrc` (stow reads it from the current
  directory, which a driver often is at, so it would change live installs), no `.stow-local-ignore`, no
  `.stow-global-ignore`, nothing inside a package.
- The stow settings live twice in a project whose driver keeps its own copy, as dotfiles' does. The
  dry run's hook check (section 5) catches the drift that matters most. The driver reading the file is
  the project's choice.

### 4. The slots, and what fills each

| Slot (base 0001) | What template-stow puts in it |
|---|---|
| `.github/workflows/stack-ci.yml` | `workflow_call`; three jobs, `lint`, `dry-run` and `tests` (section 5), each on `ubuntu-latest` with `timeout-minutes` from `CI_TIMEOUT_MINUTES` (base 0009) and checkout with `submodules: false` and `persist-credentials: false` |
| `.agents/stack.md` | The rules in section 8, at most about 2,800 characters (section 7) |
| `.gitignore` | Base's entries (`.env`, `.env.*`, `secrets/`, `*.pem`, `*.key`, `private/`, the local Claude files, the graphify caches), plus the overlay's scratch paths. The project's own lines go below a "the project's lines" comment, where `copier update`'s merge keeps them |
| `.pre-commit-config.yaml` | gitleaks, shellcheck (pinned with CI), and `sh scripts/checks.sh`, for `pre-commit run` by hand or from the project's own hooks. Never installed by the template (section 7) |
| `.claude/settings.json` | Base's lists and hook, plus denies: `Bash(stow:*)` (the dry-run script runs `stow -n` itself), `Bash(git-crypt init*)`, `Bash(git-crypt unlock*)`, `Bash(git-crypt lock*)`, `Bash(git stash*)`, `Bash(git pull *--autostash*)`, `Read(**/*.env)`. A project adds `Read` denies for its other encrypted patterns and its private submodules' paths. No deny names the driver: the overlay doesn't know it, and a project's routine read-only driver commands (a crypt check, regenerating completions) must stay usable |
| `README.md` | Seeded once (`_skip_if_exists`): the packages, the profiles and how to install. An existing README is kept untouched; the contract only needs the file to exist |
| `.github/dependabot.yml` | `github-actions` only. No `gitsubmodule` ecosystem: Dependabot would need the private submodules |
| `.github/pull_request_template.md` | Base's "Template problem found?" item, plus a checklist: which packages and profiles the change touches; links added, moved or removed (and so what each host must restow); git-crypt files staged encrypted; tests isolated |
| `.github/ISSUE_TEMPLATE/config.yml` | The private security-advisory link base requires, and a Documentation link to the README |

Other overlay files, all template-owned: `scripts/checks.d/20-stow.sh`, `scripts/stow-check.py`,
`scripts/stow-lint.sh`, `scripts/stow-dry-run.py`, `scripts/stow-tests.py`, `scripts/stow-doctor.sh`,
`scripts/bootstrap.d/20-stow.sh` (prints which of `stow`, `zsh`, `shellcheck` and `git-crypt` are
missing; installs nothing) and `docs/design/0000-template.md` (template-go's, with its change log).
`docs/design/README.md` is seeded once, then the project's.

### 5. The checks, and where each runs

| Check | What it does | Runs in | Locally |
|---|---|---|---|
| Secret scan | Base's gitleaks job (0006, 0007) | base `secrets` | `scripts/check-docs-secrets.sh` |
| Layout | `.stow-packages.toml` is valid; the packages directory exists; every profile names real packages; every package is in a profile (a warning); in a root layout, no unlisted root directory | base `checks`, via `20-stow.sh` | `sh scripts/checks.sh` |
| git-crypt plaintext | For every path whose `filter` attribute is `git-crypt` (read from that commit's `.gitattributes`, `git check-attr --source`), the blob must start with git-crypt's header `\0GITCRYPT\0`, read with `git cat-file`: no key, no unlock, no working tree. On a PR, every commit in `base..head`; on a push, `HEAD`; locally, `HEAD` and the index. Each path is checked against the base side's patterns as well as its own commit's, so a commit can't drop the attribute and add plaintext in one go; removing a `filter=git-crypt` pattern fails unless the same change adds a `stow-check: crypt-pattern-removed <why>` line to `.gitattributes`. Also fails when a `.gitattributes` file is itself marked for encryption. A repository with no `filter=git-crypt` passes with one line | base `checks`, via `20-stow.sh` | same |
| Tracked links | Every symlink git tracks resolves inside the checkout (a link into a private submodule's empty directory is reported, not failed) | base `checks`, via `20-stow.sh` | same |
| Record index | Every `docs/design/NNNN-*.md` has a line in `docs/design/README.md` and a valid `Status:` | base `checks`, via `20-stow.sh` | same |
| Lint | shellcheck at error level over every sh and bash file (by shebang or `.sh`/`.bash`), and at warning level over those a PR adds or changes; `zsh -n` over every zsh file (shebang, `.zsh`, or `[lint] zsh` globs). shellcheck at a pinned version, downloaded and checksum-checked; zsh from apt | stack `lint` | `sh scripts/stow-lint.sh` |
| Dry run | `stow -n -v` of each package alone, then of each profile's packages together, from a temporary tree of the tracked package files into a fresh empty directory as the target, with the file's ignore and folding settings. Fails on any conflict, and if a file named in `[stow] hooks` would be linked. On a PR, lists the package files deleted or renamed, for the job summary: the links each host must restow | stack `dry-run` | `python3 scripts/stow-dry-run.py` |
| Tests | Each test in `[tests] glob` and not in `[tests] exclude`, by its interpreter, one at a time, under the isolation below, with `[tests] timeout` per test. A test whose header holds `stow-test: local-only <why>` is skipped in CI with a notice naming why | stack `tests` | `python3 scripts/stow-tests.py` (the same isolation) |

**Test isolation is an allowlist, not a denylist.** The runner starts each test with `env -i` and passes
only: `HOME`, `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_STATE_HOME`, `XDG_CACHE_HOME`, `XDG_RUNTIME_DIR`
and `TMPDIR`, all inside a fresh temporary directory; `PATH` built from the system directories (`/usr/bin`,
`/bin`, `/usr/sbin`, `/sbin`) plus the runner's shim directory, never a user's own bin directories;
`LANG` and `LC_ALL` as `C.UTF-8`; `TERM=dumb`; and what the project adds in its file: `[tests] env`
(names set to fixed values, such as turning a logging hook off) and `[tests] pass` (names passed through). So a shell's config-directory variable, a shell-library path,
a GPG home, an SSH agent socket, a password-store path, a window-manager socket and every other variable
of the person running it stay out of a local run as they are out of CI. Also `umask 022` and stdin from
`/dev/null`.

**tmux never reaches a running server.** A test calls tmux with `-L <name>` or `-S <socket>` on every
call, server cleanup (`kill-server`) included: stack.md says so. The runner puts a `tmux` shim first on
`PATH` that refuses, with a message naming the test, any call without `-L` or `-S` other than `tmux -V`,
and otherwise runs the real tmux. `TMUX` and `TMUX_PANE` are absent and `TMUX_TMPDIR` points into the
temporary directory, but only as an extra layer: if that directory is missing, tmux falls back to its
default socket, so the shim and the flags are what count.

**Every script works from `git ls-files`.** Lint, the layout check, the dry run and the doctor list files
with `git ls-files`, never by walking the working tree, and skip submodule paths entirely (gitlinks, mode
`160000`, and everything below them). The dry run stows from a temporary tree of the tracked package files,
not the checkout, so a populated private submodule never shows up in its output or its logs.

What CI never runs, and no template hook either: the project's driver or its hook files; `stow` without
`-n`, or against any real home; anything with the git-crypt key, `git-crypt unlock`, `pass` or GPG; a
submodule init or update; gomplate; a self-hosted runner (the stack jobs name `ubuntu-latest` and never
read `CI_RUNNER`, because a dotfiles test exercises code written for a desktop); auto-merge of anything
(base's `template-update.yml` opens PRs only, and `dependabot_automerge` is off).

**The doctor**, `scripts/stow-doctor.sh`, is the one script that looks at the real home, and only when run
by hand, never in CI or a hook. It reads and reports; it changes nothing:

- `stow -n` of each installed package, from a temporary tree of its tracked files (no submodule paths),
  against `$HOME` lists real files in the way (class 2);
- links under `$HOME` that point into this checkout and no longer resolve, and files in an installed
  package with no link (class 1);
- group- or world-writable files in the packages directory, and the current umask (class 5);
- `rebase.autoStash` or `merge.autoStash` on for this checkout (class 3);
- whether git-crypt is unlocked where `.gitattributes` needs it, and whether `core.hooksPath` is set
  (class 6). It never unlocks, and never changes the setting.

How each failure class is covered: 1, the dry run's deleted-file list and the doctor; 2, the dry run
(conflicts between packages) and the doctor (real files); 3, `.claude/settings.json`'s denies, stack.md's
rule and the doctor; 4, the test isolation; 5, CI's `umask 022` and the doctor; 6, the git-crypt check on
every PR commit, with the project's own pre-commit gate left as it is.

### 6. How base's files coexist with an existing repository

| File | What happens |
|---|---|
| `CLAUDE.md` | Base's (600 characters: `@AGENTS.md`, `@.agents/stack.md`). An existing one is replaced; its content moves (adoption, below) |
| `AGENTS.md`, `GEMINI.md`, `.cursor/`, `.github/copilot-instructions.md`, `LICENSE`, `.editorconfig`, `.gitleaks*.toml`, `.github/` | Base's, new in a repository that has none. `.editorconfig` applies only to lines an editor touches: nothing is reformatted. A project that wants other indents for its own scripts adds its own nested `.editorconfig` |
| `README.md` | The project's, kept (section 4) |
| `.gitignore` | The overlay's composite; the project's lines are carried in below the marker in the adoption PR |
| `.gitattributes` | Neither template renders one: the project's, untouched |
| `.githooks/`, `core.hooksPath` | Left as they are, including any chain from the project's hooks to the user's global hooks. Nothing installs pre-commit (section 7); the project's hooks may call `pre-commit run` or `sh scripts/checks.sh` if it wants |
| Merge method | Neither template sets one: base's `.github/repository.toml` holds only the About box, and base adds no ruleset to a project. A project that merges by rebase keeps doing so. Base's `pr-title.yml` assumes squash merges, but it only checks the title and isn't required |
| `docs/design/` | The overlay names it as the project's records directory, as template-go does. Base renders no records directory into projects (its own `docs/decisions/` is its repository's), so there is no clash. The overlay's `0000-template.md` replaces the project's; the project's `README.md` index and records stay |
| `scripts/` | Base's and the overlay's. Inside the packages directory nothing is added |
| `REVIEW.md`, the driver, packages, tests | The project's, untouched |

**What stays the project's, never the template's:** the driver and its commands; the packages and their
contents; the hook files and what they do; `.githooks/` and `core.hooksPath`; `.gitattributes`, the
git-crypt key and its users; submodules; gomplate and any templating; the tests' content; its design
records; and everything particular to dotfiles: its shell library and dispatchers, the zsh `.d` tiers,
theme and bar tooling, launchers, the desktop-tools version pin and the `pass`/GPG bootstrap.

**What is the template's:** the checks and how they run, the test isolation, the agent rules for a stow
repository, the record template, the PR checklist, and the CI wiring.

**Adoption for dotfiles**, by its owner, as one reviewed PR. **Preconditions**, all of them: the move
under `pkgs/` is complete on `main`, not just started; everything that names the old package paths is
updated with it (on `main` today the driver, the hook files, `.gitmodules`, `.gitignore`, several scripts
and library modules, and every test name `shell/` or `desktop/`, and one test scans
`git ls-files -- shell desktop`); a restow from the new layout has been verified on a host; and the live
checkout is clean and not diverged from `origin/main`.

1. A worktree off `origin/main`, never the live checkout (its owner edits that by hand).
2. `uvx copier copy --trust --skip-tasks gh:andronics/template-base <worktree>`, with the answers above;
   then the same for template-stow. `--skip-tasks`: base's bootstrap would try to install pre-commit
   (section 7). Say no to overwriting `README.md`.
3. Move the old `CLAUDE.md` out before it's replaced. **Decided by dotfiles' owner:** `AGENTS.md`'s project
   section gets only the hard rules (about 2,700 characters are left there, section 7): edit the
   repository, not `$HOME`; the packages and profiles; never commit a git-crypt file unencrypted, never
   bypass the commit gate, never re-initialise git-crypt, nothing behind git-crypt that shell startup
   reads; never pull or stash in the live checkout; a new file needs its link on stowed hosts; the shell
   library's command wrappers stay thin; one program alone talks to the status bar; no agent names are
   written into the files; tmux in tests always with `-L` or `-S`. The reference material goes to
   `docs/` pages that `AGENTS.md` points to, not to `README.md`.
4. Carry the old `.gitignore`'s lines below the overlay's marker, rewriting each package path for `pkgs/`.
5. Run the full-history secret scan. Any findings it reports in the project's existing history are
   handled by section 7's rule before anything else, and a live credential stops the adoption. Mark the
   one line the personal-data guard flags (public DNS resolvers) with `personal-data: ok`; mark the tmux
   test `stow-test: local-only`; check the seeded `[stow]`, `[lint]` and `[tests]` against the driver
   and the tree.
6. Run `sh scripts/checks.sh`, `sh scripts/stow-lint.sh`, `python3 scripts/stow-dry-run.py` and
   `python3 scripts/stow-tests.py` in the worktree. Then prove the test suite in a clean container of the
   CI image with only `[tests] apt` installed, so the list is complete (the tests may need more than
   `zsh`). Fix what fails before the PR, or say why not.
7. The PR. Its owner points branch protection at `ci`; the held lint PR is closed as superseded
   (open question 3); the update and release Apps are installed on the repository (Stephen's step).
8. After the merge, on each host, with a clean tree: `git fetch`, then `git merge --ff-only origin/main`,
   never `git pull`. Then check what must keep working: zsh starts (`time zsh -ic exit`), the generated
   coordinator launchers, the status bar, lock-on-sleep, `./dotfiles check-crypt` and
   `git config core.hooksPath`. The PR changes no package file except the guard's one comment, so no
   restow is needed.

Rollback: revert the PR. Nothing in `$HOME` was changed by it.

### 7. What base would have to change, and what it wouldn't

Checked against base `v2.6.0`:

- **Change: `scripts/bootstrap.sh` must not fail when `core.hooksPath` is set.** It runs
  `pre-commit install` whenever pre-commit is on the PATH, and pre-commit refuses with "Cowardly refusing
  to install hooks with `core.hooksPath` set" and exit 1 (tried on a scratch repository), so under
  `set -eu` the copy's task fails. Base should skip the install with one line saying why and how to run
  the checks instead. It never unsets the setting. A `fix:`, for every project; the overlay's floor is
  the release that carries it. Adoption avoids it with `--skip-tasks` meanwhile. Also: bootstrap's
  `[ -d .git ] || git init` re-runs `git init` in a git worktree, where `.git` is a file. That's harmless
  (git reinitialises and keeps everything), but `git rev-parse --git-dir` is the better test, in the same
  fix.
- **No change: base's files at the root versus what stow links.** Base adds only root files and
  dot-directories, plus `scripts/`. With the packages in a subdirectory nothing base adds is linked. At
  the root, `scripts/` is the one hazard, handled in section 3.
- **No change: the contract's slot and settings checks.** Every slot is filled (section 4); the README
  only has to exist. The `.gitignore` entries base requires match no tracked file in dotfiles (checked),
  and keep key files out of a public repository. The settings checks see base's lists in full.
- **No change: the budget.** `AGENTS.md` renders to about 3,490 characters for dotfiles, so `.agents/stack.md`
  may take at most about 3,260 before the skeleton's 75% share (6,750 of 9,000) runs out. The overlay
  aims at 2,800, which leaves the project about 2,700 for its own rules. The overlay's tests check the
  share on a worst-case render, as base's do.
- **No change: gitleaks on a public repository with git-crypt files and private submodules.** Checkout
  doesn't fetch submodules (`submodules: false`, the default), and the scan sees a gitlink as one line.
  Encrypted blobs are binary to `git log -p`, so they yield no findings. A plaintext blob is scanned like
  any other file. Any findings the scan reports in a project's existing history fail the full-history
  scans (on a push to `main`, nightly under 0007, locally), whatever the stack. **The rule:** a finding is
  allow-listed only once its owner has confirmed it is a false positive, or the credential is revoked or
  rotated. Allow-listing never stands in for rotation, and a live credential blocks adoption until it is
  revoked or rotated. An allowed finding goes in `.gitleaks.toml` as a narrow entry (commit and path
  together, `condition = "AND"`) saying which of the two it is, which 0006 allows. The build confirms
  gitleaks 8.30 honours that, and falls back to a fingerprint `.gitleaksignore` with an amendment to
  0006 if it doesn't.
- **No change: the personal-data guard.** Run on dotfiles' tree, it flags only one line (two public DNS
  resolvers). It skips encrypted files as binary, and a submodule's empty directory as unreadable.
- **No change: the runner guard.** A public repository runs hosted whatever `CI_RUNNER` says; the stack
  jobs never read it. The desktop runner stays out (an arbiter hold).

### 8. What `.agents/stack.md` says

In order, tersely: the layout and `.stow-packages.toml`; edit the repository, never `$HOME`; never run
the driver, `stow` (except through the dry-run script) or a package's hook files, unless the project's
rules say otherwise (its own read-only driver commands, such as a crypt check or regenerating completions,
are the project's to allow); never unlock, lock or
init git-crypt, read an encrypted file's plaintext, or commit a marked file unencrypted; never fetch
private submodules or read their contents; work in a worktree, never stash or auto-stash in a live
checkout; a test is standalone, isolated as section 5 says, and never touches a running service
(start a private tmux server with `-L` or `-S` if one is needed); records in `docs/design/` (stop for
approval); the Definition of done: `sh scripts/checks.sh`, `sh scripts/stow-lint.sh`,
`python3 scripts/stow-dry-run.py`, `python3 scripts/stow-tests.py`; and on a change that adds, moves or
removes files in a package, the PR says what each host must restow.

### 9. Build order and tests

1. **Base:** the `bootstrap.sh` fix (section 7), with a test rendering base into a repository with
   `core.hooksPath` set. Released as a `fix:`.
2. **The repository** `andronics/template-stow`: Stephen creates it, sets its visibility (open question 1)
   and installs the release and update Apps. Its owner is the platform coordinator, through the actor
   steward. Base's Renovate preset (0002) covers its pins.
3. **The skeleton PR:** `copier.yml` (`base_answers`, `base_check`, the two questions), every slot, the
   seeded files, its own `0001` carrying this record. Tests render base and the overlay into a temporary
   directory for each layout (`pkgs` and `.`) and one and two profiles, check the contract and the 75%
   share, and run `copier update` across a base release as template-go's tests do.
4. **The checks PR:** `stow-check.py` and `20-stow.sh`, tested on fixture repositories made in a
   temporary directory: a marked file with git-crypt's header passes and one without fails, in `HEAD`, in
   the index and in one commit of a range; a marked `.gitattributes` fails; a dangling tracked link
   fails; an unindexed record fails; an unlisted root directory fails; a commit that drops a
   `filter=git-crypt` pattern and adds the plaintext file fails, with and without the removal marker;
   a populated submodule's files never appear in any output. No key anywhere: a "ciphertext"
   blob is any bytes after the header.
5. **The stack CI PR:** `stack-ci.yml`, `stow-lint.sh`, `stow-dry-run.py`, `stow-tests.py`. Fixtures prove
   two packages in one profile claiming one target fail; a hook file that would be linked fails; a test
   that would reach `$HOME` writes into the temporary one; a variable set by the caller and not in the
   allowlist is absent inside a test; the tmux shim refuses a call without `-L` or `-S`, cleanup included,
   and a test can't reach a running server even with `TMUX_TMPDIR` pointing at a missing directory; a hanging test is stopped at its timeout; `local-only` skips in CI only; a shellcheck warning
   fails only in a changed file. The template repository's CI runs each rendered variant's Definition of
   done, so the jobs are proven before any project uses them.
6. **The doctor PR:** tested with `HOME` set to a fixture home, never a real one.
7. Release `v1.0.0`, then dotfiles' adoption PR (section 6), by its owner.

## Alternatives considered

- **No overlay; dotfiles keeps the held lint PR.** Two checks, no update path, no agent rules, no contract,
  and the next stow repository copies them by hand. *Rejected.*
- **A feature overlay on a code stack.** A dotfiles repository has no language stack for it to sit on, and
  base needs exactly one stack overlay to fill the slots. *Rejected* for a stack overlay.
- **Run the project's driver in CI with a temporary `HOME`.** The driver sources hook files that fetch
  private submodules, unlock git-crypt from a password store and install tools. *Rejected:* CI calls
  `stow -n` itself, from settings in `.stow-packages.toml`.
- **A real `stow` into a temporary target, then inspect the links.** Says little more than the dry run, and
  breaks a simple rule: CI never stows. *Rejected.*
- **A template-owned `.stowrc`** to hold the ignore and folding settings once. stow reads it from the
  current directory, so it would change what the driver does on a live machine. *Rejected.*
- **The settings as Copier answers.** Changing them would need `copier update -d`, and agents may not edit
  the answers files. *Rejected* for a seeded, project-owned file, as `.github/repository.toml`.
- **Packages at the root only.** A driver that stows every root directory would link base's `scripts/`.
  *Rejected* as the default; kept as an option with the layout check.
- **shellcheck at warning level over every file.** Needs a bulk fix before adoption. *Rejected* for the
  ratchet: errors everywhere, warnings in what a PR touches.
- **Taking over `core.hooksPath` for pre-commit.** The project's hooks guard against plaintext commits and
  chain to global hooks. *Rejected:* the template never installs hooks.
- **Run the tmux test in CI under a pseudo-terminal.** Possible (`script`, tmux from apt), but more
  machinery for one test today. *Not now*: `local-only`, revisit when a second test needs it.
- **Tests on the desktop runner, for the ones that need X or tmux.** The runner is held, and a mistake
  there reaches a live home. *Rejected.*

## Consequences

- Stow repositories get base's update path, agent rules and contract. A change to template-stow ships only
  to them.
- dotfiles gains a required `ci` check, its first CI. Its PRs need the checklist's restow note, and its
  tests must be standalone and isolated, which they mostly are already.
- Two copies of the stow settings in dotfiles until its driver reads `.stow-packages.toml`; the dry run's
  hook check catches the dangerous drift.
- `zsh -n` reports one of dotfiles' test files today, and shellcheck about ten warnings in sh and bash
  files: the first is looked at in adoption, the second wait for the files' next change.
- A new public template repository, an eighth for the platform coordinator, with Apps installed by
  Stephen and an owner change through the actor steward.
- Rollback: a project reverts its adoption PR; the overlay is archived if unused. Base's bootstrap fix
  stands on its own.

## Open questions

Stephen's:

1. **Is template-stow public, like the other template repositories?** Recommended: yes. It holds no
   project content, and a public template lets a public project read it without a token.
2. **Is the move of dotfiles' packages under `pkgs/` confirmed?** Recommended: yes, and adoption waits
   until it is committed on `main`, with `packages_dir = "pkgs"`. If not, the driver must skip `scripts/`
   before adoption.
3. **The held lint PR in dotfiles:** recommended to keep holding it, and close it as superseded when the
   adoption PR merges. Its `-S error` floor becomes the overlay's floor, and base's secret scan replaces
   its gitleaks job. Merging it first adds a second workflow to delete later.
4. **dotfiles' licence** (base asks; a public repository with no licence today). Recommended:
   Proprietary, which changes nothing about who may reuse it; MIT if you want it reusable.

The arbiter's:

5. **Base's bootstrap fix** (section 7) as a `fix:` to every project. Recommended: yes; it changes nothing
   where `core.hooksPath` is unset.
6. **The doctor reads the real home, by hand only.** Recommended: yes, read-only. It is the only way to
   see failure classes 1, 2 and 5 on a live machine, and nothing runs it automatically.
7. **Any findings the scan reports in a project's existing history: section 7's rule, then narrow
   `.gitleaks.toml` entries (commit and path), with no new mechanism in base.** Recommended: yes, with
   `.gitleaksignore` and an 0006 amendment as the fallback. Allow-listing follows a confirmed false
   positive or a revoked or rotated credential, never stands in for rotation, and a live one blocks
   adoption.
8. **Ratcheted shellcheck** (errors everywhere, warnings in changed files). Recommended: yes; no bulk fix.
9. **`personal_data_guard` on for dotfiles.** Recommended: yes; one line to mark.
Answered:

10. **Where dotfiles' `CLAUDE.md` content goes:** decided by dotfiles' owner: only the hard rules go into
    `AGENTS.md`'s project section, and the reference material into `docs/` pages (section 6, adoption
    step 3).
