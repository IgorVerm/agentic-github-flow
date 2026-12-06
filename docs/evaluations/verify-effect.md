# Evaluation protocol: does verify pay off? (#232)

Status: **approved by the maintainer, 2026-12-06, and frozen** (`DESIGN_DECISIONS.md`,
*Evaluation of verify: the protocol*). Written before any outcome data was read. A later change
is listed in §10 with its date and reason, and the report names it.

This file owns the definitions, periods, thresholds and the classification procedure of the
evaluation. The measures it names are built in `plugins/core/scripts/verify_report.py` (H1, H2,
H4) and a separate local script for H5; `docs/proposals/verification-gate.md` §B.5 owns the
standing measurement table and points here for the evaluation.

What was read to write this draft: the issue, the proposal (§B.5, Part D), the report script's
header, and, to fix the periods, the commits that brought each part of the method and the date
of the first landing with a `Verified:` line. No defect, revert, finding, test or cost was read.

## 1. The question

Each hypothesis ends as **helps**, **no difference**, **hurts** or **too little data**, by the
thresholds of §6, per repository. A pooled verdict is secondary (§6, Pooling).

- **H1, sooner.** Of the defects found, a larger share is caught before landing.
- **H2, better.** Fewer defects escape per landing, without rework or time rising beyond H2's guardrail (§6, H2).
- **H3, useful tests.** The tests written first from the issue's `Check:` catch what they
  should.
- **H4, code quality.** The changed lines are of better quality.
- **H5, cost against gain.** Verify costs fewer tokens and less time than it saves.

## 2. The method under test, and when it entered

The method is the set Part D of the proposal built: a testable `Check:` on the issue, the
`verify` skill (failing test first), `verify.py` with `fast`/`full`, the `Verified:` line and
the `## Verification` section. Parts landed over two days, so each repository gets a
**transition window** that belongs to neither period.

