#!/usr/bin/env python3
"""PreToolUse hook (Claude Code, Bash), opt-in: refuse a network call the sandbox would keep
inside, naming the lone call that runs as the user's `excludedCommands` allow.

Claude Code runs a Bash call outside its sandbox only when every part of the call matches an
entry of `sandbox.excludedCommands`. A call that starts with `cd` never matches. It stays in the
sandbox, where gh, ssh and similar tools fail, and the agent retries it with
`dangerouslyDisableSandbox`. In one measured setup a fifth of all Bash calls left the sandbox
that way, most of them starting with `cd` (#20). Why that matters, how an agent writes a call
that matches, and the entries the method needs: docs/install.md, *Routine commands under the
sandbox* (#195). What matches was measured on Claude Code 2.1.317 (the backtick on
2026-11-30); re-measure on a new client:
- a backtick anywhere in the call, even inside single quotes, keeps it inside;
- every unescaped `*` of an entry is "any characters", `/`, quotes and spaces included; a single
  trailing ` *` also matches no arguments; `X:*` is a prefix;
- a quoted or backslash-escaped command name never matches, while quoted arguments do;
- a pipe into a command that is not excluded keeps a call inside; so does a redirection to a
  file or a here-document, while `2>&1` does not;
- `git -C <dir>` and `--git-dir` never match, not even an exact entry.

- an unquoted `{` keeps a call inside when the call also holds a quote or an unquoted `[`
  (`gh api repos/{owner}/{repo}/pulls -q ".[0]"`: 10 of 10 inside, 42 of 42 without them outside;
  transcripts, 2026-12-23); in quotes the brace does no harm, so a named command quotes it.

**It refuses ("deny") only when it can name a lone call that does the same and matches an entry the
user configured.** Every refusal says that the sandbox hides `~/.ssh` and the gh login, so that a
chat reports the failure as the sandbox's and never as a missing key (#135), and names one complete
command in about 500 bytes; only a long command makes it longer. It never answers "allow" or "ask",
so it cannot let anything run that would not run without it, and no other guard's answer is
weakened: Claude Code takes the strictest answer of all hooks. It reads `sandbox.enabled` and
`sandbox.excludedCommands` from the user's Claude Code settings
(`$CLAUDE_CONFIG_DIR/settings.json`, else `~/.claude/settings.json`) and checks every rewrite with
the client's matching rules (`matches()`); with the sandbox not enabled there, no entries, or on
native Windows (no sandbox there; WSL2 counts as Linux), it does nothing. Six kinds of call are
refused, 1 to 4 whether or not the call asks to leave the sandbox:
1. `cd <dir> && ...` (also `;`, a newline, several `cd`s, a later literal `cd`, `$HOME`) whose
   remainder runs a network command:
   - gh: `-R owner/repo`, right after the subcommand, for the repository gh itself would pick in
     `<dir>`: the remote marked `gh-resolved` (`gh repo set-default`), else the one repository
     all remotes name on github.com. A read-only pull-request command without a selector
     (`pr view|checks|diff`) gets `<dir>`'s current branch, and `gh pr create` gets
     `--head <branch>`. `gh repo view|edit|archive|unarchive|delete` get the repository as their
     argument; `gh api` gets `{owner}`, `{repo}` and `{branch}` filled into its endpoint. The
     file arguments it knows (`--body-file`, `-F`, `--notes-file`, `--input`, `-D`, `--env-file`,
     release files) become absolute. gh commands that do not depend on the folder lose only the
     `cd`, and `--body "$(cat <file>)"` becomes `--body-file <file>`;
   - `scp`/`rsync` with a remote operand: local paths become absolute (option values only where
     they are files read from the folder); `ssh`: `-F`, `-i`, `-E` and `-S` become absolute.
     An unquoted `~` and `$HOME/…` stay. `$TMPDIR` does not: inside the sandbox it names
     another folder than in an excluded call (measured with Claude Code on macOS,
     2026-11-10). A variable is filled in when the call assigns it a literal once, in a part
     that surely runs, and names it nowhere else;
   - `git fetch|pull|push|ls-remote`: see 3;
   - a script called by path whose `bash "<absolute path>"` form matches an entry: when `<dir>`
     is the session's folder, or when the script is listed in the user's `sandbox-scripts`
     (below), because only then does it do the same from the session's folder. A script without
     an entry is an ordinary command.
2. A command that matches an excluded wildcard entry only loosely, which today runs outside the
   sandbox: through `..`, or with a `*` in the middle of the entry spanning a quote or a space
   (`bash "<dir>/evil.sh" "/tools/…"`). Also, without a `cd`, a call to such a script in a form
   its entry does not match.
3. `git fetch|pull|push|ls-remote` run in another folder, after a `cd` or with `-C <dir>`,
   `--git-dir` or `--work-tree` (#122), becomes the lone `git <subcommand> …` (`lone_git()`):
   - always, when git runs in the session's folder;
   - in the session's own worktree reached another way (a subfolder, `--git-dir`): except
     `pull`, a remote given or configured as a relative path (`../x.git`, also as a push URL),
     and an option this hook does not know; with `--git-dir` from another folder git runs its
     hooks in that folder and reads its `.gitmodules`, so there the hooks must be alike as
     below and neither folder may have submodules;
   - in another worktree of the same repository, which shares branches, tags, remotes, hooks
     and the shallow file but not HEAD, its upstream or FETCH_HEAD: only `push`, `fetch` and
     `ls-remote` with an explicit remote (a configured name, a URL, an absolute path; `fetch
     --all`), `push` with a refspec or `--all`, `--branches`, `--tags` or `--mirror`, no
     per-worktree ref (`HEAD`, `@`, `refs/worktree/`, ...), `fetch` only into
     `refs/remotes/` or `refs/tags/` and never when the call names FETCH_HEAD, only the
     options in GIT_FLAGS, no submodules, no relative `core.hooksPath`, no per-worktree
     configuration beyond the sparse-checkout keys (WORKTREE_LOCAL_KEYS), and no configuration
     included per branch or folder (`includeIf "onbranch:"`, `"gitdir:"`). Hooks run in the
     session's worktree instead of the other one (`hooks_alike()`, the maintainer's choice (b) on the
     review of #140): no `reference-transaction` hook, and for a push no `pre-push` hook or the
     agentic-github-flow one, byte for byte a version of `templates/pre-push` in this clone's
     history, with both worktrees alike in its personal-data check's `exempt-dirs`, judged with
     and without CLAUDE_PROJECT_DIR (the hook has it, a push from Bash does not); a push with
     `--work-tree` passes.
   Any other global option (`-c`, `--no-pager`), a `..` in a `-C` folder (git follows a symlink
   before it, unlike `cd`), or a `~` the shell leaves literal (`--git-dir=~/x`, a quoted `~`)
   passes the call. Where no lone call exists, a
   `git` after a `cd` is named with `-C` beside the other rewrites, as a form that runs inside.
4. A gh body or title holding a backtick, with or without a `cd` (#208, the maintainer's choice
   (c): a hook, not a sentence in the rules; measured on 2.1.322 for `--body`, `-b`, `--title`,
   `--search` and `--jq`, escaped or quoted alike): `-b`/`--body` of
   `issue create|edit|comment` and `pr create|edit|comment|review|merge` becomes
   `--body-file "<file>"`, and `-t`/`--title` of `issue|pr|release create|edit` becomes the
   placeholder `'<title>'`, which the reason asks the agent to fill in without backticks: gh has
   no title file, and a title rewritten here without its backticks could expand otherwise
   (`${V%.*}`, a brace, a leading `#`; the maintainer's choice (b), 2026-12-06). Short
   flags are read as gh's pflag reads them: grouped behind the subcommand's switches (`-rb x`,
   `-rbx`), with each subcommand's switches and value flags taken from its `--help`. A backtick
   left elsewhere in the call (`--jq`, `--search`) leaves no form that runs outside: then it
   passes.
5. A call that did not ask to leave the sandbox and holds a gh command, or a git network command
   for an ssh remote, beside something that keeps it inside: a pipe, `$(...)`, a loop, a
   redirection, a wrapper, another command, the brace above (`judge_kept()`, #135). It names the
   first such command that has a lone form, its input as `"<file>"` and a loop's variable, in the first
   command of its body, as the loop's first value, and says to run the other parts as separate calls in the same
   order. It does not follow the shell: a folder or a variable's value counts only from the `cd`s
   and assignments the call starts with (`certain_start()`), and behind a later `cd` nothing is
   named. The replay over the transcripts
   of 2026-11-01 to 2026-12-23 decided it, with the threshold that at least nine in ten of the
   calls whose outcome shows failed: of 652 such calls 582 failed visibly, 42 discarded their
   errors, 28 showed no outcome and none was seen to work. Passed, because they work inside or were
   not measured: gh's help and version, a call that gives gh or git a login or configuration of its
   own (`GH_TOKEN=`, `GITHUB_TOKEN=`, `GIT_SSH_COMMAND=`, `HOME=`), a git remote that is a
   local path or https, and ssh and scp (109 calls inside, 9 failed). A `git -C` or `cd` into
   another repository has no faithful lone call from the session's folder and passes too.
6. A call that asks to leave the sandbox (`dangerouslyDisableSandbox`) although every part matches
   an entry (`runs_outside()`): it runs outside without the flag, so the same call is named
   without it. Any other call that asks to leave and has no lone form under 1 to 4 passes: the
   person's permission mode judges it.

Kinds 1 to 4 do not refuse, and only 5 may, whenever a faithful lone call of the whole does not
exist or cannot be shown to match:
- the network command reads input (`< file`, a here-document or here-string, a pipe into it),
  writes output to a file, runs in the background (`&`), contains `$(...)` or a backtick (but
  see 4.), has a leading environment assignment or wrapper, or, after a `cd` to another folder,
  a glob (`*`, `?`, `[`) the shell would expand against the wrong folder;
- a path it would have to rewrite holds `..` (the shell resolves it through symlinks), is `.`,
  starts with a quoted `~`, or holds a variable without such a literal value, or `$TMPDIR`;
- its output goes through a pipe to anything other than a display filter (`head`, `tail`,
  `grep`, `jq`, ...), or to one that writes a file;
- the call has a loop or conditional, a computed `cd` target, `cd -`, `pushd` or `popd`;
- a gh command acts on the folder (`pr checkout`, `pr status`, `pr create --fill`,
  `issue develop --checkout`, `repo clone|create|fork|sync|set-default`, downloads without
  `-D`, `ruleset check`, `pr merge --delete-branch`), changes a pull request chosen by the
  folder's branch (`pr merge|close|comment|edit…` without a selector: a branch name could match
  another fork's pull request), or is one this hook does not know; `GH_REPO` or `GH_HOST` is set
  in the hook's environment; the folder's remotes leave gh's choice open, or point to another
  host than github.com; a branch is needed and the folder has several remotes or tracks a branch
  of another name;
- scp or rsync are local only, or have an option the hook cannot place: a relative file in an
  ssh `-o` option, in rsync's `-e` command, scp's `-S` program, `ProxyCommand` and the like,
  rsync's `-R`/`--relative` or a filter that reads a rules file, ssh options after the host;
- a script run with `sh`, through `..`, from a glob, or directly while its first line names
  another interpreter than bash; after a `cd` to another folder, a listed script with an
  argument that may name a file (a `/`, an extension, or an existing file in that folder);
- input it cannot parse, or longer than MAX_INPUT characters. Such a long call is refused
  instead when it holds the fixed start of an entry with a middle `*`, which it could match
  only loosely.
The rewrite drops `2>&1` and display-filter pipes, and the reason says what to use instead. It is a
redirect, not a boundary: it does not see network commands started by scripts, `sh -c` strings or
`ssh` remote commands, nor a `GH_REPO` the user's shell profile sets for Bash calls (then `-R`
overrides it). An entry such as `rsync *` also matches local copies, which then run outside the
sandbox; that is the entry's doing, and this guard does not change it.

The user's settings, beside the personal-data guard's in
`${XDG_CONFIG_HOME:-~/.config}/agentic-github-flow/`: `sandbox-scripts`, one absolute path pattern
per line (`~` expanded, `*` matches any characters, `/` included; blank lines, `#` comments and
relative lines ignored) of scripts that find their own folder from `$0` and so do the same from
any working folder. Listing one only lets this guard name its excluded form after a `cd` to
another folder; what runs outside the sandbox is still decided by `excludedCommands`.

Faults: a crash or an unreadable input passes the call (exit 0). Installed by
`install.sh --guards sandbox`, which adds it to `~/.claude/settings.json` as
`sh run-python.sh <this file> || true`, so a missing file or Python passes too.

Usage as a hook: JSON on stdin. For tests:
`pre_tool_sandbox_network.py --check '<command>' [--cwd <dir>] [--escape]` (`--escape`: the call
asks to leave the sandbox) prints the reason and exits 2, or exits 0; `--check -` reads the command
from stdin (Windows refuses a command line over 32,767 characters). Test: `python3
tests/sandbox_network_guard.py`.
"""
from __future__ import annotations

