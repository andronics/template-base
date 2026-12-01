# meta/: the platform centre's module for `meta`

`meta/platform` answers "how are the templates?" for `meta platform …`, the front door to every knowledge
centre that the brain's design record 0019 (*One Meta Command Is The Front Door To Every Centre*) defines.
The core (`meta`, in the brain) finds it through the platform coordinator's `meta_module` property, reads
its manifest and caches its output. It is repository tooling: copier renders only `template/`, so projects
never get it.

| Verb | Shows |
|---|---|
| `status` | Each template's latest release and its CI on `main`, and the repos behind their template (Courier's open update PRs). Exit 1 on any `warn` or `fail` |
| `list templates\|updates\|releases` | The seven template repos; Courier's open update PRs; Tagwarden's open release PRs (`owner/repo#N`) |
| `show <template>` | One template: latest release and date, CI on `main`, open PRs, open release PR and its version |
| `releases [--since YYYY-MM-DD]` | Template releases since a date, newest first (default: the last 7 days) |
| `runners` | Record 0009's sweep (section 2): no public repository of the configured owners has a self-hosted runner. Exit 1 on any `fail` or `unknown` |
| `durations <template>` | Record 0009's duration check (section 4), before a release turns time limits on. Exit 1 when it names any job or anything is unknown |

Every verb takes `--json` and `--help`; `meta/platform --meta-manifest` prints the manifest. The first four
read GitHub only through one `gh api graphql` query; `runners` and `durations` read its REST API through
`gh api --method GET`. Nothing writes, and nothing keeps a cache. Exit codes are the record's: 0 well,
1 a problem found, 2 usage, 4 GitHub unreachable, 5 no such template. `status` doesn't run either check.

## The configuration for `runners` and `durations`

Which owners to sweep, and which jobs a release limits, aren't kept in this public repository (record
0009). They are read from a JSON file at `$META_PLATFORM_CONFIG`, or else
`$XDG_CONFIG_HOME/meta/platform.json` (`~/.config/meta/platform.json`):

```json
{
  "owners": ["some-user", "some-org"],
  "releases": {
    "base": {
      "limit_minutes": 15,
      "previous_limit_minutes": 360,
      "answers_file": ".copier-answers.base.yml",
      "workflows": {
        "base-ci.yml": ["Secret scan", "Personal data guard", "Checks", "Workflow lint", "ci", "GitHub's About box"],
        "pr-title.yml": ["conventional-commit"],
        "base-dependabot-automerge.yml": ["automerge"]
      }
    }
  }
}
```

- `owners`: the users and organisations that hold a project made from these templates. The templates'
  own owner is always swept as well (the record names it). A missing or unreadable file, or no owners, is
  reported as `unknown`, never as a pass.
- `releases.<template>`: the jobs that template's release limits. `workflows` maps each rendered workflow
  file to its jobs, by the name the jobs API reports (a job's `name:`, else its key; shell-style patterns
  such as `Test (*)` match matrix jobs). A job is a name, or `{"job": …, "runner": "hosted"}` for one that
  stays on GitHub's runners whatever `CI_RUNNER` says, with `"limit_minutes": N` for a literal limit
  instead of the variable form. `limit_minutes` (default 15) is the variable form's default,
  `previous_limit_minutes` (default 360) the limit in force before the release, and `answers_file`
  (default `.copier-answers.<template>.yml`) what marks a project.

## What the two checks do

**`runners`.** For each owner: every non-archived repository (for gh's own account, its private ones
too; for another user, only its public ones), each one's visibility and registered runners
(`GET /repos/{owner}/{repo}/actions/runners`), and for an organisation its runner groups
(`GET /orgs/{org}/actions/runner-groups`, then the runners of each group that allows public
repositories). A public repository with a runner fails; so does every public repository of an
organisation whose public-allowing group has runners. An endpoint it can't read makes that owner or
repository `unknown`. It uses gh's existing access and asks for no new scope. Plain output lists the
owners and every repository that isn't `ok`; `--json` lists every repository. It takes about a tenth
of a second per repository (eight calls at a time).

**`durations <template>`.** The projects are the configured owners' non-archived repositories with the
release's answers file at the root. For each project and listed job:

- *its new runner*: the guard's answer (record 0009 §2): the repository's `CI_RUNNER` (else its
  organisation's, where that variable reaches it) if the repository is private, else `ubuntu-latest`;
- *its limit*: the job's literal limit, else `CI_TIMEOUT_MINUTES` (repository, then organisation), else
  `limit_minutes`;
- *measured*: the longest run over the last 30 days that ended `success` or `failure` on that runner
  (hosted: GitHub's runner group and the `ubuntu-latest` label; self-hosted: the `CI_RUNNER` label);
- it names a job **near-limit** at 70% of its limit or more; **hit-limit** when a run in the 30 days
  ended `timed_out`, or `cancelled` after 90% of `previous_limit_minutes` (with "at least" its time);
  **unmeasured** with no such run on its new runner (giving the longest run it does have from the
  workflow's latest runs, with its runner and date, or none); **unknown** when its runner, its limit
  variable or any run in the 30 days can't be read. A workflow the project doesn't have is `absent`.
- a job no runner ever picked up (queued, then cancelled) never ran: it is left out of every measure and
  counted as `never_ran`, which an unmeasured job's detail mentions.

It reads every completed run of each workflow from the last 30 days (at least the latest ten) and the
jobs of each (`GET /repos/{owner}/{repo}/actions/runs/{id}/jobs?filter=all`): one call per run, so it
takes minutes for busy projects. Run it directly (`meta/platform durations base`), not through `meta`,
whose 60-second limit would leave it `unknown`. Its output stays out of this repository.

## How the coordinator calls them

- **The hourly sweep:** `meta platform runners --json`. Cached 15 minutes; a `fail` is reported to the
  repository's keeper and the arbiter (record 0009 §2), an `unknown` looked into.
- **Before a release that turns limits on:** `meta/platform durations <template> --json`, run directly,
  its output kept in the release's work folder. Every job it names gets its project's
  `CI_TIMEOUT_MINUTES` set, or is looked into, before the release.

## Tests

`tests/test_meta_platform.py` runs every verb through a small fake core (the record's environment and
rules) against a fake `gh` that answers from `tests/fixtures/meta_platform/` (GraphQL) and from a REST
fixture built in the test file with invented names (`runners`, `durations`), so it needs no network:

```sh
uv run pytest tests/test_meta_platform.py
```

To refresh a fixture, record a live answer and keep it small; the secret fixture holds `@@TOKEN@@`, which
the fake `gh` fills in, so no token-shaped string is ever committed.
