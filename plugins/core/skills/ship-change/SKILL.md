---
name: ship-change
description: Land finished work from a task branch in the mode the repository uses - a pull request, or a guarded fast-forward onto local main - after detecting the mode, picking the review route, running the checks and asking the user before every push a standing grant does not cover, then see the pull request through review, CI and merge. Use when work on a branch is done and ready to land or for review, or when the user asks to push, land, publish or open a pull request.
---

# Landing a finished branch

The user decides every push, unless a standing grant covers the push of your own task branch
in pull-request mode (step 6), or the repository switched automatic pushing of the landing
branch on in local-main mode ([local-main.md](local-main.md) §5). This skill prepares
everything first, so that the user's yes is the last step. It never force-pushes, and it marks a
pull request ready, or merges it, only on the user's word for that pull request or where they
switched automatic merging on (step 8).

Work starts on a branch in a worktree, in both modes. `python3 <plugin>/scripts/new_worktree.py <task>`,
run from the repository's primary checkout (from a chat's worktree with `-C <primary
checkout>`, never after a `cd`), makes `../<repo>-worktrees/<task>` on a new branch
`agent/<task>` from the freshly fetched landing branch. `<plugin>` is the folder two levels
above this skill's folder ([new_worktree.py](../../scripts/new_worktree.py)). Every worktree
this skill makes, the integration worktree of step 2 too, comes from that script, so on macOS
its tracked files are copy-on-write clones of the primary checkout's unless the user switched
that off (`AGENTIC_GITHUB_FLOW_CLONES=0`; the script's header owns the details). Run each
script below as a call of its own, nothing chained or piped: most reach GitHub.

## 1. Detect the mode, pick the review route

Run `python3 <plugin>/scripts/landing.py --explain` in your worktree ([landing.py](../../scripts/landing.py),
whose header owns the rule). Its last line is the mode, the line before it the landing branch
(`<landing>` below; the remote's default branch unless the repository names another):

- **pull request:** teams, a server that requires pull requests, and whenever GitHub's answer
  cannot settle it. Steps 2 to 7 below.
- **local main:** one person with write access, no protection, no team signal (trunk-based
  development for a very small team). Steps 2, 3 and 5 below, then
  [local-main.md](local-main.md) in place of 4, 6 and 7.
- **unknown** (exit 3): GitHub could not be asked from here, which the `check:` line before it
  explains; inside the Claude Code sandbox gh cannot read its configuration. Run the same
  command again as a call of its own, which the sandbox's configured exceptions can let out,
  and follow that answer. Never pick a mode yourself.

Run it again at every landing, with `--explain` to see the signals it read, and never carry a
mode over from an earlier task. A repository fixes its mode in `HANDOFF.md`, merged like any
other change: `landing` is `pull request`, `local main` (which cannot overrule a server that
requires pull requests) or `auto` (detect); `landing branch`, left out, is the remote's default
branch; `automatic merge` is `on` or, left out, off (step 8), and so is `automatic push`, for
the landing branch in local-main mode (local-main.md §5). A value cell holds the value alone:

```markdown
## Landing settings

| Setting | Value |
|---|---|
| landing | `auto` |
| landing branch | `main` |
| automatic merge | `off` |
| automatic push | `off` |
```

The review route, in both modes:

- **Small change:** one bounded, low-risk change with an obvious diff, simple checks and a simple
  rollback (copy, documentation, an isolated fix that keeps existing contracts). You check it; no
  separate review, but for step 8 item 2.
- **Independent review:** anything larger, or risky whatever its size: several components, a
  shared interface, a data migration, authentication, permissions, security, deployment,
  dependencies, agent rules, guards, hooks. A context that did not write the change (a fresh
  session, a subagent) reviews it with the `review-change` skill. The repository's own required
  reviewers still review it on GitHub; in local-main mode the reviewer also lands it.

On either route, whoever checks the change checks the `Efficient design:` and `Verified:` lines
of step 4 against the diff; a reviewer who lands gets the latter as a proposal.

**A review's advice** (what need not block) has one outcome, the first that fits
(`DESIGN_DECISIONS.md`, 2026-12-01): small advice inside the change's scope is fixed before it
lands, a new commit with its re-review; a defect, a concrete case where something goes wrong,
becomes a follow-up issue (`open-issue`); the rest stays in the review's note. Advice gets one
fixing round: the re-review's advice on that fix stays in the note, a defect still an issue. A
security finding keeps the effect its level has in `review-security`'s severity table.

The claim, made when you start work on an issue that has no assignee: assign it to the account
you post under (`gh issue edit <n> --add-assignee @me`) and name your branch and worktree in a
signed comment. The overlap check of step 5 reads the assignee.

## 2. Bring the landing branch in

`git fetch origin`. If `origin/<landing>` is not an ancestor of your branch
(`git merge-base --is-ancestor origin/<landing> HEAD`), merge it with
`python3 <plugin>/scripts/merge_landing.py origin/<landing>`
([merge_landing.py](../../scripts/merge_landing.py)), never a bare `git merge`: the Claude Code
sandbox keeps a session from writing its own worktree's `.claude/` and `.mcp.json`, so a merge
that changes them fails there. The tool commits the ordinary merge and keeps those files on disk
as the chat started with them (its header says how and when it refuses). The cost: a running
chat keeps the `.claude/` it started with, so its gates test that `.claude/`, and new skills and
agents arrive in the next chat. In local-main mode do the same with the local `<landing>`, which
holds landings not pushed yet. Without a remote, the local `<landing>` alone. Never rebase.
Conflicts whose combined intent is unclear go to the user. The same tool brings the landing
branch in during the work, not only here; the guards plugin's merge guard refuses a bare merge
that would fail, and the tool takes in what a failed bare merge left behind (untracked files,
and tracked files a fast-forward already rewrote) when it equals the merge's version (#108).

- A conflict outside `.claude/` stops the merge as usual: resolve, stage by name, commit; to back
  out, `merge_landing.py --abort` (a plain `git merge --abort` fails on frozen paths).
- A conflict inside `.claude/` or `.mcp.json` is refused: resolve it where the sandbox does not
  protect them, in a worktree that is not this session's working directory:
  `python3 <plugin>/scripts/new_worktree.py -C <primary checkout> <n>-integrate --branch integrate/<n>
  --base <your task branch> --no-fetch`; there a plain `git merge origin/<landing>`, resolve,
  stage by name, commit, and run the checks there. Back in your worktree,
  `merge_landing.py integrate/<n>` takes that merge in (a fast-forward).

## 3. Checks

- Read the whole diff: `git diff origin/<landing>...HEAD`.
- Run the checks the repository requires for this kind of change (`HANDOFF.md`, `AGENTS.md`,
  the CI workflow; whether `full` runs here or in CI: the `verify` skill's step 2); a failing
  check is fixed, never weakened or skipped. In local-main mode no server runs them after you:
  every check the repository requires for this change type runs here.
- `git status` shows nothing you meant to commit and did not.
- With the security plugin installed, its `scan_secrets.py` on the repository is clean, or every
  hit is explained.

## 4. Prepare the pull request

Write the title and body to a file outside the repository. The body starts with
`🤖 <model> (<role>):` and holds what changed and why, how it was checked, what is not covered,
a line `Overlap check: <result>` (step 5), the `Efficient design:` lines (below), one line
`Verified: <kind>: <evidence>` (the `verify` skill's step 5 chooses the evidence;
[verified_line.py](../../scripts/verified_line.py) owns the format, and
`python3 <plugin>/scripts/verified_line.py check --body-file <file>` exits 0 when it parses), and
`Closes #<n>` for the issue it finishes. An issue with a part of its `Check:` not shown gets a
`Check open:` line (the `verify` skill's step 6) and `Refs #<n>` instead. Draft or ready: draft
while an independent review is still open.

**`Efficient design:`** one short line per part that runs repeatedly or over growing data; no
such part, no line; a small fixed size, only its bound and why it holds. It gives the ordinary
event and the heaviest (an edit, a load, everything changing at once), what each grows with, and
a number, measured where cheap, else counted (items touched at the largest size); say which.
"Holds" is no line.

## 5. The overlap check

Other sessions may have unmerged work in the same files. Run
`python3 <plugin>/scripts/overlap_check.py --branch <your task branch> --issue <n>`
([overlap_check.py](../../scripts/overlap_check.py)), `<n>` the issue it works on. It only reads git and `gh`, compares
against the landing branch as fetched in step 2, and lists the local branches, open pull
requests and claimed (assigned) open issues that share a path with yours; `--no-github` in a
repository without a GitHub remote.

- Exit 0: nothing to do.
- Exit 1: for every hit that is older than your work or claimed, read the design note (or
  newest signed comment) it names, and add one line per hit to the pull request body of
  step 4, or in local-main mode to the landing comment: the two agree, or what the later one
  must change. A conflict of design goes to its authors or to the user, not into this landing.
- Exit 2: nothing was judged. Fix the call, or fetch, and run it again; never report it as
  no overlap.
- Exit 3 (GitHub not read; any branch hits it lists count as for exit 1): run it again; go on
  without the pull requests and claims only with that limitation stated in the body.

## 6. Ask, or push under a standing grant

**A standing grant** for the push of your own task branch, written where
[push_branch.py](../../scripts/push_branch.py) reads it (its header owns the conditions): the
repository's `HANDOFF.md` §Standing permissions on the default branch, or an overlay file the
user installed outside the repository, each with the line `standing grant | push_branch.py`.
Then go on with step 7 without asking. The grant covers only what the script lets through: your task branch alone, pull-request
mode read from the setting or from GitHub, the pre-push hook installed, no path that leaves only
on the user's word, the overlap result in the body. Whatever it refuses is asked as below.

**Otherwise,** one message to the user: the branch, how many commits, the checks and their
results, the overlap check's result, any `Efficient design:` lines, the pull request title, draft
or ready. Wait for an explicit yes for this push. A yes for an earlier push does not cover this
one.

## 7. Push and open the pull request

**Under the grant:** `python3 <plugin>/scripts/push_branch.py --grant <HANDOFF.md or the
overlay file> --title "<title>" --body-file <file> --draft` in your worktree.
It checks, pushes your branch with the pre-push hook's protected-path check switched on, and
opens the pull request. Exit 0: report its URL. Exit 1: it names each reason (a protected path,
no hook, no grant where named, a refusal by the hook): nothing was pushed; ask the user as in
step 6 for that push. Exit 3: the branch is pushed but the pull request was not opened: open it
with `gh pr create` as below and report. Never fall back to a bare `git push` without the
user's yes.

**On the user's yes:**

1. `git push origin <your task branch>`: your own task branch only, never the landing branch,
   never with `--force` or `+` (and without `-u`, which writes upstream settings into the git
   configuration). A rejected push means stop: fetch, go back to step 2, ask again.
2. `gh pr create --base <landing> --head <branch> --title "<title>" --body-file <file>`
   (`--draft` for a draft). Without `gh`, give the user the title, the body and the compare URL
   (`https://github.com/<owner>/<repo>/compare/<landing>...<branch>`), and stop.

Then report the pull request URL and the first CI result (`gh pr checks <n>`).

## 8. After the pull request is open

Your own pull request, in pull-request mode, until it is merged or the user takes it over:

1. **CI monitor.** Where the client watches a session's pull request (the Claude desktop app:
   `set_monitor` with `auto_fix: true` and the pull request's URL), switch it on for the pull
   request you opened: it wakes the session. Never the client's own auto-merge
   (`set_auto_merge`): merging goes through item 5.
2. **Independent review,** on that route of step 1, and on either where automatic merging is on
   (`merge_pr.py` asks for it). A subagent given only the pull request number, and for a
   re-review the links of the earlier findings comments, runs the `review-change` skill and
   posts its verdict for the head commit.
3. **Findings and failures become new commits** on the branch (never `--amend`), pushed as in
   step 7, under the grant without asking (`push_branch.py --grant <…>` alone: the pull request
   is open), and then, where item 2 asks for a review, a re-review of the new head, which reads
   the commits since those findings. A fix that makes a small change risky moves it to the
   independent route. After the third review with findings, stop and report to the user: a person
   decides from there. A change in the landing branch is merged in (step 2); a review of an
   earlier head still counts across conflict-free merges of the landing branch alone
   (`merge_pr.py`'s header).
4. **Wait for CI** in the foreground: `gh pr checks <n> --watch`, called again when the tool's
   timeout ends it.
5. **Ready and merge,** once every check is green, no open question to the user can change what
   lands (the `verify` skill's step 2) and, where item 2 asks for a review, the newest one
   approves the head:
   - **Automatic merging switched on** (`landing.py --explain` says `automatic merge: on`: the
     row of step 1, which only the user sets): run
     `python3 <plugin>/scripts/merge_pr.py <n> --ready` ([merge_pr.py](../../scripts/merge_pr.py)),
     never `gh pr ready` or `gh pr merge` yourself. It marks the draft ready and merges only when
     every condition in its header holds. A refusal for a path that merges only on the user's
     word (rules, guards, hooks, permission settings, the installer, CI or deployment
     configuration, the merge and push gates, the switch itself), for removed checks, for the
     third findings round, or for a closing keyword in a commit message of an issue with an open
     part (no new commit cures it; on either route, reopen that issue after the merge) waits for
     the user: ask, and on their word merge as below.
   - **Not switched on:** tell the user it is ready to merge (checks; the approving review, or
     that only you checked it) and wait for their word.
   - **On the user's word:** `gh pr ready <n> -R <owner/repo>`, then
     `gh pr merge <n> -R <owner/repo> --<method> --match-head-commit <sha> --delete-branch`,
     with the method the repository uses. The word covers deleting the branch on GitHub. Never
     without `-R`: gh then also removes the worktree holding the branch, under a live chat.
     **The word keeps holding for this pull request** while later commits only fix review findings
     or failing checks, or bring the landing branch in (versions raised included), and the new
     head, `<sha>`, meets the conditions above. Ask again when a commit makes a gate let more
     through, when the scope grows, also to a path that merges only on their word, or when the
     third review has findings.
6. **After the merge:** the `cleanup-merged` skill.