import collections
import fnmatch
import functools
import hashlib
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from typing import NamedTuple

REASON_MARKER = "sandbox-network guard"  # a measurement can count refusals by this text
GIT_NETWORK = {"fetch", "pull", "push", "ls-remote"}
GIT_VALUE_OPTS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path",
                  "--config-env"}
GIT_WHERE_OPTS = {"-C", "--git-dir", "--work-tree"}  # where git runs; any other global passes
# per subcommand: the options known to mean the same from any worktree of the repository, and
# those of them that take the next word as their value; any other option passes the call
GIT_FLAGS = {
    "push": {"-f", "--force", "-u", "--set-upstream", "--all", "--branches", "--tags",
             "--mirror", "-d", "--delete", "-n", "--dry-run", "--porcelain", "-q", "--quiet",
             "-v", "--verbose", "--progress", "--no-progress", "--follow-tags",
             "--no-follow-tags", "--verify", "--no-verify", "--atomic", "--no-atomic",
             "--force-with-lease", "--no-force-with-lease", "--force-if-includes",
             "--no-force-if-includes", "--prune", "--thin", "--no-thin", "-4", "--ipv4", "-6",
             "--ipv6", "--no-recurse-submodules", "--signed", "--no-signed", "-o",
             "--push-option"},
    "fetch": {"--all", "-a", "--append", "--atomic", "--dry-run", "-f", "--force", "-k", "--keep",
              "--multiple", "-p", "--prune", "-P", "--prune-tags", "-n", "--no-tags", "-t",
              "--tags", "--auto-gc", "--no-auto-gc", "--write-fetch-head",
              "--no-write-fetch-head", "-q", "--quiet", "-v", "--verbose", "--progress",
              "--no-progress", "--unshallow", "--update-shallow", "-4", "--ipv4", "-6", "--ipv6",
              "--no-recurse-submodules", "--prefetch", "--refetch", "--show-forced-updates",
              "--no-show-forced-updates", "--write-commit-graph", "--no-write-commit-graph",
              "--depth", "--deepen", "--shallow-since", "--shallow-exclude", "-j", "--jobs", "-o",
              "--server-option", "--negotiation-tip"},
    "ls-remote": {"-h", "--heads", "-b", "--branches", "-t", "--tags", "--refs", "-q", "--quiet",
                  "--exit-code", "--get-url", "--symref", "-o", "--server-option", "--sort"},
}
GIT_TAKES_VALUE = {"-o", "--push-option", "--server-option", "--depth", "--deepen",
                   "--shallow-since", "--shallow-exclude", "-j", "--jobs", "--negotiation-tip",
                   "--sort"}
GIT_EVERY_REF = {"--all", "--branches", "--tags", "--mirror"}  # push: refs without a refspec
# per-worktree configuration keys that do not change a network command (merge_landing.py and
# sparse checkouts set them); any other key in a worktree's config.worktree passes the call
WORKTREE_LOCAL_KEYS = {"core.sparsecheckout", "core.sparsecheckoutcone", "core.untrackedcache",
                       "index.sparse", "sparse.expectfilesoutsideofpatterns"}
# a ref whose meaning differs between worktrees: HEAD and its kin (ORIG_HEAD, FETCH_HEAD ...),
# `@` and `@{...}`, and the per-worktree ref namespaces
WORKTREE_REF = re.compile(r"HEAD|@|^(refs/(worktree|bisect|rewritten)/|main-worktree/|worktrees/)")
# gh: commands that take -R; those that do not depend on the folder; those that act on it
GH_REPO_FLAG = {"issue", "pr", "release", "run", "workflow", "label", "cache", "ruleset",
                "variable", "secret", "browse"}
GH_FOLDER_FREE = {"auth", "search", "status", "org", "completion", "alias", "help",
                  "version"}
GH_FOLDER_BOUND = {("pr", "checkout"), ("pr", "status"), ("ruleset", "check"), ("repo", "clone"),
                   ("repo", "create"),
                   ("repo", "fork"), ("repo", "sync"), ("repo", "set-default")}
GH_PR_SELECTOR = {"view", "checks", "diff", "comment", "merge", "close", "reopen", "edit",
                  "ready", "review", "update-branch", "lock", "unlock"}
GH_PR_READ = {"view", "checks", "diff"}  # the only ones that get the folder's branch filled in
GH_REPO_ARG = {"view", "edit", "archive", "unarchive", "delete"}
GH_API_VALUE_OPTS = {"-X", "--method", "-f", "--raw-field", "-F", "--field", "-H", "--header",
                     "--input", "-q", "--jq", "-t", "--template", "--cache", "--hostname", "-p",
                     "--preview"}
SSH_VALUE_OPTS = {"-B", "-b", "-c", "-D", "-E", "-e", "-F", "-I", "-i", "-J", "-L", "-l", "-m",
                  "-O", "-o", "-p", "-Q", "-R", "-S", "-W", "-w"}
SSH_FILE_OPTS = {"-F", "-i", "-E", "-S"}  # values read or written relative to the folder
# ssh -o keys whose value is a file relative to the folder, or a command run in it
SSH_FILE_KEYS = {"identityfile", "certificatefile", "userknownhostsfile", "globalknownhostsfile",
                 "controlpath", "identityagent", "include", "revokedhostkeys",
                 "securitykeyprovider", "pkcs11provider", "xauthlocation"}
SSH_COMMAND_KEYS = {"proxycommand", "localcommand", "knownhostscommand"}
SCP_VALUE_OPTS = {"-c", "-D", "-F", "-i", "-J", "-l", "-o", "-P", "-S", "-X"}
RSYNC_VALUE_OPTS = {"-e", "-f", "-T", "-B", "-M"}
RSYNC_LONG_VALUE = {"--exclude", "--include", "--filter", "--rsh", "--exclude-from",
                    "--include-from", "--files-from", "--link-dest", "--compare-dest",
                    "--copy-dest", "--backup-dir", "--partial-dir", "--temp-dir", "--log-file",
                    "--password-file", "--chmod", "--chown", "--timeout", "--bwlimit",
                    "--max-size", "--min-size", "--port", "--out-format", "--suffix",
                    "--rsync-path", "--contimeout", "--iconv", "--info", "--debug",
                    "--skip-compress", "--usermap", "--groupmap", "--modify-window",
                    "--max-delete", "--block-size", "--write-batch", "--only-write-batch",
                    "--read-batch"}
# read from the folder; --link-dest & co. are relative to the destination and stay as written
RSYNC_LONG_FILE = {"--exclude-from", "--include-from", "--files-from", "--log-file",
                   "--password-file", "--write-batch", "--only-write-batch", "--read-batch"}
RSYNC_LONG_FLAG = {"--archive", "--verbose", "--compress", "--recursive", "--delete",
                   "--delete-after", "--delete-before", "--delete-during", "--delete-excluded",
                   "--progress", "--dry-run", "--checksum", "--partial", "--update", "--inplace",
                   "--times", "--perms", "--links", "--human-readable", "--stats",
                   "--itemize-changes", "--mkpath", "--remove-source-files",
                   "--ignore-existing", "--existing", "--size-only", "--no-perms",
                   "--no-owner", "--no-group", "--quiet", "--whole-file", "--sparse",
                   "--hard-links", "--copy-links", "--safe-links", "--one-file-system",
                   "--prune-empty-dirs", "--list-only", "--append", "--append-verify",
                   "--omit-dir-times", "--no-times", "--protect-args", "--relative"}
DISPLAY_FILTERS = {"head", "tail", "grep", "egrep", "fgrep", "rg", "cut", "wc", "sort", "uniq",
                   "tr", "cat", "less", "jq", "column", "nl", "fold"}  # not sed: it can write
CONTROL = {"for", "while", "until", "if", "case", "select", "function"}
FUNCTION = re.compile(r"function\s|[\w.-]+\s*\(\s*\)")  # the start of a definition
WRAPPERS = {"time", "nohup", "command", "builtin", "exec"}
ASSIGN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
MAX_INPUT = 32_000  # characters; a longer command passes unjudged (the parsing is not linear)
HEREDOC_MARKER = re.compile(r"<<-?[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")

_spec = importlib.util.spec_from_file_location(
    "pre_tool_git_guard", os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                       "pre_tool_git_guard.py"))
gg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gg)  # owner of here-document stripping (strip_heredocs)
SHELL_INTERPRETERS = {"bash", "sh"}


class Unparsed(Exception):
    """The command is not something this hook can judge; it passes."""


class Unsafe(Exception):
    """No faithful lone call exists for this command; the whole call passes."""


# --- reading the command line ------------------------------------------------------------------

def scan(text: str) -> list[dict]:
    """Split a command line at top-level `&&`, `||`, `;`, `|`, `&` and newlines.

    Returns one dict per simple command: `text` without top-level redirections, `op` (the
    operator after it) and flags `outfile` (output to a file), `infile` (`< file`), `heredoc`
    and `subst`. Quotes, backslashes and `$(...)` nesting are honoured. A here-document body
    must have been stripped before (`gg.strip_heredocs`); one inside `$(...)` stays in the text.
    """
    parts, cur = [], []
    new_flags = lambda: {"outfile": False, "infile": False, "heredoc": False, "subst": False}
    flags = new_flags()
    i, n, stack = 0, len(text), []  # open contexts: ' " ` $( (

    def close(op: str) -> None:
        nonlocal cur, flags
        parts.append({"text": "".join(cur).strip(), "op": op, **flags})
        cur, flags = [], new_flags()

    while i < n:
        c, top = text[i], (stack[-1] if stack else None)
        if top == "'":
            cur.append(c)
            if c == "'":
                stack.pop()
            i += 1
            continue
        if c == "\\" and i + 1 < n:
            if text[i + 1] != "\n":
                cur.append(text[i:i + 2])
            i += 2
            continue
        if c == "`":
            if top == "`":
                stack.pop()
            else:
                flags["subst"] = True
                stack.append("`")
            cur.append(c)
            i += 1
            continue
        if text.startswith("$(", i):
            flags["subst"] = True
            stack.append("$(")
            cur.append("$(")
            i += 2
            continue
        if top == '"':
            if c == '"':
                stack.pop()
            cur.append(c)
            i += 1
            continue
        if c in "\"'(":
            stack.append(c)
            cur.append(c)
            i += 1
            continue
        if c == ")" and top in ("$(", "("):
            stack.pop()
            cur.append(c)
            i += 1
            continue
        if text.startswith("<<<", i):
            raise Unparsed("here-string")
        if text.startswith("<<", i):
            flags["heredoc"] = True
            marker = HEREDOC_MARKER.match(text, i)
            if not stack and marker:  # the body was stripped before: skip the marker word
                i = marker.end()
                continue
            cur.append(text[i:])  # inside $(...) or unreadable: the rest is opaque
            stack = []
            break
        if stack:  # inside `...`, $(...) or (...): no top-level operators here
            cur.append(c)
            i += 1
            continue
        m = re.match(r"(\d*|&)(>>?|<)(&\d+|&-)?", text[i:])
        if m and m.group(2) and (not m.group(1) or not cur or cur[-1] in " \t"):
            i += m.end()
            if not m.group(3):  # a file follows; `2>&1` alone keeps a call excluded (measured)
                flags["infile" if m.group(2) == "<" else "outfile"] = True
                while i < n and text[i] in " \t":
                    i += 1
                start = i
                while i < n and text[i] not in " \t;&|<>\n":
                    if text[i] in "\"'":
                        end = text.find(text[i], i + 1)
                        i = n if end < 0 else end + 1
                    else:
                        i += 1
                if i == start:
                    raise Unparsed("redirection without a target")
            continue
        for op in ("&&", "||", ";", "|", "&", "\n"):
            if text.startswith(op, i):
                close(op)
                i += len(op)
                break
        else:
            cur.append(c)
            i += 1
    if stack:
        raise Unparsed("unbalanced quote or substitution")
    close("")
    return [p for p in parts if p["text"]]


def strip_comments(text: str) -> str:
    """`text` without its `#` comments, which hold no command; a `#` in quotes is text, also where
    a `$(...)` in the quotes holds quotes of its own."""
    out, stack, i = [], [], 0  # open contexts: ' " (
    while i < len(text):
        c, top = text[i], stack[-1] if stack else "("
        if c == "\\" and top != "'":
            out.append(text[i:i + 2])
            i += 2
            continue
        if top == "'":
            if c == "'":
                stack.pop()
        elif c == '"' and top == '"' or c == ")" and stack and top == "(":
            stack.pop()
        elif c == '"' or c == "'" and top != '"' or c == "(" and (
                top != '"' or text[i - 1:i] == "$"):
            stack.append(c)
        elif c == "#" and top == "(" and (i == 0 or text[i - 1] in " \t\n;&|()"):
            end = text.find("\n", i)
            i = len(text) if end < 0 else end
            continue
        out.append(c)
        i += 1
    return "".join(out)


class Word(NamedTuple):
    raw: str    # as written, quotes included: kept in the rewrite unless the word changes
    value: str  # with the quotes removed: what the decisions read


