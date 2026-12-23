#!/usr/bin/env python3
"""Start an issue chat in the background and open it in the Claude Code desktop app.

Usage: python3 start_issue_chat.py <worktree> <chat title> --model <model> [--effort <level>]
                                   [--prefix <repository prefix>] [--handover]
       python3 start_issue_chat.py --check-effort local_<sessionId> --effort <level>

The route of skill issue-handover, *Start the next chat* (why and what was measured: the
method's *The next chat starts in the background*), as one tool so that a single narrow allow
rule covers it instead of allow rules on `claude --bg *`, which would also admit
`--dangerously-skip-permissions`, `--settings` or any prompt. It refuses before starting
anything unless: the platform is macOS or Linux (it needs `script`); the terminal CLI is logged
in; <worktree> is a clean linked git worktree (never a primary checkout) in which no active
session works but, with --handover, the chat whose claim is handed over (below); no other active
session carries <chat title> but that chat; title, model and effort are plain values;
the title has the fixed form that names the chat's GitHub issue: `<prefix>#<issue> · <topic>`,
`<prefix>Requirements · #<issue> · <topic>` or `<prefix>Requirements · new · <topic>` (the
prefix is the repository's optional setting, empty by default, e.g. `--prefix "Web · "`); and
that issue, read with `gh issue view` in <worktree>, is open and has no assignee (the claim:
another chat already works on it), unless --handover says the claim is the calling chat's own
and it hands the issue over before its branch is ready (context limit, two failed corrections):
then the issue's newest claim comment (signed, opening with `claimed for chat`) must name the
calling chat, by its session id (`CLAUDE_CODE_SESSION_ID`, or `CLAUDE_CODE_HOST_SESSION_ID` as
`local_<id>`) or by the full path of the worktree its working directory is in, so the flag
cannot take over another chat's claim; or it names by session id a chat that sits idle in
<worktree>, for which another chat (an orchestrator) hands over. That chat, the calling one or
the idle one, may stay in <worktree>, where the successor works on its branch in flight; any
other session there still refuses, and one named but busy too. The app delivers the brief with
the old chat still in the worktree (measured 2026-11-17, #80, desktop app: a successor started
there by the old chat itself, and one started by another session, each got its brief and
answered on --model; the earlier failure "this session's branch is checked out somewhere else",
seen with CLI 2.1.292, did not recur). The new session is told apart from the kept one by its
id, not its title. With --handover, exit 0 also writes the hand-over note for the kept chat
(handover_note.py), on which archive_guard.py lets that chat be archived: the successor works on
in the worktree, which the archive leaves in place. Then it runs
`claude --bg --name <title> --model <model> --effort <level> <ready prompt>` in <worktree>,
waits up to 120 s until `claude agents --json --cwd <worktree>` lists that one session idle and
its transcript (`<CLAUDE_CONFIG_DIR or ~/.claude>/projects/*/<sessionId>.jsonl`) holds a real
reply to the ready prompt, checks that reply's model against --model, runs
`claude stop <short id>`, and opens it with `claude --desktop --resume <sessionId>` under
`script` (the desktop switch refuses without a terminal; `script -q /dev/null` on macOS, the
measured form; `script -q -c` on Linux, not measured). Before `claude --bg` it records the
issue's labels, read in the same `gh issue view`, for the worktree and the issue
(context_limit.record_labels): the hook context_limit.py takes the chat's context limit from
them (a label with its own limit in the settings, #82) without a network call, and a hand-over
records them anew. It claims nothing: the caller assigns the issue right after exit 0.
--effort left out: this chat's own effort (`CLAUDE_EFFORT`), else the user's default. AGENTIC_GITHUB_FLOW_GH, a JSON list, replaces the `gh` command, and
AGENTIC_GITHUB_FLOW_START_WAIT_S the 120 s, and the 45 s of --check-effort (tests).

Why the reply and its model are checked: `idle` can be listed before the session has answered.
Stopped then, the ready prompt stays unanswered; a `<synthetic>` record ("No response
requested.") follows it in the transcript (when it is written is not known; seen 1.6 s to 281 s
after the prompt) and the chat's next turn runs on the app's default model, not --model (measured in one user's transcripts, 2026-11-09: 15 of 184 started chats had that
record first, the 11 of them since 2026-10-30 continued on another model; none of the 169 with
a real first reply changed model). So a chat whose ready reply is missing, or came from another
model, is stopped and never opened. A model alias (`opus`, `sonnet`, `haiku`, `fable`) matches
a model id of its family, a context suffix such as `[1m]` is ignored, and an id matches its
dated form (`<id>-YYYYMMDD`); any other --model must equal the reply's model, so another alias
(`default`, `opusplan`) always ends in exit 1: pass a model id.

Why the effort is not proven at `ok` (#264, measured 2026-12-22, CLI 2.1.322, desktop app
2.1.354): the app does not take over the effort `claude --bg` ran on. The opened chat runs on its
model's default (`high` on claude-opus-5-5, `medium` on claude-opus-5-6 and claude-fable-5-2),
whatever the ready reply ran on, and `claude --desktop` refuses `--effort`. So the caller sets it
in the app (`set_session_effort`) before the brief, and `--check-effort` proves it after the
brief: it starts and changes nothing, waits up to 45 s for the first real answer after the ready
reply in the chat's transcript (the field `effort` of its `assistant` records) and compares every
such answer with --effort. Its last line and exit code: 0 `ok effort <level> ...`; 1 `fail: ...`,
an answer ran on another level, which it names; 2 `unsure: ...`, no transcript, no answer yet or
no effort in the record.

Last line and exit code, for the caller:
  0  `ok local_<sessionId>`: open in the app; hand it the brief with `send_message` to that id.
     With an effort asked, `; effort <level> not proven: ...` follows the id (why: above), with
     the level of the ready reply when that differs; it stops nothing, since the app replaces it.
  1  `fail: ...`: nothing runs and nothing was opened in the app (a background session that
     started was stopped, also one that never answered the ready prompt or answered on another
     model than --model; its conversation stays on disk). Never `claude rm`, which deletes a
     session's worktree.
  2  `unsure: ...`: it may be open in the app or still running, with `local_<sessionId>` or the
     short id when known; the caller checks `list_sessions` and `claude agents --json --cwd
     <worktree>` before anything else. Any failure after `claude --bg` ran ends here.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))  # -I leaves it off
import context_limit  # noqa: E402
import handover_note  # noqa: E402
import repo_trust  # noqa: E402  (may git run in another repository, #220)

READY = "Reply with exactly one line: ready. Use no tools."
EFFORTS = ("low", "medium", "high", "xhigh", "max")
WAIT_IDLE_S = 120
WAIT_ANSWER_S = 45  # --check-effort: the first answer after the brief
ALIASES = ("opus", "sonnet", "haiku", "fable")
TITLE = r"(?:Requirements · )?#([1-9][0-9]*) · \S.*|Requirements · new · \S.*"
# A claim comment: the signature, then the opening the skill issue-handover gives it (the same
# marker next_issue.py reads), optionally in bold.
CLAIM = re.compile(r"\A\s*\N{ROBOT FACE}[^\n]*?\):\s*(?:\*\*)?claimed for chat\b", re.I)


def title_issue(title: str, prefix: str) -> tuple[bool, int | None]:
    """Whether the title has the fixed form after the repository's prefix, and its issue."""
    m = re.fullmatch(re.escape(prefix) + "(?:" + TITLE + ")", title)
    if not m:
        return False, None
    return True, int(m.group(1)) if m.group(1) else None


