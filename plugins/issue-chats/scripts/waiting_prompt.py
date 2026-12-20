#!/usr/bin/env python3
"""Show the overview chat which issue chat waits on a permission prompt (#248; the method's §8,
*The overview chat*).

A chat that waits on a permission prompt is seen only in its own window. This file is both sides
of the notice:

  python3 waiting_prompt.py hook
      The plugin's `Notification` hook (hooks/hooks.json, matcher `permission_prompt`), input on
      stdin. Claude Code runs it once a prompt has waited about six seconds, also in a chat that
      start_issue_chat.py opened in the desktop app, and also for a subagent's prompt, whose
      input names the chat and not the subagent (measured 2026-12-20, CLI 2.1.322, #248). In an
      issue-chat worktree (question_label.chat_issue says which) it writes one record: the
      repository, the issue, the chat's id and the time. Never the message or the title, which
      may hold private text. It prints nothing, decides nothing and always exits 0.

  python3 waiting_prompt.py [-C <checkout>] [--after <time>] [--wait]
      The overview's side: one line per chat of <checkout>'s repository that began to wait after
      <time> (default: the last 24 hours), oldest first, without the calling chat itself, then
      `next: --after <time>` for the next call. With --wait it prints nothing until there is
      such a chat, then prints and ends, so a background run wakes the overview once and costs
      no tokens while nothing happens. It ends with no chat after 24 hours or when the process
      that started it is gone; on Windows, where a process cannot see that through getppid(),
      after one hour.

A record says that a chat began to wait, not that it still does: no hook event marks every
answer (a refusal has none). `get_session` has the present: `state` `needs_input`. The answer
stays with the user, in the chat that asks; nothing here carries it.

The records lie in ~/.cache/agentic-github-flow/waiting-prompts (question_label.state_dir: the
user's own, 0700), one file per chat, its newest prompt only, and belong to the repository, not
to one overview chat, so an overview's successor reads the same ones. The hook removes records
older than a week. The reader writes no record: inside the Claude Code sandbox it may only read
there. AGENTIC_GITHUB_FLOW_WAITING_STATE replaces the folder.
Exit 0; 2 usage, or <checkout> is in no git repository.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))  # -I leaves it off
from question_label import chat_issue, git, marker, state_dir  # noqa: E402

KEEP = timedelta(days=7)
LOOK_BACK = timedelta(hours=24)  # without --after
LONGEST_WAIT = timedelta(hours=1) if os.name == "nt" else LOOK_BACK
POLL_S = 2
TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z")
SESSION = re.compile(r"[A-Za-z0-9-]{8,64}")
# the names clean() may remove: a record, and a part file left by a killed hook
OWN = re.compile(SESSION.pattern + r"\.json(?:\.\d+)?")


def stamp(at: datetime) -> str:
    """UTC, always with microseconds, so that times compare as text."""
    return at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def folder() -> str | None:
    # plugin_data=False: the reader runs outside the hooks, without CLAUDE_PLUGIN_DATA
    return state_dir("waiting-prompts", "AGENTIC_GITHUB_FLOW_WAITING_STATE", plugin_data=False)


def repository(path: str) -> str | None:
    """The git directory all worktrees of a repository share."""
    p = git(path, "rev-parse", "--git-common-dir")  # relative to <path>, or absolute
    out = p.stdout.strip()
    return os.path.realpath(os.path.join(path, out)) if p.returncode == 0 and out else None


def records(base: str) -> list[dict]:
    """Every readable record."""
    out = []
    for name in os.listdir(base):
        if not name.endswith(".json"):
            continue
        path = os.path.join(base, name)
        try:
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            with os.fdopen(fd, encoding="utf-8") as f:
                record = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(record, dict) and TIME.fullmatch(str(record.get("time"))):
            out.append(record)
    return out


def publish(path: str, record: dict) -> None:
    """Write <record> to <path> in one step, so a reader never sees half of it. Windows refuses
    the rename while a reader has <path> open, which it has only for an instant."""
    part = f"{path}.{os.getpid()}"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        with os.fdopen(os.open(part, flags, 0o600), "w", encoding="utf-8") as f:
            json.dump(record, f)
        for left in range(19, -1, -1):
            try:
                os.replace(part, path)
                return
            except PermissionError:
                if not left:
                    raise
                time.sleep(0.05)
    finally:
        if os.path.lexists(part):
            os.remove(part)


def clean(base: str) -> None:
    """Remove what is older than KEEP, the part file of a killed hook too.

    Only the hook's own names: a record is <session>.json as question_label.marker()
    names it, and a part file is <session>.json.<pid>. AGENTIC_GITHUB_FLOW_WAITING_STATE
    may name a folder that holds other files, so they are left alone."""
    for name in os.listdir(base):
        if not OWN.fullmatch(name):
            continue
        old = os.path.join(base, name)
        try:
            if time.time() - os.lstat(old).st_mtime > KEEP.total_seconds():
                os.remove(old)
        except OSError:
            continue


def hook(data) -> None:
    if not isinstance(data, dict) or data.get("notification_type") != "permission_prompt":
        return
    session, cwd = str(data.get("session_id") or ""), data.get("cwd")
    if not SESSION.fullmatch(session) or not isinstance(cwd, str):
        return
    found = chat_issue(cwd)
    repo = repository(cwd) if found else None
    base = folder() if repo else None
    if not base:
        return
    # the time last, after the git calls: a reader that already printed a later one skips this
    publish(marker(base, session), {"repository": repo, "issue": found[2],
                                    "chat": "local_" + session,
                                    "time": stamp(datetime.now(timezone.utc))})
    clean(base)


def waiting(repo: str, after: str) -> list[dict]:
    base = folder()
    own = "local_" + os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    found = records(base) if base else []
    return sorted((r for r in found if r.get("repository") == repo and r["time"] > after
                   and r.get("chat") != own), key=lambda r: r["time"])


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("-C", dest="checkout", default=".")
    ap.add_argument("--after", metavar="TIME")
    ap.add_argument("--wait", action="store_true")
    a = ap.parse_args(argv)
    if a.after and not TIME.fullmatch(a.after):
        ap.error("--after takes the time a former call printed after `next:`")
    repo = repository(a.checkout)
    if not repo:
        print(f"{a.checkout} is in no git repository", file=sys.stderr)
        return 2
    after = a.after or stamp(datetime.now(timezone.utc) - LOOK_BACK)
    parent, end = os.getppid(), time.time() + LONGEST_WAIT.total_seconds()
    found = waiting(repo, after)
    while a.wait and not found and time.time() < end and os.getppid() == parent:
        time.sleep(POLL_S)
        found = waiting(repo, after)
    for r in found:
        print(f"#{r.get('issue')} · {r.get('chat')} · waits on a permission prompt since {r['time']}")
    if not found:
        print("no chat began to wait on a permission prompt")
    print(f"next: --after {found[-1]['time'] if found else after}")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout, sys.stderr):  # UTF-8, also where Windows uses cp1252
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    if sys.argv[1:] == ["hook"]:
        try:
            hook(json.load(sys.stdin))
        except Exception:  # a notice that fails must not show up in the chat it is about
            pass
        sys.exit(0)
    sys.exit(main(sys.argv[1:]))