def raw_split(text: str) -> list[str]:
    """Split at unquoted blanks, keeping each word's quoting; `$(...)` and `(...)` stay whole."""
    out, cur, stack, i = [], [], [], 0
    while i < len(text):
        c, top = text[i], (stack[-1] if stack else None)
        if top == "'":
            if c == "'":
                stack.pop()
        elif c == "\\" and i + 1 < len(text):
            cur.append(text[i:i + 2])
            i += 2
            continue
        elif c == "`":
            if top == "`":
                stack.pop()
            else:
                stack.append("`")
        elif text.startswith("$(", i):
            stack.append("$(")
            cur.append("$(")
            i += 2
            continue
        elif top == '"':
            if c == '"':
                stack.pop()
        elif c in "\"'(":
            stack.append(c)
        elif c == ")" and top in ("$(", "("):
            stack.pop()
        elif c in " \t\n" and not stack:
            if cur:
                out.append("".join(cur))
            cur = []
            i += 1
            continue
        cur.append(c)
        i += 1
    if stack:
        raise Unparsed("unbalanced quote or substitution")
    if cur:
        out.append("".join(cur))
    return out


def dequote(raw: str) -> str:
    try:
        return " ".join(shlex.split(raw, comments=False)) if raw else ""
    except ValueError as exc:
        raise Unparsed(str(exc)) from exc


def words(text: str) -> list[Word]:
    return [Word(raw, dequote(raw)) for raw in raw_split(text)]


def quote(value: str) -> Word:
    """A new word for `value`, quoted for the shell; the value is literal."""
    if value and re.fullmatch(r"[A-Za-z0-9_@%+=:,./{}-]+", value):
        return Word(value, value)
    if not re.search(r'["$`\\!]', value):
        return Word(f'"{value}"', value)
    return Word(shlex.quote(value), value)


def substituted(word: Word) -> bool:
    """`$(...)` or a backtick outside single quotes: the word is computed by the shell."""
    return bool(re.search(r"\$\(|`", re.sub(r"'[^']*'", "", word.raw)))


def globbed(word: Word) -> bool:
    """An unquoted `*`, `?` or `[`: the shell expands it against the working folder."""
    raw = re.sub(r"\\.", "", word.raw)
    raw = re.sub(r"'[^']*'|\"[^\"]*\"", "", raw)
    return bool(re.search(r"[*?\[]", raw))


def absolute(path: str, base: str) -> str:
    """`path` made absolute against `base`; a trailing slash stays (rsync reads it)."""
    expanded = os.path.expanduser(path)
    result = os.path.normpath(expanded if os.path.isabs(expanded) else os.path.join(base, expanded))
    return result + "/" if path.endswith("/") and result != "/" else result


def relative_file(value: str) -> bool:
    return bool(value) and not value.startswith(("/", "~", "$", "-", "<"))


def local_path(word: Word, directory: str) -> Word:
    """A local path word, written so that it names from any folder what it names in `directory`;
    Unsafe where that cannot be written faithfully. `-` (standard input), absolute paths, an
    unquoted `~` and `$HOME/…` stay as they are."""
    v = word.value
    if not v or v in ("-", "<file>"):  # standard input; the placeholder for a here-document
        return word
    if "$" in word.raw or "`" in word.raw:
        if re.fullmatch(r'"?\$\{?HOME\}?/[^$`"]*"?', word.raw):  # not TMPDIR: see the header
            return word
        raise Unsafe("a computed path")
    if v.startswith("~"):
        if word.raw.startswith("~"):
            return word
        raise Unsafe("a quoted ~ names a folder called ~")
    if v.startswith("/"):
        return word
    if ".." in v.split("/"):
        raise Unsafe("`..` in a path: the shell resolves it through symlinks")
    if v == "." or v.endswith("/."):
        raise Unsafe("`.` as a path")
    return quote(absolute(v, directory))


def attached_path(word: Word, prefix: str, value: str, directory: str) -> Word:
    """`--flag=<path>` or `key=@<path>`: the word with its path read as from `directory`."""
    if "$" in word.raw or "`" in word.raw or value.startswith("~"):
        raise Unsafe("a computed or ~ path inside an option")
    if value == "-" or value.startswith("/"):
        return word
    return quote(prefix + local_path(Word(value, value), directory).value)


def heredoc_part(text: str) -> list[Word]:
    """Words of a part whose here-document sits inside `$(...)`, the usual
    `--body "$(cat <<'EOF' ... EOF\\n)"`: the substitution becomes `--body-file "<file>"` after
    `--body`/`-b`, and the words after it stay. Anything else raises Unsafe."""
    marker = HEREDOC_MARKER.search(text)
    if not marker:
        raise Unsafe("here-document")
    start = max(text.rfind(' "$(', 0, marker.start()), text.rfind(" $(", 0, marker.start()))
    lines = text[marker.end():].split("\n")
    for k, line in enumerate(lines[1:], 1):
        if line.strip() == marker.group(2):
            rest = "\n".join(lines[k + 1:]).lstrip()
            break
    else:
        raise Unsafe("here-document without its end")
    if start < 0 or not rest.startswith(")"):
        raise Unsafe("here-document outside a substitution")
    rest = rest[1:]
    if text[start + 1] == '"':
        if not rest.startswith('"'):
            raise Unsafe("here-document substitution")
        rest = rest[1:]
    empty = {"text": "", "op": "", "outfile": False, "infile": False, "heredoc": False,
             "subst": False}
    lead = rest.lstrip(" \t")
    if lead.startswith(("&", ";", "\n")) or lead.startswith("||"):
        raise Unsafe("a command after the here-document")
    if lead.startswith("|"):  # the gh command's own words end at the substitution
        after = [dict(empty, op="|")] + scan(lead[1:])
    else:
        after = scan(rest) if rest.strip() else [empty]
    if not after:  # only a redirection followed
        raise Unsafe("redirection after the here-document")
    if after[0]["outfile"] or after[0]["infile"] or after[0]["heredoc"]:
        raise Unsafe("redirection after the here-document")
    for prev, nxt in zip(after, after[1:]):  # only display filters may follow
        filt = words(nxt["text"])
        if prev["op"] != "|" or not filt or filt[0].value not in DISPLAY_FILTERS or nxt["outfile"]:
            raise Unsafe("a command after the here-document")
    head, tail = words(text[:start]), words(after[0]["text"])
    if not head or head[-1].value not in ("--body", "-b"):
        raise Unsafe("here-document as a value other than a gh body")
    return head[:-1] + [Word("--body-file", "--body-file"), quote("<file>")] + tail


def split_command(tokens: list[Word]) -> tuple[list[Word], list[Word], bool]:
    """(leading wrappers, the command, whether an assignment or `env` came first):
    `timeout 60 gh ...` -> ([timeout, 60], [gh, ...], False). An assignment before a network
    command makes the call pass: a rewrite would drop it, or the variable changes what the
    command does (`GH_REPO=...`)."""
    prefix, out, assigned = [], list(tokens), False
    while out:
        head = out[0].value
        if head in WRAPPERS:
            prefix.append(out.pop(0))
        elif head == "timeout" and len(out) > 1:
            prefix += out[:2]
            out = out[2:]
        elif ASSIGN.match(out[0].raw) or head == "env":
            assigned = True
            out.pop(0)
        else:
            break
    return prefix, out, assigned


def assignments(tokens: list[Word]) -> dict[str, str | None]:
    """`NAME=value` words of a part that only assigns (`f=/tmp/x`, `export F=x`): the literal
    value, `~` expanded as bash does in an assignment, or None where it is computed."""
    found = {}
    for w in tokens:
        if w.value == "export":
            continue
        m = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)=(.*)", w.raw, re.S)
        if not m:
            return {}
        raw = m.group(2)
        value = dequote(raw)
        if re.search(r"[$`]", raw) or (value.startswith("~") and not raw.startswith("~")):
            found[m.group(1)] = None
        else:
            found[m.group(1)] = os.path.expanduser(value) if raw.startswith("~") else value
    return found


def fill(word: Word, known: dict[str, str]) -> Word:
    """`$f`, `"$f"`, `${f}` for a variable assigned a literal earlier: the value instead."""
    m = re.fullmatch(r'"?\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?"?', word.raw)
    if not m or m.group(1) not in known or (
            word.raw[0] == "$" and re.search(r"[\s*?\[]|^$", known[m.group(1)])):
        return word  # unquoted, bash would split or expand the value
    return quote(known[m.group(1)])


# --- what the sandbox excludes -----------------------------------------------------------------

def claude_settings_path() -> str:
    folder = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"),
                                                                 ".claude")
    return os.path.join(folder, "settings.json")


def excluded_patterns() -> list[str]:
    """The user's `excludedCommands`, or [] when the sandbox is not enabled in their settings or
    the system is native Windows, where Claude Code has no sandbox and this guard's POSIX path
    handling would not hold (WSL2 counts as Linux)."""
    if os.name == "nt":
        return []
    try:
        with open(claude_settings_path(), encoding="utf-8") as handle:
            sandbox = json.load(handle).get("sandbox", {})
        if sandbox.get("enabled") is not True:
            return []
        entries = sandbox.get("excludedCommands", [])
    except (OSError, ValueError, AttributeError):
        return []
    if not isinstance(entries, list):
        return []
    return [e for e in entries if isinstance(e, str) and e.strip()]


def listed_scripts() -> list[str]:
    """Absolute path patterns from the user's `sandbox-scripts` file (see the header)."""
    folder = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    try:
        with open(os.path.join(folder, "agentic-github-flow", "sandbox-scripts"),
                  encoding="utf-8", errors="replace") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return []
    found = []
    for line in lines:
        line = os.path.expanduser(line.strip())
        if line and not line.startswith("#") and os.path.isabs(line) and "\0" not in line:
            found.append(os.path.normpath(line))
    return found


def pattern_regex(pattern: str, strict: bool) -> re.Pattern | None:
    """The client's rule (2.1.317, `sWe`/`uY`): `X:*` is a prefix; an unescaped `*` is any
    characters; a single trailing ` *` also matches no arguments; blanks are normalised.
    `strict`: a `*` before the last character may not span a quote or a blank."""
    p = re.sub(r"[ \t]+", " ", pattern.strip())
    if p.endswith(":*"):
        return re.compile(re.escape(p[:-2]) + r"( .*)?", re.S)
    out, stars, i = [], 0, 0
    while i < len(p):
        c = p[i]
        if c == "\\" and i + 1 < len(p) and p[i + 1] in "*\\":
            out.append(re.escape(p[i + 1]))
            i += 2
            continue
        if c == "*":
            stars += 1
            out.append(".*" if (not strict or i == len(p) - 1) else "[^\"'\\s$`()\\\\;&|<>]*")
        else:
            out.append(re.escape(c))
        i += 1
    regex = "".join(out)
    if stars == 1 and regex.endswith(re.escape(" ") + ".*"):
        regex = regex[:-len(re.escape(" ") + ".*")] + "( .*)?"
    return re.compile(regex, re.S)


def matches(text: str, patterns: list[str], strict: bool = False) -> bool:
    text = re.sub(r"[ \t]+", " ", text.strip())
    return any(pattern_regex(p, strict).fullmatch(text) for p in patterns)


# --- rewriting one network command -------------------------------------------------------------

def fits(text: str, patterns: list[str]) -> bool:
    """`matches()` for a part the client can match at all: a `cd` and git with `-C`, `--git-dir`
    or `--work-tree` never do, whatever the entry (measured)."""
    try:
        head = [w.value for w in words(text)]
    except Unparsed:
        return False
    if head[:1] == ["cd"]:
        return False
    at = 1
    while head[:1] == ["git"] and at < len(head) and head[at].startswith("-"):  # git's own options
        if head[at].split("=")[0] in GIT_WHERE_OPTS or head[at].startswith("-C"):
            return False
        at += 2 if head[at] in GIT_VALUE_OPTS else 1
    return matches(text, patterns)


@functools.lru_cache(maxsize=256)  # one call can name the same folder hundreds of times
def git_out(directory: str, *args: str) -> str:
    try:
        return subprocess.run(["git", "-C", directory, *args], capture_output=True, text=True,
                              timeout=3).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def github_repo(url: str) -> str | None:
    """`owner/name` of a github.com remote URL; None for another host or a local path."""
    m = re.fullmatch(r"(?:(?:https?|ssh|git)://(?:[^@/]+@)?github\.com(?::\d+)?/|"
                     r"(?:[^@/:]+@)?github\.com:)([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?",
                     url)
    return f"{m.group(1)}/{m.group(2)}" if m else None


def local_url(url: str) -> bool:
    return url.startswith(("/", ".", "~", "file://")) or ":" not in url


def remote_urls(directory: str) -> dict[str, str]:
    urls = {}
    for line in git_out(directory, "remote", "-v").splitlines():
        parts = line.split()
        if len(parts) >= 2:
            urls.setdefault(parts[0], parts[1])
    return urls


