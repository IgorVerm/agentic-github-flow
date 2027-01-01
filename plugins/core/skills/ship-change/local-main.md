# Local-main mode: landing on the landing branch, then pushing it

Read with [SKILL.md](SKILL.md); `<landing>` and `<plugin>` are as defined there. Landing means
the commit is on the local landing branch of the primary checkout. Pushing that branch is a
separate step and needs the user's word, unless the repository switched automatic pushing on
(§5). Nothing is rebased, squashed or forced to make a landing work. Commits name the issue as `(#n)` without a closing keyword: the issue is closed
after the push is verified, by the `cleanup-merged` skill.

Between pushes the local landing branch is ahead of origin's: `new_worktree.py` and the overlap
check start from it then, and SKILL step 2 merges it in. A repository without a remote has
nothing to fetch or push; `promote_main.py` says so and lands all the same.

Land from a worktree, not from a session whose working directory is the primary checkout: when
the landing branch changed `.claude/` or `.mcp.json`, the sandbox keeps that session from
writing them there, and `merge_landing.py` refuses to freeze them in a primary checkout, where
they would stay behind for good.

## 1. Small change: the author lands it

After SKILL steps 1 to 3 and 5, write the landing comment (below) to a file outside the
repository, then from your worktree, as a call of its own:
`python3 <plugin>/scripts/promote_main.py --body-file <file> --issue <n> <commit>`
([promote_main.py](../../scripts/promote_main.py); `--issue` once per issue the landing
names, also one that stays open for a part of its `Check:`, since the cleanup looks for that part
in the issue's own comments; `--no-issue "<reason>"` for a change without one, `--dry-run` to
check only).
Before it changes anything it asks `landing.py` again and refuses unless the mode is local
main, reads the row `verification gate` (as `push_branch.py` does: `enforce` refuses without a
`Verified:` line in the file that parses, and without `--issue` or `--no-issue`; `observe`
reports it and lands), checks the comment's first line and overlap result and reads each issue
with `gh`. Then it checks the primary checkout, fast-forwards its landing branch to exactly
that commit and posts the file on each issue that does not have it yet (its header lists every
check). It is the compare-and-swap of the landing: nobody claims or releases a slot, and of
two landings at once git lets one through.

- Refused because `<landing>` or `origin/<landing>` is not in the candidate: merge it into your
  branch (SKILL step 2), re-check per §3, run it again.
- Refused with `landing mode unknown`, or because an issue could not be read (GitHub could not
  be asked, as inside the sandbox): run it again as a call of its own (SKILL step 1,
  **unknown**).
- Exit 3, landed but a comment not posted: run the `--post-only` command it prints, once,
  which posts only where the comment is missing. When that fails again (a locked issue, no
  right to comment), stop and report gh's error. Never land again to post it.
- `PROMOTED BUT VERIFY FAILED`: the landing branch moved and no comment was posted; stop and
  report, as it says.
- Any other refusal, or git's: stop and report. Never retry with weaker flags, and never stash,
  move or delete another session's files in the primary checkout to make it pass. If your client
  may not reach the primary checkout, hand the landing to an agent that may.

The script posts the landing comment, on either route; do not post it yourself. In the same
landing, when the repository keeps `archive_implementations.md`, add its line
`YYYY-MM-DD — <item> (#n) — landed <commit>`. The landing comment, its first line as shown
(`<sha>` a prefix of the landed commit):

```text
🤖 <model> (<role>): Landed on local <landing> at <sha>: <what>; checks: <what ran, result>; overlap: <result>

Efficient design: <SKILL step 4; one such line per part, no part no line>
Verified: <kind>: <evidence>
```