class Fail(Exception):
    pass


def run(cmd: list[str], cwd: str | None = None, timeout: int = 60) -> subprocess.CompletedProcess:
    # a chat outlives this script: it gets none of the settings repo_trust adds for git here,
    # or its own pushes would run without the pre-push hook
    env = repo_trust.plain_env() if cmd[0] in ("claude", "script") else None
    return subprocess.run(cmd, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, timeout=timeout, env=env)


def git(wt: str, *args: str) -> str:
    p = run(["git", "-C", wt, *args])
    if p.returncode != 0:
        raise Fail(f"git {' '.join(args)} in {wt}: {p.stderr.strip()}")
    return p.stdout.strip()


def gh_command() -> list[str] | None:
    raw = os.environ.get("AGENTIC_GITHUB_FLOW_GH")
    if raw:
        try:
            command = json.loads(raw)
        except ValueError:
            return None
        return command if isinstance(command, list) and command else None
    found = shutil.which("gh")
    return [found] if found else None


def agents(cwd: str | None = None) -> list[dict]:
    cmd = ["claude", "agents", "--json"] + (["--cwd", cwd] if cwd else [])
    p = run(cmd)
    if p.returncode != 0:
        raise Fail(f"claude agents --json: {p.stderr.strip() or p.returncode}")
    try:
        rows = json.loads(p.stdout)
    except ValueError:
        raise Fail("claude agents --json printed no JSON")
    if not isinstance(rows, list):
        raise Fail("claude agents --json printed no list")
    return rows