def folder_branch(directory: str, repo: str) -> str:
    """The folder's current branch, for a rewrite that names it, only where gh in the folder
    would mean that same branch of `repo`: every remote names `repo` (no fork beside it), and the
    branch tracks a branch of its own name, if any."""
    branch = git_out(directory, "branch", "--show-current")
    if not branch:
        raise Unsafe("no current branch")
    if {github_repo(u) for u in remote_urls(directory).values()} != {repo}:
        raise Unsafe("several remotes: gh would name the branch with its fork")
    merge = git_out(directory, "config", "--get", f"branch.{branch}.merge")
    if merge and merge != f"refs/heads/{branch}":
        raise Unsafe("the branch tracks another branch name")
    return branch


def gh_repo(directory: str) -> str | None:
    """The repository gh picks in `directory`, when that is certain: the remote marked
    `gh-resolved` (`gh repo set-default`), else the one github.com repository every remote names.
    None when GH_REPO or GH_HOST decide instead, when remotes disagree, or when one points to
    another host (gh may be signed in there)."""
    if os.environ.get("GH_REPO") or os.environ.get("GH_HOST"):
        return None
    urls = remote_urls(directory)
    resolved = git_out(directory, "config", "--get-regexp", r"^remote\..*\.gh-resolved$")
    for line in resolved.splitlines():
        key, _, value = line.partition(" ")
        name = key[len("remote."):-len(".gh-resolved")]
        if value == "base":
            return github_repo(urls.get(name, ""))
        return value if re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", value) else None
    repos = set()
    for url in urls.values():
        repo = github_repo(url)
        if repo:
            repos.add(repo)
        elif not local_url(url):
            return None
    return repos.pop() if len(repos) == 1 else None


def remote_operand(value: str) -> bool:
    """`host:path`, `user@host:`, `[::1]:/x`, `rsync://...`: not a local path."""
    if value.startswith("rsync://"):
        return True
    head = value.split("/")[0]
    return ":" in head and not value.startswith((".", "/", "~"))


def operands(cmd: list[Word], value_opts: set[str], long_value: set[str] = frozenset()):
    """Yield (index, word, kind) for scp/rsync: kind is 'operand', 'value:<option>' or 'option'."""
    previous = None
    for at, w in enumerate(cmd[1:], 1):
        v = w.value
        if previous:
            yield at, w, "value:" + previous
            previous = None
        elif v.startswith("--"):
            name = v.split("=")[0]
            if "=" not in v and name in long_value:
                previous = name
            yield at, w, "option"
        elif v.startswith("-") and v != "-":
            letters = v[1:]
            if any(f"-{c}" in value_opts for c in letters[:-1]):
                raise Unsafe(f"option cluster {v}")
            if f"-{letters[-1:]}" in value_opts:
                previous = f"-{letters[-1]}"
            yield at, w, "option"
        else:
            yield at, w, "operand"


def classify(cmd: list[Word]) -> str | None:
    if not cmd:
        return None
    name = os.path.basename(cmd[0].value)
    if name in ("gh", "ssh"):
        return name
    if name in ("scp", "rsync"):
        opts = SCP_VALUE_OPTS if name == "scp" else RSYNC_VALUE_OPTS
        try:
            remote = any(kind == "operand" and remote_operand(w.value)
                         for _, w, kind in operands(cmd, opts, RSYNC_LONG_VALUE))
        except Unsafe:
            remote = True  # a network call we cannot rewrite: judged in rewrite()
        return name if remote else None
    if name == "git":
        i = 1
        while i < len(cmd) and cmd[i].value.startswith("-"):
            i += 2 if cmd[i].value in GIT_VALUE_OPTS else 1
        return "git" if i < len(cmd) and cmd[i].value in GIT_NETWORK else None
    if script_path(cmd):
        return "script"
    return None


def shell_script(path: str) -> bool:
    """Whether running the file directly runs bash or sh: its `#!` line names one of them, or it
    has none. A file that cannot be read counts as one (the call then fails as written too)."""
    try:
        with open(path, "rb") as handle:
            first = handle.readline(256).decode("utf-8", "replace")
    except OSError:
        return True
    if not first.startswith("#!"):
        return True
    words_ = first[2:].split()
    if words_ and os.path.basename(words_[0]) == "env":
        words_ = [w for w in words_[1:] if not w.startswith("-") and "=" not in w]
    return bool(words_) and os.path.basename(words_[0]) == "bash"


def script_faithful(cmd: list[Word], directory: str, cwd: str) -> bool:
    """Whether `bash "<absolute path>" ...` from `cwd` does what the call does from `directory`:
    the script runs under bash or sh either way, and the folder is the same or the user listed
    the script in `sandbox-scripts` as one that does not depend on its working folder."""
    at = 1 if os.path.basename(cmd[0].value) in SHELL_INTERPRETERS else 0
    if at and os.path.basename(cmd[0].value) != "bash":
        return False  # `sh x.sh` would become `bash x.sh`
    if ".." in cmd[at].value.split("/"):
        return False  # the shell resolves `..` through symlinks
    path = absolute(cmd[at].value, directory)
    if at == 0 and not shell_script(path):
        return False
    if os.path.realpath(directory) == os.path.realpath(cwd):
        return True
    for w in cmd[at + 1:]:  # arguments that may name files in the folder would name others
        v = w.value.split("=", 1)[1] if w.value.startswith("-") and "=" in w.value else w.value
        if relative_file(v) and ("/" in v or re.search(r"\.\w+$", v) or os.path.exists(
                os.path.join(directory, v))):
            return False
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in listed_scripts())


def script_forms(cmd: list[Word], directory: str) -> list[list[Word]]:
    """`bash "<absolute path>" ...`, and `bash <absolute path> ...` where the path needs no
    quotes: the forms an entry may be written in."""
    at = 1 if os.path.basename(cmd[0].value) in SHELL_INTERPRETERS else 0
    path = absolute(cmd[at].value, directory)
    forms = []
    if not re.search(r'["$`\\!]', path):
        forms.append([quote("bash"), Word(f'"{path}"', path)] + cmd[at + 1:])
    if quote(path).raw == path:
        forms.append([quote("bash"), Word(path, path)] + cmd[at + 1:])
    return forms


def script_path(cmd: list[Word]) -> Word | None:
    """The script word of a call by path (`tools/remote/wait.sh`, `"<dir>/bin/remote-ssh"`,
    directly or by bash/sh). Which scripts count is up to the settings: judge() keeps only those
    whose `bash "<absolute path>"` form matches an excluded entry."""
    at = 1 if os.path.basename(cmd[0].value) in ("bash", "sh") and len(cmd) > 1 else 0
    v = cmd[at].value
    return cmd[at] if ("/" in v and not v.startswith("-") and "$" not in cmd[at].raw
                       and not globbed(cmd[at])) else None


GH_VALUE_FLAGS = {"--json", "-q", "--jq", "-t", "--template", "-R", "--repo", "-b", "--body",
                  "-F", "--body-file", "-T", "--title", "-B", "--base", "-H", "--head", "-l",
                  "--label", "-a", "--assignee", "-m", "--milestone", "-p", "--project", "-r",
                  "--reviewer", "-L", "--limit", "-s", "--state", "-S", "--search", "-A",
                  "--author", "-i", "--interval", "-D", "--dir", "-n", "--notes",
                  "--notes-file", "--target", "--input", "-X", "--method", "-f", "--raw-field",
                  "--field", "--env-file", "-e", "--env", "-o", "--org", "-u", "--user", "-c",
                  "--color", "-w", "--workflow", "-j", "--job", "--ref", "--branch",
                  "--notes-start-tag", "--discussion-category", "--add-label", "--remove-label",
                  "--add-assignee", "--remove-assignee", "--add-reviewer", "--remove-reviewer",
                  "--add-project", "--remove-project", "--subject", "--match-head-commit",
                  "--author-email"}


def gh_flags_and_positionals(cmd: list[Word], start: int) -> tuple[list[Word], list[int]]:
    """The flag words and the indices of positional words from `start` on; the value after a
    flag that takes one (GH_VALUE_FLAGS) is neither."""
    flags, positionals, skip = [], [], False
    for i in range(start, len(cmd)):
        v = cmd[i].value
        if skip:
            skip = False
        elif v == "--":
            positionals += list(range(i + 1, len(cmd)))
            break
        elif v.startswith("-") and v != "-":
            flags.append(cmd[i])
            skip = "=" not in v and v in GH_VALUE_FLAGS
        else:
            positionals.append(i)
    return flags, positionals


def gh_flag_value(cmd: list[Word], *names: str) -> bool:
    """Whether a flag is given in any spelling: `-R x`, `-Rx`, `-R=x`, `--repo x`, `--repo=x`;
    a flag's value (`--title "-Rough"`) is not a flag."""
    for w in gh_flags_and_positionals(cmd, 1)[0]:
        v = w.value
        for name in names:
            if v == name or v.startswith(name + "="):
                return True
            if len(name) == 2 and not name.startswith("--") and v.startswith(name) and v[2:3] != "-":
                return True
    return False


GH_BODY = {("issue", "create"), ("issue", "edit"), ("issue", "comment"), ("pr", "create"),
           ("pr", "edit"), ("pr", "comment"), ("pr", "review"), ("pr", "merge")}  # -b, --body
GH_TITLE = {("issue", "create"), ("issue", "edit"), ("pr", "create"), ("pr", "edit"),
            ("release", "create"), ("release", "edit")}  # -t, --title
# The short switches (no value) of those subcommands, per `gh <group> <sub> --help` (gh 2.101.0):
# several take a value elsewhere (GH_VALUE_FLAGS: `-e` is `--env` in `gh secret`), and read as one
# here they would swallow a `-b`/`-t` that follows.
GH_SWITCHES = {("issue", "create"): {"-e", "-w"}, ("issue", "comment"): {"-e", "-w"},
               ("pr", "comment"): {"-e", "-w"}, ("pr", "create"): {"-d", "-e", "-f", "-w"},
               ("pr", "review"): {"-a", "-c", "-r"}, ("pr", "merge"): {"-d", "-m", "-r", "-s"},
               ("release", "create"): {"-d", "-p"}}
# Their long flags that take a value but are not in GH_VALUE_FLAGS (same --help).
GH_BODY_VALUE_FLAGS = {"--attach", "--type", "--parent", "--blocked-by", "--blocking", "--recover",
                       "--add-blocked-by", "--add-blocking", "--add-sub-issue",
                       "--remove-blocked-by", "--remove-blocking", "--remove-sub-issue", "--tag"}


def gh_backticks(cmd: list[Word]) -> tuple[list[Word], set[str]]:
    """A gh body or title holding a backtick (#208), which keeps the whole call inside: the body
    becomes `--body-file "<file>"`, the title the placeholder `'<title>'` for the agent to write
    without backticks (gh has no title file, and a title rewritten here could expand otherwise).
    Returns the command and which of "body" and "title" changed."""
    if len(cmd) < 3 or os.path.basename(cmd[0].value) != "gh":
        return cmd, set()
    pair = (cmd[1].value, cmd[2].value)
    names = {}
    if pair in GH_BODY:
        names.update({"--body": "body", "-b": "body"})
    if pair in GH_TITLE:
        names.update({"--title": "title", "-t": "title"})
    switches = GH_SWITCHES.get(pair, set())
    takes_value = (GH_VALUE_FLAGS | GH_BODY_VALUE_FLAGS) - switches
    out, changed, i = list(cmd[:3]), set(), 3
    while i < len(cmd):
        w, v = cmd[i], cmd[i].value
        if v == "--":
            out += cmd[i:]
            break
        # flag: -b, -t, --body or --title; lead: switches grouped before it (`-r` of `-rb x`);
        # value: the word holding its value, the same word when attached (`--body=x`, `-rbx`)
        flag, lead, value, step = None, "", None, 1
        if v in names and i + 1 < len(cmd):  # `--body x`, `-b x`
            flag, value, step = v, cmd[i + 1], 2
        elif v.startswith("--"):
            if v.split("=", 1)[0] in names and "=" in v:  # `--body=x`
                flag, value = v.split("=", 1)[0], w
            elif v in takes_value:
                out += cmd[i:i + 2]  # another flag's value is not a flag
                i += 2
                continue
        elif v.startswith("-") and len(v) > 1:  # short flags, grouped as pflag reads them
            j = 1
            while j < len(v) and "-" + v[j] in switches:
                j += 1
            if j < len(v) and "-" + v[j] in names:  # `-bx`, `-b=x`, `-rb x`, `-rbx`
                flag, lead = "-" + v[j], v[:j] if j > 1 else ""
                if j + 1 < len(v):
                    value = w
                elif i + 1 < len(cmd):
                    value, step = cmd[i + 1], 2
                else:
                    flag = None
            elif j == len(v) - 1 and "-" + v[j] in takes_value:  # `-m x`, `-dm x`
                out += cmd[i:i + 2]
                i += 2
                continue
        if flag and "`" in value.raw:
            kind = names[flag]
            changed.add(kind)
            if kind == "body":
                out += [Word(f, f) for f in (lead, "--body-file") if f] + [quote("<file>")]
            else:
                out += [Word(f, f) for f in (lead, flag) if f] + [Word("'<title>'", "<title>")]
        else:
            out += cmd[i:i + step]
        i += step
    return out, changed