It holds one `Verified:` line per landing (the `verify` skill's step 5), plain at the start of
its line, no bullet or bold: the form [verified_line.py](../../scripts/verified_line.py) parses.
Beside it stands a `Check open:` line for each part of an issue's `Check:` that the landing does
not show, for each issue it names (the `verify` skill's step 6). The issue stays open, assigned
to you, until the push; with an open part it stays open after it too (§5).

## 2. Independent review: the reviewer lands it

1. **The author** hands over a clean branch at an exact commit S on the issue, with its
   evidence (what was checked, the commands and their results, a task check's comment URL),
   what is not covered, any `Efficient design:` lines and one line
   `Proposed Verified: <kind>: <evidence>`, and stops writing to it. That is the landing's line
   (§1) as the author would have it, plain at the start of its line; with `Proposed` before it
   no script takes it for the landing's own. Each part of the `Check:` not shown is a line
   `Proposed Check open: ...` in the same way.
2. **The reviewer,** a fresh session or subagent that did not write the change, reviews the diff
   and the evidence of S with the `review-change` skill, and confirms or disputes the proposed
   line as its `verified-line.md` says. What affects correctness or the stated
   requirements goes back to the author; a new author commit needs a new review.
3. **It lands S.** An open question to the user goes first (the `verify` skill's step 2). Then
   `git fetch origin`. Before each `promote_main.py` call below it writes step 4's record,
   naming the commit that call lands, to a file outside the repository and passes it as `--body-file <file> --issue <n>`, so the gate reads the `Verified:` line as
   checked and the script posts the record. When the local `<landing>` and the fetched
   `origin/<landing>` are both in S: the overlap check (SKILL step 5) on S's branch, then
   `promote_main.py <S>`. Otherwise it builds away from the landing branch:
   `python3 <plugin>/scripts/new_worktree.py -C <primary checkout> <n>-integrate --branch integrate/<n> --base <landing>`,
   there `git merge origin/<landing>` when the local `<landing>` lacks it, then
   `git merge --no-ff <S>`: plain merges, since this worktree is not the reviewing session's
   working directory and the sandbox does not protect its `.claude/`, so the gate runs on M's
   own `.claude/`. A reviewer that is a session working in this worktree uses
   `merge_landing.py` for both merges (SKILL step 2). Conflicts whose combined intent is unclear go back to the
   author or the user. A merge commit commits the whole reviewed merge index: stage the resolved
   paths by name, read the complete staged diff, then commit without paths. The full gate runs on
   that result M, then the overlap check, then `promote_main.py <M>`. Its refusals are
   handled as in §1: a moved landing branch is merged into the integration branch and checked per §3.
4. **It records** on the issue through that call, which posts the file once it landed:
   §1's landing comment, signed by the reviewer, with the landing branch's commit
   before, S, which commit each check covered, any `Efficient design:` lines as checked, and
   the landing's one `Verified:` line: the author's proposed line where the reviewer confirmed
   it, else the reviewer's corrected one; and a `Check open:` line for each part still not
   shown. The author posts no second landing comment. With automatic pushing on, the
   reviewer then pushes (§5).

## 3. When the landing branch moved: reusing evidence

After merging a newer landing branch into a checked candidate, read the whole delta from the
checked commit to the new one, deletions and both sides of renames included:

- documents no gate or build consumes: their document checks are enough;
- code or inputs of a gate: the repository's declared fast landing gate, else its mandatory gate;
- your own fixes, a behavioural conflict resolution or a changed S: a new review and the full
  gate.

Record the reason any earlier result was reused. Another move of the landing branch needs
another such step.

## 4. What a landing leaves

A landed commit is "landed, awaiting push": never call it pushed or published. Report unpushed
landings, branches and worktrees at the end of a session. Failed or abandoned work stays on its
branch until the user decides; a correction after a landing is a new change or `git revert`.

## 5. Push the landing branch

**Automatic pushing switched on** (`landing.py --explain` says `automatic push: on`: the row
`automatic push` | `on` in `HANDOFF.md` §Landing settings, which only the user sets, off when
missing): right after each landing whoever landed runs, as a call of its own,
`python3 <plugin>/scripts/push_landing.py` in its worktree
([push_landing.py](../../scripts/push_landing.py), whose header owns the conditions). Every
landing that goes out needs its landing comment, so one with `--no-issue` waits for the user.
- Exit 0: pushed and verified, or nothing to push. Go on with 6 and 7 below.
- Exit 1: it names each reason, and nothing went out: one landing held back holds the push.
  Origin ahead: 1 below. The repository now lands through a pull request: a yes does not help,
  2 below says what to do. A secret or personal data, or GitHub forbids the push: a yes does not
  help either; stop and report. Anything else: ask the user as in 3, with the reasons; their yes
  covers the range, pushed as in 4.
- Exit 2: nothing was pushed, and what it could not read was not judged. GitHub not read (the
  sandbox, a long issue that timed out): run it again as a call of its own; still so, ask the
  user as in 3, with the reason.
- Exit 3: pushed, but origin does not show the commit: stop and report.

Never fall back to a bare `git push` without the user's yes.

**Otherwise, on the user's word:**

1. `git fetch origin`. `origin/<landing>` must be an ancestor of the local `<landing>`
   (`git merge-base --is-ancestor origin/<landing> <landing>`). If not, someone else pushed:
   stop, bring their commits in through a task branch (SKILL step 2) and land again; never force.
2. Run `landing.py` again (on `unknown`, as SKILL step 1 says). If the mode is now
   pull request (a protection or a collaborator was added since), the push would be wrong or
   rejected: stop and tell the user. The landed commits then go out through a pull request from
   a branch at `<landing>`'s tip.
3. Tell the user what goes out (`git log --oneline origin/<landing>..<landing>`: the commits,
   their issues, the checks) and wait for an explicit yes for this push.
4. `git push origin <landing>`, never with `--force` or `+`, and without `-u`. A rejected push
   means stop and go back to 1.
5. Verify: `git ls-remote origin refs/heads/<landing>` equals `git rev-parse <landing>`.
6. The `cleanup-merged` skill: the sweep of landed worktrees and branches, the landed remote task
   branches, and closing each landed issue with its landing commit, except one with an open part
   of its `Check:`, which stays open.
7. Report the pushed commit and what the cleanup removed and kept.

## 6. Undo a landing

With `git revert`, reading the actual history: an ordinary commit takes an ordinary revert; for
an independent landing, revert any later follow-up commits newest first, then
`git revert -m 1 <merge commit>`. Never move or rewrite the landing branch.