def real(path: str) -> str:
    return os.path.realpath(os.path.expanduser(path))


def preflight(wt: str, title: str, model: str, effort: str | None, prefix: str = "",
              handover: bool = False) -> tuple[set[str], list[str] | None]:
    """The checks before anything starts; returns the sessions that may stay in <wt> (with
    --handover: the chat whose claim is handed over), else an empty set, and the issue's labels
    (None without an issue)."""
    if sys.platform not in ("darwin", "linux"):
        raise Fail(f"no form of `script` known for {sys.platform}: give the user the brief")
    if not shutil.which("script"):
        raise Fail("the `script` command is not on PATH")
    if not shutil.which("claude"):
        raise Fail("the claude CLI is not on PATH")
    if not title.strip() or title.startswith("-") or "\n" in title or len(title) > 200:
        raise Fail("the chat title must be one plain line")
    if "#" in prefix or "\n" in prefix or len(prefix) > 60:
        raise Fail(f"not a plain repository prefix: {prefix!r}")
    form_ok, issue = title_issue(title, prefix)
    if not form_ok:
        raise Fail(f"the chat title {title!r} lacks the form {prefix}#<issue> · <topic> "
                   "(the method's title form; a repository prefix goes in --prefix)")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._\[\]-]*", model):
        raise Fail(f"not a plain model id: {model!r}")
    if effort is not None and effort not in EFFORTS:
        raise Fail(f"effort must be one of {', '.join(EFFORTS)}")
    p = run(["claude", "auth", "status"])
    try:
        logged_in = json.loads(p.stdout).get("loggedIn") is True
    except (ValueError, AttributeError):
        logged_in = False
    if not logged_in:
        raise Fail("the claude CLI is not logged in (claude auth login)")
    if not os.path.isdir(wt):
        raise Fail(f"no such directory: {wt}")
    if real(git(wt, "rev-parse", "--show-toplevel")) != wt:
        raise Fail(f"{wt} is not the top of a git worktree")
    gd = real(os.path.join(wt, git(wt, "rev-parse", "--git-dir")))
    common = real(os.path.join(wt, git(wt, "rev-parse", "--git-common-dir")))
    if gd == common:
        raise Fail(f"{wt} is a primary checkout, not a linked worktree")
    keep: set[str] = set()
    labels = None
    if git(wt, "status", "--porcelain"):
        raise Fail(f"{wt} has changes: commit what is verified first (a hand-over), or the next "
                   "chat needs a fresh worktree")
    if issue is not None:
        keep, labels = unclaimed(wt, issue, handover)
    me = os.environ.get("CLAUDE_CODE_SESSION_ID")
    for row in agents():
        sid = str(row.get("sessionId"))
        cwd = real(str(row.get("cwd") or "/nonexistent"))
        if cwd == wt or cwd.startswith(wt + os.sep):
            if sid not in keep:
                raise Fail(f"session {sid} already works in {wt}")
        if row.get("name") == title and sid != me and sid not in keep:
            raise Fail(f"session {sid} already carries the title {title!r}")
    return keep, labels


