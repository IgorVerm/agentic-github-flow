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
    own worktree where that does the same (#122; replayed over three days of transcripts), refuses
    a gh or git network command that a pipe, a loop or another command keeps inside and an escape
    that is not needed, and has a start sentence on trial for a week (#135; the replay is in
    `DESIGN_DECISIONS.md`, the hooks not yet seen live); the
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
    twice it (at most 900k) only asking the user and the hand-over run until the user answers.
    After a compaction it withdraws the note, and it says a value above Claude Code's own
    compaction point (#267).
    A third hook (`waiting_prompt.py`, #248) records an issue chat that waits on a permission
    prompt, and the overview chat waits for such a record in the background. That the event fires
    in a desktop chat, also for a subagent's prompt, was measured live (#248).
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
  in the git common directory (its header owns the format); in a staged tree without a remote,
  `--base`, `--record` and `import` bring its runs into the pushing machine's record (#225).
  The `Verified:` line's format is owned by `plugins/core/scripts/verified_line.py` (#155):
  `ship-change` step 4 writes it (in local-main mode it stands in the landing comment; for an
  independent reviewer the author proposes it in the hand-over: `local-main.md` §1 and §2, #226,
  #274), `review-change` step 4 checks it against the diff and reruns a
  task check from its issue comment. A part of an issue's `Check:` that a landing does not show
  stands beside it as `Check open: #<n>: <part>; can show it: <who or what>` (#283, the same
  owner): it holds back the closing of that issue, never the landing. `merge_pr.py` refuses a
  merge that would close it, whatever the gate; `cleanup-merged` step 4 closes only once each
  part is shown or dropped, which no script judges. The gate (#156): the row `verification gate` (`off` when missing) makes
  `push_branch.py` and `merge_pr.py` check that the body's line parses, and `promote_main.py`
  the landing comment it is given with `--body-file` in local-main mode (#187), which it checks
  before the landing and posts on each `--issue` after it (#231); `observe` prints
  `OBSERVED, not refused`, `enforce` refuses the unasked push, the automatic merge and the
  landing on local main (there also one without `--issue` or `--no-issue`).
  The report (#159, a small first version): `plugins/core/scripts/verify_report.py --since
  <date|commit>`, run on demand outside the sandbox, prints Markdown over the period asked:
  merged changes reverted, findings rounds per merged pull request and per landing on local main
  (an issue closed in the period with a landing comment), the `Verified:` kinds and disputes of
  both, and `fast` and `full` seconds from this machine's record. The candidates of H1 and H2
  of the verify evaluation (#232, protocol `docs/evaluations/verify-effect.md` §2–§4):
  `plugins/core/scripts/verify_measures.py` (#233), over a before-period, a transition and an
  after-period (and a second split) with *W* = 14 days: escape candidates (reverts across
  landings, references and `Missed by:`, reopens, bug issues), caught ones (fix-ups, findings
  items, failed CI runs), the control set, misses per stage, rework and size and area strata;
  one JSON file with a record per landing, to a path the caller names; aggregates on stdout,
  with `<5` for a cell under 5 landings (and for a cell that would give one away by
  subtraction); the second split only in the file. It reads GitHub in time windows and stops
  with an error when a list does not add up to GitHub's own total (#275), as run on this
  repository and the maintainer's game repository.
  `merge_pr.py` guards `## Verification` in two halves: the list of critical systems merges
  alone as an audit change, every other line on the maintainer's word. It holds removed checks
  by the row `removed checks` (`maintainer`, or `reviewer` with a critical or unknown trigger
  held) and the merge after a third findings round (#157). This repository's own section,
  §Verification below (#158): `fast` selects the test files by `tests/check_triggers.json`, the
  map `merge_pr.py` reads for removed checks as well; `critical paths` holds the proposal's first
  guess until the audit change replaces it. Here the gate is `observe` (#199; the ruling in
  `DESIGN_DECISIONS.md`): the observe period starts with the merge on `main` that set the row, the
  first line of
  ``git log --first-parent --reverse --format=%H -S'| `verification gate` | `observe` |' main -- HANDOFF.md``,
  and the report of #159 reads the first 20 landings after it, before #162 chooses the gates to
  enforce.
- Efficient design (#37): the core skill `efficient-design` is a checklist at design and review
  (work per frame, request or job run grows with what changed, not with all data), and the core
  rule *Work grows with what changed* has the author write an `Efficient design:` line for each
  part that runs repeatedly or over growing data, its heaviest event and a number in it (#287;
  the content: `ship-change` step 4), and the reviewer check it.
- Landing modes (#13): finished work lands through a pull request or on local main, detected
  per repository at every landing by `plugins/core/scripts/landing.py` (its header owns the
  rule; a copy in the issue-chats plugin). Where GitHub cannot be asked (gh unreadable inside
  the Claude Code sandbox, #62) it answers `unknown` (exit 3), the scripts that need the mode
  refuse, and the skills rerun it outside the sandbox. Local main lands with `promote_main.py`
  and pushes the landing branch on the user's word, or through `push_landing.py` where the
  repository switched automatic pushing on (`plugins/core/skills/ship-change/local-main.md`). The setting `## Landing settings` can fix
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
  independent review (on that route, and always with automatic merging on), the fixes and the
  merge; an issue chat stays until the merge and its cleanup (`issue-handover` step 7).
- The unasked push of the landing branch in local-main mode (#281), off unless `HANDOFF.md`
  §Landing settings has `automatic push` | `on`: `plugins/core/scripts/push_landing.py`, which
  takes the landing comment (`landing_comment.py` owns its format) as the proof that a commit
  landed. Switched on in no repository yet; not yet run in a real one.
- The pre-push hook (#40): besides force pushes, tag moves and unmerged deletions,
  `templates/pre-push` refuses every push whose outgoing commits carry a secret
  (`scan_secrets.py --commits`) or personal data (`pre_tool_personal_data.py --commits`), run
  from the installed clone `~/.agentic-github-flow`, failing closed. Both skip the content of
  a file that is binary in a commit and no UTF-16 text (#55: `.glb` model data read as
  addresses); its name is still judged. A reviewed false positive is listed in the
  repository's `.secret-scan-allow` (#180), read from the outgoing commits, which leaves and
  merges only on the user's word. The hook's protected-path check
  (`plugins/core/scripts/push_paths.py`, the paths of `merge_pr.py`) runs only when
  `AGENTIC_GITHUB_FLOW_UNASKED_PUSH` is set: `push_branch.py` and `push_landing.py` set it for their own push. This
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
| `critical paths` | `plugins/guards/*`, `plugins/core/scripts/merge_pr.py`, `plugins/core/scripts/push_branch.py`, `plugins/core/scripts/push_paths.py`, `plugins/core/scripts/push_landing.py`, `plugins/core/scripts/landing_comment.py`, `plugins/core/scripts/landing.py`, `plugins/core/scripts/review_verdict.py`, `templates/pre-push`, `tools/installer.py`, `install.sh`, `install.ps1`, `rules/*`, `plugins/*/.claude-plugin/*`, `plugins/*/.codex-plugin/*`, `.claude-plugin/marketplace.json`, `plugins/*/skills/*`, `plugins/security/scripts/scan_secrets.py`, `plugins/core/scripts/verified_line.py`, `plugins/core/scripts/remove_merged_worktree.py`, `plugins/*/scripts/work_proof.py`, `plugins/core/scripts/delete_merged_branch.py`, `plugins/core/scripts/merge_landing.py`, `plugins/core/scripts/promote_main.py`, `plugins/core/scripts/clone_dedupe_worktree.py`, `plugins/issue-chats/scripts/archive_guard.py`, `plugins/issue-chats/scripts/chat_archivable.py`, `plugins/issue-chats/scripts/run-guard.sh`, `plugins/issue-chats/scripts/landing.py`, `plugins/issue-chats/hooks/hooks.json`, `plugins/issue-chats/scripts/start_issue_chat.py`, `plugins/codex/scripts/*`, `plugins/security/scripts/audit_dependencies.py`, `templates/gitignore-secrets`, `plugins/security/scripts/gitignore-secrets`, `.agents/plugins/marketplace.json`, `.github/workflows/*`, `tests/run_all.py`, `tests/repo_checks.py`, `.gitattributes`, `plugins/core/scripts/verify.py`, `plugins/core/scripts/verify_report.py`, `tests/check_triggers.json`, `plugins/core/scripts/new_worktree.py`, `plugins/issue-chats/scripts/overview_state.py`, `plugins/issue-chats/scripts/handover_note.py`, `tools/remove_reaching_rules.py`, `tools/sync_copies.py`, `docs/install.md`, `plugins/*/scripts/repo_trust.py`, `plugins/core/scripts/gh_read.py` |
| `verification gate` | `observe` |
| `removed checks` | `maintainer` |
| `check triggers` | `tests/check_triggers.json` |

- `plugins/guards/*`: loss: the hooks and permission rules in every user's sessions that refuse destructive git and ask before deletes, pushes and personal data leaving; a miss lets an agent destroy uncommitted work or history, or send personal data off the machine.
- `plugins/core/scripts/merge_pr.py`: gate: the automatic merge; a miss merges what only the maintainer may merge (rules, guards, the installer, §Verification's commands and gate) or a change without its review, and `main` reaches every user at their next update.
- `plugins/core/scripts/push_branch.py`: gate: the push and pull request without asking, under a standing grant; a miss publishes a branch, or a repository, the grant does not cover.
- `plugins/core/scripts/push_paths.py`: gate: the paths a push without the user's yes may not carry, which the pre-push hook asks it for; a miss publishes guards, hooks or permission settings the maintainer has not seen.
- `plugins/core/scripts/push_landing.py`: gate: the push of the landing branch without asking, in local-main mode where the maintainer switched it on; a miss publishes commits that no landing brought in, or guards and settings the maintainer has not seen, on the default branch.
- `plugins/core/scripts/landing_comment.py`: gate: the landing comment's format, which `push_landing.py` takes as the proof that a commit landed and `promote_main.py` checks before a landing; a miss reads another comment, commit or branch as that proof, and pushes work that never landed.
- `plugins/core/scripts/landing.py`: gate: the landing mode, the landing branch, the automatic-merge switch and the verification gate as the default branch holds them, which every gate reads; a miss makes every gate apply the wrong rules, merging where merging is off.
- `plugins/core/scripts/review_verdict.py`: gate: the review verdict's format, which `merge_pr.py` reads through its `verdict()`; a miss reads a findings verdict, a comment signed with another role, or a wrong SHA as an approval, and merges without an independent review.
- `templates/pre-push`: loss: the hook every repository installs, the last check before anything leaves the machine (deleted refs, force pushes, moved tags, secrets, personal data, held paths); a miss publishes a secret or personal data, or rewrites the remote's history, none of which can be taken back.
- `tools/installer.py`: loss: writes every user's setup: the rules, the plugins, the guards and the permission settings merged into `~/.claude` and `~/.codex`; a miss overwrites the user's own settings or leaves the guards out.
- `install.sh`: loss: the installer's entry on macOS and Linux: it makes sure of the clone in `~/.agentic-github-flow` and starts `tools/installer.py` from it; a miss starts another clone's installer or leaves a user's setup half written.
- `install.ps1`: loss: the same entry on Windows, with the same loss.
- `rules/*`: loss: the rules every session of every user loads, Codex's part included; a rule lost or loosened there reaches every user's sessions at their next update, and the git rules are what keep agents from destroying work.
- `plugins/*/.claude-plugin/*`: silent: the Claude Code manifests; a version out of step leaves every installed copy on old files (both clients cache plugins per version), a broken manifest keeps the plugin, the guards among them, from loading.
- `plugins/*/.codex-plugin/*`: silent: the Codex manifests, with the same loss in Codex.
- `plugins/*/scripts/repo_trust.py`: loss: decides whether an excluded script, running outside the Claude Code sandbox, may run git in another repository and with which settings (#220); a miss runs a command that a sandboxed call wrote into that repository's configuration or hooks, outside the sandbox, with everything the person can reach, keys included.
- `plugins/core/scripts/gh_read.py`: loss: reads GitHub under a standing permission, outside the sandbox and without a question; a miss lets an agent write or delete on GitHub with the user's login, or read a token out of the environment, while nobody is asked.
- `.claude-plugin/marketplace.json`: silent: the Claude Code marketplace: which plugins exist, where and at which version; a miss leaves users without a plugin, the guards among them, or on its old files.
- `plugins/*/skills/*`: gate: the procedures both clients load in every user's sessions (landing, review, cleanup, verification); a skill outside what both accept is not loaded, and a wrong step leads agents to push, merge or remove work the way the gates were meant to stop.
- `plugins/security/scripts/scan_secrets.py`: loss: the secret scan of the pre-push hook, the `review-security` skill and `tests/repo_checks.py`; a miss lets a committed secret leave the machine.
- `plugins/core/scripts/verified_line.py`: gate: the `Verified:` line's format, which `merge_pr.py` reads under `verification gate`; a miss lets a landing through without its evidence once the gate is `enforce`, and under `observe` reports a landing falsely.
- `plugins/core/scripts/remove_merged_worktree.py`: loss: the agents' one way to remove a worktree (the guards refuse a raw `git worktree remove`), ignored files included; a miss deletes uncommitted or unpushed work.
- `plugins/*/scripts/work_proof.py`: loss: the proofs that a worktree's work survives it (stranded commits, the merged pull request), in core for the cleanup and as the copy the archive check reads; a miss calls unpushed work safe, and the worktree that holds it is removed.
- `plugins/core/scripts/delete_merged_branch.py`: loss: deletes a task branch on the remote only while its tip is the merged commit; a miss deletes a branch whose work is nowhere else once its worktree is gone.
- `plugins/core/scripts/merge_landing.py`: loss: the merge of `main` into a task branch that the merge guard names in place of `git merge`; it writes the worktree's index, skip-worktree bits and files, and a miss overwrites untracked files or loses changes git no longer shows.
- `plugins/core/scripts/promote_main.py`: loss: lands a candidate on the primary checkout's `main` in local-main mode; a miss overwrites the user's uncommitted, untracked or ignored files there, or moves `main` past work only the remote holds.
- `plugins/core/scripts/clone_dedupe_worktree.py`: loss: replaces a worktree's tracked files with clones of the primary checkout's, for itself and for `new_worktree.py`; a miss replaces an uncommitted edit, which cannot be got back.
- `plugins/issue-chats/scripts/archive_guard.py`: loss: the hook that lets the desktop app archive a chat, which removes its worktree, only when `chat_archivable.py` calls the worktree safe; a miss removes a worktree whose work is only on this machine.
- `plugins/issue-chats/scripts/chat_archivable.py`: loss: the answer the archive guard rests on (clean, and every commit on GitHub or landed); a miss loses the work of an archived chat.
- `plugins/issue-chats/scripts/run-guard.sh`: loss: starts the archive guard and denies when no Python runs it; a miss lets every archive through unchecked.
- `plugins/issue-chats/scripts/landing.py`: loss: the copy of `landing.py` that the issue-chats scripts read, the archive check's answer in local-main mode included; a miss loses what a miss of the owner loses there.
- `plugins/issue-chats/hooks/hooks.json`: loss: wires the archive guard (and the question-label and context-limit hooks) wherever the plugin is enabled; a miss leaves archiving, and the worktrees it removes, unguarded.
- `plugins/issue-chats/scripts/start_issue_chat.py`: loss: the one route an allow rule lets start a session without a prompt; a miss starts one with flags or a prompt of an agent's choosing, or beside a session that is working in the same worktree.
- `plugins/codex/scripts/*`: loss: the Codex worker, which runs outside every sandbox under an allow rule, with its sandboxed job, tools and import; a miss runs bytes the chat or Codex wrote outside a sandbox, or imports commits that plant hooks, settings or instructions in the chat's worktree.
- `plugins/security/scripts/audit_dependencies.py`: loss: the dependency audit the `review-security` and `check-web-deploy` skills run; a miss reports a vulnerable dependency as clean before a deploy.
- `templates/gitignore-secrets`: loss: the secrets block of every repository's `.gitignore` and the owner of the secret file names the scan reads; a miss lets a key file be committed and pushed.
- `plugins/security/scripts/gitignore-secrets`: loss: the copy `scan_secrets.py` reads those names from; a miss lets the scan pass a key file.
- `.agents/plugins/marketplace.json`: silent: the Codex marketplace: which plugins Codex installs, and from where; a miss leaves Codex users without a plugin, the guards among them.
- `.github/workflows/*`: gate: CI, the required check on three systems that `merge_pr.py` waits for; a workflow that runs nothing turns green, and the automatic merge rests on it.
- `tests/run_all.py`: gate: the runner of `fast` and `full`, the command CI runs with `--require-all`; a runner that passes without running its files turns every check green, the gates' own included.
- `tests/repo_checks.py`: loss: the repository-wide scan for personal data and absolute home paths, a property of every path, listed by the check that holds it because a pattern for every path would put every change under `full`; it also holds the three versions in step and the copies equal; a miss publishes an e-mail address or a home path with the next push, which cannot be taken back.
- `.gitattributes`: stop: `* text=auto eol=lf`, which keeps the shell scripts LF in the clone `install.ps1` makes on Windows, where Git checks out CRLF by default; a miss makes the hooks' `run-python.sh` and `run-guard.sh` exit 2 on a syntax error, so every guarded tool call is blocked for every Windows user, and makes `templates/pre-push` exit 2 in a repository that copied it from that clone (the installer does not install it), so every push from there is refused.
- `plugins/core/scripts/verify.py`: gate: the instrument of the verification gate: every agent runs `fast` or `full` through it before a push, and its record is where the report #159 adds reads what each stage caught, the measurement the choice of the gates to enforce rests on (#162); a miss records a failing check as passed, or the wrong time, and the gates are chosen on false numbers, which a revert of the code does not undo.
- `plugins/core/scripts/verify_report.py`: gate: the report on how the checks perform, from which the maintainer chooses the gates to enforce (#162); it counts the reverts, findings rounds and `Verified:` kinds of the landings on `main` and the seconds of `verify.py`'s record; a miss reports false counts, which nothing else shows, and the gates are chosen on false numbers, which a revert of the code does not undo.
- `tests/check_triggers.json`: gate: the map `fast` selects the test files by, which `merge_pr.py` also reads to judge a removed check under `removed checks`; a miss leaves out the test a change needs while `fast` and `verify.py`'s record show a pass, and lets the removal of a check on a critical path merge as if its trigger were not critical.
- `plugins/core/scripts/new_worktree.py`: daily: makes every task worktree a chat starts in, from the landing branch, with its tracked files cloned from the primary checkout; a miss starts every chat on the wrong base or with a file whose bytes are not the base's, and nothing shows it until the work built on it is reviewed or lands.
- `plugins/issue-chats/scripts/overview_state.py`: daily: the overview chat's state and claim, read from the standing issue's newest comments in place of its thread; a miss prints an older state or another claim as the newest, and the overview steers every chat by it.
- `plugins/issue-chats/scripts/handover_note.py`: loss: the hand-over note the archive guard reads, which lets a chat whose commits are not on GitHub be archived once its successor works on in the same worktree; a wrong note lets the guard pass the archive of a chat whose work is only on this machine.
- `tools/remove_reaching_rules.py`: loss: removes rules from the ask and deny lists of the user's own `~/.claude/settings.json`; a miss removes a rule that is not one of the reaching ones, and the user's sessions run without that protection while nothing shows it.
- `tools/sync_copies.py`: silent: the one list of the deliberate copies (`landing.py`, `work_proof.py`, the secret file names among them) and the check `tests/repo_checks.py` runs on them; a miss lets a copy drift from its owner, so a plugin installed on its own runs the old rules while every test passes.
- `docs/install.md`: silent: the installing agent's guide: the steps and the decisions it asks the person before it runs the installer; a wrong step installs a setup the person did not choose (no guards, a personal overlay on a work machine), and nothing shows it afterwards.

## What to read for which work

| Work on | Read |
|---|---|
| the always-loaded rules | `rules/core.md`, `AGENTS.md` §Rule budget |
| a skill | its `SKILL.md`, `plugins/core/skills/repo-docs/skill-standard.md`, `tests/skills_format.py` |
| the installer | `tools/installer.py` (its docstring owns the behaviour), `tests/installer.py`, `tools/remove_reaching_rules.py` (removes the user's own rules that reach into a commit, #33; `tests/remove_reaching_rules.py`), `docs/install.md` (the installing agent's guide, kept true to the docstring) |
| the documents for users | `README.md` (the entry), `docs/guide.md` (for colleagues: what it does, what to ask for), `docs/install.md` (for the installing agent) |
| the guards | `plugins/guards/scripts/*.py` headers, `plugins/guards/policy/*.rules`, `tests/git_guard.py`, `tests/claude_git_rules.py` (the Claude permission rules and the git guard's `--claude` mode together, against the rules before #33), `tests/delete_guard.py` (cases in `tests/delete_guard_cases.py`; `tests/delete_guard_differential.py` checks it never asks less than before issue 4), `tests/personal_data_guard.py`, `tests/sandbox_network_guard.py` (with `--guards sandbox` in `tools/installer.py`), `tests/merge_guard.py`, `tests/claude_permissions.py`, `tests/codex_policy.py` (part 3: the opt-in `gcloud.rules`) |
| automatic merging and the unasked push | `plugins/core/scripts/merge_pr.py`, `push_branch.py` and `review_verdict.py` headers, `plugins/core/skills/ship-change/SKILL.md` steps 6 to 8, `plugins/core/skills/review-change/SKILL.md`, `DESIGN_DECISIONS.md`, `tests/merge_pr.py`, `tests/push_branch.py`, `tests/review_verdict.py` |
| verification | §Verification above, `tests/run_all.py` header and `tests/check_triggers.json` (the selection of `fast`), `plugins/core/skills/verify/` (`SKILL.md`, `writing-the-section.md`), `plugins/core/scripts/verify.py`, `verified_line.py` and `verify_report.py` headers, `plugins/core/skills/review-change/verified-line.md`, `tests/verify.py`, `tests/verify_report.py`, `tests/review_verdict.py` (the `Verified:` line's cases), `docs/proposals/verification-gate.md` |
| landing modes | `plugins/core/scripts/landing.py`, `promote_main.py`, `landing_comment.py` and `push_landing.py` headers, `plugins/core/skills/ship-change/` (`SKILL.md`, `local-main.md`), `tests/landing.py`, `tests/promote_main.py`, `tests/push_landing.py` |
| worktrees and cleanup | `plugins/core/scripts/*.py` headers, `plugins/core/skills/cleanup-merged/SKILL.md`, `tests/worktree_tools.py`, `tests/new_worktree.py` |
| merging the landing branch in the sandbox | `plugins/core/scripts/merge_landing.py` header, `frozen_unexplained` in `plugins/core/scripts/work_proof.py`, `plugins/core/skills/ship-change/SKILL.md` step 2, `DESIGN_DECISIONS.md`, `tests/merge_landing.py`, `plugins/guards/scripts/pre_tool_merge_guard.py` header, `tests/merge_guard.py` |
| the security scanners | `plugins/security/scripts/*.py` headers, `plugins/security/skills/review-security/sources.md`, `tests/scan_secrets.py`, `tests/audit_dependencies.py` |
| the pre-push hook | `templates/pre-push` header, `plugins/core/scripts/push_paths.py`, the push check in `plugins/guards/scripts/pre_tool_personal_data.py`, `tests/pre_push_checks.py`, its older refusals in `tests/worktree_tools.py` (`PrePushTests`) |
| issue chats | `plugins/issue-chats/skills/issue-handover/method.md`, `plugins/issue-chats/scripts/*.py` headers, `tests/overview_state.py`, `tests/start_issue_chat.py`, `tests/chat_archivable.py`, `tests/archive_guard.py` |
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
| merge on the user's word | `plugins/core/scripts/gh_read.py` |

`main` is protected on GitHub by the ruleset "main: pull request and CI on three platforms"
(id 26891172, active since 2026-11-09, read 2026-11-30 with
`gh api repos/{owner}/{repo}/rulesets/26891172`): no deletion and no force push;
every change through a pull request (no approvals required, merge commits only); the checks
`test (ubuntu-latest)`, `test (macos-latest)` and `test (windows-latest)` required (not strict).
No bypass actors (Igor, 2026-11-30, `DESIGN_DECISIONS.md`): a stuck runner is rerun, and in an
emergency Igor switches the ruleset off on GitHub. Beside it, on the client: `templates/pre-push`
where it is installed, and `merge_pr.py`'s conditions for the automatic merge.

## Issue chats settings

The method: the `issue-handover` skill's method file (agentic-github-flow-issue-chats plugin). This
section switches on its standing permission in this repository: picking and claiming the next ready
issue, starting its chat, and archiving chats that pass the worktree check. Pushes, merges and
ready-marking follow the `ship-change` skill: the user's word, unless a standing grant or the
`automatic merge` or `automatic push` row of §Landing settings says otherwise. Switched on by
Igor, 2026-11-11: "zet de knop aan" (#51).

| Setting | Value |
|---|---|
| model and effort | `claude-opus-5-6`, `high` |
| ready label | `agent-ready` |
| area labels | none |
| spread over areas | `no` |
| sidebar section | `agentic-github-flow` |

## Standing permissions

None beyond §Issue chats settings.