| Repository | Transition starts | Transition ends (after-period starts) | Source |
|---|---|---|---|
| this one | 2026-11-27 16:00 UTC: `Check:` in `open-issue` (#153, merged by PR #164); the first body with a `Verified:` line follows at 16:36 UTC (PR #165, the skill itself) | 2026-11-29 10:37 UTC: `## Verification` with its `fast` row lands (#158, PR #178) | `git log --first-parent origin/main`; `gh pr list --state merged` bodies parsed by `verified_line.lines()` |
| game repository (private) | 2026-11-27 16:00 UTC: the core skills are published (same commits) | 2026-11-28 16:03 UTC: the first landing comment with a `Verified:` line | `gh issue list` comments parsed by `verified_line.lines()` |

Notes the verdicts depend on:

- **The game repository did not start from nothing.** It had a one-command landing gate
  (`tools/gate.sh`, 2026-09-23), its own `verify-game-change` skill (2026-10-15) and its own
  earlier use of the word `Verified` in comments (from 2026-09-29). Its comparison is therefore
  *the core method on top of an existing gate*, not *verify against no verification*. The report
  says so beside every game-repository verdict.
- **Two splits in the game repository.** Its `## Verification` section landed only on
  2026-12-05 00:47 UTC. The **primary split** is the one in the table: the after-period starts at
  the first `Verified:` landing, 2026-11-28 16:03 UTC, and its verdicts are the game
  repository's verdicts. The **second split** ends the transition at 2026-12-05 00:47 UTC
  instead, with every other rule unchanged (the same *L*, *W*, minimums and thresholds), and is
  reported beside the primary one in its own clearly labelled column, so both readings stay
  visible. Where the two disagree, the report says so; the second split never replaces the
  primary verdict (`DESIGN_DECISIONS.md`, 2026-12-06).
- **A landing belongs to the period in which its issue's work started**: the first commit of its
  branch (this repository), or its claim comment or first commit (game repository), whichever is
  earlier. Work started before the transition and landed after it belongs to the transition and
  is left out. This keeps half-verify work out of both sides.
- **Equal windows.** The before-period has the same length *L* as the after-period, ending where
  the transition starts, cut at the repository's first commit. *L* is fixed on the day the report
  is run and stated in it.

## 3. Definitions

- **Landing.** A merged pull request (this repository), or an issue's landing on local main
  as `verify_report.py` defines it (game repository). Issues closed without a landing are counted
  apart and are in no denominator.
- **Defect.** A fault in a change that makes its behaviour differ from its issue's goal or
  breaks behaviour that worked, shown by one of the signals below and confirmed by the blind
  classifier (§5). Style, naming and documentation wording are not defects; a failing test the
  author wrote on purpose before the code (test first) is not a defect.
- **Signals that find a candidate defect** (the same signals in both periods; the classifier
  decides):
  - *Author:* a commit on the change's own branch that repairs an earlier commit of that branch
    (fix-up of own work), and, from the H5 script only, a red run of a test or gate in the
    issue's session followed by a code change.
  - *Review:* a findings item in a review verdict (`review_verdict.py` format, or the
    integrator's findings on the issue in local-main mode).
  - *Gate or CI:* a failed CI check run on the pull request's head, or a recorded gate failure.
  - *Escaped:* within the observation window *W* after landing: (1) a revert of the landing's
    commits; (2) a later change that names the landing as what it repairs, by `Missed by:`, a
    reference to its issue, pull request or commit, or by touching the lines it added in a fix
    the classifier confirms (SZZ-style blame, §4 H4); (3) the issue reopened; (4) a bug issue that
    names the landing as cause.
- **Escaped defect.** A confirmed defect whose first signal comes after landing. **Caught
  defect:** one whose first signal comes before.
- **Stage.** `author`, `review`, `gate-ci`, `escaped`. **Stage that missed it:** every stage the
  defect passed before the one that caught it.
- **Observation window *W* = 14 days.** Only landings whose *W* has elapsed on the report's day
  count for H1, H2 and H4, and escapes are counted only within *W* in both periods, so the
  after-period is not favoured by having had less time to fail.
- **Exclusions.**
  - *Temporary diagnostic reverts:* a revert whose reverted commit and revert both carry the
    same issue reference, or both land in the same landing, is rework inside the issue, not an
    escape. A revert across landings is a candidate escape; the classifier marks it
    non-defect when the reverted commit only added logging or instrumentation.
  - Reverts of documentation-only or rules-only text are not defects unless they restore
    behaviour of a script, hook or game system.
  - Bot and dependency-update changes; the evaluation's own changes (#232 and its sub-issues).
- **Vocabulary asymmetry.** `Missed by:`, `Verified:` and `Check:` exist only after the
  transition. They may *find* candidates, but every candidate from both periods goes through the
  same neutral search (reverts, references, reopen, blame) and the same blind classifier; a
  candidate found only through `Missed by:` is reported in a separate count.

## 4. Measures

**H1.** Share caught = caught ÷ (caught + escaped), over confirmed defects of landings in the
period. Secondary: the share caught per stage, misses per stage.

**H2.** Escaped defects per landing. Guardrails: findings rounds per landing (`merge_pr.py`'s
count), median wall-clock from the start of work to landing, and `fast`/`full` seconds per
landing (missing in the game repository until its Spark route writes `verify.py` records; this
repository's before-period has none either, so seconds are reported, not judged).

**H3.** For each test a landing adds, in both periods:
- *fails on base for the right reason:* run on the landing's base commit, it fails on an
  assertion about the changed behaviour (a compile error from a missing symbol counts apart, as
  "fails by absence");
- *mutation kill rate:* on a sample of up to 10 mutants in the landing's changed lines
  (cargo-mutants restricted to the diff for Rust; a diff-limited mutator for Python, to be
  chosen in the H3 sub-issue), the share killed by that landing's own tests;
- *later catches:* failures of the test on another change before that change landed (CI runs
  here; gate records in the game repository once they exist);
- *survival:* still present after 30 days and not removed by a pruning pass;
- *weak:* no assertion on the changed behaviour (classifier), or passes with the change reverted;
- *flake rate:* failures in 5 reruns on the landing commit;
- *seconds per catch:* the seconds the period's added tests ran in the recorded runs, divided by
  their later catches (*no catch* when there are none).
A run that loads the Spark waits for the maintainer's word.

**H4.** Per landing, on its changed lines: lint and static-analysis warnings added (clippy,
ruff, or what the repository runs, measured on the landing's diff with the gate's settings
relaxed to warnings); cyclomatic complexity added per changed function; churn, the share of its
lines rewritten or deleted within 14 and 30 days; defect-attributed lines, the share of its
lines that a confirmed later fix touches (blame on the fix's parent, SZZ); review findings per
100 changed lines. A measure that is constant in both periods (for example clippy warnings where
the gate denies them) is reported as not informative and left out of the verdict.

**H5.** From the clients' local session records, per issue, matched by the `#<n> ·` session
title and the worktree path; unmatched sessions are counted and left out. Cost: input tokens
(uncached), cache writes, cache reads and output tokens, each reported, and *weighted tokens* =
input + cache writes + output + 0.1 × cache reads as the primary figure (the ratio is a fixed
convention, not a price); active time (sum of session durations); tool calls; refused or failed
calls; questions to the maintainer (question tool calls and `needs-igor` labels); time to the
first green test or gate run; the share of weighted tokens spent on verification steps (tool
calls that write or run tests, run the gate, `verify.py` or write the `Verified:` line, and the
turns that produce them). Gain: the weighted tokens and time of later fix work attributed to the
landing's escaped defects within *W*. Full cost per landed issue = own cost + attributed fix
cost. Model versions are recorded per session; a period mix that differs by model is a stated
limit.

## 5. Blind classification

1. **Packets.** One per candidate defect: the change's diff hunks, commit messages, the issue
   title and body, review findings, and the later change that signalled it. Removed or replaced:
   dates and times; `Verified:`, `Check:` and `Missed by:` lines; the words verify, verified,
   `fast`, `full`, gate rows and test-first phrasing (replaced by `[redacted]`); issue, pull
   request and commit identifiers (replaced by random tokens, since higher numbers mean later
   work); model and session names.
2. **Leak test first.** A fresh subagent gets 20 packets, half from each period, and guesses the
   period. Above 70% correct, the redaction is tightened and the test repeated before any
   classification counts.
3. **Classifier.** A fresh subagent with no other context returns per packet: defect yes or no;
   the stage that caught it; the stages it passed; for a revert, whether it was diagnostic only.
4. **Second classifier.** An independent fresh subagent, on a different model, classifies a
   random 30% sample (at least 20 packets). Cohen's kappa on *defect* and on *stage* is
   reported. Kappa below 0.6: verdicts that rest on it carry the label *low agreement*. Below
   0.4: H1 and H2 are *too little data*.
5. The classifiers' prompts are fixed in the H1/H2 sub-issue before their first run and do not
   change after it.

## 6. Thresholds

All intervals are 90% bootstrap intervals over landings (10,000 resamples, a fixed seed in the
script). Each verdict is computed per repository.

**An informal test.** Where a statistic is undefined on the data (an empty cell, an empty
resample, a zero count, a negative value, a tie), the script takes a simple default and the
report names it. These defaults need no separate approval and no property-test gate (the
maintainer, 2026-12-06).

**The verdict procedure.** Each hypothesis's verdict, per repository and split, is reached by
these steps in this order. The first step that gives a verdict ends the procedure. A *too little
data* verdict names its step as its reason.
1. **Minimum.** Below the minimum of §7: *too little data* (*below the minimum*).
2. **Agreement.** For H1 and H2, a classifiers' kappa below 0.4 (§5): *too little data* (*low
   agreement*). A kappa from 0.4 to below 0.6 gives no verdict here; the final verdict carries
   the label *low agreement*.
3. **No signal.** H2 with no escape in either period: *too little data* (*no events*). H4 with
   no informative measure: *too little data* (*no informative measure*).
4. **Base rule.** The hypothesis's rule below, tried as *helps*, then *hurts*, then *no
   difference*. The first that holds is the base verdict, so where a band of *no difference*
   overlaps a threshold of *helps* or *hurts*, *helps* or *hurts* wins. If none holds: *too
   little data* (*inconclusive*). Steps 5 to 7 apply only to a base verdict of *helps* or
   *hurts*.
5. **Placebo** (below). If it gives the same verdict as the base: *too little data*
   (*placebo*).
6. **Strata** (below). If the direction fails in a cell that counts: *no difference*, with the
   cells named.
7. **H2's guardrail.** If H2's base verdict is *helps* and the guardrail is breached: *no
   difference*, with the trade-off stated.

Otherwise the base verdict stands.

**Values of zero.**
- **H2's ratio of escape rates** adds 0.5 to the escape count of each period before dividing
  by its landings. Every resample is then defined: a period's landings are never 0 above the
  minimum.
- **A ratio or relative change of medians** (H2's guardrails, H4, H5) uses the means in place of
  the medians when the before median is 0, and the report says so. The choice is made once,
  on the observed values, and every resample uses the same statistic. In every resample, as in
  the observed values:
  - 0 before and 0 after counts as no change (ratio 1);
  - 0 before and more than 0 after counts as an unbounded increase.
- **An H4 measure that is 0 in both periods** is *not informative*.
- **A guardrail that is 0 in both periods** has not risen.

1. **H1:** difference *d* = share caught (after) − share caught (before). Helps: interval above
   0 and *d* ≥ +10 points. Hurts: interval below 0 and *d* ≤ −10 points. No difference: the
   whole interval within ±10 points. Otherwise too little data.
2. **H2:** ratio *r* = escapes per landing (after ÷ before). Helps: interval below 1 and
   *r* ≤ 0.75. Hurts: interval above 1 and *r* ≥ 1.33. No difference: the whole interval within
   [0.67, 1.5]. Otherwise too little data. Guardrail (step 7): the median findings rounds per
   landing or the median wall-clock per landing rises by more than 25% (point estimate).
3. **H3:** primary, the difference in mutation kill rate of a landing's own tests (after −
   before), with the rule of H1: helps at ≥ +10 points with the interval above 0, hurts at
   ≤ −10 points with the interval below 0, no difference when the whole interval lies within
   ±10 points, otherwise too little data. Secondary, with no verdict of its own: the
   after-period's tests fail on base for the right reason in at least 70% and are weak in at most
   20% of cases; a miss is reported as *ceremony risk*.
4. **H4:** each informative measure gets a relative change of the period medians with its
   interval and an equivalence band of ±20%. Helps: at least 3 measures better beyond the band
   (interval outside it) and none worse beyond it. Hurts: the mirror. No difference: every
   measure's interval within the band. Otherwise too little data. With one or two informative
   measures H4 can be only *no difference* or *too little data*, and the report says so; with
   none, step 3 applies.
5. **H5:** ratio of the median full cost per landed issue (after ÷ before). Helps: interval
   below 1 and ratio ≤ 0.85. Hurts: interval above 1 and ratio ≥ 1.15. No difference: the whole
   interval within [0.87, 1.15]. Otherwise too little data. Time gets the same rule, reported
   beside tokens; the verdict is on weighted tokens.
6. **Pooling.** A pooled verdict over both repositories is computed stratified by repository
   and is secondary; where the repositories disagree, the report says so and gives no pooled
   verdict.

**Comparable work.** Every measure is broken down by size (changed lines ≤ 50, 51–300, > 300)
and by area (this repository: the plugin or `tests`/`tools`; game repository: the crate or
tool folder).

**The strata rule (step 6).**
- **Which cells count.** A cell counts when both periods have at least 10 landings in it (for
  H5, landed issues) and the measure can be computed in both. For H1 that means at least one
  defect in each period.
- **The test.** In every cell that counts, the point estimate must lie on the same side of no
  change as the base verdict.
- **H4.** The test is applied to each measure that counted towards the 3 of the base verdict. A
  measure that fails it no longer counts. If fewer than 3 remain, the direction has failed.
- **No cell counts:** the rule is not applied, and the report says so.

**The placebo (step 5).** The before-period alone is split in its middle, and its first half is
compared with its second half by steps 1 to 4 only. The real verdict's strata, guardrail and
placebo are not applied to it. If either half is below the minimum of §7, the placebo is *not
possible*: the report says so beside the verdict, and the procedure goes on to step 6.

### 6.7 Reporting: the numbers first, the verdict after

The maintainer wants a result for every category of the thresholds, not only a pass or fail
(2026-12-06, `DESIGN_DECISIONS.md`). So the report gives one row per measure below, per
repository, and for the game repository per split (the primary split and the 2026-12-05 split in
separate columns). The verdict comes after the rows, never instead of them.

Each row gives:
- the before value and the after value, side by side;
- the difference or ratio and its 90% interval;
- the threshold it is compared with, or *no threshold of its own* for a measure reported beside
  a verdict;
- *n* on each side (landings, defects, tests or issues, whichever the measure counts);
- the command that produced it;
- *too little data* in place of the interval when the minimum of §7 is not met. The counts are
  still shown.

| Hypothesis | Rows |
|---|---|
| H1 | Share caught before landing (the verdict measure); share caught per stage: author, review, gate-ci; misses per stage |
| H2 | Escapes per landing and the ratio (the verdict measure); findings rounds per landing; median wall-clock per landing (the two guardrails, each with its +25% limit); `fast`/`full` seconds per landing (reported, not judged; *missing* where no record exists) |
| H3 | Mutation kill rate (the verdict measure); share failing on base for the right reason (against 70%); share weak (against 20%); share failing by absence; survival at 30 days; later catches; flake rate; seconds per catch |
| H4 | Each of the five measures with its ±20% band: lint warnings added, complexity added per function, churn at 14 and 30 days, defect-attributed lines, review findings per 100 lines; a measure that is *not informative* says so |
| H5 | Full cost per landed issue (the verdict measure), then its parts: input, cache writes, cache reads, output and weighted tokens; active time and wall-clock from the start of work (§2) to landing, as H2's guardrail measures it; tool calls and refused or failed calls; questions to the maintainer; time to the first green run; verification share; attributed fix cost (the gain) |

After the rows of each hypothesis come:
- the strata table (size and area cells);
- the placebo split's result;
- the classifiers' kappa where the hypothesis rests on classification;
- the verdict, with the rule of §6 that produced it.

## 7. Minimum sample

Per repository and per period, with *W* elapsed:

| Hypothesis | Minimum |
|---|---|
| H1 | 15 confirmed defects (caught + escaped) |
| H2, H4 | 30 landings |
| H3 | 20 added tests with a mutation run |
| H5 | 20 landed issues with matched sessions |

Below it the verdict is *too little data*, with the counts and no conclusion. The report states
the earliest date on which the minimum could be met.

## 8. Private data

- The game repository is private. Its packets, classifications, per-issue numbers and full
  report stay on this machine or on an issue in that repository. This repository receives the
  protocol, the scripts, tests on stub data and aggregate numbers per period and cell, only
  after the maintainer's OK, and no cell with fewer than 5 landings.
- The clients' session records never leave this machine. The H5 script reads them locally and
  prints aggregates only; it copies no transcript text, and its test runs on a stub record.
- Packets go to subagents of the client on this machine, as the game repository's own sessions
  already do; nothing else is sent anywhere.

## 9. What this design cannot show

- Other changes landed in the same weeks (the one-line landing comment of #226, guards, issue
  chats, model versions, the maintainer's own pace). Equal windows, strata and the placebo
  reduce this; they do not remove it.
- In the game repository the before-period already had a gate and its own verification skill.
- Author-stage catches inside a session are visible only through the H5 script; a defect fixed
  before the first commit leaves no trace in git.
- With two repositories and one maintainer, nothing here generalises to other teams.

## 10. Changes after approval

On approval (2026-12-06):
- The draft's open choice in §2 was settled: the game repository's primary split starts
  2026-11-28, with the 2026-12-05 split reported beside it.
- The same day the maintainer clarified what he wants reported. Every category of the
  thresholds gets its measured result, not only a verdict: §6.7 was added. The definitions and
  thresholds are unchanged.
- The same day, the independent review of the pull request found gaps that would have left a
  verdict to be chosen after the data were read. These rules were added and no number changed;
  the maintainer approved them on 2026-12-06 ("akkoord"):
  - the order in which the verdict rules are tried, where H2's band overlaps its thresholds;
  - H3's *no difference* and *too little data* written out as H1's;
  - the rule for a before value of zero (+0.5 on event counts, means when a before median is 0);
  - the two reasons for *too little data*;
  - the strata rule for cells that go the other way;
  - the placebo as the before-period split in its middle, with no "comparable size";
  - H4 with fewer than 3 informative measures;
  - the definition of *seconds per catch*.
- The same day, round 2 of the review found that these rules could still decide a case in two
  ways. §6 now gives one verdict procedure with fixed steps: minimum, agreement, no signal, base
  rule, placebo, strata, H2's guardrail. Each *too little data* names its step. Also added:
  - zero escapes in both periods is *no events*;
  - 0/0 in a resample counts as no change;
  - which strata cells count, including H1's cells without a defect;
  - how H4's measures meet the strata rule;
  - the placebo uses steps 1 to 4 only.

  No number changed. The maintainer approved it on 2026-12-06 ("akkoord met 232"), with the
  placebo (step 5) before the strata (step 6). After that approval, round 2's advice added two
  things:
  - the means-or-medians choice is made once, on the observed values;
  - the zero rule holds in every resample.

  H5's claim-to-landing time is now the wall-clock from the start of work.
- The same day, round 3 of the review found more cases where a statistic is undefined on the
  data. The maintainer ruled: "het is een informele test, we moeten dit niet veranderen in een
  wetenschappelijk onderzoek". §6 now says that the script takes a simple default in such cases
  and the report names it. Round 3's broken cross-references (§6.2, §6.6) were fixed.