def unclaimed(wt: str, issue: int, handover: bool = False) -> tuple[set[str], list[str]]:
    """The issue is open and nobody claimed it (no assignee), read in the worktree's repository;
    with handover, the caller's own claim may stand. Also returns the issue's labels."""
    command = gh_command()
    if not command:
        raise Fail("gh is not on PATH: the claim on the issue cannot be checked")
    fields = "state,assignees,labels,comments" if handover else "state,assignees,labels"
    p = run(command + ["issue", "view", str(issue), "--json", fields], cwd=wt)
    try:
        data = json.loads(p.stdout) if p.returncode == 0 else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise Fail(f"gh issue view {issue}: {(p.stderr or p.stdout).strip()[:200] or 'no answer'}")
    if data.get("state") != "OPEN":
        raise Fail(f"issue #{issue} is {str(data.get('state')).lower()}, not open")
    labels = [str(lb.get("name")) for lb in data.get("labels") or []
              if isinstance(lb, dict) and lb.get("name")]
    if not data.get("assignees"):
        return set(), labels
    if handover:
        return own_claim(wt, issue, data.get("comments")), labels
    who = ", ".join(str(a.get("login")) for a in data["assignees"] if isinstance(a, dict))
    raise Fail(f"issue #{issue} is already claimed (assigned to {who}): another chat works on it")


def own_claim(wt: str, issue: int, comments) -> set[str]:
    """--handover: the newest signed claim comment names this chat, by its session id or by
    the full path of the worktree it works in (never a folder name alone, which another
    repository's worktree may share); or it names, by session id, a chat that sits idle in <wt>
    (another chat, an orchestrator, hands over for it). Returns the sessions that may stay in
    <wt>: this chat's ids, or that idle chat."""
    claims = [str(c.get("body") or "") for c in comments or [] if isinstance(c, dict)]
    claims = [b for b in claims if CLAIM.match(b)]
    if not claims:
        raise Fail(f"issue #{issue} is assigned but has no signed claim comment: --handover "
                   "hands over only this chat's own claim")
    newest = claims[-1]
    names, mine = set(), set()
    for var in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_HOST_SESSION_ID"):
        v = os.environ.get(var, "").strip()
        v = v[len("local_"):] if v.startswith("local_") else v
        if v:
            mine.add(v)
        if len(v) >= 8:
            names.add("(?:local_)?" + re.escape(v))
    p = run(["git", "rev-parse", "--show-toplevel"])
    if p.returncode == 0 and p.stdout.strip():
        top = p.stdout.strip()
        names.update({re.escape(top), re.escape(real(top))})
    if any(re.search(r"(?<![\w./-])" + n + r"(?![\w.-]|/[\w.-])", newest) for n in names):
        return mine
    named = []
    for row in agents(wt):
        sid = str(row.get("sessionId") or "")
        if len(sid) >= 8 and re.search(
                r"(?<![\w./-])(?:local_)?" + re.escape(sid) + r"(?![\w.-]|/[\w.-])", newest):
            named.append(row)
    if len(named) > 1:
        raise Fail(f"the newest claim on issue #{issue} names {len(named)} chats in {wt}: "
                   "--handover hands over for exactly one")
    if named and named[0].get("status") == "idle":
        return {str(named[0].get("sessionId"))}
    raise Fail(f"the newest claim on issue #{issue} names another chat, and no chat it names sits "
               f"idle in {wt}: --handover hands over only this chat's own claim, or that of an "
               "idle chat in the worktree")


def start(wt: str, title: str, model: str, effort: str | None,
          keep: set[str] = frozenset()) -> tuple[int, str]:
    cmd = ["claude", "--bg", "--name", title, "--model", model]
    if effort:
        cmd += ["--effort", effort]
    p = run(cmd + [READY], cwd=wt)
    # From here on a session may run: any failure is `unsure`, never `nothing started`.
    m = re.search(r"backgrounded\s*·\s*(\S+)", p.stdout + p.stderr)
    if p.returncode != 0 or not m:
        try:
            running = [r for r in agents(wt) if str(r.get("sessionId")) not in keep]
        except (Fail, subprocess.TimeoutExpired) as e:
            return 2, (f"unsure: claude --bg gave no short id ({(p.stderr or p.stdout).strip()[:200]})"
                       f" and the sessions in {wt} could not be listed: {e}")
        if running:
            return 2, f"unsure: claude --bg gave no short id but a session runs in {wt}"
        return 1, f"fail: claude --bg: {(p.stderr or p.stdout).strip()[:300]}"
    short = m.group(1)
    try:
        return after_start(wt, title, short, model, effort, keep)
    except (Fail, subprocess.TimeoutExpired) as e:
        try:
            s = run(["claude", "stop", short])
            state = "stopped" if s.returncode == 0 else "maybe still running"
        except (OSError, subprocess.TimeoutExpired):
            state = "maybe still running"
        return 2, f"unsure: {e}; background session {short} {state}; check list_sessions"


