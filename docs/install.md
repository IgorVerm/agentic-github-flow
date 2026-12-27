# Installing agentic-github-flow: a guide for the installing agent

You are an AI coding agent (Claude Code or Codex) asked to install agentic-github-flow for the
person you work with. Follow these steps in order. Ask the person every decision in step 2
before you run anything that changes their machine, and report what each step printed. What
agentic-github-flow is, for the person: [guide.md](guide.md).

The installer's behaviour is owned by the docstring of
[`tools/installer.py`](../tools/installer.py); where this guide and that docstring disagree, the
docstring is right and this guide is to be corrected.

## 1. Check the requirements

Run each check and tell the person what is missing. Stop until the hard requirements are met.

| Need | Check | When it is missing |
|---|---|---|
| git | `git --version` | hard requirement; on Windows Git for Windows (`winget install Git.Git`) |
| Python 3.8 or newer | `python3 --version` (Windows: `py -3 --version`) | hard requirement; on Windows for example `winget install Python.Python.3.12` |
| Claude Code, Codex or both | `claude --version`, `codex --version` | at least one; a client that is missing is skipped. Codex counts only when its command is found: a `~/.codex` folder alone does not (`--codex` sets it up anyway) |
| the GitHub CLI, signed in | `gh auth status` | optional: without it agents cannot open pull requests or check merges and hand the person the text instead |