def gh_files(cmd: list[Word], group: str | None, sub: str | None, directory: str) -> list[Word]:
    """File arguments made absolute: --body-file, --notes-file, --input, --dir (also -F for
    issue/pr/release bodies, -D for downloads), `-F key=@file` for api, release upload files."""
    file_flags = {"--body-file", "--notes-file", "--input", "--dir", "--env-file"}
    if group in ("issue", "pr", "release"):
        file_flags.add("-F")
    if group in ("run", "release"):
        file_flags.add("-D")
    if group in ("secret", "variable"):
        file_flags.add("-f")
    out, previous = [], None
    upload = group == "release" and sub in ("upload", "create")
    assets = set(gh_flags_and_positionals(cmd, 1)[1][3:]) if upload else set()  # after the tag
    for i, w in enumerate(cmd):
        v = w.value
        if previous:
            out.append(local_path(w, directory))
            previous = None
            continue
        name = v.split("=")[0]
        if v in file_flags:
            previous = v
        elif name in file_flags and "=" in v:
            w = attached_path(w, name + "=", v.split("=", 1)[1], directory)
        elif group in ("api", "workflow") and re.fullmatch(r"[^=]+=@.*", v) and cmd[i - 1].value in (
                "-F", "--field"):
            key, path = v.split("=@", 1)
            w = attached_path(w, key + "=@", path, directory)
        elif i in assets:  # release upload|create TAG files, `file#label`
            path, hashed, label = v.partition("#")
            if not hashed:
                w = local_path(w, directory)
            elif "$" in w.raw or "`" in w.raw or path.startswith("~"):
                raise Unsafe("a computed release file")
            elif not path.startswith("/"):
                w = quote(local_path(Word(path, path), directory).value + "#" + label)
        out.append(w)
    return out


def rewrite_gh(cmd: list[Word], directory: str, same: bool) -> list[Word]:
    if len(cmd) < 2:
        raise Unsafe("bare gh")
    if cmd[1].value.startswith("-"):
        if all(w.value in ("--version", "--help", "-h") for w in cmd[1:]):
            return cmd
        raise Unsafe("gh with a leading flag")
    group = cmd[1].value
    sub = cmd[2].value if len(cmd) > 2 and not cmd[2].value.startswith("-") else None
    sub = "create" if sub == "new" else sub  # gh's alias
    if (group, sub) in GH_FOLDER_BOUND or group in ("extension", "codespace", "gist"):
        raise Unsafe("gh acts on the folder")
    if group == "pr" and sub == "create" and (any(
            w.value.startswith("--fill") for w in cmd) or gh_flag_value(cmd, "-f")):
        raise Unsafe("gh pr create --fill reads the folder's commits")
    if group in ("pr", "issue") and sub == "create" and gh_flag_value(
            cmd, "-T", "--template", "--recover"):
        raise Unsafe("a template or recovery file looked up in the folder")
    if group == "pr" and sub == "merge" and not same and gh_flag_value(cmd, "-d", "--delete-branch"):
        raise Unsafe("gh pr merge --delete-branch also deletes the folder's branch")
    if group == "issue" and sub == "develop" and gh_flag_value(cmd, "--checkout", "-c"):
        raise Unsafe("gh issue develop --checkout")
    if sub == "download" and group in ("run", "release") and not gh_flag_value(cmd, "-D", "--dir"):
        raise Unsafe("a download into the folder")
    for w in cmd:
        if substituted(w):
            prev = cmd[cmd.index(w) - 1].value
            m = re.fullmatch(r'"?\$\(cat\s+([^\s)$`\'"\\]+)\)"?', w.raw)
            if not (m and prev in ("--body", "-b")):
                raise Unsafe("$(...) in a gh argument")
    out = []
    for i, w in enumerate(cmd):  # --body "$(cat f)" -> --body-file f
        m = re.fullmatch(r'"?\$\(cat\s+([^\s)$`\'"\\]+)\)"?', w.raw)
        if m and out and out[-1].value in ("--body", "-b"):
            out[-1] = Word("--body-file", "--body-file")
            path = m.group(1)
            out.append(quote(os.path.expanduser(path) if path.startswith("~") else path))
        else:
            out.append(w)
    cmd = out
    if same:
        return cmd
    cmd = gh_files(cmd, group, sub, directory)
    if group in GH_FOLDER_FREE:
        return cmd
    named = group in GH_REPO_FLAG and gh_flag_value(cmd, "-R", "--repo")
    headless = group == "pr" and sub == "create" and not gh_flag_value(cmd, "-H", "--head")
    if named and not headless or (
            group == "api" and len(cmd) > 2
            and not re.search(r"\{\w+\}|/:\w", " ".join(w.value for w in cmd))):
        return cmd  # the call names its repository itself, whatever the folder holds
    repo = gh_repo(directory)
    if named:  # `gh pr create -R`: its head is still the folder's branch
        if not repo or not any(re.fullmatch(r"(-R|--repo)?=?" + re.escape(repo), w.value, re.I)
                               for w in cmd[3:]):
            raise Unsafe("gh pr create -R for a repository the folder may be a fork of")
        return cmd[:3] + [quote("--head"), quote(folder_branch(directory, repo))] + cmd[3:]
    if not repo:
        raise Unsafe("not certain which repository gh would pick in the folder")
    if group == "api":
        positional = None
        skip = False
        for i, w in enumerate(cmd[2:], 2):
            if skip:
                skip = False
            elif w.value in GH_API_VALUE_OPTS:
                skip = True
            elif not w.value.startswith("-"):
                positional = i
                break
        if positional is None:
            raise Unsafe("gh api without an endpoint")
        if any(re.search(r"\{(owner|repo|branch)\}|/:(owner|repo|branch)\b", w.value) for i, w in enumerate(cmd)
               if i != positional):
            raise Unsafe("a placeholder outside the endpoint")
        endpoint = re.sub(r"(?<=/):(owner|repo|branch)\b", r"{\1}", cmd[positional].raw)
        if "{branch}" in endpoint:
            branch = git_out(directory, "branch", "--show-current")
            if not branch:
                raise Unsafe("no current branch")
            endpoint = endpoint.replace("{branch}", branch)
        owner, name = repo.split("/")
        endpoint = endpoint.replace("{owner}", owner).replace("{repo}", name)
        return cmd[:positional] + [Word(endpoint, dequote(endpoint))] + cmd[positional + 1:]
    if group == "repo":
        if sub not in GH_REPO_ARG:
            raise Unsafe("gh repo subcommand")
        at = 3
        if at < len(cmd) and not cmd[at].value.startswith("-"):
            return cmd  # the repository is named
        return cmd[:at] + [quote(repo)] + cmd[at:]
    if group not in GH_REPO_FLAG:
        raise Unsafe("unknown gh command")
    at = 3 if sub else 2
    extra = []
    if group == "pr" and sub in GH_PR_SELECTOR and not gh_flags_and_positionals(cmd, at)[1]:
        if sub not in GH_PR_READ:
            raise Unsafe("a change to the pull request of the folder's branch")
        extra.append(quote(folder_branch(directory, repo)))
    extra += [quote("-R"), quote(repo)]
    if headless:
        extra += [quote("--head"), quote(folder_branch(directory, repo))]
    return cmd[:at] + extra + cmd[at:]


def rewrite_copy(kind: str, cmd: list[Word], directory: str) -> list[Word]:
    value_opts = SCP_VALUE_OPTS if kind == "scp" else RSYNC_VALUE_OPTS
    out = list(cmd)
    for at, w, role in operands(cmd, value_opts, RSYNC_LONG_VALUE if kind == "rsync" else set()):
        v = w.value
        if kind == "rsync" and role == "option" and (
                v == "--relative" or (not v.startswith("--") and "R" in v[1:])):
            raise Unsafe("rsync --relative keeps the path as written")
        if kind == "rsync" and (role in ("value:-f", "value:--filter") or v.startswith(
                "--filter=")) and re.match(r"\s*(merge|dir-merge|[.:])", v.split("=", 1)[-1]
                                           if role == "option" else v):
            raise Unsafe("an rsync filter that reads a rules file")
        if role == "operand" and not remote_operand(v):
            out[at] = local_path(w, directory)
        elif role in ("value:-i", "value:-F") or role[6:] in RSYNC_LONG_FILE:
            out[at] = local_path(w, directory)
        elif role == "value:-o":
            if not ssh_option_faithful(v):
                raise Unsafe("an ssh option the rewrite cannot place")
        elif role == "value:-S" and kind == "scp":
            if "/" in v and relative_file(v):
                raise Unsafe("a relative ssh program")
        elif role in ("value:-e", "value:--rsh") and kind == "rsync":
            if not ssh_line_faithful(v):
                raise Unsafe("an rsync remote shell the rewrite cannot place")
        elif role == "option" and kind == "rsync" and v.startswith("--"):
            name = v.split("=")[0]
            if name == "--rsh" and "=" in v and not ssh_line_faithful(v.split("=", 1)[1]):
                raise Unsafe("an rsync remote shell the rewrite cannot place")
            if "=" in v and name in RSYNC_LONG_FILE:
                out[at] = attached_path(w, name + "=", v.split("=", 1)[1], directory)
            elif "=" not in v and name not in RSYNC_LONG_VALUE | RSYNC_LONG_FLAG:
                raise Unsafe(f"unknown rsync option {name}")
    return out


def ssh_file_value(option: str, value: str) -> bool:
    """Whether an ssh option's value is a file relative to the working folder."""
    return relative_file(value) and not (option == "-S" and value.lower() == "none")


def ssh_option_faithful(value: str) -> bool:
    """An ssh `-o` value that means the same from another folder."""
    m = re.match(r"\s*([A-Za-z0-9]+)\s*(?:=|\s)\s*(.*)", value, re.S)
    if not m:
        return False
    key, setting = m.group(1).lower(), m.group(2).strip().strip("\"'")
    if key in SSH_COMMAND_KEYS:
        return False
    if key in SSH_FILE_KEYS:
        return setting.startswith(("/", "~", "%d")) or setting.lower() == "none"
    return True


def ssh_options(cmd: list[Word]):
    """Yield (index, word, option, value word or None, attached value) over ssh's options, up to
    the destination; Unsafe for a value option without its value."""
    i = 1
    while i < len(cmd):
        w = cmd[i]
        v = w.value
        if not v.startswith("-") or v == "-":
            return
        letters, found = v[1:], False
        for k, c in enumerate(letters):
            option = "-" + c
            if option in SSH_VALUE_OPTS:
                attached = letters[k + 1:]
                if not attached and i + 1 >= len(cmd):
                    raise Unsafe("an ssh option without its value")
                yield i, w, option, None if attached else cmd[i + 1], attached
                i += 0 if attached else 1
                found = True
                break
        if not found:
            yield i, w, None, None, ""
        i += 1


def ssh_line_faithful(line: str) -> bool:
    """rsync's `-e` command: plain ssh whose options mean the same from another folder."""
    try:
        tokens = [Word(t, t) for t in shlex.split(line)]
    except ValueError:
        return False
    if not tokens or os.path.basename(tokens[0].value) != "ssh":
        return False
    try:
        options = list(ssh_options(tokens))
    except Unsafe:
        return False
    if len(options) != len(tokens) - 1 - sum(1 for o in options if o[3] is not None):
        return False  # words after the options: not a plain remote shell
    for _, _, option, value, attached in options:
        text = attached or (value.value if value else "")
        if option in SSH_FILE_OPTS and ssh_file_value(option, text):
            return False
        if option == "-o" and not ssh_option_faithful(text):
            return False
    return True


def rewrite_ssh(cmd: list[Word], directory: str) -> list[Word]:
    """ssh with its file options absolute; the destination and remote command as written."""
    out, end = [cmd[0]], 1
    for i, w, option, value, attached in ssh_options(cmd):
        out.append(w)
        end = i + 1
        text = attached or (value.value if value else "")
        if option == "-o" and not ssh_option_faithful(text):
            raise Unsafe("an ssh option the rewrite cannot place")
        if option in SSH_FILE_OPTS and ssh_file_value(option, text):
            if attached:
                raise Unsafe("a relative ssh file the rewrite cannot place")
            value = local_path(value, directory)
        if value is not None:
            out.append(value)
            end = i + 2
    if end + 1 < len(cmd) and cmd[end + 1].value.startswith("-"):
        raise Unsafe("ssh reads options after the destination too")
    return out + cmd[end:]


