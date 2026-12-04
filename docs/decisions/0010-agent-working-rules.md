# 0010: Agent rules: briefing, acting through issues, review loops, choosing

<!-- Add a line for this record to the index in docs/decisions/README.md (CI checks). -->

Status: Approved (by Stephen, 2026-12-04, in the platform coordinator's session, on the coordinator's summary of the changes)
Date: 2026-12-04
Authors: Stephen Cox

## Context

Every project's `AGENTS.md` comes from `template/AGENTS.md.jinja`. Issues #73, #74 and #75 report four
things it doesn't cover, or covers in a way that costs the user's time:

1. **Briefing another agent** (#73). Agents now write briefs and prompts for other agents. A brief that
   leans on this session's context fails: one named "the two package principles" without saying which
   (the Common Closure and Common Reuse Principles), and the receiving agent couldn't know.
2. **Acting through issues** (#73). The Never rule on another codebase says to search its issues, then
   "draft one for the user to confirm". It comes from project-template's
   [0013](https://github.com/metalayerlab/project-template/blob/main/docs/design/0013-repository-boundary.md),
   carried by [0001](0001-stacked-templates.md) ("What carries over"), whose decision 4 left `gh issue
   create -R` to ask the user, and `AGENTS.md` to ask in `bypassPermissions`. Base has since allowed every
   `gh` command but a listed few (0001: `Bash(gh:*)`, with `gh pr create -R` denied), so the only gate left
   is the user's confirmation, and for a repository the user owns it hands back work the agent could do.
   `scripts/repo-boundary.py`'s `ADVICE` says the same ("draft it for the user to confirm").
3. **Review loops** (#74). Nothing says when an agent stops reviewing its own work. A thorough review almost
   always finds something, so "review until clean" doesn't end: one session ran four rounds (10, 7, 10 and
   8 findings), the later ones edge cases, each fix adding code for the next round, and stopped only when
   the user asked.
4. **Process** (#75). How to work rule 4 ("Asking the user something? Give your recommendation and why.")
   doesn't say when to ask, so agents ask for choices they could make and undo. #75 proposed a new section
   ("cut steps, questions and checks that prevent no real harm"); the same session shows why that can't be
   the wording: the steps that slowed it most (not publishing history that named a private project, not
   working around a denied command) prevented real harm. Rule 4 came from project-template's PR #35, not a
   record.

Constraints: the wording is tool-neutral (`CLAUDE.md`, `GEMINI.md`, Cursor and Copilot all import
`AGENTS.md`); `AGENTS.md` plus `.agents/stack.md` share a 9,000-character budget, and the skeleton may use
75% of it, 6,750 (0001, carrying project-template's
[0006](https://github.com/metalayerlab/project-template/blob/main/docs/design/0006-context-budget-review.md),
which says to review the budget with a new record when the skeleton reaches 6,750, never piecemeal).

## Decision

All in `template/AGENTS.md.jinja` unless said. The quoted wording is the target; the build may tighten it,
not change what it means.

1. **Briefing another agent** (#73): a new short section after How to work.

   > ## Briefing another agent
   >
   > A brief or prompt for another agent stands alone: it has none of this session. Name each principle,
   > standard or decision in full and say what it means. Separate decided from open; give exact paths, the
   > deliverable and where to stop.

2. **Acting through issues** (#73): the Never rule on another codebase becomes:

   > Change another codebase from here (repos, submodules, dependencies), even when asked: use its issues,
   > never a PR, or the user opens a session there. Search them (`gh issue list -R <owner/repo> --state all
   > -S <terms>`) and comment on a match. Else, in its issue form (or the owner's `.github` repo), every
   > field: if the user owns the repo, file it and give them the link; if not, draft it for them to
   > confirm. No form? Hand-write only on the user's yes, saying why. Say an agent filed it, as a request,
   > not an approval; in a public repo name nothing private. A workaround stays minimal, links the issue
   > next to it, and goes when the fix lands.

   - *The user owns the repo:* its owner is the user's GitHub account or an organisation they own.
   - *Issues only:* never a PR or a code change in another repository, even one the user owns; `gh pr
     create -R`/`--repo` stays denied. Never push to `main`, tag or release stay as they are.
   - *Unchanged:* a repository the user doesn't own still gets a draft for the user to confirm, and a
     hand-written issue (no form) still needs the user's yes.
   - `scripts/repo-boundary.py`: `ADVICE` and its docstring agree, for example "Change another codebase by
     an issue in its own repository (search first; file it if the user owns the repository, else draft it
     for the user to confirm), or in a session opened there."
   - No permission change: `Bash(gh:*)` already allows `gh issue create -R`.

3. **Review loops** (#74): a How to work item.

   > Review your own change once. Fix what a real user would hit, and always security and data-loss
   > problems; list the rest in the PR as known limits. Review again only if a fix touched security, data
   > or what passes and fails; a third round needs the user's yes. Findings turning to edge cases? Say so
   > and stop. This limits your own rounds, not a human's or an independent reviewer's.

   It covers any repeated check-and-fix cycle an agent runs on its own work. Rule 3 (a human reviews every
   change) is untouched.

4. **Process** (#75): not #75's section, and never the words "cut checks". How to work rule 4 becomes:

   > Choose what can be undone yourself and say what you chose. Ask, with your recommendation and why, when
   > the answer is the user's and changes what happens next, or can't be undone.

   Rules 1 (a convention is the user's call) and 2 (a decision gets a design record and stops for
   approval) stay word for word and are not weakened: those answers are the user's by definition. The
   Never line on checks grows:

   > Weaken a check (loosen `scripts/checks.sh`, a `scripts/checks.d/` check or the secret scan, add
   > `continue-on-error`), or bypass a permission denial, hook or rule. If one seems wrong, say so.

5. **Tests** in `tests/test_base.py`: a rendered project's `AGENTS.md` shows each rule, and the hook's
   advice no longer says every issue is drafted for the user to confirm.

6. **Budget** (decided by Stephen, 2026-12-04, in the platform coordinator's session): the 9,000-character
   budget and the skeleton's 75% share (6,750) are unchanged. The build makes room by tightening base's
   existing `AGENTS.md` text, keeping every existing rule's meaning, measured per stack, so that each
   stack's skeleton (`AGENTS.md` plus its `.agents/stack.md`) stays within 6,750. Only if that is not
   enough are the stacks' `.agents/stack.md` files trimmed; that is overlay work, agreed before it starts.

### What this supersedes

- **0001's carried repository-boundary rule** (project-template's 0013, decisions 1 and 4): "draft a new
  one for the user to confirm" and "`AGENTS.md` asks for the user's confirmation" now hold only for a
  repository the user doesn't own. The hook, the issue form and the PR deny stand.
- **How to work rule 4**, which no record held (project-template PR #35).
- Not superseded: 0001's carried terse-session rules (project-template's 0007: reply tersely, end of
  session), kept word for word.

## Alternatives considered

- **#75's "Don't let process get in the way" section:** "cut steps, questions and checks" reads as leave
  to drop a safeguard, and it restates rule 4. Rejected; rule 4 changes and the checks line names
  bypassing instead.
- **PRs in another repository the user owns:** faster, but the code lands without its owners' review and
  outside its sessions; the issue is the request, the work happens there. Rejected.
- **Filing without confirmation in any repository:** in someone else's tracker the agent speaks for the
  user. Rejected; drafting stays there.
- **Review until a round finds nothing:** doesn't end (Context, 3). Rejected.
- **A budget review record, raising the budget or the skeleton's 75% share, to fit the rules:** takes the
  room from projects' own rules. Not chosen; base's existing text is tightened instead.
- **#73's "abbreviation, one-line definition and a test" for every principle:** tightened to "in full and
  say what it means", which carries the meaning in fewer characters.

## Consequences

- Projects get the rules and the hook's advice in their next base update PR: a `feat(agents):` change, a
  minor release, nothing to migrate (`AGENTS.md` and the hook are template-owned).
- **The budget is tight.** Rendered on 2026-12-04 (base v2.5.0, each stack overlay's `main`), `AGENTS.md`
  is 2,925 characters and `.agents/stack.md` 52 (stub) to 3,484 (python). The wording above adds about 995,
  taking the code stacks' skeletons to about 7,060 (typescript-cli) to 7,400 (python): under the 9,000
  budget that `scripts/checks.sh` enforces, over the 6,750 share. Base's headroom test renders only the stub
  (about 3,970) and passes. So the build tightens base's existing text by about 650 characters (Decision,
  6), and its PR reports each stack's skeleton before and after; a stack still over 6,750 then needs its
  overlay to trim `.agents/stack.md`, agreed first.
- The code overlays' project wiki (`docs/wiki/Contributing.md.jinja`) says an assistant that asks "still
  waits for your answer": still true for what it asks, but the overlays may want a line on what it now
  chooses itself. Their change, not base's.
- Rollback: revert the build PR; projects return to the old text on their next update.

## Resolved questions

1. **How does the build fit 6,750?** Decided by Stephen, 2026-12-04: tighten base's existing `AGENTS.md`
   text first, measured per stack; trim the stacks' `.agents/stack.md` only if that is not enough
   (Decision, 6). A budget review raising either number was not chosen.
