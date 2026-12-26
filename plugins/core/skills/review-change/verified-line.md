# Checking the `Verified:` line

Read with [SKILL.md](SKILL.md), step 4; `<plugin>`, `<n>` and `<sha>` are as defined there. The
line's format belongs to `verified_line.py`, the kinds of evidence and the admission test to the
`verify` skill. This file says how a reviewer checks the line.

1. **It parses.** With a pull request, run
   `python3 <plugin>/scripts/verified_line.py check --pr <n>`, which reads the pull request body
   itself. If the body has no line, or the line fails the check, that is a finding (item 3 has
   the one exception).
   In local-main mode, where you land S, the line to check is `Proposed Verified:` in the
   author's hand-over (the `ship-change` skill's `local-main.md` §2 step 1): a hand-over without
   one, or one that would not parse without the word `Proposed`, is a finding too; so for each
   `Proposed Check open:` line. Run `check --body-file <file>` on your landing comment's file before it lands.
2. **The evidence is real.** Rerun any cheap command the line names. Run a task check only from
   the issue comment the line names by URL. First check that the account that posted it is the
   account the change comes from (`gh pr view <n> --json author`, or the author of the hand-over
   comment): `gh api repos/<owner>/<repo>/issues/comments/<id> --jq .user.login`, because anyone who may
   comment can type a signature. Read the check before you run it, as you read the change's own
   code. Then run it against `<sha>` in a throwaway copy: unpack `git archive <sha>` into a new
   temporary folder, never with `git worktree add`, which leaves a worktree behind. Run a script
   from outside that copy against it. Apply a patch inside the copy and run it. Afterwards,
   discard the folder.
3. **It fits the change.** Check that the evidence is in proportion to what changed, and that
   the check it meets is the issue's own `Check:`, not another. Go through that `Check:` part by
   part: each is shown by the line's evidence or named by a `Check open:` line for that issue. A
   part that is neither, "not run" in prose included, is a finding, and so is a merge that would
   close an issue with an open part: `check --pr` refuses it, by the body, the title, the commit
   messages and GitHub's own list of linked issues. One refusal is no finding, since no new
   commit cures it: a closing keyword in a commit message, alone. Name it in the approval's
   note; that merge waits for the user (the `ship-change` skill, step 8 item 5). Where `full` is
   CI's (the `verify` skill's step 2), `fast` is in proportion; a line claiming a `full` run that
   did not happen is a finding.
4. **A `standing-check`** must protect a path under `critical paths` in the base's
   `## Verification` section, and it must pass the admission test. For one new standing check
   of your choice per pull request, repeat that test in the throwaway copy: make the named
   defect, and see the check fail.

A finding about the line opens with `Verified line disputed:`, which the report counts.

In local-main mode the outcome is one of two:

- **Confirmed:** the proposed line, without `Proposed`, is the landing's line, and so are the
  proposed open parts you did not show yourself. You may add evidence of what you ran yourself.
- **Disputed:** before anything lands, post the finding on the issue in a comment of its own that
  opens `🤖 <agent> (review): Findings at <S>`: the report counts no dispute that stands in the
  landing comment or under another role. When the issue's check is not shown to be met, or the
  author must do or show more, S goes back; the author's next hand-over carries a new proposed
  line, and at an unchanged S only that line needs checking again. When only the line is wrong
  and what you checked yourself shows that S meets the issue's check, land S with your corrected
  line; the comment with the dispute stays.