def git_where(cmd: list[Word]) -> tuple[list[tuple[str, str]], int]:
    """git's `-C`, `--git-dir` and `--work-tree` before the subcommand, as (option, literal
    value) pairs, and the subcommand's index; Unsafe for any other global option (`-c` and the
    like change what git does) or a value the shell computes."""
    pairs, i = [], 1
    while i < len(cmd) and cmd[i].value.startswith("-"):
        name, eq, attached = cmd[i].raw.partition("=")
        if name in ("--git-dir", "--work-tree") and eq:
            raw, i = attached, i + 1
        elif cmd[i].value in GIT_WHERE_OPTS and i + 1 < len(cmd):
            name, raw, i = cmd[i].value, cmd[i + 1].raw, i + 2
        else:
            raise Unsafe(f"the git option {cmd[i].value}")
        value = dequote(raw)
        if re.search(r"[$`]", raw) or not value or value.startswith("~") and (
                eq or not raw.startswith("~")):  # the shell keeps `~` after `=` and in quotes
            raise Unsafe("a computed or literal-tilde git folder")
        if name == "-C" and ".." in value.split("/"):  # git follows a symlink before `..`
            raise Unsafe("`..` in a -C folder")
        pairs.append((name, os.path.expanduser(value) if raw.startswith("~") else value))
    return pairs, i


def where_args(pairs: tuple[tuple[str, str], ...]) -> list[str]:
    args = []
    for name, value in pairs:
        args += [name, value] if name == "-C" else [f"{name}={value}"]
    return args


def git_repository(directory: str, pairs: tuple[tuple[str, str], ...]) -> tuple[str, str, str]:
    """(git dir, common dir, top level or '') of what git finds in `directory` with these
    options; Unsafe when it finds no repository."""
    args = where_args(pairs)
    found = git_out(directory, *args, "rev-parse", "--path-format=absolute", "--absolute-git-dir",
                    "--git-common-dir").splitlines()
    if len(found) != 2:
        raise Unsafe("no repository there")
    top = git_out(directory, *args, "rev-parse", "--show-toplevel")
    return (os.path.realpath(found[0]), os.path.realpath(found[1]),
            os.path.realpath(top) if top else "")


def git_folder(directory: str, pairs: list[tuple[str, str]]) -> str:
    """The folder git works in after its `-C` options."""
    for name, value in pairs:
        if name == "-C":
            directory = absolute(value, directory)
    return os.path.realpath(directory)


def git_arguments(sub: str, args: list[Word]) -> tuple[set[str], list[str]]:
    """The options and the positional words of a network subcommand; Unsafe for an option this
    hook does not know to mean the same from another worktree."""
    known, options, positional, i = GIT_FLAGS.get(sub, set()), set(), [], 0
    while i < len(args):
        v = args[i].value
        if v == "--":
            positional += [w.value for w in args[i + 1:]]
            break
        if v.startswith("--"):
            name, eq, value = v.partition("=")
            if name not in known or (eq and name == "--force-with-lease"
                                     and WORKTREE_REF.search(value)):
                raise Unsafe(f"the {sub} option {v}")
            options.add(name)
            i += 2 if name in GIT_TAKES_VALUE and not eq else 1
        elif v.startswith("-") and len(v) > 1:
            letters = [f"-{c}" for c in v[1:]]
            if any(c not in known for c in letters) or any(
                    c in GIT_TAKES_VALUE for c in letters[:-1]):
                raise Unsafe(f"the {sub} option {v}")
            options.update(letters)
            i += 2 if letters[-1] in GIT_TAKES_VALUE else 1
        else:
            positional.append(v)
            i += 1
    return options, positional


def fixed_url(value: str) -> bool:
    """A repository URL that names the same repository from every folder: a URL with a scheme
    (`file://` only with an absolute path), `host:path`, an absolute path or `~/…`."""
    if value.startswith("file://"):
        return value.startswith("file:///")
    return (value.startswith(("/", "~")) or remote_operand(value)
            or bool(re.match(r"[A-Za-z][A-Za-z0-9+.-]*://", value)))


def git_remote(value: str, session: str) -> bool:
    """A remote the same from every folder: a fixed URL, or a configured remote whose every
    URL and push URL is one (a relative one names another repository from another folder)."""
    lines = [line.split() for line in git_out(session, "remote", "-v").splitlines()]
    urls = [parts[1] for parts in lines if len(parts) >= 2 and parts[0] == value]
    return all(fixed_url(u) for u in urls) if urls else fixed_url(value)


HERE = os.path.dirname(os.path.abspath(__file__))


@functools.lru_cache(maxsize=1)
def template_blobs() -> frozenset[str]:
    """The git blob ids of every version of templates/pre-push in the clone this script lives
    in (its history, and the file as it is now): an installed hook equal to one of them is the
    agentic-github-flow pre-push hook, whatever version the repository copied."""
    root = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
    blobs = set()
    try:
        with open(os.path.join(root, "templates", "pre-push"), "rb") as handle:
            blobs.add(blob_id(handle.read()))
    except OSError:
        pass
    for line in git_out(root, "log", "--format=", "--raw", "--no-abbrev", "--",
                        "templates/pre-push").splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[0].startswith(":"):
            blobs.update(p for p in parts[2:4] if p.strip("0"))
    return frozenset(blobs)


