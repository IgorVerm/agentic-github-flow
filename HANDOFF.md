# agentic-github-flow: current state

Checked on 2026-11-29.

## State

- Six plugins: core, security, web-deploy, guards, issue-chats and codex; where each version
  lives: `AGENTS.md`, *Plugin names never change*. Not published in a directory yet.
- Maintainers: the author named in `NOTICE`.
- v2 brought the team edition up to date with the personal rules repository it was built from;
  the item-by-item inventory and its verdicts are on issue #3.
  - core: `requirements` and `open-issue` for the issue queue, an overlap check in `ship-change`,
    a cleanup sweep of merged and scratch branches, the Agent Skills standard
    (`plugins/core/skills/repo-docs/skill-standard.md`) and its checks in `tests/skills_format.py`.
  - security: the dependency audit names what it cannot audit and can ask osv-scanner for a
    second opinion; review-security has due dates, acceptances and stack notes, and
    `sources.md` (sources, read dates, the osv-scanner pin).
  - web-deploy: mail-domain and EU privacy checks; a Google Cloud route (Cloud Run, IAP, Cloud
    SQL, Secret Manager) beside Vercel + Supabase, written from Google's documentation and not
    yet exercised in a live project (#89).
  - guards: a delete guard for Claude Code (asks, never denies); Codex prompt rules for deletes;
    Codex rules files installed as copies, because Codex skips a symlinked rules file; the
    personal-data guard's settings `exempt-dirs` and `local-mcp`, and its Codex hook installed by
    `--guards` (#15); the opt-in sandbox-network guard for Claude Code (`--guards sandbox`,
    #20), wired by the installer in `~/.claude/settings.json`, not by the plugin's hooks, which
    also turns `git -C <dir> push|fetch|pull|ls-remote` into the lone call from the session's
    own worktree where that does the same (#122; replayed over three days of transcripts); the
    opt-in Google Cloud guard (`--guards gcloud`, #89): ask rules for `gcloud`, `gsutil`, `bq`
    and `cloud-sql-proxy`, the gcloud configuration folder closed to reads, and Codex prompt
    rules (`plugins/guards/policy/gcloud.rules`); permission rules only, no hook.
  - issue-chats (new, opt-in): one issue per chat, hand-over to the next ready issue, archiving
    only once a chat's work is on GitHub (also when a successor's pushed branch holds it); a
    side chat started with `start_session` only once its work landed or its pull request merged. The method: `plugins/issue-chats/skills/issue-handover/method.md`.
    The automatic start of the next chat needs the Claude Code CLI and desktop app (measured on
    macOS only); Codex uses its own thread tools (the codex plugin's `codex-issue-chats` skill);
    elsewhere the chat hands over a brief to paste.
    A hook (`question_label.py`, #75) keeps an issue's question label true in Claude Code: it
    refuses a question the work waits on while the issue lacks the label and removes the label
    at the answer and at the close. Measured live in the desktop app (#75).
    The overview chat (#168, method.md §8) is the issue chat of a standing issue, labelled
    `overview`, in a worktree `<n>-overview`, and hands over by the in-place route; a successor
    reads only the newest state through `overview_state.py`, and past 100 comments the overview
    rolls over to a new standing issue. Probe #169 (2026-11-27): the successor had no parent and
    one worktree remained, but the classifier refused the predecessor's self-archive (no allow
    rule for `archive_session` on that machine).
    A second hook (`context_limit.py`, #77) enforces `context limit` (default 300,000; per label,
    #82, e.g. 600k for `work: model` and `work: animation`): past it a note to hand over, past
    twice it (at most 900k) only asking the user and the hand-over run until the user answers. Measured
    offline; not yet in a live chat.
  - codex (#98, installed only with issue-chats and Codex in the plan, in both clients): nothing
    of Codex reaches a Claude-only install; Codex counts only when its command is found or
    `--codex` asks; Codex's side of the shared skills is `rules/codex.md`, in the Codex block
    only. With the settings row `codex worker` (#103, #107; the `codex-worker` skill owns it), a
    Claude issue chat hands the
    implementation of an issue with that label to Codex through `codex_worker.py` (`codex exec`
    in a job folder of the worker's own, under a permission profile: writes only the job, no
    network, a read deny list, approval `never`, a time limit per turn; the worker runs no git
    outside a sandbox, `codex_job.py` does the setup and the export inside Codex's), imports
    Codex's commits from a git bundle with `codex_import.py` inside its own sandbox and reviews
    them once; macOS only; measured live on a scratch worktree, not yet in a real issue chain. Its threads are not listed in the Codex desktop
    app. A project may list tools in `.agents/codex-tools.json` (Blender, its QA runs, the
    Spark scripts) that the worker serves to Codex from sandboxes of its own, anchored in the
    Claude Code settings (#116, `codex_tools.py`). What a turn keeps in its context (#149): each
    tool output capped at 2,000 tokens (`tool_output_token_limit`), a tool call's full log in a
    file, and a fresh thread per round with the worker's hand-over instead of `--resume`; offline
    tests only, not yet in a live job (the Codex weekly limit was spent); and at most 2 of
    Codex's own subagents at a time (Igor, "2 is goed"), with the note asking for subagents
    without the parent's context. Not measured live: which of the two keys Codex's multi-agent
    v2 honours, and whether the root thread counts toward the 2.
- Verification (#146, proposal `docs/proposals/verification-gate.md`, stage 1 of Part D): the
  core skill `verify` (#152) holds the procedure (the issue's check, evidence in proportion, the
  fast check, a task check kept on its issue, the `Verified:` line) and the rules for which checks
  are kept; `repo-docs` lays out the `## Verification` section of a repository's `HANDOFF.md`.
  `plugins/core/scripts/verify.py` (#154) runs the `fast` or `full` row as the default branch
  holds it, hands `fast` the changed paths, and appends a line per run to `verify-record.tsv`
  in the git common directory (its header owns the format). The `Verified:` line's format is
  owned by `plugins/core/scripts/verified_line.py` (#155): `ship-change` step 4 writes it,
  `review-change` step 4 checks it against the diff and reruns a task check from its issue
  comment. The gate (#156): the row `verification gate` (`off` when missing) makes
  `push_branch.py` and `merge_pr.py` check that the body's line parses; `observe` prints
  `OBSERVED, not refused`, `enforce` refuses the unasked push and the automatic merge.
  `merge_pr.py` guards `## Verification` in two halves: the list of critical systems merges
  alone as an audit change, every other line on the maintainer's word. It holds removed checks
  by the row `removed checks` (`maintainer`, or `reviewer` with a critical or unknown trigger
  held) and the merge after a third findings round (#157). This repository's own section,
  §Verification below (#158): `fast` selects the test files by `tests/check_triggers.json`, the
  map `merge_pr.py` reads for removed checks as well; `critical paths` holds the proposal's first
  guess until the audit change replaces it.
- Efficient design (#37): the core skill `efficient-design` is a checklist at design and review
  (work per frame, request or job run grows with what changed, not with all data), and the core
  rule *Work grows with what changed* has the author write an `Efficient design:` line in the
  pull request body or landing comment and the reviewer check it.
- Landing modes (#13): finished work lands through a pull request or on local main, detected
  per repository at every landing by `plugins/core/scripts/landing.py` (its header owns the
  rule; a copy in the issue-chats plugin). Where GitHub cannot be asked (gh unreadable inside
  the Claude Code sandbox, #62) it answers `unknown` (exit 3), the scripts that need the mode
  refuse, and the skills rerun it outside the sandbox. Local main lands with `promote_main.py`
  and pushes the landing branch on the user's word
  (`plugins/core/skills/ship-change/local-main.md`). The setting `## Landing settings` can fix
  the mode and name a landing branch; the worktree, overlap and cleanup scripts and
  `templates/pre-push` follow that branch.
- Frozen .claude (#50, `DESIGN_DECISIONS.md`): the landing branch is merged in with
  `plugins/core/scripts/merge_landing.py`, which commits the ordinary merge inside the Claude
  Code sandbox and keeps the worktree's `.claude/` and `.mcp.json` on disk as the chat started
  with them; the cleanup and archive checks accept those paths while they match its manifest.
  Merged that way inside the sandbox in two pax_deorum issue chats on 2026-11-21 (#108); their
  landing and cleanup not seen yet (#50). During the work too: the guards plugin's merge guard
  (`pre_tool_merge_guard.py`, #108) refuses a bare `git merge` the sandbox would break, and the
  tool takes in the leftovers of one (untracked files, and tracked files a fast-forward already
  rewrote) only when they equal the merge's version.
- Automatic merging (#13, narrowed by #26, `DESIGN_DECISIONS.md`): off by default, switched on per
  repository by the row `automatic merge` | `on` in `HANDOFF.md` §Landing settings, next to the
  landing mode (`landing.py` owns it, `--explain` reports it); an overlay cannot switch it on. There
  `merge_pr.py --ready` marks an agent's own draft ready and merges it when its checks, review,
  overlap line and paths allow it. Here it is on (§Landing settings below owns the value); the
  chain ran live on pull requests #61 and #69. The review it needs
  comes from the core skill `review-change` (#39), whose `review_verdict.py` writes the verdict
  comment and owns its format; `merge_pr.py` parses it through the same module.
- Unasked push (#26): under a standing grant (`HANDOFF.md` §Standing permissions or an overlay)
  an agent pushes its own task branch in pull-request mode and opens its pull request through
  `plugins/core/scripts/push_branch.py`, which refuses without the pre-push hook, for a
  protected path or without the overlap line, and pushes with `AGENTIC_GITHUB_FLOW_UNASKED_PUSH`
  set. After the pull request is open, `ship-change` step 8 runs the CI monitor, the
  independent review, the fixes and the merge; an issue chat stays until the merge and its
  cleanup (`issue-handover` step 7).
- The pre-push hook (#40): besides force pushes, tag moves and unmerged deletions,
  `templates/pre-push` refuses every push whose outgoing commits carry a secret
  (`scan_secrets.py --commits`) or personal data (`pre_tool_personal_data.py --commits`), run
  from the installed clone `~/.agentic-github-flow`, failing closed. Both skip the content of
  a file that is binary in a commit and no UTF-16 text (#55: `.glb` model data read as
  addresses); its name is still judged. A reviewed false positive is listed in the
  repository's `.secret-scan-allow` (#180), read from the outgoing commits, which leaves and
  merges only on the user's word. The hook's protected-path check
  (`plugins/core/scripts/push_paths.py`, the paths of `merge_pr.py`) runs only when
  `AGENTIC_GITHUB_FLOW_UNASKED_PUSH` is set: `push_branch.py` sets it for its own push. This
  repository's tests build their planted tokens and addresses by concatenation, or the hook refuses
  the push that carries them.
- Worktree clones (#19, `DESIGN_DECISIONS.md`): on macOS `new_worktree.py` makes the tracked
  files APFS clones of the primary checkout's by default, checked by git to equal a plain
  `git worktree add`; `--no-clones` or `AGENTIC_GITHUB_FLOW_CLONES=0` turns it off. Elsewhere
  nothing changes. `clone_dedupe_worktree.py` turns an existing worktree's files into clones.
  Measured 2026-11-11 with 512 MiB of tracked files: `df` 507.8 MiB
  for a plain worktree, 0.0 MiB with clones.
- Not run yet: the live skill-choice probe for the new and changed descriptions, an end-to-end
  issue-chat chain in the desktop app or in Codex.

## Build, test, run

- Every offline test: `python3 tests/run_all.py` (`--require-all` in CI). Only the tests a
  change triggers: `python3 tests/run_all.py --changed` (`--dry-run` lists them; its header
  owns the selection).
- One test: `python3 tests/<name>.py`. `tests/start_issue_chat.py` needs a pseudo-terminal: in a
  sandbox without one it runs only its refusal cases and exits 77 (skipped); CI runs it whole.
- Live skill-choice probe (spends tokens): `python3 tests/skill_triggers.py --client claude`.
- Validate the manifests: `claude plugin validate --strict .` and on each `plugins/<name>`.
- Try the installer without touching your own setup: `python3 tests/installer.py` runs it in
  temporary home folders with stand-in clients; `--real` uses the installed `claude` and `codex`.

## Verification

| Setting | Value |
|---|---|
| `fast` | `python3 tests/run_all.py --changed` |
| `full` | `python3 tests/run_all.py` |
| `drive` | `none`: the tests already run the real hooks, installer and scripts |
| `check paths` | `tests/**` |
| `critical paths` | `plugins/guards/*`, `plugins/core/scripts/merge_pr.py`, `plugins/core/scripts/push_branch.py`, `plugins/core/scripts/push_paths.py`, `plugins/core/scripts/landing.py`, `plugins/core/scripts/review_verdict.py`, `templates/pre-push`, `tools/installer.py`, `install.sh`, `install.ps1`, `rules/*`, `plugins/*/.claude-plugin/*`, `plugins/*/.codex-plugin/*`, `.claude-plugin/marketplace.json`, `plugins/*/skills/*`, `plugins/security/scripts/scan_secrets.py` |
| `verification gate` | `off` |
| `removed checks` | `maintainer` |
| `check triggers` | `tests/check_triggers.json` |

- `plugins/guards/*`: first guess (proposal §C.3): the hooks and permission rules that stop destructive git, deletes and personal data leaving; a miss there loses work or publishes data.
- `plugins/core/scripts/merge_pr.py`: first guess: the automatic merge; a miss merges what only the maintainer may merge.
- `plugins/core/scripts/push_branch.py`: first guess: the unasked push; a miss publishes a branch the grant does not cover.
- `plugins/core/scripts/push_paths.py`: first guess: the paths a push may carry; a miss publishes what the gate holds.
- `plugins/core/scripts/landing.py`: first guess: the landing mode and the settings every gate reads; a miss makes every gate read the wrong rules.
- `plugins/core/scripts/review_verdict.py`: first guess: the review verdict the merge rests on; a miss merges without a review.
- `templates/pre-push`: first guess: the last check before anything leaves the machine; a miss publishes secrets or personal data.
- `tools/installer.py`: first guess: every user's setup; a miss breaks or overwrites it.
- `install.sh`: first guess: the installer's entry on macOS and Linux.
- `install.ps1`: first guess: the installer's entry on Windows.
- `rules/*`: first guess: the rules every session loads; `tests/skills_format.py` holds their budget.
- `plugins/*/.claude-plugin/*`: first guess: the manifests; versions out of step leave installed copies on old files.
- `plugins/*/.codex-plugin/*`: first guess: the Codex manifests, as above.
- `.claude-plugin/marketplace.json`: first guess: the third place a plugin's version lives.
- `plugins/*/skills/*`: first guess: the skills both clients must accept.
- `plugins/security/scripts/scan_secrets.py`: first guess: the secret scan of the pre-push hook and `tests/repo_checks.py`; the repository-wide scan for personal data, a property of every path, is left for the audit to list.

## What to read for which work

| Work on | Read |
|---|---|
| the always-loaded rules | `rules/core.md`, `AGENTS.md` §Rule budget |
| a skill | its `SKILL.md`, `plugins/core/skills/repo-docs/skill-standard.md`, `tests/skills_format.py` |
| the installer | `tools/installer.py` (its docstring owns the behaviour), `tests/installer.py`, `tools/remove_reaching_rules.py` (removes the user's own rules that reach into a commit, #33; `tests/remove_reaching_rules.py`), `docs/install.md` (the installing agent's guide, kept true to the docstring) |
| the documents for users | `README.md` (the entry), `docs/guide.md` (for colleagues: what it does, what to ask for), `docs/install.md` (for the installing agent) |
| the guards | `plugins/guards/scripts/*.py` headers, `plugins/guards/policy/*.rules`, `tests/git_guard.py`, `tests/claude_git_rules.py` (the Claude permission rules and the git guard's `--claude` mode together, against the rules before #33), `tests/delete_guard.py` (cases in `tests/delete_guard_cases.py`; `tests/delete_guard_differential.py` checks it never asks less than before issue 4), `tests/personal_data_guard.py`, `tests/sandbox_network_guard.py` (with `--guards sandbox` in `tools/installer.py`), `tests/merge_guard.py`, `tests/claude_permissions.py`, `tests/codex_policy.py` (part 3: the opt-in `gcloud.rules`) |
| automatic merging and the unasked push | `plugins/core/scripts/merge_pr.py`, `push_branch.py` and `review_verdict.py` headers, `plugins/core/skills/ship-change/SKILL.md` steps 6 to 8, `plugins/core/skills/review-change/SKILL.md`, `DESIGN_DECISIONS.md`, `tests/merge_pr.py`, `tests/push_branch.py`, `tests/review_verdict.py` |
| verification | §Verification above, `tests/run_all.py` header and `tests/check_triggers.json` (the selection of `fast`), `plugins/core/skills/verify/` (`SKILL.md`, `writing-the-section.md`), `plugins/core/scripts/verify.py` and `verified_line.py` headers, `plugins/core/skills/review-change/verified-line.md`, `tests/verify.py`, `tests/review_verdict.py` (the `Verified:` line's cases), `docs/proposals/verification-gate.md` |
| landing modes | `plugins/core/scripts/landing.py` and `promote_main.py` headers, `plugins/core/skills/ship-change/` (`SKILL.md`, `local-main.md`), `tests/landing.py`, `tests/promote_main.py` |
| worktrees and cleanup | `plugins/core/scripts/*.py` headers, `plugins/core/skills/cleanup-merged/SKILL.md`, `tests/worktree_tools.py`, `tests/new_worktree.py`, `tests/overlap_check.py` |
| merging the landing branch in the sandbox | `plugins/core/scripts/merge_landing.py` header, `frozen_unexplained` in `plugins/core/scripts/work_proof.py`, `plugins/core/skills/ship-change/SKILL.md` step 2, `DESIGN_DECISIONS.md`, `tests/merge_landing.py`, `plugins/guards/scripts/pre_tool_merge_guard.py` header, `tests/merge_guard.py` |
| the security scanners | `plugins/security/scripts/*.py` headers, `plugins/security/skills/review-security/sources.md`, `tests/scan_secrets.py`, `tests/audit_dependencies.py` |
| the pre-push hook | `templates/pre-push` header, `plugins/core/scripts/push_paths.py`, the push check in `plugins/guards/scripts/pre_tool_personal_data.py`, `tests/pre_push_checks.py`, its older refusals in `tests/worktree_tools.py` (`PrePushTests`) |
| issue chats | `plugins/issue-chats/skills/issue-handover/method.md`, `plugins/issue-chats/scripts/*.py` headers, `tests/next_issue.py`, `tests/overview_state.py`, `tests/start_issue_chat.py`, `tests/chat_archivable.py`, `tests/archive_guard.py`, `tests/question_label.py`, `tests/context_limit.py` |
| the Codex plugin | `plugins/codex/skills/codex-worker/SKILL.md`, `plugins/codex/skills/codex-issue-chats/SKILL.md`, `plugins/codex/scripts/*.py` headers, `rules/codex.md`, `tests/codex_worker.py`, `tests/codex_tools.py` (live part outside Claude Code's sandbox only), the Codex cases of `tests/installer.py` |

## Landing settings

This repository is the team edition others install, and its changes are reviewed as pull
requests, whatever the detection would say about its one writer.
Automatic merging is on (Igor, 2026-11-13: "Ja, beide aan", to run the issue-to-merge chain
live here); the paths that merge only on the user's word still do.

| Setting | Value |
|---|---|
| landing | `pull request` |
| automatic merge | `on` |

## Issue chats settings

The method: the `issue-handover` skill's method file (agentic-github-flow-issue-chats plugin). This
section switches on its standing permission in this repository: picking and claiming the next ready
issue, starting its chat, and archiving chats that pass the worktree check. Pushes, merges and
ready-marking follow the `ship-change` skill: the user's word, unless a standing grant or the
`automatic merge` row of §Landing settings says otherwise. Switched on by Igor, 2026-11-11: "zet de
knop aan" (#51).

| Setting | Value |
|---|---|
| model and effort | `claude-opus-5-5`, `high` |
| ready label | `agent-ready` |
| area labels | none |
| spread over areas | `no` |
| sidebar section | `agentic-github-flow` |

## Standing permissions

None beyond §Issue chats settings.