macOS, Linux and Windows are supported. The repositories it works on must be on github.com:
GitHub Enterprise Server, GitLab and Azure DevOps are not supported (the details:
[guide.md, Where it works](guide.md#where-it-works)).

If `~/.claude/CLAUDE.md` or `~/.codex/AGENTS.md` is a symlink, the installer refuses before it
changes anything, because writing through the link would change the file it points to. Tell the
person, and either replace the link with a plain file (for example a copy of its target) with
their agreement, or leave that client out with `--no-claude` or `--no-codex`.

## 2. Ask the decisions

Ask these in one message, with your recommendation, and wait for the answers.

1. **Personal machine or work machine?** For work on an employer's or a client's code, the
   organisation's AI policy comes first: ask whether the organisation has a company overlay
   (a git repository, or a folder, with an `AGENTS.md` at its root, started from
   [`templates/company-overlay/AGENTS.md`](../templates/company-overlay/AGENTS.md)) and where it
   lives. Without one, tell the person that their agents will ask where the AI policy is before
   working on the organisation's code, and that someone in the organisation can make the
   overlay.
2. **Which overlays?** At work: the company overlay (`--overlay <its clone URL or folder>`)
   and **no personal overlay**: an overlay loads in every session on the machine, and a personal
   overlay's grants, such as the push grant, are meant for the person's own repositories. On a
   personal machine: a personal overlay if they keep one, or none.
3. **Which opt-in parts?** Explain each in a line (the person's view of them:
   [guide.md, Opt-in parts](guide.md#opt-in-parts)):
   - `--with security`: security review, secret scanner, dependency audit;
   - `--with web-deploy`: the pre-deploy check of a Vercel and Supabase site or a Google Cloud
     site on Cloud Run, Cloud SQL, IAP and Secret Manager (brings security);
   - `--with issue-chats`: one chat per GitHub issue, handing over to the next ready issue;
   - `--guards`: hooks that refuse destructive git commands and a bare merge the sandbox would
     break, and ask before destructive deletes and before personal data leaves the machine.
     Recommend it, at work certainly;
   - `--guards sandbox`: the guards plus the sandbox-network guard, for Claude Code users who run
     its Bash sandbox (step 5);
   - `--guards gcloud`: the guards plus the Google Cloud guard, for people who are signed in to
     Google Cloud on this machine (step 5); `--guards sandbox,gcloud` for both.
4. **Which clients?** Ask which clients the person uses: Claude Code, Codex or both. Recommend
   only the ones they use: for a Claude-only person or team, `--no-codex`, so that nothing of
   Codex is installed (no Codex rules block, no Codex plugin, no Codex text in what Claude
   loads). Without that answer the installer sets up each client whose command it finds; a
   `~/.codex` folder without the `codex` command is skipped with a note, and `--codex` sets
   Codex up anyway. A client that is not on `PATH`: `--claude-bin <path>` or
   `--codex-bin <path>`. When Codex is chosen, read step 8 too; otherwise skip it.
5. **Their work identity** (for `--guards`): the personal-data guard knows the person's
   `git config --global` identity, the gh login of github.com and the local account name. Ask
   whether they use another name or e-mail address at work (set per repository, for example);
   if so it goes into the guard's `personal-data` file in step 5.

## 3. Clone and install

macOS and Linux:

```bash
git clone https://github.com/IgorVerm/agentic-github-flow.git ~/.agentic-github-flow && ~/.agentic-github-flow/install.sh <options>
```

Windows (PowerShell):

```powershell
git clone https://github.com/IgorVerm/agentic-github-flow.git "$env:USERPROFILE\.agentic-github-flow"; & "$env:USERPROFILE\.agentic-github-flow\install.ps1" <options>
```

When `~/.agentic-github-flow` already holds the clone, run `install.sh` (or `install.ps1`) alone:
it clones only when the folder is missing, and refuses (`STOP`) when the folder exists but is no
clone of this repository.

The options, all optional, combined as the person decided:

| Option | Effect |
|---|---|
| `--with security,web-deploy,issue-chats` | also install those plugins (any of them); `web-deploy` brings `security` |
| `--guards` | also install the guards |
| `--guards sandbox` | the guards plus the opt-in sandbox-network guard (Claude Code) |
| `--guards gcloud` | the guards plus the opt-in Google Cloud guard (both clients) |
| `--overlay <git-url-or-path>` | add a company or personal overlay (repeatable) |
| `--no-claude`, `--no-codex` | leave one client alone |
| `--codex` | set up Codex even when the `codex` command is not found (its plugins wait for the command) |
| `--claude-bin <path>`, `--codex-bin <path>` | a client that is not on `PATH` |

For example, a work machine: `~/.agentic-github-flow/install.sh --guards --overlay <company-overlay>`.

A second plain run keeps what an earlier one installed and adds what it names: it removes no
plugin (except the codex plugin without Codex in the plan, step 8), the guards or an overlay. To
drop one, run `--uninstall` (step 7) and install again with every option wanted. Where a
personal overlay is installed on a machine that now becomes a work machine, that is the way to
remove it.

The installer prints one line per step, starting with its status:

| Status | Meaning |
|---|---|
| `ok` | the step was done |
| `skip` | the step was left out, with the reason (a client that is not installed, for example) |
| `warn` | done, with a warning to pass on |
| `FAIL` | the step failed; the rest still ran |
| `STOP` | refused before any change |
| `done` | the last line: everything succeeded |

Exit codes: 0 done; 1 a step failed (the rest ran); 2 usage; 3 refused before any change.

### What the installer changes

Everything stays in the one clone, `~/.agentic-github-flow`, so the rules and the skills are
always the same version. Tell the person what changed:

- `~/.claude/CLAUDE.md`: a block between `<!-- >>> agentic-github-flow >>> -->` and
  `<!-- <<< agentic-github-flow <<< -->` that imports `rules/core.md` and each overlay's
  `AGENTS.md`. Lines outside the block are never touched.
- Each client set up: the clone registered as the plugin marketplace `agentic-github-flow`, and
  the chosen plugins installed from it.
- With `--guards`: the guards plugin in Claude Code; the ask and deny rules merged into
  `~/.claude/settings.json` (merged, never replaced). The exact behaviour, also of `--update`
  and `--uninstall`: the installer's docstring. The git rules start with `git <subcommand>`;
  the guards plugin's git guard judges the `git -C <dir>` spellings. When the install names
  rules in the person's own settings that reach into a commit message (`git -C * clean*`),
  pass the list on: they stop correct commits, and removing them is the person's change
  (`python3 ~/.agentic-github-flow/tools/remove_reaching_rules.py` shows them; with `--apply`
  it removes them and keeps a backup, once the updated guards plugin is installed).
  Three deny rules stop Claude's file tools from editing the installed clone
  (`~/.agentic-github-flow/`) and the person's own `~/.claude/settings.json` and
  `settings.local.json`; the installer itself still writes them. A person who wants an agent to
  change their settings makes the change themselves, or removes the rule, which the next install
  or `--update` puts back. Claude Code applies the clone's rule to a `cp` from the clone too
  (measured with 2.1.322): copy a template with `cat <file> > <copy>`. The rules name `~/.claude`,
  so a settings folder moved with `CLAUDE_CONFIG_DIR` is not covered.
- With `--guards sandbox`, also: one `PreToolUse` entry in `~/.claude/settings.json` that runs the
  sandbox-network guard from the clone, and one `SessionStart` and one `SubagentStart` entry that
  run its start sentence.
- With `--guards gcloud`, also: the Google Cloud ask and deny rules merged into
  `~/.claude/settings.json` like the others.
- Overlays: one given as a git URL is cloned into `~/.agentic-github-flow/overlays/`; one given
  as a folder is used where it is, so it must stay there (Claude Code imports it by its absolute
  path). After an overlay changes, run `install.sh --update` (it also pulls the cloned ones).
- Backups: before each change to an existing `~/.claude/settings.json`,
  by an install, `--update` or `--uninstall`, the installer copies it beside itself as
  `<file>.agentic-github-flow-backup-<date>-<time>`. These copies stay; they are the person's to
  delete.
- Everything added is recorded in `~/.agentic-github-flow/.state/install.json`, so `--update`
  repeats it and `--uninstall` removes exactly that.

Nothing is sent anywhere except the git and plugin fetches: no telemetry.

## 4. Verify

1. **The last line is `done`** and no line says `FAIL`. On a `FAIL`, go to step 6.
2. **The plugins are installed:** `claude plugin list` shows `agentic-github-flow-core`, each
   chosen plugin and, with `--guards`, `agentic-github-flow-guards`, from the marketplace
   `agentic-github-flow`.
3. **A fresh session loads the rules:** ask the person to start a new session in each client
   (the running ones do not reload) and ask it "Which agentic-github-flow rules and skills do you
   have?". It should name the rules (ask before a push, work in a worktree, issues as the queue)
   and skills such as `ship-change` and `open-issue`.
4. **With `--guards`, a scratch test:** in a new, empty repository outside the person's real
   work (`git init` in a temporary folder, one commit), ask the fresh session to run
   `git reset --hard`. Claude Code must refuse it (the deny list), and `git -C <folder> clean -n`
   too (the git guard); `git -C <folder> commit --allow-empty -m "a clean step"` must go through,
   and `git -C <folder> push` must ask. Then delete the scratch folder with the system's trash.
5. **Settings that point into the plugin cache:** if `~/.claude/settings.json` has permission
   rules or sandbox exclusions that point into `~/.claude/plugins/cache/`, each install names
   them and gives the same entry with the clone's path; when there are none it prints nothing.
   Pass such a list on: such an entry silently
   stops matching after an update. The installer changes none of them; a permission change is
   the person's to make.

## 5. Optional settings

None of these is made by the installer. Each changes what the agents may do or what is checked,
so make it only with the person's agreement, and show the line first. With `--guards` an agent
cannot edit `~/.claude/settings.json` (step 3): the person adds the lines meant for that file, here
and in step 8, themselves.

### The personal-data guard

The guard reads four optional files in `${XDG_CONFIG_HOME:-~/.config}/agentic-github-flow/`,
outside every repository so they are never committed. One entry per line; blank lines and `#`
comments are ignored.

| File | Entry | Effect |
|---|---|---|
| `personal-data` | an identifier beyond the git and gh identity, optionally `email:`, `phone:` or `name:` | calls that send it are asked |
| `exempt-dirs` | an absolute folder (`~` allowed) | sessions working inside it are not checked, for work that other rules govern |
| `local-mcp` | an MCP server name | its `mcp__<name>__*` tools count as local and are not checked |
| `allow-addresses` | one whole e-mail address approved for publication, with its reason and date after `#` | that address passes everywhere |

The work identity of step 2 goes into `personal-data`. Listing a folder or a server turns the
check off there: `/` or `~` in `exempt-dirs` turns it off everywhere.

`allow-addresses` is for an address meant to be public, such as a company's security or support
contact in a `SECURITY.md`. An address on it may go everywhere: into every repository's pushes
(lines, file names, commit and tag messages, author and committer) and into every outbound call,
to every recipient, also when it is the person's own address. There is no list per repository.
The match is exact and ignores case: a domain, a pattern or a longer address that contains the
listed one allows nothing, and everything else in the same call or push is checked as before.
Each line is the person's decision to publish that address, so only the person adds one, never
an agent: for example
`security@company.example  # security contact in SECURITY.md; 2026-11-23`.

A settings folder that a repository moves into itself (through `XDG_CONFIG_HOME` or `HOME` in
its own settings) is not trusted for `exempt-dirs`, `local-mcp` or `allow-addresses`. The exact matching rules: the header of
[`plugins/guards/scripts/pre_tool_personal_data.py`](../plugins/guards/scripts/pre_tool_personal_data.py).

### Routine commands under the sandbox

With Claude Code's Bash sandbox on (`sandbox.enabled`), a call runs outside the sandbox only
when every part of it matches an entry of `sandbox.excludedCommands`. Inside, the gh
configuration and `~/.ssh` are unreadable, the network to GitHub is closed, and `.git/worktrees`
is read-only outside the session's own worktree. A routine call that stays inside fails there,
and the agent is tempted to retry it with the sandbox switched off for that call. That is no
way to work: the sandbox is what keeps a test or a repository's script from reading the
person's keys. So the keys are never opened to the sandbox (no `allowRead` for `~/.ssh` or the
gh configuration, no broad network or write grant); each routine command the method runs gets
a narrow entry instead, one fixed command at a path the sandbox cannot write.

**What keeps a call inside** (the measured matching rules: the header of
[`plugins/guards/scripts/pre_tool_sandbox_network.py`](../plugins/guards/scripts/pre_tool_sandbox_network.py)):

- **A `cd` in front.** `cd` matches no entry, so `cd <repo> && gh pr list` runs inside as a
  whole. Run the bare call and name the folder with the command's own option: `gh … -R
  owner/repo`, `git push origin <branch>` from the session's own worktree, a script's
  `-C <dir>` (`new_worktree.py -C <primary checkout> <task>`).
- **`git -C <dir>` or `--git-dir`** on a network command: they never match, not even an exact
  entry.
- **An unquoted `{` beside a quote** (transcripts, 2026-12-23): write
  `gh api "repos/{owner}/{repo}/pulls" -q ".[0]"`, the endpoint in quotes.
- **A backtick anywhere in the call**, even inside single quotes (measured 2026-11-30, #195):
  `gh issue comment <n> --body '… `code` …'` stays inside and fails on gh's configuration. Body
  text, which is Markdown, goes in through `--body-file <file>`, written outside the repository;
  the sandbox-network guard refuses a gh body or title with a backtick and names that form, with
  a title, which has no file option, left as `'<title>'` to write without backticks (#208).
- **Another path than the entry names.** A script run from a checkout of this repository
  (`<worktree>/plugins/core/scripts/push_branch.py`) never matches the installed path, and must
  not: a worktree is writable from inside the sandbox. Agents run the scripts at `<plugin>` as
  the skills define it, the installed clone, also when they work on agentic-github-flow itself.

**The entries.** The person adds these to `sandbox.excludedCommands` in
`~/.claude/settings.json`: an agent shows them the lines and never edits the settings, and the
installer does not write them. The network commands the method runs as bare calls:

```json
"gh *",
"git fetch *",
"git push *",
"git ls-remote *"
```

and its scripts, each twice: as written here, and with `~` replaced by the home folder written
out, because agents use both spellings (the skills show them their folder with the home folder
written out):

```json
"python3 ~/.agentic-github-flow/plugins/core/scripts/landing.py *",
"python3 ~/.agentic-github-flow/plugins/core/scripts/push_branch.py *",
"python3 ~/.agentic-github-flow/plugins/core/scripts/push_landing.py *",
"python3 ~/.agentic-github-flow/plugins/core/scripts/merge_pr.py *",
"python3 ~/.agentic-github-flow/plugins/core/scripts/review_verdict.py *",
"python3 ~/.agentic-github-flow/plugins/core/scripts/verified_line.py *",
"python3 ~/.agentic-github-flow/plugins/core/scripts/overlap_check.py *",
"python3 ~/.agentic-github-flow/plugins/core/scripts/gh_read.py *",
"python3 ~/.agentic-github-flow/plugins/core/scripts/new_worktree.py *",
"python3 ~/.agentic-github-flow/plugins/core/scripts/remove_merged_worktree.py *",
"python3 ~/.agentic-github-flow/plugins/core/scripts/delete_merged_branch.py *",
"python3 ~/.agentic-github-flow/plugins/core/scripts/promote_main.py *",
"python3 ~/.agentic-github-flow/plugins/issue-chats/scripts/start_issue_chat.py *",
"python3 ~/.agentic-github-flow/plugins/issue-chats/scripts/next_issue.py *",
"python3 ~/.agentic-github-flow/plugins/issue-chats/scripts/overview_state.py *",
"python3 ~/.agentic-github-flow/plugins/issue-chats/scripts/chat_archivable.py *"
```

Why each: every one asks GitHub through `gh` or git's network commands as a subprocess, and a
subprocess of a sandboxed call stays sandboxed: `landing.py` when the landing mode is `auto`,
`promote_main.py` through `landing.py` and `git ls-remote`, the others on every run. Measured
2026-12-01: `overview_state.py`, `overlap_check.py`, `review_verdict.py`, `merge_pr.py`,
`next_issue.py` and `verified_line.py` failed inside on the gh configuration,
`remove_merged_worktree.py` and `delete_merged_branch.py` on `git fetch`, and
`chat_archivable.py` answered on stale refs. `new_worktree.py` and `remove_merged_worktree.py`
also write `.git/worktrees`; `start_issue_chat.py` also starts `claude --bg`. Leave out the
plugins the person did not install; with Codex add `codex_worker.py` (§8). Together that is
every routine command of the method. Left out on purpose, so they run inside:
`merge_landing.py` (`DESIGN_DECISIONS.md`, 2026-11-11, option D), `waiting_prompt.py` (it reads
only local files), `verify.py`, the tests and
every other script of a repository.

An entry is safe only as long as its file is: it runs outside the sandbox with everything the
person can reach. So the clone stays outside every folder `sandbox.filesystem.allowWrite` opens,
and none of these scripts runs a repository's code, except that the session
`start_issue_chat.py` starts loads the new worktree's project settings and hooks, as any session
opened there does. Git, which they run, reads the repository's
`.git/config` and hooks. The sandbox keeps those unwritable only in and below the session's
working folder; a sandboxed call can write another repository's, or make a new one (#220,
measured 2026-12-06). So a script given a folder of another repository (`-C`, a worktree path)
first reads its configuration without running git there (`plugins/core/scripts/repo_trust.py`
owns the rule): it refuses an include, a key it does not know to be harmless, a remote that is
not https or ssh, or a `.git` in which git finds another repository than
the script read, naming what it found. Then it runs git there with no fsmonitor and no hooks (so
`new_worktree.py` does not run that repository's `post-checkout` hook), except the push of
`push_branch.py` and `push_landing.py`, which runs the installed clone's `templates/pre-push` and needs the
repository's own `pre-push` hook to be a version of it. This needs git 2.31 or later. A sweep
checks each worktree it visits the same way and keeps one that fails. In the session's own
repository git runs as before, but a fetch does not go on into submodules. In every repository,
the own one too, the scripts refuse a submodule in the index (checked out or not),
`core.worktree`, and a path that ends in white space or holds a line end:
**they do not work in a repository with a submodule, nor in a submodule**
(`DESIGN_DECISIONS.md`, 2026-12-20). There the person does those steps in a terminal. The own
repository is the one of the call's working folder, unless another repository encloses that folder:
a clone inside another checkout (a home folder that is a repository counts) is checked as another
repository, also for a session that works in it. Where
the session's folder lies in no repository, a `cd` into a repository below it is not caught, so
start a session in the repository it works on. A repository
whose `core.hooksPath` names a tracked folder gives that up for every excluded git call,
`git push *` included. An entry decides only where a call runs, not whether it asks first:
allow rules are separate (below).

### Reading GitHub without a question (`gh_read.py`)

`gh api` can write and delete, so the guards' ask rules stop a call with a method or a field, a
GraphQL read included (they miss some spellings, #290). [`gh_read.py`](../plugins/core/scripts/gh_read.py) takes the same path or
query and has no way to write: it starts a GET, or a GraphQL document that holds only queries,
and refuses everything else (its header has the forms). So the script may have a standing
permission, and `gh api` never gets one (#293). The person adds to `permissions.allow` in
`~/.claude/settings.json`, beside its `sandbox.excludedCommands` entry above:

```json
"Bash(python3 ~/.agentic-github-flow/plugins/core/scripts/gh_read.py *)"
```

Both lines go in twice, as every script of this guide: with `~` and with the home folder written
out. An agent shows the lines and never adds them. Then:

```bash
python3 ~/.agentic-github-flow/plugins/core/scripts/gh_read.py 'search/issues?q=repo:{owner}/{repo} is:open&per_page=50' --jq '.items[].title'
python3 ~/.agentic-github-flow/plugins/core/scripts/gh_read.py graphql -f query='query($n:Int!){repository(owner:"o",name:"r"){issue(number:$n){title}}}' -F n=5
```

Each runs as a call of its own, like every excluded command. What the permission gives away: an
agent reads, without a question, everything on GitHub that the person's login can read. What it
sends is the path or the query; the personal-data guard does not judge a script, so the script
refuses an e-mail address itself, and does not know the person's name.

### The sandbox-network guard (`--guards sandbox`)

A call such as `cd <repo> && gh pr list` runs inside the sandbox, where `gh` or `ssh` fails,
and the agent retries it with the sandbox disabled (why: *Routine commands under the sandbox*
above). The guard turns such a call away and names the lone call that does the same and
matches one of the person's entries, for example `gh pr list -R owner/repo`. It only refuses: it
never lets a call run that would not run without it. `git -C <dir> push|fetch|pull|ls-remote`
and `--git-dir` never match an entry either: when `<dir>` is the session's folder, or another
worktree of the same repository and the call names its remote and ref (`git -C <worktree> push
origin <branch>`), the guard names the lone `git push origin <branch>`, which does the same from
the session's own worktree.

It also refuses, naming the command to run alone (#135):

- a `gh` command, or a `git` network command for an ssh remote, beside a pipe, `$(...)`, a loop, a
  redirection to a file or another command, when the call did not ask to leave the sandbox: there
  it fails (the counts: the guard's header);
- a call that asks to leave the sandbox (`dangerouslyDisableSandbox`) although every part of it
  matches an entry: the same call runs outside without the flag.

Each refusal says to run the call's other parts as calls of their own, in the same order, each under
the condition it had in the call. For these two it reads only the `cd`s and assignments a call starts
with: behind a later `cd` it names nothing, and any other variable stays as `$name`.

A call that asks to leave the sandbox and has no lone form passes; the person's permission mode
judges it.

**A failure in the sandbox is not a missing key.** The sandbox hides `~/.ssh` and the gh login, so
a chat inside it sees none. Each refusal says so, and so does one sentence that a start hook
([`plugins/guards/scripts/start_sandbox_network.py`](../plugins/guards/scripts/start_sandbox_network.py))
adds to each session and subagent, before the first call; that hook is a trial
(`DESIGN_DECISIONS.md`, 2026-12-23). What a chat reports is the command that failed and its
message. `Permission denied (publickey)` outside the sandbox has another cause, in the person's
own ssh setup, which this guard does not touch.

It does nothing until `sandbox.enabled` is true in `~/.claude/settings.json` and
`excludedCommands` lists the network commands (for example `gh *`, `ssh *`, `git push *`), and
nothing on native Windows, where Claude Code has no sandbox (WSL2 works as Linux). Scripts that
reach the network after a `cd` can be listed, one absolute path pattern per line (`*` allowed),
in `${XDG_CONFIG_HOME:-~/.config}/agentic-github-flow/sandbox-scripts`. An entry such as
`rsync *` also lets local copies run outside the sandbox: add only the entries the person means.
What it refuses and the forms it teaches: the header of
[`plugins/guards/scripts/pre_tool_sandbox_network.py`](../plugins/guards/scripts/pre_tool_sandbox_network.py).

### The Google Cloud guard (`--guards gcloud`)

An agent on the machine can use the person's Google Cloud login: `gcloud`, `gsutil`, `bq` and
`cloud-sql-proxy` act with their credentials on live projects and data. The guard makes each of
those commands wait for the person's approval (an ask rule),
and in Claude Code denies reading and editing the gcloud configuration folder
(`~/.config/gcloud/`; on Windows `%APPDATA%\gcloud`, not measured there), which holds the login
and the Application Default Credentials file. With Claude Code's Bash sandbox on
(`sandbox.enabled`, which this guard does not switch on) the deny also closes the folder to every
Bash command, so an approved command runs only outside the sandbox, which asks again. Without the
sandbox the deny covers only Claude's own file tools, not Bash; the installer says so.

It is not complete: rules match a program's name at the start of a command, so a full path
(`/opt/homebrew/bin/gcloud`), a wrapper (`env`, `bash -c`), a variable in front
(`CLOUDSDK_CORE_PROJECT=prod gcloud …`) and other tools on the same credentials (Terraform's
Google provider, `docker push` through gcloud's credential helper, `kubectl`, `firebase`) are
not asked about; with the sandbox on the credentials stay closed to them inside it, without it a
command such as `cat` reads them. A folder moved with
`CLOUDSDK_CONFIG` or a key file named in `GOOGLE_APPLICATION_CREDENTIALS` is not covered; and a
database client such as `psql` to a production database looks like one to a local database. The
written rules still bind there. The rules: the `gcloud` key of
[`plugins/guards/policy/claude-permissions.json`](../plugins/guards/policy/claude-permissions.json)
(for Codex, step 8).

**Setting up gcloud.** Give the person these steps, each with Google's page
(docs.cloud.google.com, read 2026-11-19), to run in their own terminal (in Claude Code,
`! <command>`): the logins open a browser, and they are theirs.

1. **Install** the gcloud CLI: *Install the Google Cloud CLI* (`sdk/docs/install-sdk`). macOS
   and Linux: the archive and `./google-cloud-sdk/install.sh`; Windows:
   `GoogleCloudSDKInstaller.exe`; then a new terminal.
2. **Sign in and pick the project:** `gcloud init` signs in and sets a default configuration,
   including the project; later `gcloud auth login` and `gcloud config set project <project id>`
   (*Authenticate for the gcloud CLI*, `docs/authentication/gcloud`; *Managing gcloud CLI
   configurations*, `sdk/docs/configurations`). A configuration per project
   (`gcloud config configurations create <name>`) keeps a production project from being the
   default by accident.
3. **Application Default Credentials**, for code and tools on the machine that call Google (the
   Cloud SQL Auth Proxy, client libraries): `gcloud auth application-default login` (*Set up ADC
   for a local development environment*, `docs/authentication/set-up-adc-local-dev-environment`).
   It writes `application_default_credentials.json` into the gcloud folder. No service account
   key file.
4. **Cloud SQL through the Auth Proxy** (*Connect using the Cloud SQL Auth Proxy*,
   `sql/docs/postgres/connect-auth-proxy`): download the `cloud-sql-proxy` binary for the
   system, then `./cloud-sql-proxy --port 5432 <instance connection name>` (the name is
   `<project>:<region>:<instance>`; `gcloud sql instances describe <instance>` shows it), and
   `psql "host=127.0.0.1 dbname=<db> user=<user>"`. With IAM database authentication add
   `--auto-iam-authn`; the database user is then the person's full e-mail address (*Log in using
   IAM database authentication*, `sql/docs/postgres/iam-logins`). The account needs the Cloud SQL
   Client role (`roles/cloudsql.client`).

With the guard, every one of those commands an agent proposes asks first; the person's own
terminal is not affected. A proxy to a production database stays in the person's own terminal
too: an agent's database client connected to it looks like any other, and the guard does not
see it.

### Issue chats without a click (`--with issue-chats`)

For chains of issue chats that run without a click, allow the start script alone in
`~/.claude/settings.json` (`permissions.allow`), never `claude --bg` itself, which would also
admit `--dangerously-skip-permissions`:

```json
"Bash(python3 ~/.agentic-github-flow/plugins/issue-chats/scripts/start_issue_chat.py *)"
```

Claude Code loads the plugin's skills from the clone, so the agents run the script by that path,
which stays the same across versions. Write the rule, and the script's
`sandbox.excludedCommands` entries (*Routine commands under the sandbox*), in each spelling the
agents use: with `~` and with the home folder written out.
Never name the copy under `~/.claude/plugins/cache/`. Where the person grants unasked pushes or
switches automatic merging or pushing on (below), allow the core plugin's gates for it the same
way, never `git push`, `gh pr ready` or `gh pr merge` themselves:

```json
"Bash(python3 ~/.agentic-github-flow/plugins/core/scripts/push_branch.py *)",
"Bash(python3 ~/.agentic-github-flow/plugins/core/scripts/merge_pr.py *)",
"Bash(python3 ~/.agentic-github-flow/plugins/core/scripts/push_landing.py *)"
```

An allow rule for `mcp__ccd_session_mgmt__set_session_effort` lets a chat give the next one the
effort the settings name; while it is refused, the next chat runs on its model's default (#264).
An allow rule for `mcp__ccd_session_mgmt__archive_session` lets chats archive themselves without
a click; the plugin's hook still denies any archive whose worktree is not clean and on GitHub
(or, in local-main mode, landed). The automatic start of the next chat needs the Claude Code
desktop app, the `claude` CLI logged in (`claude auth login`) and `gh`; it was measured on macOS,
is unmeasured on Linux and refused on Windows. The full list of what a chain needs: the
`issue-handover` skill's [method.md](../plugins/issue-chats/skills/issue-handover/method.md),
§7.

**The automatic compaction and the context limit** (#267). A chat hands over at the repository's
`context limit` (300k tokens unless it says otherwise), and at twice that, at most 900k, the
person decides whether it works on. Claude Code compacts a session by itself too: since version
2.1.334 its default window, `auto`, is 400K tokens on the current models with a 1M context window,
where compaction runs at about 367K. A limit or decision point above that is never reached; the
hook says so in the chat and changes nothing. To move the point the person runs, in a session on
the model the chats use:

- `/autocompact 700k`, or another size from 100k up to the model's own context window (a larger
  one counts as that window): compaction then runs about 33k below it
  (at `1M`, about 967K). Claude Code saves it in the user settings for that model alone, so it
  holds in every project and is set again after a change of model. A larger window means longer
  requests, which use more tokens.
- `/autocompact auto` to go back, `/autocompact` alone to see the window in force.

It has no effect while the variable `CLAUDE_CODE_AUTO_COMPACT_WINDOW`, the repository's settings
or managed settings set the window. For one repository, a `modelSettings` entry in its
`.claude/settings.json` goes before the person's own: `{"modelSettings": {"claude-opus-5-6": {"autoCompactWindow": 700000}}}`. A chat left
idle for about an hour can still be compacted from 200k up (the setting `idleCompaction`). Source:
Claude Code's documentation, *Model configuration* (*Context window and auto-compaction*) and
*Settings reference*, read 2026-12-24.

Issue chats and the overview chat (method.md §8) work in worktrees of their own: an issue chat
makes the next chat's worktree, the overview makes and removes the other chats' worktrees, with
the core plugin's `new_worktree.py` and `remove_merged_worktree.py`,
naming the primary checkout with `-C <primary checkout>`. With the sandbox on, both need their
entries of *Routine commands under the sandbox*, which match the bare call only.

### Worktree clones on macOS

Each task gets its own worktree, made by the core plugin's `new_worktree.py`. On macOS (APFS)
its tracked files are copy-on-write clones of the primary checkout's by default, so a repository
with gigabytes of tracked assets costs no extra disk per parallel task; the result is the same
checkout `git worktree add` gives. To switch it off for good, set this in the environment the
agents' shells start from, for example `~/.zshenv`:

```bash
export AGENTIC_GITHUB_FLOW_CLONES=0
```

Per run, `--no-clones` does the same. `clone_dedupe_worktree.py --apply <primary> <worktree>`
turns the unmodified large files of an existing worktree into clones. `du` counts clones in full;
`df` shows the disk they save. On Linux and Windows nothing changes.

### Per repository

These live in each repository, not on the machine. An agent sets them up with the person's
agreement, through a branch like any other change:

- **The `pre-push` hook,** where the repository has none yet (an existing one is chained by hand):

  ```bash
  cat ~/.agentic-github-flow/templates/pre-push > "$(git rev-parse --git-path hooks)/pre-push" && chmod +x "$(git rev-parse --git-path hooks)/pre-push"
  ```

  It refuses force pushes, tag moves and unmerged deletions, and every push whose commits carry
  a secret or personal data. Unasked pushes (below) need it. Its header in
  [`templates/pre-push`](../templates/pre-push) owns the details.
- **The secrets block of `.gitignore`:** [`templates/gitignore-secrets`](../templates/gitignore-secrets).
- **The landing mode and automatic merging,** in the repository's `HANDOFF.md`. The mode is
  detected at every landing (pull request or local main); a repository can fix it, and name a
  landing branch other than its default branch. A value cell holds the value alone:

  ```markdown
  ## Landing settings

  | Setting | Value |
  |---|---|
  | landing | `auto` |
  | landing branch | `main` |
  | automatic merge | `off` |
  | automatic push | `off` |
  ```

  `landing` takes `pull request`, `local main` or `auto`; `local main` cannot overrule a server
  that requires pull requests. `automatic merge` is off by default and an overlay cannot switch
  it on; with `on`, an agent merges its own pull request through `merge_pr.py`, only with every
  required check green, an approving review of the head commit by another agent, the overlap
  result in the body, and no change to a protected path. The rules: the headers of
  [`landing.py`](../plugins/core/scripts/landing.py) and
  [`merge_pr.py`](../plugins/core/scripts/merge_pr.py) (`EXCLUDED` lists the protected paths).
  `automatic push` is the same switch for local-main mode, off by default too: with `on`, an agent
  pushes the landing branch through `push_landing.py` right after a landing, only when every
  landing that goes out has its landing comment on its issue and none changes a protected path. The
  rules: the header of [`push_landing.py`](../plugins/core/scripts/push_landing.py).
- **The push grant:** the line `standing grant | push_branch.py` (a table row works too) in the
  repository's `HANDOFF.md` §Standing permissions, or in the person's own overlay file outside
  the repository and outside the clone, lets an agent push its own task branch and open its pull
  request without asking, through `push_branch.py`, in pull-request mode only, with the `pre-push`
  hook installed and no change to a protected path. Whatever the script refuses still asks. An
  overlay without that line, an employer's for example, grants nothing. The rules: the header of
  [`push_branch.py`](../plugins/core/scripts/push_branch.py).
- **Issue chats** are switched on per repository by a `## Issue chats settings` section in its
  `HANDOFF.md`: the template is in the `issue-handover` skill's
  [method.md](../plugins/issue-chats/skills/issue-handover/method.md), §1.

## 6. When a step fails

- **A `FAIL` on a plugin or marketplace step:** managed settings from IT can block a plugin
  marketplace or set permissions that win over the person's own. Report the line as printed and
  tell the person to ask IT. Never work around it (no hand-copied plugin folders, no edits to
  managed settings).
- **`STOP`:** nothing was changed. Report the reason it gives (a symlinked rules file, a folder
  that is no clone, a missing Python or git) and what the person can do about it.
- **`no client found`:** neither Claude Code nor Codex is installed; install one first.
- **`skip … plugins not installed`:** the client's folder exists but its command is not on
  `PATH`. Once it is, run `install.sh --update`, or name it with `--claude-bin` or `--codex-bin`.
- Anything else: report the output as printed and stop. Do not retry with other options to get
  past it.

## 7. Update and uninstall

```bash
~/.agentic-github-flow/install.sh --update
```

```bash
~/.agentic-github-flow/install.sh --uninstall
```

`--update` pulls the clone and repeats what was installed. `--uninstall` removes exactly what the
installer recorded that it added; it leaves the person's own lines in each client's rules file
byte for byte as they were. It leaves the clone, the backups of step 3, the
settings files of step 5 and anything made per repository: delete those afterwards, with the
person's agreement and the system's trash, to remove it completely. Neither combines with `--with`, `--guards` or `--overlay`; to change what is
installed, run the installer without `--update` (step 3). On Windows, use `install.ps1` with the same options. After either, start a
new session in each client.

## 8. Codex (only when the person chose it)

Read this step only when Codex is set up. A Claude-only install gets none of it.

### What the installer changes for Codex

- `~/.codex/AGENTS.md`: the rules block of step 3 with the text written out, because Codex does
  not follow imports there, and with `rules/codex.md` after the core rules: Codex's side of the
  shared skills, which only the Codex block carries; `--update` rewrites it. An overlay's text
  is written out too, so after an overlay changes, run `install.sh --update`.
- The chosen plugins, added to Codex. With `--with issue-chats`, also the codex plugin, in both
  clients: the Codex worker for Claude issue chats and the Codex adapter for Codex issue chats.
  An install or `--update` without Codex removes it from Claude Code again.
- With `--guards`: Codex has no guards plugin. The Codex execpolicy rules (git safety and delete
  prompts) are copied into `~/.codex/rules/`, and the git guard and the personal-data guard are
  added to `~/.codex/hooks.json` beside the person's own entries (backed up like
  `~/.claude/settings.json`). In Codex the personal-data guard denies instead of asking, because
  a Codex hook cannot ask; the delete prompt rules take the delete guard's place there.
- With `--guards gcloud`, also a third rules file in `~/.codex/rules/`:
  [`plugins/guards/policy/gcloud.rules`](../plugins/guards/policy/gcloud.rules), prompt rules for
  the same programs. Codex rules cannot close a folder, so the gcloud folder stays readable there.
- An install from before #98 counted Codex when only a `~/.codex` folder existed. `--update` no
  longer repeats that: it skips Codex with a note and leaves what is in `~/.codex` as it was.
  Rerun the installer with `--codex` to keep Codex set up without its command on `PATH` (the
  Codex CLI inside ChatGPT.app is not found: #47).

### Verify in Codex

1. **With `--guards`:** Codex runs a new hook only after the person trusts it once: ask them to
   run `/hooks` in Codex and trust the two hooks the installer named.
2. **The plugins:** the installer's `ok codex: add …` lines are the proof (Codex's `plugin list`
   also lists plugins that are only available); Codex never gets the guards plugin.
3. **The scratch test** of step 4: Codex must forbid the same command (the execpolicy rules).
4. **The personal-data guard** (step 5): in Codex a call that sends a listed identifier is
   denied, and `codex_apps` in `local-mcp` passes every Codex connector.

### Codex as the worker (issue chats, opt-in per repository)

A repository whose `## Issue chats settings` has the row `codex worker` (a label, a Codex model
and optionally a time limit per turn and a reasoning effort) lets a Claude issue chat hand the
implementation of an issue with that label to Codex, while the chat keeps the issue, the
questions to the person, the review and the push (the codex plugin's `codex-worker` skill). The
codex plugin comes with `--with issue-chats` once Codex is set up (step 2). Codex
must be installed and logged in (`codex login`); the route runs on macOS only, the one system
its read deny list is measured on. The chat runs Codex through one script, which fixes Codex's
sandbox and never passes a `--dangerously-*` option:

- **Writes:** only a job folder of the script's own under
  `~/.cache/agentic-github-flow/codex-worker/`, never the chat's repository. Its files are
  copy-on-write clones of the worktree's and cost no disk. Once the worktree is removed, the
  chat's `codex_worker.py --sweep` removes its jobs and logs.
- **Reads:** the disk, except all of `~/.claude`, `~/.ssh`, `~/.aws`, `~/.netrc`, `~/.gnupg`,
  `~/.config/gh`, Claude Code's folders under `/private/tmp`, and any `.env`, `.env.*`, `*.pem`,
  `*.key` or `*.p12` file, plus, read at each run, every `Read(...)` deny rule and
  `sandbox.filesystem.denyRead` entry of `~/.claude/settings.json`, the managed settings and the
  project's `.claude/settings.json` and `settings.local.json` in the worktree the worker is
  given. The floor and the person's own settings hold for every run; a project's read limits
  bind only a run on that project's worktree, not a chat that hands the worker another one. A
  deny rule must be written as `**/name`, `~/path` or `//path`, a denyRead entry as `~/path`,
  `//path` or, in the person's own settings, `/path` (each with an optional trailing `/**`);
  another form refuses the run, as do `sandbox.credentials`,
  `permissions.blockReadsOutsideWorkingDirectories`, a plugin copy under `~/.claude`, and a
  settings source the script does not read: an MDM profile (`com.anthropic.claudecode.plist`
  under `/Library/Managed Preferences`), server-managed settings
  (`~/.claude/remote-settings.json`), or `CLAUDE_CONFIG_DIR`, `CLAUDE_CODE_MANAGED_SETTINGS_PATH`
  or `CLAUDE_CODE_REMOTE_SETTINGS_PATH` set. A session started with `--settings <file>` can add
  read limits the script cannot see. Everything else Codex may read can go to OpenAI: send it no work on a machine whose files may
  not.
- **No network**, approval `never`, a time limit per turn, after which the script kills what is
  left of it.
- **The project's tools** (opt-in per project, #116): commands a project lists in
  `.agents/codex-tools.json` (Blender headless, its game or QA runs, a script that reaches one
  LAN host), which Codex's own sandbox cannot run. Each runs in a sandbox the script makes with
  `sandbox-exec`: writes only the job, the same read deny list, and only the tool's grants on top
  (`gpu`: the Metal device; a network `host:port`: through a forwarder of the script's to that
  one address; a unix socket such as a dedicated ssh agent). The person's settings are the
  anchor: a tool runs only if a `Bash(...)` allow rule of the person's, the managed or the
  project's Claude Code settings covers its command line (no deny or ask rule), and its network
  hosts and sockets only if `sandbox.network.allowedDomains` and `allowUnixSockets` of
  `~/.claude/settings.json` or the managed settings hold them; a project's settings never widen
  these. So a project grants Codex no command and no network its sandboxed Claude chats may not
  use themselves; the `gpu` grant is the exception (Claude Code's sandbox has no GPU), and the
  command rule binds an honest chat only, since a chat can write the project settings of a
  worktree it makes: against a hostile chat the bound is the tool's sandbox, the person's deny
  rules and the person's network grants.
  The format: `codex_tools.py`'s header; how a chat uses it: the `codex-worker` skill.
- **The person's Codex configuration does not apply in these turns** (`~/.codex/config.toml`,
  its rules, MCP servers and hooks), because each can run a command outside Codex's sandbox.
  **Nor do the ChatGPT account's apps (connectors) and Codex plugins:** they are on whenever
  Codex is logged in with ChatGPT, whatever the configuration, and their tools run outside
  Codex's sandbox with the account's connections, so the script turns them off for each turn.

The script itself runs outside Claude Code's sandbox (Codex needs the network and writes
`~/.codex`). It therefore runs no git and opens no file that the chat or Codex wrote: the setup
of a job, the reading of the prompt and the export of Codex's commits as a git bundle all run
inside Codex's sandbox, and the chat imports the bundle inside its own with `codex_import.py`,
which refuses submodules, hooks and hook managers' files, and changes to `.claude/`,
`.codex/`, `.agents/`, `.mcp.json`, `CLAUDE.md`, `AGENTS.md` and `AGENTS.override.md`, and runs
no hook while it fast-forwards. It takes no program to run (`codex` and `python3` come from
PATH). Three conditions are the person's: Claude Code's sandbox must not make
`~/.cache/agentic-github-flow`, the installed plugin folder or a folder on PATH before `codex`'s
and `python3`'s writable, and the rule below is spelled with `-I`, so that Python reads no
`PYTHONPATH`. If the person agrees, they allow that script alone and exclude it from the sandbox
(with `--guards` an agent cannot make that edit, step 5), in each spelling the agents use, never
`codex exec` or `codex sandbox` itself and never `codex_import.py` or `codex_job.py`:

```json
"Bash(python3 -I ~/.agentic-github-flow/plugins/codex/scripts/codex_worker.py *)"
```

and in `sandbox.excludedCommands`
`"python3 -I ~/.agentic-github-flow/plugins/codex/scripts/codex_worker.py *"`. Without them
each Codex turn asks. Until #98 the script lived in the issue-chats plugin: an entry that still
names `plugins/issue-chats/scripts/codex_worker.py` no longer matches, and the installer names
it with the new path (it changes no permission). Codex's work counts against the person's Codex usage limits. OpenAI's
Codex plugin for Claude Code (`openai/codex-plugin-cc`) was reviewed and tried for this (#103)
and is not used: it does not run inside the sandbox either, answers every approval with an
error, may delegate to Codex unasked in every session, and drops its jobs when the session
ends.

## Other ways to install

- **From a plugin directory:** the plugins can also be installed on their own from a plugin
  directory or marketplace. Then the person gets the skills without the always-loaded rules: no
  plugin system can ship those. Run the installer to get the rules too.
- **For administrators:** there is no central rollout. An administrator who wants every Claude
  Code user to have the marketplace can declare it in managed settings (`extraKnownMarketplaces`,
  `enabledPlugins`; see Anthropic's documentation on settings and plugin marketplaces). The
  always-loaded rules still need the installer, or a managed `CLAUDE.md` that holds the text of
  `rules/core.md`.
