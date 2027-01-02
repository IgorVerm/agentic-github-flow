# agentic-github-flow: design decisions

Rulings of the maintainers named in `HANDOFF.md`, newest first, with their words. Detail lives on
the linked issue.

## Verify: `full` holds what it can run, and an open question goes before it, 2027-01-01

**Decision (the maintainer),** on #300, chosen there by button: "A: volledige controle compleet
(Aanbevolen)" (full check complete) and "B: eerst jouw antwoord (Aanbevolen)" (your answer
first). **Why:** in a private repository a fault passed a green `full` twice, because the two
checks that would have caught it ran by hand alone since CI was switched off; a document named the
moment, and both landings missed it. And `full` ran on a version with a part the user had not yet
been asked about and then turned down. **What** (the form is the implementer's, on #300, not the
maintainer's words): (A) at the first writing and at every audit `full` is compared with every
check the repository holds, and runs each one it can, also one a document leaves to a person; only
what it cannot run gets a line with the reason. (B) a question to the user already open whose
answer can change what lands goes to them before `full`; where `full` is CI's, the push goes on
and the merge waits. **Shown by fresh subagents** on made-up
cases, old text against new: for A with hand-run checks named in a document 0 of 2 against 2 of 2;
for B, as overview chat and as integrator, 0 of 2 against 2 of 2. Where no document named a
moment, the old text found the gap as well (3 of 3). **Left as it is:** closing with an open part
and the form of the lines (#283 covers them), and that the review, not the `Verified:` line, finds
faults. **Rejected:** a script that compares `full` with the workflows; an extra run before every
`full` to find expected values a change makes stale. **Binds:** `verify` step 2 and
`writing-the-section.md`, `ship-change` step 8 and `local-main.md` §2, `issue-handover` `method.md` §8.
**Detail:** issue #300.

## A chat at work is written to by name, and a hand-over waits for its own helpers, 2026-12-28

**Decision (the maintainer),** on #299, through the overview chat, chosen there by button:
"Antwoorden op tijd (Recommended)" (answers in time) and "Eerst controleurs afwachten" (wait for
the reviewers first). **Why the answers were late:** the desktop app holds a message to a chat's
`local_…` id until that chat's turn ends. Of 559 such messages to a chat at work about 515 arrived
at a turn's end, about 240 after more than 5 minutes, the longest after ten hours; of the 19 sent by
name and read mid-turn the median was 18 seconds. **What** (the form is the implementer's, on #299,
not the maintainer's words): the sender uses the name, with the ruling on the issue first; the
receiver looks at its issue at four moments, about 5 calls per hour of work; a hand-over before the
branch is ready waits for its own subagents and runs, or names each under `Not judged yet:`, and
stops one that writes in the worktree. **Not shown by the task check:** that the receiver's
sentence changes anything: fresh subagents looked at the issue with the old text too, in all four
cases, while in 4 of 7 long waits in practice (the eight traced, two overlapping ones as one) the
chat read no issue at all. **Rejected:** a hook that asks GitHub (a call per tool call, or a loop,
for what the name already solves). **Binds:** `issue-handover` and its `method.md` §4, §5, §6 and
§8. **Detail:** issue #299.

## GitHub reads go through a script that cannot write, 2026-12-26

**Decision (the maintainer),** chosen twice by button, through the overview chat: "Stoppen,
leesscript maken" (stop, make the read script). It stops #282, where the git guard judged from the
text of a shell command whether a `gh api` call only reads. Six reviews each found a spelling in
which a write would pass without a question: reading shell text has no end. The boundary is now a
program without a way to write. Only that program may get a standing permission; for a `gh api`
call the ask rules stay as they were, with the spellings they miss (#290). Of 60 recorded questions
the script serves 40 as they stand, and 6 more once the read is a call of its own; 12 were writes.
**What** (the form is the implementer's, on #293, not the maintainer's words): `gh_read.py` takes
`gh api`'s own words for a path or a GraphQL query and starts one of two fixed calls. What its
reader of GraphQL does not know, it refuses. gh gets a short list of environment variables, because
its jq can read them. The git guard adds a note for the chat that names the script and decides
nothing, because the question itself comes from permission rules, which carry no text.
**Rejected:** the guard's judgment of shell text (#286); an allow rule for `gh api` in any form; a
wrapper for other `gh` commands; a header, a host or a field on a path. **Binds:**
`plugins/core/scripts/gh_read.py`, `pre_tool_git_guard.py` (the note), `docs/install.md` (*Reading
GitHub without a question*), `HANDOFF.md` (critical, and merged only on the user's word).
**Detail:** issue #293.

## Agent-made procedure trimmed: four changes, 2026-12-26

**Decision (the maintainer),** on #289, through the overview chat, chosen there by button:
"Ja, openen en starten" (yes, open and start it), on the four changes below. Two read-only checks
of 2026-12-26 found that the prohibitions rest mostly on his words or on real accidents and stay,
and that the excess is procedure agents added: 49 question cards about pushes and merges in four
days, and a review asked for small changes too, against his "enkel groter werk" (only larger work).
**What** (the wording is the implementer's, on #289, not the maintainer's words): (1) his word on
a merge keeps holding for that pull request while later commits only fix review findings or
failing checks, or bring the landing branch in, each new head with green checks and, on the
independent route, an approving review; a commit that makes a gate let more through, a grown
scope or a third review with findings asks again. (2) The author checks a small, low-risk change;
`merge_pr.py` still asks for an approving review where it merges by itself. (3) A number or limit
an agent proposed holds only for the case the maintainer said yes to. (4) The `merged:` comment
and the sentence on mode and route on the issue go: no script, hook, test or skill reads them.
What stays open of a `Check:` is said by `cleanup-merged` step 4, as before. **Unchanged:** the
rules against lost work and leaked secrets, no push, publication or merge without his yes, the
guards, hooks and permission lists. **Binds:** `rules/core.md` §Work and documents, `ship-change`
steps 1 and 8, `issue-handover` step 7 and `method.md` §4, `cleanup-merged` step 4,
`codex-issue-chats`. **Detail:** issue #289.

## Efficient design: the line names the heaviest event, with a number, 2026-12-26

**Decision (the maintainer),** on #287, through the overview chat: "akkoord" (agreed), on the
advice to keep the rule of 2026-11-11 (below) and sharpen it, and to keep measuring at intervals.
Measured in one private repository: 152 of 173 larger landings carried the line and 14 of 16
checked ones were right, but what slipped through were mostly peaks, a rare event that rebuilds far
more than it changed. **What** (the form is the implementer's, on #287, not the maintainer's
words): one line per part that runs repeatedly or over growing data, with its ordinary and its
heaviest event, what each one's work grows with, and a number, measured or counted. A small fixed
size needs only its bound, a change without such a part no line; the reviewer finds a line left out
wrongly, and a heavier event the author did not name. **Not shown by the task check:** that the new
text finds more. Fresh subagents named the peak with the old text too, in all six heavy cases;
whether it helps at the end of long work, the count after 30 landings shows. A project with a
performance budget writes down when its heavy events are measured again and who starts that.
**Rejected:** a gate or a script that reads the line; a line that only says nothing runs repeatedly
(the issue still allowed it; the overview asked to weigh it). **Binds:** `rules/core.md` §How to
work, `ship-change` step 4 (the owner of the line's content) and `local-main.md` §1,
`review-change` step 4, `efficient-design`, `verify`'s `writing-the-section.md`. **Detail:** issue
#287.

## An open part of the `Check:` holds back the closing, not the landing, 2026-12-25

**Decision (the maintainer),** on #283, through the overview chat, chosen there by button:
"Beide starten (Recommended)" (start both), on the proposal that an issue does not close while a
part of its `Check:` is open and that the evidence names that part. Measured over two days of
landings in one repository in local-main mode: at least 9 of 40 `Verified:` lines did not show
the issue's own `Check:`; 6 of the 9 said so in prose, and nothing acted on it. **What** (the
form is the implementer's, on #283, not the maintainer's words): one line per open part beside
the `Verified:` line, `Check open: #<n>: <part>; can show it: <who or what>`, owned by
`verified_line.py`. `merge_pr.py` refuses a merge that would close that issue, whatever the
verification gate says. In local-main mode the `cleanup-merged` skill holds the close: whether a
later comment shows the part is a reading of prose, so no script decides it. A landing without
the line has no open part known, so earlier ones parse as before. **Rejected:** refusing the
landing or the push over an open part; a kind of its own inside the `Verified:` line (it could
not name the issue of a landing with several); reading "not run" in prose with a script; a
second fixed line for a part shown later. **Binds:** `verify` step 6, `ship-change` step 4,
`local-main.md` §1, §2 and §5, `cleanup-merged` step 4, `review-change` `verified-line.md`,
`codex-issue-chats`. **Detail:** issue #283.

## Local-main: landed work is pushed without asking where the user switches it on, 2026-12-25

**Decision (the maintainer),** through the overview chat, chosen there by button: "Ja, openen en
starten (Recommended)" (yes, open and start it), on one script that pushes landed work without
asking, only in a repository where he switched it on. In a private repository in local-main mode
14 pushes in 24 hours had each asked him twice. **What** (the form is the implementer's, on #281,
not the maintainer's words): the row `automatic push` | `on` in `HANDOFF.md` §Landing settings,
off when missing, no overlay; `push_landing.py` pushes the landing branch alone, and only when
each move of the local landing branch since origin's commit is proven by the unedited landing
comment for exactly that commit. One landing held back holds the whole push. What leaves only
on the user's word (protected paths, the settings sections, removed checks) still asks, and so
does a bare `git push`. **Rejected:** an allow rule for `git push` of the landing branch (it checks
nothing); proof by the commits' `(#n)` alone (a commit made on the landing branch has one too);
pushing only the part before a held landing (a second kind of push for a rare case).
**Binds:** `rules/core.md` §Git, `plugins/core/scripts/push_landing.py`, `landing_comment.py`,
`landing.py` (and its copy), `merge_pr.py` (`EXCLUDED`), `ship-change` `local-main.md` §5,
`issue-handover`, `docs/install.md`. **Detail:** issue #281.

## Local-main: the author proposes the `Verified:` line, the integrator judges it, 2026-12-24

**Decision (the maintainer),** on #274, through the overview chat, chosen there by button:
"Bewijs laten controleren (Recommended)" (have the evidence checked). On the independent
local-main route the integrator wrote the landing's line and landed it, so nobody checked it,
while reviewers of pull requests did find faults in the author's line. This changes the ruling
of 2026-12-05 on #226 (below, *One `Verified:` line per landing, in local-main mode the
lander's*) in who proposes and who judges; one parsable line per landing, in the landing
comment, stays. **What** (the form is the implementer's, on #274, not the maintainer's words):
the hand-over carries `Proposed Verified: <kind>: <evidence>`, which `verified_line.py` does
not read as a line. The integrator lands it as confirmed, or posts `Verified line disputed:` in
a review comment of its own on the issue, where `verify_report.py` counts it. Then S goes back
to the author, or, when only the line was wrong, lands with the integrator's corrected line.
The small-change route, without a second reader, stays as it was, and so does the rule for new
standing checks. **Rejected:** a plain `Verified:` line in the hand-over (two parsable lines
per landing again); a dispute only in the landing comment (not counted). **Binds:**
`ship-change` `local-main.md` §2, `review-change` step 4 and `verified-line.md`, `verify` step
5, `issue-handover` step 2, the `codex-issue-chats` and `codex-worker` skills. **Detail:**
issue #274.

## The sandbox-network guard refuses what fails inside, and says it at the start, 2026-12-23

**Decision (the maintainer),** on #123, 2026-11-22, on a precise refusal, a sentence at the start
and the strict setting: "akkoord 2 harde regel niet standaard want er gaat waarschijnlijk veel
niet werken dan" (agreed; the hard rule not as the default, because then much will probably not
work). Started on 2026-12-23 with his "ok", which adds: a failed connection is never reported as a
missing SSH key. **What:** the guard refuses with one complete command, in about 500 bytes:
(1) a call that asks to leave the sandbox although every part matches an entry; (2) a call with a
faithful lone form, whether or not it asks to leave; (3) a call that keeps a gh command, or a git
one for an ssh remote, inside the sandbox. What asks to leave and has no lone form passes to the
person's permission mode. A `SessionStart` and a `SubagentStart` hook, installed only with
`--guards sandbox`, say the same in one sentence of fact.
**Why (3), by replay** (transcripts of 2026-11-01 to 2026-12-23; threshold: nine in ten of the
calls whose outcome shows failed): of 652 such calls 582 failed visibly, 42 discarded their errors,
28 showed no outcome, none was seen to work. ssh and scp stay out: 9 of 109 failed.
**The sentence is a trial of one week** after it is installed: the share of sessions whose first
network call is lone with the sandbox on (7% before the guard, 25% with it; `refusal_stats.py` of
#123) goes on #135; if it did not rise, the hook comes out.
**Rejected:** a hook that rewrites the call (auto mode refuses a call a hook changed);
`allowUnsandboxedCommands: false` as the default; naming a command for `git -C` into another
repository, where the lone call would run in the wrong one. **Binds:**
`plugins/guards/scripts/pre_tool_sandbox_network.py` (kinds 5 and 6), `start_sandbox_network.py`
beside it, `tools/installer.py`, `docs/install.md`. **Detail:** issue #135.

## Excluded scripts refuse a repository with a submodule, 2026-12-20

**Decision (the maintainer),** on #220, through the overview chat, after four reviews of the check
below. Each round found a narrower way past it (11, 6, 4 and 2 blocking findings); the last ones
hid a written submodule behind a `core.worktree` or a folder name that the scripts strip. Asked
whether to land with those two open or to simplify first, he chose "A: eerst vereenvoudigen". A
fifth review found a checked-out submodule missed at a path too long for the system; he chose
"Nog één kleine commit", reviewed on its own, knowing that no review approved the change as a
whole. The excluded scripts refuse every submodule in the index, checked out or not, and every
`core.worktree`, in the session's own repository too, and every path that ends in white space or
holds a line end. They judge none of them. **Cost:** these scripts do not work in a repository with
a submodule, nor in a submodule. **Rejected:**
landing with findings open; judging a submodule by its own files; git that never reads
the target's configuration (git has no such switch; a private git dir would not serve the scripts
that fetch, push or change worktrees there). **Binds:** as the entry below.

## A correction from a user's project becomes an issue here, 2026-12-20

**Decision (the maintainer),** on #251 (finding 12). Four files of `check-web-deploy` told the
first project on a route to correct the file "in the same change", which an agent with an
installed copy cannot do. To the proposal that the correction goes into an issue on this
repository, opened only with that user's word, because the project may be confidential, he
answered "ja op alles". **Rejected:** leaving the paragraphs, which only a maintainer could
follow. **Binds:** the opening paragraphs of `cloud-run.md`, `cloud-sql.md`, `iap.md` and
`google-auth.md`. **Detail:** issue #252.

## Claude Code's best practices against this flow: what is taken over, 2026-12-20

**Decision (the maintainer),** on the overview's comparison of this flow with Anthropic's Claude
Code best practices, shown as a numbered list with a "not to adopt" part: "voer allemaal uit 2
en 3 via voorstel akkoord met wat je onder niet overnemen plaatst".
- **Go,** each as an issue of its own: a notification when a chat waits on a prompt (#248); deny
  rules for edits of the installed clone and of Claude Code's settings (#249); the full test run
  in CI only, for pull-request repositories and not for the game repository (#250); the prompt
  audit of the skills (#251).
- **By written proposal** (points 2 and 3), which the maintainer applies in person: an `autoMode`
  block in the user's own settings, and the clean-up of broad allow rules there.
- **Open, not decided:** the strict sandbox (`allowUnsandboxedCommands` false,
  `failIfUnavailable` true). It was shown apart as "not yet", and the answer does not mention it.

**Rejected:** a Stop hook that runs the tests; cloud sessions and Projects; `/ship`, `/steward`
and Claude Approvals; a `CODEOWNERS` file; `gh pr merge` as a deny rule;
`autoMode.classifyAllShell`; moving the git rules out of `rules/core.md` (Codex has no auto mode
and not these hooks). **Binds:** `plugins/guards/policy/claude-permissions.json`, and #248, #250
and #251, which link here and add no entry of their own. **Detail:** issue #249.

**What #249 denies** (the scope was chosen in that work, not in the answer above): edits of the
whole clone, `Edit(~/.agentic-github-flow/**)`, not only of its `plugins/`: `rules/` and
`overlays/` load in every session, `install.sh` and `tools/` run with the person's rights, and
`--update` refuses a clone with local changes anyway.

## Excluded scripts check another repository's configuration before running git there, 2026-12-07

**Decision (the maintainer),** on #220, through the overview chat. An excluded script runs git
outside the sandbox, and git runs commands that a repository's `.git/config` and hooks name. A
sandboxed call can write those for every repository outside its session's working folder
(measured 2026-12-06). The first proposal refused any target in another repository. He answered
"er zijn toch situaties dat we buiten de repo map werken wat dan" and "het gebeurt wel ik laat
soms alle repos opruimen door 1 chat". The count bore that out: 650 of 8,145 excluded script
calls in six weeks had a target in another repository. He accepted the revised proposal with
"ok zoals ik zei cross repo werk is constant" (2026-12-07). Cross-repository work keeps working;
the target is checked, not refused. The script reads the target's configuration without running
git there. It refuses an include, an unknown key or a remote that is not https or ssh, naming
it, until a person has looked. It then runs git with no fsmonitor and no hooks, except a push,
whose `pre-push` hook must be a version of `templates/pre-push` from the installed clone, which
the sandbox cannot write. **Rejected:** refusing every other repository; `-c` settings alone
(the list of dangerous keys is never complete); the sandbox-network guard (opt-in, sees only the
call's text); a `denyWrite` setting alone (cannot cover the temporary folder without breaking
the tests); running the local git part inside the sandbox (the network part still runs git in
the target). **Binds:** `plugins/core/scripts/repo_trust.py` and the excluded scripts that take
a folder. **Detail:** issue #220.

## A merge on the user's word deletes the branch on GitHub, with `-R`, 2026-12-06

**Decision (the maintainer),** on #222. A merge through `merge_pr.py` deleted the head branch
at the merge, while a merge on the user's word (`ship-change` step 5) did not. That left the
task branch on GitHub and made `cleanup-merged` step 3 ask: "waarom moet je dit vragen dit is
toch deel vande automatisch opruim flow ?" (2026-12-05). He agreed to narrow the issue to that
one line ("4 ja"). Measured on #226 (2026-12-06): `gh pr merge --delete-branch` without `-R`,
run from another worktree of the repository, also removed the task's worktree and its local
branch under a live chat. gh 2.101's source (`pkg/cmd/pr/merge/merge.go`) skips the local side
whenever `--repo` is given (`CanDeleteLocalBranch = !Changed("repo")`), and that is the form
`merge_pr.py` uses. To the proposal "the word route uses `gh pr merge <n> -R <owner/repo>
--<method> --match-head-commit <sha> --delete-branch`, the same form as `merge_pr.py`; that
script and the guards stay untouched" he answered "akkoord" (2026-12-06). The user's word on
the merge covers deleting the merged branch on GitHub. The local branch and the worktree wait
for `cleanup-merged`. **Rejected:** `--delete-branch` without `-R`; a separate deletion in
`cleanup-merged` without asking. **Binds:** `ship-change` step 5. **Detail:** issue #222.

## Evaluation of verify: the protocol, 2026-12-06

**Decision (the maintainer),** on #232, through the overview chat, on the draft protocol
`docs/evaluations/verify-effect.md`: "akkoord met drempels maar duidelijk opsplitsen". The
thresholds, the observation window of 14 days, the minimum samples and the weighting of cache
reads in H5 stand as drafted, and the protocol is frozen. He did not pick between the two dates
for the game repository; the overview took the draft's recommendation: the primary split starts
at the first `Verified:` landing (2026-11-28), and the split at its `## Verification` section
(2026-12-05) is reported beside it, clearly apart, so both readings stay visible. "duidelijk
opsplitsen" also binds the work: one sub-issue per group of hypotheses, each standing on its own
with its own `Check:`, paths and order, one pull request each. He then clarified what he meant:
"ik bedoel niet gewoon pass fail zeggen maar per categorie van dei drempels resultaat geven aan
me". So the report gives, for every threshold category, per repository and per split: the
measured before and after values, the 90% interval, the threshold and *n*. The verdict follows
the numbers and never replaces them. The independent review of the pull request then found gaps
that would have left a verdict to be chosen after the data were read. The overview put the added
rules to him (the order in which the verdict rules are tried, a before value of zero, the strata
and placebo rules, listed in the protocol's §10), with no number changed. He answered "akkoord".
Round 2 of the review then found that the rules could still decide a case in two ways. §6 now
has one verdict procedure of seven fixed steps, with the placebo before the strata. He answered
"akkoord met 232". **Rejected:** the 2026-12-05 date as the only split; a report of verdicts
alone. **Binds:** `docs/evaluations/verify-effect.md` §2, §6, §10; the sub-issues of #232.
**Detail:** issue #232.
- 2026-12-06, after review round 3 found more statistical edge cases: "het is een informele test,
  we moeten dit niet veranderen in een wetenschappelijk onderzoek". Where a statistic is undefined
  on the data, the script takes a simple default and the report names it. These defaults need no
  separate approval.

## One `Verified:` line per landing, in local-main mode the lander's, 2026-12-05

**Decision (the maintainer),** on #226, to the overview's proposal "one `Verified:` line per
landing, in the integrator's checked comment, instead of the author's line plus a restated
copy": "akkoord". In local-main mode a landing carried the line twice, the author's in its
hand-over and the integrator's restated copy in the landing comment, and in the one repository
measured the copy was a bullet with a bold `Verified` that `verified_line.py` does not parse.
Now the author hands over its evidence and no line; whoever lands writes the one line in the
landing comment that `promote_main.py` reads and that is posted on the issue, plain at the start
of its line, in the form `verified_line.py` parses. **Rejected:** teaching `verified_line.py`
the bullet form. **Binds:** `ship-change` `local-main.md` §1 (the comment's form, the owner) and
§2, `verify` step 5, `review-change` step 4 and `verified-line.md`, `ship-change` step 1's
review routes, `issue-handover` step 2. Changed on 2026-12-24 (above): on the independent route
the author proposes the line.
**Detail:** issue #226.

## A gh body with a backtick: refused by the sandbox-network guard, 2026-12-01

**Decision (the maintainer),** on #208: a `gh` call whose body holds a backtick stays in the
sandbox even inside single quotes and fails there, and agents then retry it with the sandbox
off. Of the overview's three options, (a) a sentence in `rules/core.md`, (b) the skills only, or
(c) the sandbox-network guard, he answered "akkoord" to (c) (2026-12-01), as the repository's
`AGENTS.md` asks of a rule that must hold every time. **What:** the guard refuses a gh body or
title with a backtick, with or without a `cd`, and names the form that runs outside: the body
through `--body-file "<file>"`; a title, which has no file option (a backtick in `--title` was
measured to break the same way, 2026-12-05), as a placeholder `'<title>'` the agent fills in
itself without backticks. Review rounds 3 to 7 kept finding spellings where removing backticks
changed what bash expands (`${V%.*}`, `{1.\`.3}`, a leading `#`); of the overview's options (a)
another round or (b) no rewritten title, the maintainer chose "b, push 208 als het klaar is"
(2026-12-06). **Rejected:** (a) and (b) of the first question; naming the title without its
backticks. **Binds:** `plugins/guards/scripts/pre_tool_sandbox_network.py` (its header, kind
4), `tests/sandbox_network_guard.py`. **Detail:** issue #208.

## A review's advice: fixed in the pull request, an issue only for a defect, 2026-12-01

**Decision (the maintainer),** on #209, after the overview had turned each review's
non-blocking advice into follow-up issues whose reviews left new advice (#144, #200, #204, #206):
"waarom blijven er follow up issues komen". To the overview's proposal he answered "akkoord":
small advice inside the change's scope is fixed in the same pull request before the merge; a
follow-up issue is opened only for a defect, a concrete case in which something goes wrong; all
other advice stays in the review's note, for a later audit to pick up. A `review-security`
finding keeps the effect of its level in that skill's severity table: the review of #209 found
the two in conflict, and to that reading he answered "2 akkoord" (2026-12-01). Advice gets one
fixing round; the re-review's advice on that fix stays in the note, a defect still becomes an
issue. He asked "voegt dit niet overhead tokencost toe voor weinig winst, indien nee akkoord"
(2026-12-01); the overview answered no, since the sentence caps the re-review rounds.
**Rejected:** a follow-up issue for every batch of advice. **Binds:** `ship-change` step 1
(*A review's advice*, the owner), pointed to from `review-change` step 4 and `issue-handover`
`method.md` §8. **Detail:** issue #209.

## `REVIEW.md` stays small, 2026-11-30

**Decision (the maintainer),** on #160, the reviewer's checklist built from past findings: "het
is niet de bedoeling dat we nog een mega memory file maken nog een archive", and on the
overview's plan for it, "doorgaan, klein houden". The overview made that concrete, and these
are not his words: at most 10 items and 3,000 bytes, a new item over the cap replacing a weaker
one, each item a trigger, a question and two pull requests. An item leaves when a test, hook or
script catches the pattern, or when the pattern no longer occurs. Its value is measured with
#159's report after the observe period, and the file goes if the numbers do not drop.
**Rejected:** an archive or history section; raising the cap to fit. **Binds:** the header of
`REVIEW.md`, `REVIEW_LIMIT` and `REVIEW_ITEMS` in `tests/skills_format.py`, `review-change`
step 4. **Detail:** issue #160.

## Routine commands under the sandbox: narrow exclusions, keys never opened, 2026-11-30

**Decision (the maintainer),** on #195: "We moeten niet telkens de sandbox uitzetten. Dat is ook
geen veilige werkwijze" (we must not keep switching the sandbox off; that is no safe way to work
either), and on the boundary: "Een test of een script uit een repo kan je sleutels niet lezen.
Die grens wil #195 zo houden: de sleutels nooit openzetten voor de sandbox, alleen smalle
uitzonderingen per commando. akkoord" (a test or a repository's script cannot read your keys;
#195 keeps that boundary: never open the keys to the sandbox, only narrow exceptions per
command; agreed).
**What:** no `allowRead` for `~/.ssh` or the gh configuration and no broad network or write
grant to the sandbox. Each routine command of the method gets a `sandbox.excludedCommands`
entry naming one fixed command at a path the sandbox cannot write (the installed clone), never a
worktree path; the list is text for the user to apply, not an edit by an agent or the
installer. Agents write the bare call (no `cd`, no `git -C` on a network command, no backtick:
body text through `--body-file`) and run the scripts at the installed path.
**Binds:** `docs/install.md` (*Routine commands under the sandbox*, the owner of the list and of
why a call stays inside), `method.md` §8,
`plugins/issue-chats/scripts/question_label.py` (its hint), `tests/repo_checks.py` (the listed
paths exist).
**Detail:** issue #195, the ruling issuecomment-7280542943.

## The verification gate here: observe, 2026-11-30

**Decision (the maintainer),** on #199: "zet observe aan". The row `verification gate` of
`HANDOFF.md` §Verification goes from `off` to `observe`, stage 3 of the proposal's Part D: a
landing without a valid `Verified:` line is reported as `OBSERVED, not refused`, and nothing is
refused for it. The observe period starts with the merge on `main` that set the row (§State
names the command that finds it); the report of #159 reads the first 20 landings after it,
before #162 chooses the gates to enforce. **Binds:** `HANDOFF.md` §Verification.
**Detail:** issue #199.

## Ruleset on main, 2026-11-30

**Decision (the maintainer),** on #46: "pas die docs aan ivm merge pull". The ruleset he set up
on 2026-11-09 stays as it is and is recorded: `main` takes changes only through a pull request
with the three CI checks green, merge commits only, and cannot be deleted or force-pushed. He
keeps it without a bypass, accepting the overview's advice: agents work under his account, so an
admin bypass would be theirs too (`gh pr merge --admin`); a stuck runner is handled by rerunning
the job, an emergency by his switching the ruleset off on GitHub.
**Rejected:** an admin bypass for the maintainer's account. **Binds:** `HANDOFF.md` §Landing
settings (the owner of the ruleset's terms). **Detail:** issue #46.

## Critical paths: what makes a part critical, and the audit's bound, 2026-11-30

**Decision (the maintainer),** on #185, after the audit of #182 left `verify.py` off the list
("is het niet de bedoeling dat verify een kern deel wordt van de workflow ?"): "ik denk dat de
definitie van kritiek pad te nauw is". Both audits had read the question as irreversible loss
only. His answers, 2026-11-30, to the candidates the overview put to him:
- Instruments the method's decisions rest on are critical, even when they block nothing
  (`verify.py`'s record, the observe report (#159)): "1 akkoord".
- Scripts every chat relies on daily are critical when a silent failure stops or misleads all
  chats: "2 akkoord".
- A silent wrong result is critical even when it can be undone: "3 akkoord MAAR agents schatten
  vaak de hoeveelheid werk sterk mis in"; on the reading that silence decides and no estimate of
  the amount of work keeps a part off the list: "lezing klopt".
- Tools that fail loudly and are redone by running them again stay off: "4 ja want dit wordt
  direct opgemerkt".
- The audit's reviewer names missing parts for every category: "5 ja, maar dit mag niet leiden
  tot extreme overengineering bij elke audit hoe pakken we dit aan". The bound is the overview's
  proposal, the stated assumption he can redirect on the pull request: one line per part, a
  doubt listed rather than investigated, a later audit reading what changed since the last
  audit's commit plus any new category, a missing-part finding blocking only when it names the
  part, its category and the loss, and the audit's pull request stating how many parts it read.
- The order: this wording, then a fresh audit change, then the first pruning pass (#161)
  resumes: "6 ja".
- `HANDOFF.md` stays off the list, on the audit of #188 (pull request #191): "handoff weg".
  Its guarded parts already merge only on his word: `merge_pr.py` refuses a change of
  §Standing permissions, §Landing settings (`GUARDED_SECTIONS`) or §Verification's commands and
  gate (`verification_halves()`), and its list of critical paths changes only as an audit
  change. Recorded so that a later audit does not list it again (#196): "2 ja".

**Rejected:** irreversible loss as the only test; an agent's estimate of the work a wrong result
would cost as a reason to leave a part off. **Binds:** `plugins/core/skills/verify/writing-the-section.md`
§The list of critical paths (the owner), the reason-line form in `repo-docs`' `skeleton.md`,
`docs/proposals/verification-gate.md` §B.2. **Detail:** issues #185, #188.

## Verification in this repository: the section, its selection and its audit, 2026-11-29

**Decision (the maintainer),** in four rounds on the proposal
`docs/proposals/verification-gate.md` (#147), 2026-11-24, his words as the proposal records them:
- First round: the `Verified:` line per "landing"; no frozen file budget, "dit is niet logisch
  bij een groeiende codebase het systeem moet voor elk van onze repos werken niet puur gericht
  op deze repo deze repo legt onze algemene werkwijze vast"; a `verify` skill; removed checks
  wait for him, "testen die nooit falen en geen kritiek onderdeel beschermen zijn nutteloze
  fluf"; a stop after three findings rounds; `REVIEW.md` merging without his word; Windows in
  every CI run here; and of the whole: "dit voorstel is te gericht op deze repo ik wil een
  algemene werkwijze gebaseerd op anthropics document en de vaststelling van METR dat agents
  beter scoren als ze duidelijke testbare doelen krijgen".
- Second round: "1 time limit is geen goed criteria een vast amount of max tests ook niet 2 een
  audit agent 3 nu snoeien en duurzaam systeem die zorgt dat we een een toetsbaar doel op de
  issue vóór het werk begint maar dit hoeft niet mee genomen te worden naar volgende issues die
  mogen achtergelaten worden tenzij ze kritische systemen beschermen 4 ja elke repo werkt op
  deze manier."
- Third round: the audit agent lists the critical systems, "audit agent kiest er zijn veel
  teveel tests om als mens door te gaan"; having caught something keeps no check, "nee want dan
  kan je een test die een mini bug opvangt zogezegd eeuwig moeten houden dat is onwerkbaar en
  beschermt niets in de toekomst"; the two questions he left to Fable ("wat raadt fable aan ik
  ben open voor allebei", "laat fable de beste optie kiezen") went to the strict reading and to
  the task check on its issue.
- Fourth round: a removal outside the critical systems, once the first pruning pass has gone
  through him: "Reviewer, en merge".

**What this repository holds** (#158): `HANDOFF.md` §Verification. `fast` is
`python3 tests/run_all.py --changed`, which selects the test files by `tests/check_triggers.json`,
the map `merge_pr.py` also reads for removed checks (one owner for both); `skills_format.py` and
`repo_checks.py` run on every change for as long as they stand, and a path the map does not know
runs everything. `full` is `python3 tests/run_all.py`, in CI on three systems. `removed checks`
stays `maintainer` until the first pruning pass (#161) has merged. `critical paths` holds the
proposal's first guess (§C.3) until the audit change replaces it; the audit change gets an issue
of its own. `verification gate` stays `off` for now (`observe` since 2026-11-30: *The
verification gate here: observe, 2026-11-30*). His answers on #158, 2026-11-29: "1 off 2
nieuwe issue 3 2 weken revieuw test repo pax_deorum".
**Rejected:** a number of tests or of seconds as a gate (first and second rounds); keeping a
check for having caught something (third round). **Binds:** `HANDOFF.md` §Verification,
`tests/run_all.py`, `tests/check_triggers.json`, `AGENTS.md` §Test gate. **Review by:**
2026-12-13, two weeks after the section merges ("2 weken"); the audit runs again by then.
**Detail:** issues #146, #158.

## Removed checks and the round limit refuse whatever the verification gate says, 2026-11-28

**Decision (the maintainer):** "A", the first of two readings put to him on #157: the two
refusals `merge_pr.py` gained (a change that removes checks, by the `removed checks` row, and
the merge after a third findings round) hold the automatic merge whatever the row
`verification gate` says, `off` included, as Part D's table of the verification proposal has
it. **Rejected:** "B", which would follow the gate (`observe` only reports, refusing from
`enforce` on, as its stage 5 has it). **Binds:** `plugins/core/scripts/merge_pr.py` (its
`removed` and `rounds` conditions), `tests/merge_pr.py`. **Detail:** issue #157.

## The overview chat hands over by the issue-chat route, on a standing issue, 2026-11-27

**Decision (the maintainer):** "dit moet ook bestaan en zoveel mogelijk hetzelfde hergebruiken"
(this must exist too, reusing as much of the same as possible); on a standing issue: "wordt die
mega issue dan niet vervuilende context die extreem veel pakt ?" (won't that mega issue become
polluting context that takes an extreme amount?); "dit moet zo voor alle repos werken" (this must
work like this for all repositories); asked whether one overview may cover several
repositories: "1 per repo" (one per repository); on the `overview` label: "ja in alle repos"
(yes, in all repositories); on an allow rule for `archive_session`: "ja voeg toe" (yes, add it),
which the maintainer adds to his own settings. **What:** this replaces "No standing coordinator
chat" of the method's §3 item 8. The overview chat is the issue chat of a standing issue (the
overview label, one per repository), in a worktree `<n>-overview` made by the worktree tool (a
new one at each rollover), and hands over by the in-place route of a hand-over before the branch
is ready: state comment, `start_issue_chat.py --handover`, new claim, archive of itself after
"delivered". Before, the method had no step that made the predecessor archive itself, which is
why an old overview stayed (#168). A successor never reads the thread: `overview_state.py`
prints only the newest claim and the newest `overview state:` comment (at most 1,500
characters; detail in a notes file outside the checkout), from the newest 100 comments; at 100
comments the hand-over rolls the overview over to a new standing issue. Measured before: Pax
#223 held 731 comments, 487,930 characters; `overview_state.py` printed 460 characters of it.
The live probe (#169) gave a successor without a parent and one worktree; the predecessor's
`archive_session "self"` was refused once by the auto-mode classifier, a second risk that the
allow rule (method §7) removes. **Binds:** `plugins/issue-chats/skills/issue-handover/method.md` §1, §2, §3 item 8, §4 and §8,
`SKILL.md`, `scripts/overview_state.py` (and `question_label.py`, which exempts the standing
issue), `tests/overview_state.py`, `tests/question_label.py`. **Detail:** issue #168.

## Codex only where Codex is chosen: its own plugin, 2026-11-22

**Decision (the maintainer):** first, on #98: "het codex deel moet ook optioneel zijn op het werk
zijn er enkel claude users. Dit zou nutteloze tokenkost/overhead creeren" (the Codex part must be
optional too: at work there are only Claude users, and it would create useless token cost and
overhead). Then: "alles wat we hier toegevoegd hebben ivm met codex mag niet meekomen op een
andere user als die geen codex heeft enkel enkel de claude versie wil ga dit na" and "er mag
niets ivm codex meekomen in dat geval wat dat is verspilde context" (nothing added here for
Codex may come along for a user who has no Codex and wants only the Claude version; that is
wasted context). And: "alle info moet er wel zijn maar enkel geladen worden als je codex kiest"
(all the information must still be there, but loaded only when you choose Codex).
**What:** Codex counts in the installer only when the `codex` command is found, or `--codex`
asks for it; a bare `~/.codex` is skipped with a note. The plugin `agentic-github-flow-codex`
(`plugins/codex/`) holds the worker's scripts, the `codex-worker` skill (the route and the
settings row `codex worker`) and the `codex-issue-chats` skill (the Codex adapter); the installer
adds it to both clients only with issue-chats and Codex in the plan, and removes it from Claude
Code when Codex leaves the plan. Codex's side of the shared skills is `rules/codex.md`, inlined
into the Codex block only. No skill file of the other plugins and not `rules/core.md` names
Codex; where the issue-chats method needs a seam it is client-neutral ("another client's adapter
skill", "a row an installed plugin adds"). `tests/skills_format.py` and `tests/installer.py`
check both.
**Why:** a Claude-only install carried 11.3 KB of Codex lines in its skill files, 7.3 KB of
them method.md §4 *Codex as the worker*, read at every issue chat's start, besides the 7 KB
Codex adapter and 126 KB of Codex scripts (measured on a9dae85, #98).
**Binds:** `tools/installer.py`, `rules/codex.md`, `plugins/codex/`, the client-neutral seams in
`issue-handover` (`SKILL.md`, `method.md` §1, §4, §6), `requirements`, `review-change`,
`review-security`, `repo-docs/skill-standard.md`, `tests/skills_format.py`, `tests/installer.py`.
**Detail:** issue #98.

## Codex as the worker of a Claude issue chat, 2026-11-20

**Decision (the maintainer):** the aim: "astra 6.2 is very good but apparently very bad at
interfacing with humans. Is it possible to let the claude orchestrator also manage codex 6.2
chats the same way it handles local chats for claude". After the source review and the trial of
OpenAI's Codex plugin for Claude Code: "Meteen de issue-handover-route" (the issue-handover
route right away, over a line in `docs/install.md`, an installer opt-in, or nothing). How the
chat starts Codex: "codex exec direct" (over the plugin). The call outside Claude Code's
sandbox: "Allow-regel voor dat commando" (an allow rule for that command, over asking each
time). Commits: "Codex commit, Claude reviewt" (Codex commits, Claude reviews). Which issues:
"we hebben al labels voor astra" (we already have labels for Astra). Asked against an own client
on `codex app-server` that relays each approval: "codex exec houden, app-server later" (keep
codex exec, the app-server client later, as its own issue).
**What:** the settings row `codex worker` names a label and a Codex model; on an issue with that
label the Claude issue chat stays the owner and hands the implementation to Codex through
`codex_worker.py` (since #98 in `plugins/codex/scripts/`), which runs `codex exec` in a job folder of its
own under a permission profile: writable only that job, no network, a read deny list, approval
`never`, with a time limit per turn. The script runs outside Claude Code's sandbox and therefore
runs no git and opens no file that the chat or Codex wrote: the setup of a job, the reading of
the prompt and the export of Codex's commits as a git bundle run inside Codex's sandbox
(`codex_job.py`), and the chat imports the bundle inside its own (`codex_import.py`) and reviews
it once before the push. The chat records the Codex thread id on the issue. The person allows
that script alone and excludes it from the sandbox (`docs/install.md`); the team edition writes
no allow rule. The plugin `openai/codex-plugin-cc` is not used.
**Why:** measured on 2026-11-20: the plugin cannot run inside Claude Code's sandbox; it answers
every approval request with an error; its app-server threads got write access to the person's
whole projects folder; its `SessionEnd` hook drops the session's jobs; and its rescue agent may
delegate unasked in every session. `codex exec` through one script needs no third-party
dependency and fixes the sandbox per call. Five reviews of #105 each found git run outside every
sandbox on a repository the chat or Codex could write; Codex's own process does the same on
every turn (`git status` in its working folder). The maintainer on the clone design (#107): "ok
maak de issue aan"; and on 2026-11-21, on reads, disk and who continues: "1 ok 2 nee het is
specifiek voor pax het moet via de ontdubbelde worktree kunnen werken 3 akkoord laat fable
kijken en indien nodig onderzoek doen": a measured read deny list for Codex is a condition to
merge, a full checkout per issue and a size limit are refused (the job's files are APFS clones:
pax_deorum, 13 GiB, costs 15.7 MiB), and the architecture was redone so that the class is gone
instead of one more door closed. On what that read deny list must cover, after three reviews
each found another source of Claude Code's read limits, the maintainer chose on 2026-11-21
"(a)+(b)+(c), dan mergen": (a) a fixed floor, (b) the user's and the managed Claude Code
settings, (c) the project settings of the worktree the worker is given; a project's read limits
do not bind a chat that hands the worker another worktree, since the worker cannot know the
chat's project. Codex commits in its job and Claude reviews after the import, so "Codex commit,
Claude reviewt" holds.
**Binds:** `plugins/codex/skills/codex-worker/SKILL.md` (the settings row, the route; until
#98 method.md §1 and §4), `plugins/codex/scripts/codex_worker.py`, `codex_job.py` and
`codex_import.py` beside it, `tests/codex_worker.py`, `docs/install.md`.
**Detail:** issues #103, #107.

## Signatures name the model, 2026-11-19

**Decision (the maintainer):** "bijkomend wil ik dat elke github issue niet enkel signed is als
claude maar als claude opus 5.5 of claude fable 5.2" (in addition, I want every GitHub issue
signed not just as Claude but as Claude Opus 5.5 or Claude Fable 5.2), "zodat ik weet welk model
het deed" (so that I know which model did it). **What:** agents sign comments, issues and pull
request bodies `🤖 <model> (<role>):`, where `<model>` is the client and its model without
parentheses: `Claude Opus 5.5`, `Claude Fable 5.2`, and for Codex `Codex` with its model (for
example `Codex GPT-5.5`). The parsers of signed comments accept any such name, so earlier
signatures (`Claude Code`, `Codex`) stay valid. **Binds:** `rules/core.md` §Work and documents,
`review-change` (the `--agent` value), `requirements`, `open-issue`, `ship-change`,
`local-main.md`, `review-security`. **Detail:** issue #95.

## Google Cloud guard: ask, by permission rules, opt-in, 2026-11-19

**Decision (the maintainer):** "A, opt-in", choosing from the options on issue #89: ask before
`gcloud`, `gsutil`, `bq` and `cloud-sql-proxy` and deny reading the gcloud configuration folder
with permission rules (A), over a new hook that refuses with a per-folder exemption (B) or no
guard (C); and opt-in as `--guards gcloud` over a default of `--guards`.
**What:** the `gcloud` lists of `plugins/guards/policy/claude-permissions.json` and
`plugins/guards/policy/gcloud.rules`, installed only with `--guards gcloud`. No hook: a user's
deny and ask rules cannot be relaxed by a repository, so a per-repository exemption would have
needed one, and the ask leaves each command to the user instead.
**Why:** an agent can act with the user's own Google Cloud login on live data; most users of the
team edition do not use Google Cloud, and an agent that deploys there on purpose would ask at
every command.
**Binds:** `tools/installer.py` (`GUARD_EXTRAS`), `docs/install.md` §The Google Cloud guard,
`tests/claude_permissions.py`, `tests/codex_policy.py`, `tests/installer.py`.
**Detail:** issue #89.

## A Codex issue chat starts its integrator and waits for the receipt, 2026-11-18

**Decision (the maintainer):** "zorg dat voortaan elke codex issuechat zelf de integrator start
en pas stopt als die de overdracht heeft aangenomen" (make sure that from now on every Codex
issue chat starts the integrator itself and stops only once it has accepted the hand-over).
**What:** on the independent local-main route a Codex issue chat freezes its commit, starts the
integrator in its own turn, and ends the turn or hands over only after the integrator explicitly
accepted that exact commit with access to the worktree and evidence, recorded on the issue;
before a retry it looks for an existing integrator, and without a receipt it keeps custody and
reports. Which changes take the independent route is unchanged. **Binds:**
`plugins/codex/skills/codex-issue-chats/SKILL.md` *Start the integrator* (until #98
`issue-handover/codex.md`), the client-neutral reference in `issue-handover` step 2. **Detail:** issue #85.

## Issue chats hand over at 300k context; past 600k the user decides, 2026-11-17

**Decision (the maintainer):** "zet de grens op 300k" (set the limit to 300k); "boven 2x grens
moet de chat manueel toestemming van mij krijgen om door te werken" (above twice the limit the
chat needs my manual permission to work on); subagents "zelfde grens" (the same limit); for all
repositories ("2 ja voor alle repos"); "boven 300k doorwerken mag als een chat dicht bij een
oplossing denkt te zitten" (working on past 300k is allowed when a chat thinks it is close to a
solution); "zorg dat we af en toe die 300k waarde herzien indien de werking van context zou
wijzigen" (make sure we review the 300k value now and then, should the way context works
change). **What:** `context limit` defaults to 300,000 tokens in every repository with issue
chats; the issue-chats hook `context_limit.py` tells a chat past it to hand over after its step
unless it is close to a solution, and past twice it lets only asking the user and the hand-over
run until the user answers. Measured before (30 days, Igor's transcripts): in pax_deorum, with a
150k limit as a sentence, 335 of 349 issue chats passed it and 51% of their usage came from calls
above 300k. **Binds:** `plugins/issue-chats/scripts/context_limit.py`, `context-gate.sh`,
`hooks/hooks.json`, `skills/issue-handover/method.md` §1 and §4, `tests/context_limit.py`.
**Review by:** 2027-02-17 — and earlier when Claude Code's context window, prompt-cache lifetime
or compaction changes; measure the share of issue-chat usage above the limit again and compare.
**Detail:** issue #77.

## Model and animation chats get a 600k context limit, keyed by label, 2026-11-22

**Decision (the maintainer):** "dit klopt niet een modeler of een animation chat moet 600k
context krijgen. Is dit nog niet geimplementeerd?" (this is wrong: a modelling or an animation
chat must get 600k context; is this not implemented yet?); "nee er zijn ook fable lanes die niet
modelen en animeren het moet specifiek over dat soort werk gaan" (no, there are also Fable lanes
that do not model or animate; it must be about that kind of work specifically); on the proposed
labels "akkoord met work: model, animation" (agreed with work: model, animation). **What:** this
narrows the entry of 2026-11-17. The settings row `context limit` takes a limit per label
(`` `300k`; label `work: model`: `600k`; label `work: animation`: `600k` ``); an issue chat whose
issue carries such a label gets the largest of them, every other chat keeps 300k. It goes by
the kind of work, not by the model. `start_issue_chat.py` records the issue's labels before a
chat starts (a hand-over too), so the hook reads no network per tool call; a chat started
otherwise reads them once. The settings are read again whenever origin's default branch or the
local branch moves, the local one when it is ahead (a setting landed in local-main mode). The
decision point is twice the limit, at most 900k: measured, a 1M context window and automatic
compaction at about 967k–977k kept a 600k chat from reaching 1.2M; asked on #82, the maintainer
chose "optie 1, plafond op 900k" (option 1, a ceiling at 900k). Measured before (issue
#82): Fable building chats reached 190–280k before their first model code, so they handed over
at 300k at or just after their first write. **Since then (#267):** Claude Code 2.1.334 compacts at
about 367k by default, before 600k and 900k; the values stand, the hook says when one is out of
reach, and each person sets their own window (`docs/install.md`). **Binds:** `context_limit.py`,
`start_issue_chat.py`, `skills/issue-handover/method.md` §1 and §4, `tests/context_limit.py`,
`tests/start_issue_chat.py`. **Review by:** with the entry of 2026-11-17. **Detail:** issue #82.

## The question label enforced by a hook, not by a rule or a GitHub Action, 2026-11-17

**Decision (the maintainer):** asked whether the rule could be enforced "via script/hook zodat
het afgedwongen is ipv een suggestie voor een agent" (by a script or hook, so that it is
enforced instead of a suggestion to an agent), then on the proposed design "Ja, zo bouwen" (yes,
build it like that), and on its GitHub Action for closed issues "niet via actions" (not through
Actions). **What:** the issue-chats hook `question_label.py` refuses a question the work waits
on while the issue lacks the question label, and removes the label at the answer and when a
merge or `gh issue close` by an agent closes the issue; it posts no words to GitHub. No bullet in
`rules/core.md` (its budget, and the gap is in issue chats only); no workflow, so an issue closed
on github.com keeps its label until `cleanup-merged` step 4. **Binds:**
`plugins/issue-chats/scripts/question_label.py`, `plugins/issue-chats/hooks/hooks.json`,
`tests/question_label.py`. **Detail:** issue #75.

## Worktree clones on by default on macOS, 2026-11-11

**Decision (the maintainer):** "B, standaard aan op macOS, overal waar klonen lukt: APFS,
hetzelfde volume, geen sparse checkout. Uitzetten kan met --no-clones of
AGENTIC_GITHUB_FLOW_CLONES=0. Op andere systemen verandert niets." (B: on by default on macOS
wherever cloning works: APFS, the same volume, no sparse checkout. It can be switched off with
--no-clones or AGENTIC_GITHUB_FLOW_CLONES=0. On other systems nothing changes.) The issue had
proposed opt-in; integrator worktrees of ~14 GB each filled the disk twice the same day.
**What:** `new_worktree.py` makes the tracked files APFS clones of the primary checkout's on
macOS unless switched off; where cloning cannot work there it says why and makes a plain
worktree. Elsewhere the default is today's plain worktree, without a note; `--clones` or
`AGENTIC_GITHUB_FLOW_CLONES=1` there gives one note and the same plain worktree.
**Binds:** `plugins/core/scripts/new_worktree.py`, `clone_dedupe_worktree.py`,
`tests/new_worktree.py`.
**Detail:** issue #19.

## Automatic merging only where the user switches it on; unasked push of the own task branch, 2026-11-11

**Decision (the maintainer):** on merging, "automatisch mergen mag enkel voor repos waar ik dit
manueel aanzet" (automatic merging only in repositories where I switch it on by hand), and on
the form of that switch, "auto merge is defaulth uit maar kan aan op wens net zoals local en
pull mode" (automatic merge is off by default but can be switched on at will, just like local
and pull mode). On the
push, from the issue: "pushing to the non main remote branch should be allowed without me giving
it permissions since it doesn't enter main and stays on the pull request". On the steps after
the pull request: "start en voeg die stappen na PR toe aan die issue" (start, and add those
steps after the PR to the issue).
**What:** automatic merging needs the row `automatic merge` | `on` in the repository's own
`HANDOFF.md` §Landing settings, next to `landing`, on the default branch, set by the user;
missing, it is off. `landing.py` owns the setting and `--explain` reports it; `merge_pr.py`
refuses while it is off, whatever an overlay or `--grant` says, and with `--ready`
marks the draft ready only when every other condition holds. The push of an agent's own task
branch in pull-request mode needs no word where a standing grant allows it (the repository's
§Standing permissions or an overlay, as a line `standing grant | push_branch.py` that the script
reads), and goes only through `push_branch.py`: not the default
or landing branch, no force, pull-request mode, the pre-push hook installed (secret scan and
personal-data check on every outgoing commit), no path that merges only on the user's word,
the overlap result in the body; anything it refuses still asks. After its pull request is open
the agent switches on the client's CI monitor, has a subagent run `review-change`, turns
findings into new commits, waits for CI and merges through `merge_pr.py --ready` where the
switch is on, else asks for the merge; an issue chat stays until the merge and its cleanup.
**Why:** a task branch enters the default branch only through a merge, so its push integrates
nothing; what a push cannot take back (secrets, personal data) and what changes later sessions'
powers (rules, guards, hooks, CI, the installer) are checked or still asked. Merging integrates,
so the user decides per repository, not once for all.
**Narrows:** the ruling of 2026-11-09 below: an overlay's grant no longer switches automatic
merging on.
**Binds:** `rules/core.md` §Git, `plugins/core/scripts/landing.py` (and its copy in the
issue-chats plugin), `merge_pr.py`, `push_branch.py`, `tests/landing.py`, `tests/merge_pr.py`,
`tests/push_branch.py`, `plugins/core/skills/ship-change/SKILL.md` steps 6
to 8, `plugins/issue-chats/skills/issue-handover/` (`SKILL.md` steps 2, 6 and 7, `method.md`).
**Detail:** issue #26.

## Merging the landing branch inside the sandbox: frozen .claude (option D), 2026-11-11

**Decision (the maintainer):** "Ja, D vastleggen" (yes, record D).
**What:** a chat merges the landing branch into its task branch with
`plugins/core/scripts/merge_landing.py`. When the merge changes `.claude/` or `.mcp.json`, which
the Claude Code sandbox keeps a session from writing in its own working directory, those paths
get the skip-worktree bit and a per-worktree sparse-checkout exclusion, their on-disk state goes
into a manifest in the worktree's git dir, and the merge runs with the sparse settings passed by
`-c`: the merge commit is the ordinary one, the files on disk stay as the chat started with
them. A conflict inside those paths is refused. The cleanup and archive checks accept the frozen
paths only while the disk matches the manifest. The cost: a running chat's gates test the
`.claude/` it started with; new skills and agents arrive in the next chat.
**Rejected:** B, a merge tool outside the sandbox (git still reads repository configuration the
chat can write, and a check before the merge is racy); H, no longer tracking `.claude/`.
**Not in this decision, on the maintainer's word:** a guard rule refusing a bare merge or pull
that touches `.claude/`, and removing `git pull *` from `sandbox.excludedCommands`
(agent-rules#67, the maintainer's own rules repository).
**Binds:** `plugins/core/scripts/merge_landing.py`, `work_proof.py` (`frozen_unexplained`),
`remove_merged_worktree.py`, `plugins/issue-chats/scripts/chat_archivable.py`,
`plugins/core/skills/ship-change/SKILL.md` step 2, `local-main.md`.
**Detail:** issue #50; the report agent-rules#65.

## Efficient design: a skill and a review rule, for any kind of software, 2026-11-11

**Decision (the maintainer):** "Skill + regel" (a skill and a rule), adding "maar algemener dan
wereld want we maken ook andere zaken dan game wereld" (but more general than the world, because
we build other things than a game world too). The request: a way to enforce algorithmically
efficient solutions, because "ik moet deze vraag vaak stellen er er bestaat vaak een
efficientere oplossing" (I often have to ask this question and there often is a more efficient
solution).
**What:** the core skill `efficient-design`, a checklist loaded at design and at review for
games, web apps, data pipelines and tools; the core rule *Work grows with what changed, not with
all data*: the author writes an `Efficient design:` line in the pull request body or landing
comment, the reviewer checks it against the diff, and a cost growing with all data where what
changed would do goes back, unless its bound is stated.
**Why not a hook:** a hook sees a command or a file, not a design.
**Binds:** `rules/core.md` §How to work, `plugins/core/skills/efficient-design/SKILL.md`,
`plugins/core/skills/ship-change/SKILL.md` steps 1, 4 and 6, `local-main.md` §1 and §2.
**Detail:** issue #37.

## Git rules: the git guard judges `git -C`, not a permission `*`, 2026-11-09

**Decision (the maintainer):** "laat dit oplossen door een agent betere regel dat een correcte
commit niet gestopt wordt" (have an agent solve this: a better rule, so that a correct commit is
not stopped); split off as #33: "Yes, open it" (2026-11-10).
**What:** `plugins/guards/policy/claude-permissions.json` holds no git rule whose `*` can reach
into a commit message (`git -C * …`, `git -c * …`, `git * …`, `git commit * …`; 69 deny and 10
ask rules dropped, `git commit --all*` became `git commit --all *`). The git guard's `--claude`
mode judges those spellings by parsing instead: it blocks the commands they denied (checked on
an example of every former rule, `tests/claude_git_rules.py`) and asks for a push,
`commit --amend`, `update-ref` and a remote change; a commit's option values are never flags and
shell comments are removed first. After three review rounds each found a `#` the comment
scanner misread, the maintainer approved "#33 nieuwe aanpak" (2026-11-23): the rest of a line
after each removed `#` is judged as well when it may run git, and a block or an ask from either
side wins; a comment that names a forbidden git command is refused, which costs an agent only a
reworded comment. `git restore --staged` is refused in every spelling, as the Codex rules and
`git restore *` already did (the dropped `git -C * restore *` had refused it too). After nine
review rounds each found new spellings, the maintainer chose "(b) structureel vangnet"
(2026-11-24): when a git command's subcommand slot holds no plain word (`git $(true) stash
drop`, `git -C r <<<x stash drop`, none at all), every subcommand word after a `git` in the
whole text is judged as the subcommand (`judge_loose`), as the dropped `git -C * …` rules
matched. A tenth review showed that belt still was no superset of the dropped rules (zsh's
`git -C r >! out stash drop` passed), and the maintainer had a new design made ("Ja, start
Fable", 2026-11-24; the design is on issue #33, posted before it was built): **exact where the
reading is certain, the former rules where it is not.** The guard's reader knows only the part
of the shell language that bash (3.2 and later), zsh and sh read the same way, and stops at
anything else instead of guessing. The commands before that point are judged by their words;
from the command it stopped in to the end of the text, the guard reads the text as the former
permission rules did (all of them, kept in the guard as `NET_DENY` and `NET_ASK`) and by the
belt. A text the reader does not know is therefore stopped whenever those rules stopped it,
a commit whose message names a rule's words included, and a misreading can no longer pass a
command. That rest is read a second time by a reader that skips what it does not know, so
that what the words say still counts there; the belt is for a command it had to skip in. The
reading is checked against bash 3.2, zsh and dash themselves (`tools/fuzz_git_guard.py`:
random texts run with a `git` that logs its words; outside the test gate, it needs those
shells). A second independent review (2026-11-24) found no class this design does not close,
and texts the reader was wrongly certain of; since then `$'…'` is never certain (no two shells
decode it alike), nor zsh's `repeat` after `do` or `then`, a command after `]]`, `<->`, an
`alias`; an unquoted `$IFS` in a word is also read as a split; a substitution in a
here-document body without a quoted delimiter is judged by the rules and the belt; and the
second reading gives up, and the text is refused, once it has read `MAX_AGAIN` characters
again or `MAX_SECONDS` have passed (it took 38 s on 32,000 braces, where the hook has 10 s).
A here-document body stays data unless a shell or an interpreter reads it, or a command in the
text runs a text that is not in its own words (`eval "$(cat <<'EOF' … EOF)"`): then every
body is judged as a shell text. A body written to a file that is run later is not seen, as
before, though the former rules stopped it by its text: asked "Here-documents als data laten
(zoals de branch doet) en #33 pushen?", the maintainer answered "Ja, alles" (2026-11-24), so a
here-document body stays data. A third independent review (2026-11-24, the last findings
round by the maintainer's rule of three) again found no class the design does not close, and
four texts read wrongly: the word of `${@:-word}`, `${!x:-word}` and `${x/pattern/word}` is
now read as the value it may be and any other unknown form of `${…}` is uncertain;
`${IFS%x}` splits as `${IFS}` does; a `$'…'` inside a substitution of a here-document body;
`/dev/fd/0` as a shell's input. Those last fixes were not reviewed again. The hook also covers the
terminal tool. The installer removes
the rules it added that the policy dropped, and names the user's own such rules without
changing them; `tools/remove_reaching_rules.py` removes those for the user (a dry run unless
`--apply`, a backup first, and only once the installed guards plugin runs the guard with
`--claude`).
**Why:** such a `*` spans the rest of the command, so `git -C r commit -m "a clean step"` was
refused by `git -C * clean*` and a message saying "push" asked the user (six refused commits in
one day in another repository).
**Binds:** `plugins/guards/scripts/pre_tool_git_guard.py`, `plugins/guards/hooks/hooks.json`,
`tools/installer.py` (`REACHES_COMMIT`), `tools/remove_reaching_rules.py`, `tests/claude_git_rules.py` (against
`tests/claude_git_rules_former.json`), `tests/claude_permissions.py`, `tests/git_guard.py`.
**Detail:** issue #33.

## Agents may merge their own pull request under a standing grant, 2026-11-09

**Decision (the maintainer):** "ja zo wil ik dat het werkt" (that is how I want it to work), on
the rule below; for what is excluded, "Not rules, guards, CI (recommended)".
**What:** in pull-request mode an agent merges its own pull request without a word for that pull
request only where a standing grant allows it: the repository's `HANDOFF.md` §Standing
permissions, or an overlay the user installed. It merges through
`plugins/core/scripts/merge_pr.py`, and only when all hold: pull-request mode; not a draft and
merge state CLEAN, no review requesting changes; every required check (the ruleset's or branch
protection's, and the `required checks` row) passed on the head, so every platform; the newest
signed review by the user's own account (agents post under it), role `review`, by an agent
that did not write the change, approves the head commit (or an earlier one followed only by
conflict-free merges of the base branch, which need green checks again and no new review); the
overlap check's result in the body; no path that merges only on the user's word.
**Excluded, merged only on the user's word:** `rules/core.md` and a repository's own rules
(`AGENTS.md`, `CLAUDE.md`), a personal or company overlay, the guards, permission settings,
hooks and plugin manifests beyond their versions, the installer, CI and `.github/`
configuration, deployment configuration, the merge gate itself (`merge_pr.py`, `landing.py`),
and the `HANDOFF.md` sections that hold the grant and these settings (§Standing permissions,
§Landing settings); a repository adds patterns in `## Landing settings`. Skills, scripts,
tests and documents may merge automatically. Paths compare without case.
**Why:** a green CI on three systems and an independent review are what the user's word checked
for; the excluded paths change what every later session may do, so they stay with the user.
**Where the grant lives:** this repository grants nothing (`HANDOFF.md`: Standing permissions:
None); the maintainer's grant is in a private overlay, so it never extends to other
contributors. Narrowed on 2026-11-11 (above): only the repository's own switch counts. A bare
`gh pr merge` stays an ask rule in the guards.
**Binds:** `rules/core.md` §Git, `plugins/core/scripts/merge_pr.py`, `tests/merge_pr.py`,
`plugins/core/skills/ship-change/SKILL.md` steps 1, 4 and 7.
**Detail:** issue #13.

## Landing mode: local main or pull request, per repository, 2026-11-09

**Decision (the maintainer):** "er moet een automatische landing modus in de teams zitten, kies
tussen lokale main of pull requests op basis van industry standaarden" (an automatic landing
mode in the team edition, choosing local main or pull requests by industry practice). On the
open points: "Always worktree" (local-main mode also works on a branch in a worktree and lands by
a checked fast-forward, never directly on main) and "Reviewer lands" (a large or risky change is
reviewed and landed by an agent that did not write it). The `landing branch` setting stays.
**What:** `plugins/core/scripts/landing.py` decides at every landing (its header owns the rule);
`ship-change` and `cleanup-merged` follow both modes; this repository declares pull request.
**Binds:** `rules/core.md` §Git, `plugins/core/scripts/landing.py`, `promote_main.py`,
`plugins/core/skills/ship-change/`, `cleanup-merged`, the issue-chats plugin.
**Detail:** issue #13.
