---
name: review-change
description: Review another agent's pull request or branch as the independent reviewer - confirm this session did not write it, run the client's code review and review-security where it applies, check the Efficient design line, and post the verdict for the exact head commit with the script whose format merge_pr.py accepts. Use when asked to review a pull request by its number, or another agent's branch or change before it lands.
---

# Reviewing another agent's change

You are the context that did not write the change, which the review route of the `ship-change`
skill asks for. You find and report: you do not fix the change unless asked, never push to its
branch, never merge it. Your verdict names one commit, which `merge_pr.py` merges on where
automatic merging is on, so [review_verdict.py](../../scripts/review_verdict.py) writes and
posts it (its header owns the format), run as a call of its own, never by hand. `<plugin>` is
the folder two levels above this skill's folder; `<n>` the pull request's number.

## 1. Did this session write it?

If this session wrote or edited any commit of the change, or planned it with the author, stop
and tell the user: the review needs a fresh session, or a subagent given only the pull request
number and the issue, without the author's reasoning. Every agent posts under the same account,
so nothing on GitHub can tell; your word in the verdict is the attestation.

## 2. Pin the commit you review

`python3 <plugin>/scripts/review_verdict.py head <n>` prints the head SHA: `<sha>` below. That
commit, and nothing pushed after it, is what you review and what the verdict names. Fetch it
and the base: `git fetch origin <base>`, then `git fetch origin refs/pull/<n>/head`, and check
that `git rev-parse FETCH_HEAD` prints `<sha>`; if not, the author pushed meanwhile: start this
step again. `<base>` is the pull request's base branch (`gh pr view <n> --json baseRefName`).

## 3. Read the context

The pull request body, each issue it closes or names with `Refs`, with its comments, the
repository's `AGENTS.md`, `HANDOFF.md` and `REVIEW.md` (where it exists) as the base has them
(`git show origin/<base>:<file>`), and the whole diff of the pinned commit:
`git diff origin/<base>...<sha>`. Your verdict rests on this diff.

## 4. Review

- **Code review:** Claude Code `/code-review <n>`; another client its own review command, told
  to review `git diff origin/<base>...<sha>`. It is an aid: `/code-review <n>` reads the pull
  request as it is when it runs, which may no longer be `<sha>`. Check what it reports against
  the diff of step 3: a finding you cannot confirm there is dropped or marked uncertain, and
  what it missed is still yours.
- **`REVIEW.md`:** for each item whose trigger matches the diff, answer its question from the
  diff; a "no", or an answer you cannot give, is a finding.
- **Security:** when the change touches authentication, permissions, secrets or environment
  configuration, dependencies or deployment, the `review-security` skill too. Not installed:
  say so in the verdict.
- **Efficient design:** check the body's `Efficient design:` line against the diff (the
  `efficient-design` skill, §At review). A missing or wrong line, or work growing with all data
  where what changed would do and no bound is stated, is a finding.
- **Verified line:** the body's `Verified:` line, checked against the diff as
  [verified-line.md](verified-line.md) says ([verified_line.py](../../scripts/verified_line.py)
  owns the format). A missing, failing or unproven line is a finding, and so is a part of the
  issue's `Check:` neither shown nor named in a `Check open:` line; in local-main mode the lines
  are the hand-over's `Proposed` ones.
- **Overlap:** the body's `Overlap` line (the `ship-change` skill's step 5). A conflict it names
  that the change does not settle is a finding.
- **Tests:** the checks the repository requires for this kind of change ran and pass (the
  pull request's CI, or run them). A weakened test or gate is a finding.

A finding is a defect the change must fix before it lands: file and line, what goes wrong in
which case, and the fix it needs. Advice that need not block goes into the approval's note;
advice that names a defect states its failing case; what becomes of it: `ship-change` step 1. An
open question you cannot settle from the code is a finding, not an approval.

## 5. Post the verdict

`<agent>` is the name you sign comments with: your client and model (`Claude Opus 5.5`, `Claude
Fable 5.2`; the core rules' signature), without parentheses.

- **No finding:** `python3 <plugin>/scripts/review_verdict.py approve <n> --sha <sha> --agent
  "<agent>" --note "<what you checked, review-security yes or no, the Efficient design and Verified
  lines, advice>"`.
- **Findings:** write them to a file outside the repository, one numbered item each, then
  `python3 <plugin>/scripts/review_verdict.py findings <n> --sha <sha> --agent "<agent>"
  --body-file <file>`.

`--dry-run` shows the comment without posting. The exit codes:

- 0: posted for the head. Report the verdict, `<sha>` and the comment's URL to whoever asked.
- 1: refused, nothing posted. *The head is …, not …*: the author pushed during the review; go
  back to step 2 for the new head. If `git merge-base --is-ancestor <sha> <new head>` succeeds,
  only the commits since `<sha>` need reading; otherwise (a force-push) the whole diff again.
- 2: a usage error, an unreadable body file (UTF-8 only) or GitHub not read; nothing was
  posted. Fix the call and run it again.
- 3: posted, or possibly posted, but the head moved or could not be read afterwards: the
  comment covers `<sha>` only. Look at the pull request, then review the new commits and post
  for the new head.

## A branch without a pull request

In local-main mode there is no pull request and no script to run: the author hands over an
exact commit S on the issue. Run steps 1, 3 and 4 on S (`git diff <landing>...S`); post the
findings on the issue, signed `🤖 <agent> (review):` and naming S. Without any, or with
only a line that verified-line.md lets you correct yourself, land S as §2 of `ship-change`'s
`local-main.md` says; else S goes back.

## Gotchas

- An approval covers `<sha>` only. After a new commit of the author, `merge_pr.py` refuses
  until a new review approves the head; only conflict-free merges of the base may follow an
  approval.
- Never edit a verdict comment; post a new one. `merge_pr.py` counts the newest signed verdict
  of the account, and an edited one never approves.
- Post the verdict as the script does, a pull request comment. A GitHub review (Approve,
  Comment) never approves for `merge_pr.py`, because gh cannot say whether it was edited; a
  signed one that does not approve still blocks.
- A request for changes on GitHub by someone with write access still blocks the merge after
  your approval; it is theirs to withdraw.