def wait_s(default: int = WAIT_IDLE_S) -> int:
    try:
        return max(1, min(600, int(os.environ.get("AGENTIC_GITHUB_FLOW_START_WAIT_S", ""))))
    except ValueError:
        return default


def transcript(sid: str, wt: str) -> str | None:
    """The session's transcript file: under the folder Claude Code names after its working
    directory, else under any project folder (the naming may differ)."""
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    projects = os.path.join(base, "projects")
    guess = os.path.join(projects, re.sub(r"[^A-Za-z0-9]", "-", wt), sid + ".jsonl")
    if os.path.isfile(guess):
        return guess
    hits = glob.glob(os.path.join(glob.escape(projects), "*", sid + ".jsonl"))
    return hits[0] if hits else None


def replies(path: str | None) -> list[tuple[str, str | None, bool]]:
    """The chat's own real assistant records, in order: model, effort (None when the record has
    none) and whether a prompt came between the first of them (the ready reply) and it. Not the
    `<synthetic>` placeholder, an API error or a subagent's record. A tool result is no prompt; a
    brief from another chat is one, though its record says `isMeta`."""
    found: list[tuple[str, str | None, bool]] = []
    briefed = False
    if not path:
        return found
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(r, dict) or r.get("isSidechain"):
                    continue
                message = r.get("message") if isinstance(r.get("message"), dict) else {}
                if r.get("type") == "user" and found:
                    content = message.get("content")
                    if not (isinstance(content, list) and any(
                            isinstance(c, dict) and c.get("type") == "tool_result"
                            for c in content)):
                        briefed = True
                if r.get("type") != "assistant" or r.get("isApiErrorMessage"):
                    continue
                m, e = message.get("model"), r.get("effort")
                if isinstance(m, str) and m and m != "<synthetic>":
                    found.append((m, e if isinstance(e, str) and e else None, briefed))
    except OSError:
        return []
    return found


def same_model(requested: str, got: str) -> bool:
    want = re.sub(r"\[[^\]]*\]$", "", requested).lower()
    got = re.sub(r"\[[^\]]*\]$", "", got).lower()
    if want in ALIASES:
        return f"-{want}-" in f"-{got}-"
    return want == got or re.fullmatch(re.escape(want) + r"-[0-9]{8}", got) is not None


def check_effort(session: str, effort: str) -> tuple[int, str]:
    """--check-effort: the effort of every answer after the ready reply, read from the
    transcript; waits for the first one."""
    sid = session[len("local_"):] if session.startswith("local_") else session
    if not re.fullmatch(r"[0-9a-f-]{36}", sid):
        raise Fail(f"not a session id: {session[:60]!r}")
    limit = wait_s(WAIT_ANSWER_S)
    deadline = time.monotonic() + limit
    while True:
        path = transcript(sid, "")
        after = [e for _, e, briefed in replies(path) if briefed]
        if after or time.monotonic() >= deadline:
            break
        time.sleep(2)
    if not path:
        return 2, f"unsure: no transcript of local_{sid} found"
    if not after:
        return 2, f"unsure: local_{sid} gave no answer after its ready reply within {limit} s"
    other = sorted({e for e in after if e and e != effort})
    if other:
        return 1, (f"fail: local_{sid} was asked for effort {effort}, but answered on "
                   f"{', '.join(other)} after its brief (first answer: {after[0]}, "
                   f"newest: {after[-1]})")
    if None in after:
        return 2, f"unsure: the transcript of local_{sid} names no effort for its answers"
    return 0, f"ok effort {effort} on {len(after)} answer record(s) after the brief, local_{sid}"