def blob_id(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


@functools.lru_cache(maxsize=1)
def personal_data():
    """The personal-data guard beside this file, the owner of `exempt-dirs`."""
    spec = importlib.util.spec_from_file_location(
        "pre_tool_personal_data", os.path.join(HERE, "pre_tool_personal_data.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def hooks_alike(sub: str, hooks_dir: str, target_top: str, session_top: str) -> bool:
    """Whether the repository's hooks do the same for this command run from the session's
    worktree as from the other one (review of #140, finding 2; the maintainer chose (b)): no
    reference-transaction hook, and for a push no pre-push hook or the agentic-github-flow one,
    which reads refs and objects only, apart from its personal-data check, which `exempt-dirs`
    switches off by the worktree's folder: both worktrees must be treated alike there."""
    if os.path.lexists(os.path.join(hooks_dir, "reference-transaction")):
        return False
    pre_push = os.path.join(hooks_dir, "pre-push")
    if sub != "push" or not os.path.lexists(pre_push):
        return True
    try:
        with open(pre_push, "rb") as handle:
            if blob_id(handle.read()) not in template_blobs():
                return False
        return bool(target_top) and all(alike_exempt(target_top, session_top, project)
                                        for project in (os.environ.get("CLAUDE_PROJECT_DIR"),
                                                        None))
    except Exception:  # unreadable hook, a missing or failing personal-data guard
        return False


def alike_exempt(target_top: str, session_top: str, project: str | None) -> bool:
    """Both worktrees alike in `exempt-dirs` with CLAUDE_PROJECT_DIR as given: the hook judges
    with Claude Code's variable set, the pre-push hook of a push from Bash runs without it
    (review of #140, finding 3 of the second round), so the guard asks under both."""
    saved = os.environ.pop("CLAUDE_PROJECT_DIR", None)
    try:
        if project:
            os.environ["CLAUDE_PROJECT_DIR"] = project
        exempt = personal_data().exempt_session
        return exempt(target_top) == exempt(session_top)
    finally:
        os.environ.pop("CLAUDE_PROJECT_DIR", None)
        if saved is not None:
            os.environ["CLAUDE_PROJECT_DIR"] = saved


def no_submodules(common: str, *tops: str) -> None:
    """Unsafe when the repository has submodules or either work tree a `.gitmodules`: git reads
    it from the work tree it runs in, which differs between the two."""
    if os.path.isdir(os.path.join(common, "modules")) or any(
            top and os.path.exists(os.path.join(top, ".gitmodules")) for top in tops):
        raise Unsafe("submodules")


def same_hooks(sub: str, cwd: str, common: str, target_top: str, session_top: str) -> None:
    """Unsafe unless the hooks git runs for `sub` in `target_top` do the same in `session_top`."""
    hooks = git_out(cwd, "config", "core.hooksPath")
    if hooks and not os.path.isabs(os.path.expanduser(hooks)):
        raise Unsafe("hooks found relative to the worktree")
    if not hooks_alike(sub, os.path.expanduser(hooks) if hooks else
                       os.path.join(common, "hooks"), target_top, session_top):
        raise Unsafe("a hook that may do otherwise in the session's worktree")


def lone_git(cmd: list[Word], directory: str, cwd: str, fetch_head: bool) -> list[Word]:
    """`git <subcommand> …` run from `cwd` where it does the same as `cmd` run from `directory`;
    Unsafe when that cannot be shown.

    The session's own folder: always the same. The same worktree from another folder (a
    subfolder, `--git-dir`): the same HEAD and upstream, so only a relative path, pull (it
    changes the folder's files) and unknown options pass. Another worktree of the same
    repository: branches, tags, remotes, hooks and the shallow file are shared, HEAD, its
    upstream and FETCH_HEAD are not; so it needs an explicit remote, a refspec or `--all`-like
    option for push, refs that are not per-worktree, no pull, no FETCH_HEAD read anywhere in
    the call, no submodules and no per-worktree configuration."""
    pairs, at = git_where(cmd)
    sub, args = cmd[at].value, cmd[at + 1:]
    here = os.path.realpath(cwd)
    if git_folder(directory, pairs) == here and all(name == "-C" for name, _ in pairs):
        return [cmd[0]] + cmd[at:]
    target = git_repository(directory, tuple(pairs))
    session = git_repository(cwd, ())
    if target[1] != session[1]:
        raise Unsafe("another repository")
    if sub == "pull":
        raise Unsafe("pull changes the other folder's files")
    options, positional = git_arguments(sub, args)
    remote = positional[0] if positional else None
    if remote is not None and not git_remote(remote, cwd):
        raise Unsafe("a local path or an unknown remote")
    if sub == "push" and any(name == "--work-tree" for name, _ in pairs):
        raise Unsafe("the push's hooks would run in another work tree")
    if target[0] == session[0]:
        if target[2] != session[2]:  # `--git-dir` alone: git's hooks run in the folder it is in
            same_hooks(sub, cwd, session[1], target[2], session[2])
            no_submodules(session[1], target[2], session[2])
        return [cmd[0]] + cmd[at:]
    # another worktree of the same repository
    if remote is None and not (sub == "fetch" and "--all" in options):
        raise Unsafe("the remote depends on the other worktree's branch")
    if sub == "fetch" and fetch_head:
        raise Unsafe("FETCH_HEAD is each worktree's own")
    if "--multiple" in options and not all(git_remote(p, cwd) for p in positional):
        raise Unsafe("fetch --multiple with an unknown remote")
    refs = positional[1:] if "--multiple" not in options else []
    if sub == "push" and not refs and not options & GIT_EVERY_REF:
        raise Unsafe("what is pushed depends on the other worktree's branch")
    for ref in refs if sub != "ls-remote" else []:
        if ref == "tag":
            continue
        src, _, dst = ref.lstrip("+").partition(":")
        if WORKTREE_REF.search(src) or WORKTREE_REF.search(dst):
            raise Unsafe("a per-worktree ref")
        if sub == "fetch" and dst and not dst.startswith(("refs/remotes/", "refs/tags/")):
            raise Unsafe("fetch into a local branch")
    if git_out(cwd, "config", "--bool", "extensions.worktreeConfig") == "true" and any(
            key not in WORKTREE_LOCAL_KEYS
            for folder, args in ((directory, where_args(tuple(pairs))), (cwd, []))
            for key in git_out(folder, *args, "config", "--worktree", "--name-only",
                               "--list").lower().splitlines()):
        raise Unsafe("per-worktree configuration")
    if re.search(r"^includeif\.(onbranch|gitdir)", git_out(
            cwd, "config", "--name-only", "--get-regexp", r"^includeif\."), re.M | re.I):
        raise Unsafe("configuration included per branch or folder")
    same_hooks(sub, cwd, session[1], target[2], session[2])
    no_submodules(session[1], target[2], session[2])
    return [cmd[0]] + cmd[at:]


def rewrite_git(cmd: list[Word], directory: str, cwd: str, fetch_head: bool) -> list[Word]:
    """The lone git call that does the same from `cwd`, else the call with `-C <directory>`,
    which matches no entry (measured) and so is only named, never asked for."""
    try:
        return lone_git(cmd, directory, cwd, fetch_head)
    except Unsafe:
        return [cmd[0], quote("-C"), quote(directory)] + cmd[1:]


def same_branch(command: str, cmd: list[Word], new: list[Word], directory: str) -> None:
    """Unsafe when the rewrite filled in the folder's branch and the call itself switches it."""
    if re.search(r"\bgit\s([^;&|\n]*\s)?(switch|checkout|branch\s+-[mM])(\s|$)|"
                 r"\bgh\s+pr\s+checkout\b", unquoted(command)):
        branch = git_out(directory, "branch", "--show-current")
        if branch in {w.value for w in new} - {w.value for w in cmd}:
            raise Unsafe("the call switches the branch first")


def rewrite(kind: str, cmd: list[Word], directory: str, cwd: str,
            fetch_head: bool = False) -> list[Word]:
    """The command as a lone call that does the same from `cwd`; Unsafe when there is none."""
    same = os.path.realpath(directory) == os.path.realpath(cwd)
    if kind == "git":
        return rewrite_git(cmd, directory, cwd, fetch_head)
    if kind == "gh":
        return rewrite_gh(cmd, directory, same)
    if kind == "script":
        forms = script_forms(cmd, directory)
        if not forms:
            raise Unsafe("a script path that cannot be quoted plainly")
        return forms[0]
    if same:
        return cmd
    if kind in ("scp", "rsync"):
        return rewrite_copy(kind, cmd, directory)
    return rewrite_ssh(cmd, directory)


# --- the decision ------------------------------------------------------------------------------

def parse_part(part: dict) -> list[Word]:
    if part["heredoc"] and "<<" in part["text"]:
        return heredoc_part(part["text"])
    return words(part["text"])


CD_OPS = ("&&", ";", "\n")


def cd_target(tokens: list[str], directory: str) -> str:
    """The folder a literal `cd <dir>` moves to from `directory`; Unsafe for any other cd."""
    target = re.sub(r"^\$(HOME\b|\{HOME\})", lambda _: os.path.expanduser("~"),
                    tokens[1] if len(tokens) == 2 else "")
    if len(tokens) != 2 or target in ("-", "") or re.search(r"[$`*?\[]", target):
        raise Unsafe("a computed or relative-history cd")
    return absolute(target, directory)


def judge(command: str, cwd: str, patterns: list[str] | None = None,
          escape: bool = False) -> str | None:
    """The refusal reason for `command` run from `cwd`, or None when it passes. `escape`: the call
    asks to leave the sandbox (`dangerouslyDisableSandbox`)."""
    patterns = excluded_patterns() if patterns is None else patterns
    if not patterns:
        return None
    if len(command) > MAX_INPUT:
        return long_input(command, patterns)
    text = gg.strip_heredocs(command)[0]
    try:
        whole = scan(text)
    except Unparsed:
        whole = None
    loose = loose_match(whole or [], patterns)  # with its comments, which an entry's `*` can span
    if loose:
        return loose
    try:
        parts = scan(strip_comments(text))
    except Unparsed:
        return None
    if runs_outside(command, parts, patterns):
        return needless_escape(command) if escape and whole and runs_outside(
            command, whole, patterns) else None
    found = judge_moved(command, parts, cwd, patterns)
    if found or escape:  # no faithful lone form: the person's permission mode judges the escape
        return found
    return judge_kept(command, parts, cwd, patterns)


def named_once(command: str):
    """Tells of a name whether it stands once in the command, beside its uses as `$name`: only
    then is its one assignment its value."""
    counts = collections.Counter(re.findall(r"(?<![\w${])[A-Za-z_]\w*", command))
    return lambda name: counts[name] == 1


def judge_moved(command: str, parts: list[dict], cwd: str, patterns: list[str]) -> str | None:
    """Kinds 1 to 4 of the header: a call whose network commands all have a lone form that does
    the same, whether or not it asks to leave the sandbox."""
    directory, i = cwd, 0
    while i < len(parts):
        try:
            tokens = [w.value for w in words(parts[i]["text"])]
        except Unparsed:
            tokens = []
        if not tokens or tokens[0] != "cd" or parts[i]["op"] not in CD_OPS:
            break
        try:
            directory = cd_target(tokens, directory)
        except Unsafe:
            return None
        i += 1
    if i == len(parts):
        return None
    had_cd, rest = i > 0, parts[i:]
    found, known, lone_all, certain = [], {}, True, True
    chained = False  # the folder comes from a cd that ran only if what precedes it succeeded
    lost = False     # ... and that chain ended: the folder is not certain
    grouped = False  # a `{ ...; }` began, which may not run

    once = named_once(command)
    try:
        for n, part in enumerate(rest):
            tokens = parse_part(part)
            if tokens and (tokens[0].value in CONTROL or FUNCTION.match(part["text"])):
                return None
            if chained and rest[n - 1]["op"] not in ("&&", "|"):
                chained, lost = False, True
            grouped = grouped or bool(tokens) and tokens[0].value == "{"
            if tokens and tokens[0].value in ("cd", "pushd", "popd"):  # a later cd moves on
                if grouped or tokens[0].value != "cd" or part["op"] not in CD_OPS or (
                        n > 0 and rest[n - 1]["op"] not in CD_OPS):
                    raise Unsafe("a cd this hook cannot follow")
                directory = cd_target([w.value for w in tokens], "" if lost else directory)
                if not directory.startswith("/"):
                    raise Unsafe("a relative cd from an uncertain folder")
                lost = False
                chained = chained or (n > 0 and rest[n - 1]["op"] == "&&" and not certain)
                had_cd, lone_all = True, False
                certain = certain and part["op"] in CD_OPS
                continue
            # a part surely runs when every part before it is a cd or an assignment joined by
            # `&&`, `;` or a newline; only such an assignment, of a name used nowhere else, counts
            assigned_here = assignments(tokens)
            runs = certain and part["op"] not in ("|", "&")
            if OWN_LOGIN.search(unquoted(part["text"])):
                raise Unsafe("gh or git gets a login or configuration of its own")
            for name, value in assigned_here.items():
                if value is None or not runs or not once(name):
                    known.pop(name, None)
                else:
                    known[name] = value
            certain = runs and bool(assigned_here) and part["op"] in CD_OPS
            prefix, cmd, assigned = split_command(tokens)
            cmd = [fill(w, known) for w in cmd]
            kind = classify(cmd)
            cmd, ticked = gh_backticks(cmd) if kind == "gh" else (cmd, set())
            script_form = None
            if kind == "script":
                fitting = [f for f in script_forms(cmd, directory)
                           if matches(" ".join(w.raw for w in f), patterns)]
                if fitting and script_faithful(cmd, directory, cwd):
                    script_form = fitting[0]
                else:
                    kind = None  # no excluded entry, or not the same from the session's folder
            piped_in = n > 0 and rest[n - 1]["op"] == "|"
            if not kind:
                lone_all = False
                if MOVES.search(unquoted(part["text"])):  # `{ cd x`, `eval`, `command cd x`
                    chained, lost = False, True
                continue
            if lost:
                raise Unsafe("the folder is not certain")
            same = os.path.realpath(directory) == os.path.realpath(cwd)
            if part["op"] == "&":
                raise Unsafe("a network command in the background")
            if not same and any(globbed(w) for w in cmd):
                raise Unsafe("a glob the shell would expand against another folder")
            if assigned or prefix or piped_in or part["infile"] or part["outfile"]:
                raise Unsafe("input, output to a file, an assignment or a wrapper "
                             "(`command`, `exec`, `timeout`: the client does not exclude them)")
            if part["heredoc"] and (kind != "gh" or "<<" not in part["text"]):
                raise Unsafe("a here-document feeds the command")
            if any(substituted(w) for w in cmd) and kind != "gh":
                raise Unsafe("$(...) in the command")
            filters = []
            k = n
            while rest[k]["op"] == "|" and k + 1 < len(rest):  # what its output goes through
                k += 1
                ftokens = words(rest[k]["text"])
                if not ftokens or ftokens[0].value not in DISPLAY_FILTERS or rest[k]["outfile"] \
                        or (ftokens[0].value == "sort" and any(
                            w.value.startswith("--output") or (
                                re.match(r"-[^-]", w.value) and "o" in w.value)
                            for w in ftokens[1:])):
                    raise Unsafe("output piped into a command, or a filter that writes a file")
                filters.append(rest[k])
            new = prefix + (script_form or rewrite(kind, cmd, directory, cwd,
                                                   "FETCH_HEAD" in command))
            if kind == "gh":
                same_branch(command, cmd, new, directory)
            new = quote_braces(new)
            text = " ".join(w.raw for w in new[len(prefix):])
            ok = fits(text, patterns) and "`" not in text  # a backtick keeps it inside
            written_ok = (fits(" ".join(w.raw for w in cmd), patterns) and not filters
                          and not part["heredoc"] and not part["subst"] and not ticked)
            lone_all = lone_all and written_ok
            moved = kind == "git" and len(new) - len(prefix) < len(cmd)  # lost -C or --git-dir
            found.append((kind, new, ok, bool(filters), written_ok, moved, ticked))
    except (Unsafe, Unparsed):
        return None
    if not found:
        return None
    if had_cd:
        if not any(f[2] for f in found):
            return None  # e.g. only git for another folder: no form of it is excluded
    else:  # without a cd: a script outside its excluded form, git through -C or --git-dir, or
        # a gh body or title with a backtick
        if not any(ok and ((kind == "script" and not (written_ok and lone_all))
                           or (kind == "git" and moved) or ticked)
                   for kind, _, ok, _, written_ok, moved, ticked in found):
            return None
    return reason([Named(new, ok, filtered, ticked) for _, new, ok, filtered, _, _, ticked in found],
                  "chained" if had_cd else "script" if any(f[0] == "script" for f in found)
                  else "git", len(parts) > 1)


# --- a network command the call keeps in the sandbox (kind 5) ----------------------------------

LEADERS = {"do", "then", "else", "elif", "if", "while", "until", "!", "{"}
KEPT_KINDS = {"gh", "git"}  # the kinds the replay measured (see the header)
MOVES = re.compile(r"(^|[\s;&|)!])(cd|pushd|popd|eval)(\s|$)")
# variables that give gh or git a login or configuration of its own, set or unset
OWN_LOGIN = re.compile(r"(?<![\w${])(GH_[A-Z_]+|GITHUB_[A-Z_]*TOKEN|GIT_[A-Z_]+|HOME|XDG_CONFIG_HOME)"
                       r"(?=\+?=|\s|$)")
HEREDOC_BODY = re.compile(r"(<<-?[ \t]*(['\"]?)(\w+)\2[^\n]*)\n(?:.*?\n)??[ \t]*\3(?=[\s)]|$)", re.S)
MAX_NESTING = 8  # `$(...)` in `$(...)`: deeper ones are not read


def unquoted(text: str) -> str:
    """`text` with escaped characters and quoted strings left out."""
    return re.sub(r"'[^']*'|\"[^\"]*\"", "", re.sub(r"\\.", "", text))


def brace_trap(text: str) -> bool:
    """An unquoted `{` beside a quote or an unquoted `[`: such a call stays inside (measured)."""
    bare = unquoted(text)
    return "{" in bare and ("'" in text or '"' in text or "[" in bare)


def quote_braces(cmd: list[Word]) -> list[Word]:
    """The command with a word holding a literal unquoted brace (`repos/{owner}/{repo}/pulls`)
    in double quotes, where leaving it bare would keep the call inside."""
    if not brace_trap(" ".join(w.raw for w in cmd)):
        return cmd
    return [Word(f'"{w.raw}"', w.value) if re.fullmatch(r"[^\s'\"\\$`!,]*\{[^\s'\"\\$`!,]*", w.raw)
            and ".." not in w.raw else w for w in cmd]


def runs_outside(command: str, parts: list[dict], patterns: list[str]) -> bool:
    """Whether the client runs the whole call outside the sandbox by itself: every part matches
    an entry and nothing in the call keeps it inside."""
    return bool(parts) and "`" not in command and not brace_trap(command) and all(
        fits(p["text"], patterns) and p["op"] != "&"
        and not (p["outfile"] or p["infile"] or p["heredoc"] or p["subst"]) for p in parts)


def needless_escape(command: str) -> str:
    text = command.strip()
    shown = f":\n    {text}" if len(text.encode()) <= 300 else ", unchanged."
    return (f"Refused by the {REASON_MARKER}: every part of this call matches your "
            f"`sandbox.excludedCommands`, so it runs outside the sandbox without "
            f"`dangerouslyDisableSandbox`. Run the same call without that flag{shown}")


def substitution_bodies(text: str) -> list[str]:
    """The commands inside `$(...)` and `( ... )` of a part, outermost first."""
    bodies, stack, quote_ = [], [], ""
    i = 0
    while i < len(text):
        c = text[i]
        if quote_ == "'":
            quote_ = "" if c == "'" else quote_
        elif c == "\\":
            i += 1
        elif c == "'" and not (stack and stack[-1][1] == '"') and quote_ != '"':
            quote_ = "'"
        elif c == '"':
            quote_ = "" if quote_ == '"' else '"'
        elif c == "(" and (quote_ != '"' or text[i - 1:i] == "$"):
            stack.append((i + 1, quote_))
            quote_ = ""
        elif c == ")" and stack:
            start, quote_ = stack.pop()
            if not stack:
                bodies.append(text[start:i])
        i += 1
    return bodies


def ssh_remote(cmd: list[Word], directory: str) -> bool:
    """Whether a git network command certainly talks to a host over ssh, which the sandbox
    never lets through (measured); a local path works inside, https was not measured."""
    pairs, at = git_where(cmd)
    folder = git_folder(directory, pairs)
    urls, value, named = remote_urls(folder), False, None
    for w in cmd[at + 1:]:  # the first word that is no option and no option's value
        if value or w.value.startswith("-"):
            value = not value and w.value in GIT_TAKES_VALUE
        else:
            named = w.value
            break
    chosen = list(urls.values()) if named is None else [urls.get(named, named)]
    return bool(chosen) and all(u.startswith("ssh://") or (
        "://" not in u and remote_operand(u)) for u in chosen)


def judge_kept(command: str, parts: list[dict], cwd: str, patterns: list[str]) -> str | None:
    """Kind 5: a call that did not ask to leave the sandbox and holds a gh or git network
    command beside something that keeps it inside, where the replay saw it fail nearly always:
    refused with the first such command that has a lone form, else passed."""
    named = kept_commands(command, parts, cwd, patterns)
    alone = len(parts) == 1 and matches(parts[0]["text"], patterns) and brace_trap(command)
    others = len(parts) > 1 or any(p["subst"] for p in parts)
    return reason(named, "brace" if alone else "chained", others) if named else None


def certain_start(parts: list[dict], folder: str | None, once) -> tuple[list, str | None, dict]:
    """The `cd`s and assignments a call starts with, the only ones that surely ran: the folder
    each of them ran in, the folder after them (None: not certain) and the variables they set."""
    ran, known, i = [], {}, 0
    while i < len(parts):
        op = parts[i]["op"]
        try:
            tokens = words(parts[i]["text"])
        except Unparsed:
            break
        assigned = assignments(tokens)
        if tokens and tokens[0].value == "cd":
            ran.append(folder)
            try:
                folder = cd_target([w.value for w in tokens], folder or "")
            except Unsafe:
                return ran, None, known
            if op == "||" and i + 1 < len(parts) and re.fullmatch(
                    r"(exit|return)( \d+)?", parts[i + 1]["text"]):  # `cd <dir> || exit 1`
                ran.append(None)
                i += 1
                op = parts[i]["op"]
            if not os.path.isabs(folder) or not is_folder(folder) or op not in ("", *CD_OPS):
                return ran, None, known
        elif assigned and op in ("", *CD_OPS):
            ran.append(folder)
            known.update({n: v for n, v in assigned.items() if v is not None and once(n)})
            if op == "&&" and None in assigned.values():  # `x=$(...) &&`: it may have failed
                break
        else:
            break
        i += 1
    return ran, folder, known


def is_folder(path: str) -> bool:
    return os.path.isdir(path)


def kept_commands(command: str, parts: list[dict], cwd: str, patterns: list[str]) -> list:
    """The lone forms of the gh and git network commands in a call. It does not follow the shell:
    a folder or a value counts only from the call's certain start, and after any later `cd` the
    folder is unknown and nothing more is named; a function's body may never run."""
    if re.search(r"(^|[\s;&|])(gh|git)\s*\(\)|\balias\s", command):
        return []  # gh or git may be something else here
    found, once = [], named_once(command)

    def walk(items: list[dict], folder: str | None, values: dict[str, str], depth: int) -> None:
        if any(FUNCTION.match(part["text"]) or OWN_LOGIN.search(unquoted(part["text"]))
               for part in items):
            return
        ran, folder, own = certain_start(items, folder, once)
        known, looped = {**values, **own}, None
        for n, part in enumerate(items):
            text = HEREDOC_BODY.sub(r"\1", part["text"]) if "<<" in part["text"] else part["text"]
            bodies = substitution_bodies(text) if "(" in text and depth < MAX_NESTING else []
            for body in bodies:
                try:
                    walk(scan(strip_comments(gg.strip_heredocs(body)[0])),
                         ran[n] if n < len(ran) else folder, known, depth + 1)
                except Unparsed:
                    pass
                text = text.replace(f"({body})", "()")
            if n < len(ran):
                continue
            if MOVES.search(unquoted(text)):
                folder = None
            if folder is None:
                return
            try:
                tokens = parse_part(part)
            except (Unsafe, Unparsed):
                continue
            while tokens and tokens[0].value in LEADERS:
                tokens = tokens[1:]
            if tokens:
                name_command(items, n, tokens, folder, known)
            known.pop(looped, None)
            looped = None
            if tokens and tokens[0].value == "for" and len(tokens) > 3 and tokens[2].value == "in":
                name, first = tokens[1].value, tokens[3]
                if once(name) and not re.search(r"[$`*?\[{~]", first.raw):  # the loop's first
                    known[name], looped = first.value, name  # value, for its first command alone

    def name_command(items: list[dict], n: int, tokens: list[Word], folder: str,
                     known: dict[str, str]) -> None:
        part = items[n]
        _, cmd, assigned = split_command(tokens)
        cmd = [fill(w, known) for w in cmd]
        kind = classify(cmd)
        if kind not in KEPT_KINDS or assigned or part["op"] == "&":
            return
        fed = part["infile"] or part["heredoc"] and "<<" not in part["text"] or (
            n > 0 and items[n - 1]["op"] == "|")
        try:
            named = kept_form(kind, cmd, folder, cwd, fed, "FETCH_HEAD" in command, patterns)
            if kind == "gh":
                same_branch(command, cmd, named.words, folder)
        except (Unsafe, Unparsed):
            return
        named = named._replace(filtered=part["op"] == "|")
        if named.words not in [f.words for f in found]:
            found.append(named)

    walk(parts, cwd, {}, 0)
    return found


def kept_form(kind: str, cmd: list[Word], directory: str, cwd: str, fed: bool, fetch_head: bool,
              patterns: list[str]) -> "Named":
    """The lone form of one network command of a call that stays inside; Unsafe when none."""
    if kind == "git":
        if fed or any(w.value in ("-h", "--help", "--get-url") for w in cmd[1:]) or not ssh_remote(
                cmd, directory):
            raise Unsafe("no network, or a remote that may work inside")
        new, ticked = lone_git(cmd, directory, cwd, fetch_head), set()
    else:
        if len(cmd) > 1 and cmd[1].value in ("help", "version", "completion") or any(
                w.value in ("--help", "-h", "--version") for w in cmd[1:]):
            raise Unsafe("gh's help works inside")
        dashes = [i for i, w in enumerate(cmd) if w.value == "-"]  # alone it has no input
        if any(cmd[i - 1].value not in ("--body-file", "-F", "--input", "--notes-file")
               for i in dashes) or any(w.value.endswith("=-") for w in cmd) or (
                fed and not dashes) or [w.value for w in cmd[1:3]] in (
                ["secret", "set"], ["variable", "set"]):
            raise Unsafe("input that is not a file argument")
        cmd = [quote("<file>") if i in dashes else w for i, w in enumerate(cmd)]
        cmd, ticked = gh_backticks(cmd)
        same = os.path.realpath(directory) == os.path.realpath(cwd)
        if not same and any(globbed(w) for w in cmd):
            raise Unsafe("a glob the shell would expand against another folder")
        new = rewrite_gh(cmd, directory, same)
    new = quote_braces(new)
    text = " ".join(w.raw for w in new)
    if "`" in text or brace_trap(text) or any(substituted(w) for w in new) or not fits(
            text, patterns):
        raise Unsafe("no form that runs outside")
    return Named(new, True, False, ticked)


def long_input(command: str, patterns: list[str]) -> str | None:
    """A call too long to parse passes, unless it holds the fixed start of an entry with a `*`
    in the middle, which it could match only loosely: that one is refused unjudged."""
    for pattern in patterns:
        if "*" in re.sub(r"\\\*", "", pattern).rstrip("*"):
            start = re.sub(r"[ \t]+", " ", pattern.split("*")[0]).strip()
            if start and start in re.sub(r"[ \t]+", " ", command):
                return (f"Refused by the {REASON_MARKER}: this call is longer than {MAX_INPUT} "
                        f"characters and holds the start of the excluded entry `{pattern}`, so "
                        f"it cannot be checked against it. Split it into shorter calls.")
    return None


def loose_match(parts: list[dict], patterns: list[str]) -> str | None:
    """A part that matches an excluded entry only through `..` or a `*` spanning a quote."""
    patterns = [p for p in patterns if "*" in re.sub(r"\\\*", "", p).rstrip("*")]
    for part in parts:
        try:
            _, cmd, _ = split_command(words(part["text"]))
        except Unparsed:
            continue
        text = " ".join(w.raw for w in cmd)
        head = " ".join(w.raw for w in cmd[:2])  # where a path a `*` spans can stand
        dotted = bool(re.search(r"/\.\.?(/|\"|'|$)", head))
        strict = " ".join(w.raw for w in cmd).replace(head, re.sub(r"/\.\.?/", "/", head), 1)
        if cmd and matches(text, patterns) and (dotted or not matches(strict, patterns, strict=True)):
            return (f"Refused by the {REASON_MARKER}: this call matches an "
                    f"excluded command only loosely (through `..`, or a `*` of the entry "
                    f"spanning a quote or a space), so it would run outside the sandbox:\n"
                    f"    {text}\n"
                    f"Write the path plainly, without `..` and as the entry's single word; "
                    f"a call that does not match runs inside the sandbox.")
    return None


class Named(NamedTuple):
    words: list     # the command to run instead
    ok: bool        # it matches an entry
    filtered: bool  # its output went through a pipe or to a file
    ticked: set     # "body", "title": a backtick there kept the call inside


HIDDEN = "the sandbox, which hides ~/.ssh and the gh login"
MAX_REASON = 500  # bytes a refusal aims at; only the one command it must name can exceed it


def reason(found: list[Named], why: str, others: bool) -> str:
    """The refusal: why the call fails, the command to run (as many as fit, in the order of the
    call), and with `others` that the call's other parts keep their order and conditions."""
    ticked = set().union(*(f.ticked for f in found))
    if ticked:
        cause = f"a backtick, even in single quotes, keeps a call in {HIDDEN}"
    elif why == "git":
        cause = f"`git -C` and `--git-dir` keep a call in {HIDDEN}"
    elif why == "script":
        cause = f"this form of the script matches no excluded entry, which keeps it in {HIDDEN}"
    elif why == "brace":
        cause = f"an unquoted `{{` beside a quote or `[` keeps a call in {HIDDEN}"
    else:
        cause = f"a `cd`, pipe, `$(...)`, file or other command keeps this call in {HIDDEN}"
    lines, notes = [], []
    for named in found:
        line = "    " + " ".join(w.raw for w in named.words)
        if not named.ok:
            line += ("   [a backtick keeps it in the sandbox]" if "`" in line else
                     "   [matches no excluded command: stays in the sandbox]")
        lines.append(line)
    raws = [re.sub(r"'[^']*'", "", w.raw) for named in found for w in named.words]
    if any(re.search(r"\$\{?(?!(HOME|USER|PATH|PWD)\b)[A-Za-z_]", raw) for raw in raws):
        notes.append("Write a variable's value in literally.")
    if any(w.value == "<file>" for named in found for w in named.words):
        notes.append("Write the text to `<file>` with the Write tool.")
    if "title" in ticked:
        notes.append("Write the title in `'<title>'`, without backticks.")
    filtered = {named.words[0].value for named in found if named.filtered}
    if any(named.filtered and named.words[0].value == "gh" and len(named.words) > 2 and (
            named.words[1].value == "api" or named.words[2].value in ("list", "view", "checks"))
           for named in found):
        notes.append("Filter with `--jq`.")
    if "ssh" in filtered:
        notes.append("Filter on the ssh side.")
    head = f"Refused by the {REASON_MARKER}: {cause}, so it fails. Run as its own call, sandbox on:"
    if others:
        notes.append("Other parts: own calls, same order, each under the condition it had in "
                     "the call.")
    tail = " ".join(notes + ["If it still fails, report the command and its message, not a "
                             "missing key or login."])

    def text(chosen: set[int]) -> str:  # in the order of the call, the left-out ones counted
        left = [named.ok for i, named in enumerate(found) if i not in chosen]
        more = [f"    (and {left.count(ok)} more, {what})" for ok, what in (
            (True, "each its own call"),
            (False, "with no form that leaves the sandbox")) if ok in left]
        return "\n".join([head, *(lines[i] for i in sorted(chosen)), *more, tail])

    chosen = {next((i for i, named in enumerate(found) if named.ok), 0)}
    for i in range(len(found)):
        if len(text(chosen | {i}).encode()) <= MAX_REASON:
            chosen.add(i)
    return text(chosen)


def main(argv: list[str]) -> int:
    if len(argv) > 1 and argv[1] == "--check":
        if len(argv) < 3:
            print("usage: pre_tool_sandbox_network.py --check '<command>'|- [--cwd <dir>] "
                  "[--escape]")
            return 64
        cwd = argv[argv.index("--cwd") + 1] if "--cwd" in argv else os.getcwd()
        found = judge(sys.stdin.read() if argv[2] == "-" else argv[2], cwd,
                      escape="--escape" in argv[3:])
        if found:
            print(found)
            return 2
        return 0
    try:
        data = json.load(sys.stdin)
        if data.get("tool_name") != "Bash":
            return 0
        call = data.get("tool_input") or {}
        command = call.get("command")
        if not isinstance(command, str):
            return 0
        found = judge(command, data.get("cwd") or os.getcwd(),
                      escape=call.get("dangerouslyDisableSandbox") is True)
    except Exception:  # a fault in this guard never blocks work
        return 0
    if found:
        json.dump({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                          "permissionDecision": "deny",
                                          "permissionDecisionReason": found}}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