def after_start(wt: str, title: str, short: str, model: str, effort: str | None,
                keep: set[str] = frozenset()) -> tuple[int, str]:
    def stop_and(code: int, msg: str) -> tuple[int, str]:
        s = run(["claude", "stop", short])
        if s.returncode != 0:
            return 2, f"unsure: {msg}; claude stop {short} failed too"
        return code, f"fail: {msg}; background session {short} stopped, not opened in the app"

    sid = got = ran = None
    limit = wait_s()
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        rows = [r for r in agents(wt) if str(r.get("sessionId")) not in keep]
        if len(rows) > 1:
            return stop_and(1, f"{len(rows)} sessions run in {wt}")
        if rows and rows[0].get("name") == title and rows[0].get("status") == "idle":
            sid = str(rows[0].get("sessionId") or "")
            if not re.fullmatch(r"[0-9a-f-]{36}", sid):
                return stop_and(1, f"the session id {sid[:40]!r} is not plain")
            answers = replies(transcript(sid, wt))
            if answers:
                got, ran, _ = answers[0]
                break
        time.sleep(2)
    if not sid:
        return stop_and(1, f"the session did not turn idle within {limit} s")
    if not got:
        return stop_and(1, f"the session turned idle but gave no real reply to the ready prompt "
                           f"within {limit} s (none in its transcript): opened now, it would run "
                           "on the app's default model")
    if not same_model(model, got):
        return stop_and(1, f"the session answered on {got}, not on --model {model}")
    s = run(["claude", "stop", short])
    if s.returncode != 0:
        return 2, f"unsure: claude stop {short}: {s.stderr.strip()}; local_{sid}"

    resume = ["claude", "--desktop", "--resume", sid]
    if sys.platform == "darwin":
        cmd = ["script", "-q", "/dev/null", *resume]
    else:
        cmd = ["script", "-q", "-c", shlex.join(resume), "/dev/null"]
    d = run(cmd, cwd=wt)
    if d.returncode != 0 or "Opening session" not in d.stdout + d.stderr:
        return 2, (f"unsure: the open in the app answered "
                   f"{(d.stdout + d.stderr).strip()[:200]!r}; local_{sid}")
    if effort:
        differs = f"the ready reply ran on {ran}, and " if ran and ran != effort else ""
        return 0, (f"ok local_{sid}; effort {effort} not proven: {differs}the app opens a chat "
                   f"on its model's default, so set it with set_session_effort before the brief and "
                   f"prove it after with --check-effort local_{sid} --effort {effort}")
    return 0, f"ok local_{sid}"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("worktree", nargs="?")
    ap.add_argument("title", nargs="?")
    ap.add_argument("--model")
    ap.add_argument("--effort")
    ap.add_argument("--prefix", default="")
    ap.add_argument("--handover", action="store_true")
    ap.add_argument("--check-effort", metavar="SESSION")
    try:
        a = ap.parse_args(argv)
        if a.check_effort is not None:
            if a.worktree or a.title or a.model or a.prefix or a.handover or \
                    a.effort not in EFFORTS:
                ap.error("--check-effort takes a session and --effort <level>, nothing else")
        elif a.worktree is None or a.title is None or a.model is None:
            ap.error("a start needs <worktree>, <chat title> and --model")
    except SystemExit as e:
        if e.code in (0, None):
            return 0
        print("fail: bad arguments; nothing started")
        return 1
    if a.check_effort is not None:
        try:
            code, line = check_effort(a.check_effort, a.effort)
        except Fail as e:
            code, line = 2, f"unsure: {e}"
        print(line)
        return code
    effort = a.effort or (os.environ.get("CLAUDE_EFFORT") or None)
    if effort is not None and effort not in EFFORTS and not a.effort:
        effort = None
    wt = real(a.worktree)
    try:
        repo_trust.guard(wt)
        keep, labels = preflight(wt, a.title, a.model, effort, a.prefix, a.handover)
        issue = title_issue(a.title, a.prefix)[1]
        if issue is not None:  # the context limit's labels, before the chat's first tool call
            context_limit.record_labels(wt, issue, labels, "start_issue_chat")
        code, line = start(wt, a.title, a.model, effort, keep)
        if code == 0 and a.handover and keep:
            opened = line.split(";")[0].split()[-1]
            if not handover_note.write(keep, wt, opened, issue):
                line += ("; the hand-over note could not be written: the archive guard will "
                         "refuse to archive the old chat")
    except (Fail, repo_trust.Refused) as e:
        code, line = 1, f"fail: {e}; nothing started"
    except subprocess.TimeoutExpired as e:
        code, line = 2, (f"unsure: {' '.join(map(str, e.cmd[:3]))} timed out; check "
                         f"claude agents --json --cwd {wt}")
    print(line)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
