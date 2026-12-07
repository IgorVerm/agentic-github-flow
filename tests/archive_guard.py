#!/usr/bin/env python3
"""Runs plugins/issue-chats/scripts/archive_guard.py on sample hook inputs and transcripts;
exit 1 on a mismatch.

Protects: plugins/issue-chats/scripts/archive_guard.py (loss),
  plugins/issue-chats/scripts/run-guard.sh (loss), plugins/issue-chats/hooks/hooks.json (loss),
  plugins/issue-chats/scripts/handover_note.py (loss)

    python3 tests/archive_guard.py

Builds a scratch git repository with a local bare origin, a clean worktree (HEAD in origin's
main), a dirty one and one with a commit that was never pushed, writes transcripts in Claude
Code's record shape (type, isSidechain, sessionId, message.content blocks) and checks the guard's
exit code per case: 0 pass, 2 deny. Every deny case is a way a chat could lose work, leave the
sidebar with work only on this machine, or archive the wrong chat if the guard let it through.
It also checks that the plugin's hooks.json wires the guard on archive_session, failing closed.
Offline.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile

PLUGIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugins",
                      "issue-chats")
HOOK = os.path.join(PLUGIN, "scripts", "archive_guard.py")
TOOL = "mcp__ccd_session_mgmt__archive_session"
GET = "mcp__ccd_session_mgmt__get_session"
SID = "11111111-2222-3333-4444-555555555555"  # this Claude Code session (hook input session_id)
APP = "local_aaaaaaaa-0000-0000-0000-000000000001"  # this chat's id in the app
OTHER = "local_bbbbbbbb-0000-0000-0000-000000000002"


ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
# a gh that knows no merged pull request: a side chat's pushed branch has not landed
ENV["AGENTIC_GITHUB_FLOW_GH"] = json.dumps([sys.executable, "-c", "print('[]')"])


def git(*args: str, cwd: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t.invalid", *args], cwd=cwd,
                   check=True, capture_output=True, env=ENV)


def repo(tmp: str) -> tuple[str, str, str, str]:
    """A repository whose main is on origin, a clean worktree on main's HEAD, a dirty one, one
    with a commit that was never pushed, and a path that is gone. Also (handed): a worktree
    whose unpushed commit a successor's pushed branch holds, and one where it also dropped a
    commit that only its reflog holds; (pushed): a branch pushed whose pull request is open."""
    main = os.path.join(tmp, "repo")
    origin = os.path.join(tmp, "origin.git")
    os.makedirs(main)
    git("init", "-q", "--bare", "-b", "main", origin, cwd=tmp)
    git("init", "-q", "-b", "main", cwd=main)
    git("remote", "add", "origin", origin, cwd=main)
    with open(os.path.join(main, "f"), "w") as fh:
        fh.write("x\n")
    git("add", "f", cwd=main)
    git("commit", "-q", "-m", "c", cwd=main)
    git("push", "-q", "origin", "main", cwd=main)
    git("fetch", "-q", "origin", cwd=main)
    git("remote", "set-head", "origin", "main", cwd=main)
    clean, dirty = os.path.join(tmp, "wt-clean"), os.path.join(tmp, "wt-dirty")
    git("worktree", "add", "-q", "-b", "agent/clean", clean, cwd=main)
    git("worktree", "add", "-q", "-b", "agent/dirty", dirty, cwd=main)
    with open(os.path.join(dirty, "unsaved.txt"), "w") as fh:
        fh.write("work\n")
    ahead = os.path.join(tmp, "wt-ahead")
    git("worktree", "add", "-q", "-b", "agent/ahead", ahead, cwd=main)
    git("commit", "-q", "--allow-empty", "-m", "not pushed", cwd=ahead)
    for name, drop in (("handed", False), ("handed-reflog", True)):
        pred = os.path.join(tmp, "wt-" + name)
        git("worktree", "add", "-q", "-b", "agent/" + name, pred, cwd=main)
        git("commit", "-q", "--allow-empty", "-m", "handed over", cwd=pred)
        if drop:
            git("commit", "-q", "--allow-empty", "-m", "dropped", cwd=pred)
            git("reset", "-q", "--hard", "HEAD~1", cwd=pred)
        succ = os.path.join(tmp, "wt-" + name + "-succ")
        git("worktree", "add", "-q", "-b", "agent/" + name + "-succ", succ, "agent/" + name,
            cwd=main)
        git("push", "-q", "origin", "agent/" + name + "-succ", cwd=succ)
    pushed = os.path.join(tmp, "wt-pushed")
    git("worktree", "add", "-q", "-b", "agent/pushed", pushed, cwd=main)
    git("commit", "-q", "--allow-empty", "-m", "pull request open", cwd=pushed)
    git("push", "-q", "origin", "agent/pushed", cwd=pushed)
    return clean, dirty, os.path.join(tmp, "wt-gone"), ahead


def use(uid: str, target: str, ts: str, side: bool = False, sess: str = SID) -> dict:
    return {"type": "assistant", "isSidechain": side, "sessionId": sess, "timestamp": ts,
            "message": {"content": [{"type": "tool_use", "id": uid, "name": GET,
                                     "input": {"session_id": target}}]}}


def res(uid: str, data, ts: str, side: bool = False, sess: str = SID, err: bool = False,
        rtype: str = "user") -> dict:
    body = data if isinstance(data, str) else json.dumps(data)
    return {"type": rtype, "isSidechain": side, "sessionId": sess, "timestamp": ts,
            "message": {"content": [{"type": "tool_result", "tool_use_id": uid, "is_error": err,
                                     "content": [{"type": "text", "text": body}]}]}}


def bash(uid: str, text: str, ts: str) -> list[dict]:
    """A Bash call whose output an agent controls, printing JSON that looks like get_session."""
    return [{"type": "assistant", "isSidechain": False, "sessionId": SID, "timestamp": ts,
             "message": {"content": [{"type": "tool_use", "id": uid, "name": "Bash",
                                      "input": {"command": "cat fake.json"}}]}},
            res(uid, text, ts)]


def run(tmp: str, name: str, records: list[dict], target, extra: dict | None = None,
        raw: str | None = None, sub: bool = False) -> int:
    d = os.path.join(tmp, re.sub(r"[^A-Za-z0-9._-]", "_", name))  # no ":" and the like (Windows)
    os.makedirs(os.path.join(d, SID, "subagents"))
    tpath = os.path.join(d, SID, "subagents", "agent-x.jsonl") if sub else os.path.join(d, SID + ".jsonl")
    with open(tpath, "w") as fh:
        fh.writelines(json.dumps(r) + "\n" for r in records)
    event = {"session_id": SID, "transcript_path": tpath, "cwd": tmp, "tool_name": TOOL,
             "hook_event_name": "PreToolUse", "tool_input": {"session_id": target, "reason": "t"}}
    event.update(extra or {})
    stdin = raw if raw is not None else json.dumps(event)
    # the hook runs in the session's project folder: here the repository (#220: from another
    # repository chat_archivable.py would refuse its local-folder origin)
    return subprocess.run([sys.executable, HOOK], input=stdin, capture_output=True,
                          text=True, encoding="utf-8", env=ENV,
                          cwd=os.path.join(tmp, "repo")).returncode


def wiring() -> list[str]:
    """The plugin's hooks.json runs this guard before archive_session and denies on a crash."""
    with open(os.path.join(PLUGIN, "hooks", "hooks.json"), encoding="utf-8") as fh:
        entries = json.load(fh)["hooks"]["PreToolUse"]
    problems = []
    found = [e for e in entries if re.fullmatch(e.get("matcher", ""), TOOL)]
    # Other hooks may match archive_session too (context-gate.sh matches every tool, #77); the
    # guard must be among them and fail closed.
    guards = [h.get("command", "") for e in found for h in e.get("hooks", [])
              if "archive_guard.py" in h.get("command", "")]
    if not guards:
        problems.append("hooks.json: no PreToolUse entry for " + TOOL + " runs archive_guard.py")
    for command in guards:
        if not command.rstrip().endswith("|| exit 2"):
            problems.append("hooks.json: the guard must end in `|| exit 2`: " + command)
    with open(os.path.join(PLUGIN, "scripts", "run-guard.sh"), encoding="utf-8") as fh:
        if not fh.read().rstrip().endswith("exit 2"):
            problems.append("run-guard.sh: without Python it must deny (exit 2)")
    return problems


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        clean, dirty, gone, ahead = repo(tmp)
        handed, handed_reflog = os.path.join(tmp, "wt-handed"), os.path.join(tmp, "wt-handed-reflog")
        pushed = os.path.join(tmp, "wt-pushed")
        primary = os.path.join(tmp, "repo")
        os.makedirs(os.path.join(ahead, "sub"))  # a working directory below a worktree's top
        # Hand-over notes (#80): this chat handed over in place in `inplace` (a commit not on
        # GitHub, as `ahead`); OTHER's note names another worktree than the one it works in.
        inplace = os.path.join(tmp, "wt-inplace")
        git("worktree", "add", "-q", "-b", "agent/inplace", inplace, cwd=primary)
        git("commit", "-q", "--allow-empty", "-m", "in flight", cwd=inplace)
        ENV["AGENTIC_GITHUB_FLOW_HANDOVER_STATE"] = os.path.join(tmp, "handovers")
        os.environ["AGENTIC_GITHUB_FLOW_HANDOVER_STATE"] = ENV["AGENTIC_GITHUB_FLOW_HANDOVER_STATE"]
        sys.path.insert(0, os.path.join(PLUGIN, "scripts"))
        import handover_note
        handover_note.write([APP[len("local_"):]], inplace, "local_succ0001", 12)  # bare CLI id
        appwt = os.path.join(primary, ".claude", "worktrees", "x")  # a worktree in the app's folder
        git("worktree", "add", "-q", "-b", "agent/appwt", appwt, cwd=primary)
        git("commit", "-q", "--allow-empty", "-m", "in flight", cwd=appwt)
        handover_note.write(["cccccccc-0000-0000-0000-000000000003"], appwt, "local_succ0003", 14)
        handover_note.write([OTHER], clean, "local_succ0002", 13)

        def session(sid, wt=None, **where):
            # without a worktreePath, the app reports where the chat works (default: primary)
            return {"sessionId": sid, **({"worktreePath": wt} if wt else where or {"cwd": primary})}

        def side(sid, wt, detached=False):
            # a side chat: started by another session with start_session, not detached
            return {"sessionId": sid, "worktreePath": wt, "parentSessionId": "local_parent",
                    "detached": detached}

        me = lambda wt=None, **where: session(APP, wt, **where)  # noqa: E731
        other = lambda wt=None, **where: session(OTHER, wt, **where)  # noqa: E731
        as_user = lambda rec: dict(rec, type="user")  # noqa: E731
        T1, T2 = "2026-10-24T10:00:00.000Z", "2026-10-24T11:00:00.000Z"
        cases = [
            # (name, records, target, extra, raw, sub, expected)
            ("garbage: not json", [], "self", None, "not json", False, 2),
            ("garbage: a list", [], "self", None, "[]", False, 2),
            ("garbage: tool_input not an object", [], "self", {"tool_input": "self"}, None, False, 2),
            ("garbage: no session_id", [], "", None, None, False, 2),
            ("garbage: no transcript_path", [], OTHER, {"transcript_path": None}, None, False, 2),
            ("another tool passes", [], "self", {"tool_name": "Bash"}, None, False, 0),
            ("other ok: clean, on GitHub", [use("a", OTHER, T1), res("a", other(clean), T1)], OTHER, None, None, False, 0),
            ("other ok: primary checkout", [use("a", OTHER, T1), res("a", other(), T1)], OTHER, None, None, False, 0),
            ("other ok: lookup by a subagent", [use("a", OTHER, T1, side=True), res("a", other(clean), T1, side=True)], OTHER, None, None, False, 0),
            ("other not-ok: dirty", [use("a", OTHER, T1), res("a", other(dirty), T1)], OTHER, None, None, False, 2),
            ("other not-ok: no lookup", [], OTHER, None, None, False, 2),
            ("other spoof: Bash output", bash("b", json.dumps(other()), T1), OTHER, None, None, False, 2),
            ("self ok: clean, on GitHub", [use("a", "self", T1), res("a", me(clean), T1)], "self", None, None, False, 0),
            ("self ok: primary checkout", [use("a", "self", T1), res("a", me(), T1)], "self", None, None, False, 0),
            ("self ok: worktree gone", [use("a", "self", T1), res("a", me(gone), T1)], "self", None, None, False, 0),
            ("self ok: newest result counts", [use("a", "self", T1), res("a", me(dirty), T1), use("b", "self", T2), res("b", me(clean), T2)], "self", None, None, False, 0),
            ("self not-ok: dirty", [use("a", "self", T1), res("a", me(dirty), T1)], "self", None, None, False, 2),
            ("self not-ok: a commit not on GitHub", [use("a", "self", T1), res("a", me(ahead), T1)], "self", None, None, False, 2),
            ("self not-ok: newest result dirty", [use("a", "self", T1), res("a", me(clean), T1), use("b", "self", T2), res("b", me(dirty), T2)], "self", None, None, False, 2),
            ("self not-ok: no lookup", [], "self", None, None, False, 2),
            ("self not-ok: error result", [use("a", "self", T1), res("a", me(clean), T1, err=True)], "self", None, None, False, 2),
            ("self not-ok: worktreePath not a string", [use("a", "self", T1), res("a", {"sessionId": APP, "worktreePath": 7}, T1)], "self", None, None, False, 2),
            ("self spoof: lookup of another session", [use("a", OTHER, T1), res("a", other(), T1)], "self", None, None, False, 2),
            ("self spoof: lookup by a subagent", [use("a", "self", T1, side=True), res("a", me(), T1, side=True)], "self", None, None, False, 2),
            ("self spoof: forked transcript", [use("a", "self", T1, sess="old"), res("a", me(), T1, sess="old")], "self", None, None, False, 2),
            ("self spoof: Bash output", bash("b", json.dumps(me()), T1), "self", None, None, False, 2),
            ("self spoof: api-request-blob copy", [use("a", "self", T1), res("a", me(), T1, rtype="api-request-blob")], "self", None, None, False, 2),
            ("self from a subagent: agent_id", [use("a", "self", T1), res("a", me(clean), T1)], "self", {"agent_id": "x"}, None, False, 2),
            ("self from a subagent: transcript", [use("a", "self", T1), res("a", me(clean), T1)], "self", None, None, True, 2),
            # no worktreePath: the working directory's worktree is checked (renamed key, tool-made)
            ("self ok: cwd in a clean worktree on GitHub", [use("a", "self", T1), res("a", me(cwd=clean), T1)], "self", None, None, False, 0),
            ("self ok: cwd gone", [use("a", "self", T1), res("a", me(cwd=gone), T1)], "self", None, None, False, 0),
            ("self ok: cwd outside any repository", [use("a", "self", T1), res("a", me(cwd=tmp), T1)], "self", None, None, False, 0),
            ("self not-ok: cwd below a worktree with a commit not on GitHub", [use("a", "self", T1), res("a", me(cwd=os.path.join(ahead, "sub")), T1)], "self", None, None, False, 2),
            ("self not-ok: originCwd in a dirty worktree", [use("a", "self", T1), res("a", me(originCwd=dirty, cwd=primary), T1)], "self", None, None, False, 2),
            ("self not-ok: no worktreePath and no working directory", [use("a", "self", T1), res("a", {"sessionId": APP}, T1)], "self", None, None, False, 2),
            ("other not-ok: cwd in a dirty worktree", [use("a", OTHER, T1), res("a", other(cwd=dirty), T1)], OTHER, None, None, False, 2),
            ("other not-ok: no worktreePath and no working directory", [use("a", OTHER, T1), res("a", {"sessionId": OTHER}, T1)], OTHER, None, None, False, 2),
            # the app's record shape for any target: tool_use in assistant, tool_result in user
            ("other spoof: api-request-blob copy", [use("a", OTHER, T1), res("a", other(dirty), T1), use("b", OTHER, T2), res("b", other(clean), T2, rtype="api-request-blob")], OTHER, None, None, False, 2),
            ("other spoof: tool_use in a user record", [as_user(use("a", OTHER, T1)), res("a", other(clean), T1)], OTHER, None, None, False, 2),
            # #14: a handed-over chat whose commits a successor's pushed branch holds
            ("other ok: work held by a successor's pushed branch", [use("a", OTHER, T1), res("a", other(handed), T1)], OTHER, None, None, False, 0),
            ("other not-ok: successor, but a commit only its reflog holds", [use("a", OTHER, T1), res("a", other(handed_reflog), T1)], OTHER, None, None, False, 2),
            # #18: a side chat goes only once its work landed or its pull request merged
            ("other ok: issue chat, branch pushed", [use("a", OTHER, T1), res("a", other(pushed), T1)], OTHER, None, None, False, 0),
            ("other not-ok: side chat, pull request open", [use("a", OTHER, T1), res("a", side(OTHER, pushed), T1)], OTHER, None, None, False, 2),
            ("other not-ok: side chat, held by a successor only", [use("a", OTHER, T1), res("a", side(OTHER, handed), T1)], OTHER, None, None, False, 2),
            ("other ok: side chat, landed", [use("a", OTHER, T1), res("a", side(OTHER, clean), T1)], OTHER, None, None, False, 0),
            ("other ok: side chat gone", [use("a", OTHER, T1), res("a", side(OTHER, gone), T1)], OTHER, None, None, False, 0),
            ("other ok: detached side chat, branch pushed", [use("a", OTHER, T1), res("a", side(OTHER, pushed, detached=True), T1)], OTHER, None, None, False, 0),
            ("self not-ok: side chat, pull request open", [use("a", "self", T1), res("a", side(APP, pushed), T1)], "self", None, None, False, 2),
            ("self ok: side chat, landed", [use("a", "self", T1), res("a", side(APP, clean), T1)], "self", None, None, False, 0),
            ("self ok: handed over in place, cwd in a worktree with a commit not on GitHub", [use("a", "self", T1), res("a", me(cwd=inplace), T1)], "self", None, None, False, 0),
            ("self not-ok: handed over, but the app made the worktree (worktreePath)", [use("a", "self", T1), res("a", me(inplace), T1)], "self", None, None, False, 2),
            ("other not-ok: a note for a worktree in the app's own folder", [use("a", "local_cccccccc-0000-0000-0000-000000000003", T1), res("a", {"sessionId": "local_cccccccc-0000-0000-0000-000000000003", "cwd": appwt}, T1)], "local_cccccccc-0000-0000-0000-000000000003", None, None, False, 2),
            ("other not-ok: its hand-over note names another worktree", [use("a", OTHER, T1), res("a", other(cwd=ahead), T1)], OTHER, None, None, False, 2),
            ("other not-ok: no hand-over note, cwd in a worktree with a commit not on GitHub", [use("a", OTHER, T1), res("a", other(cwd=dirty), T1)], OTHER, None, None, False, 2),
            ("self not-ok: side chat, cwd in a pushed worktree", [use("a", "self", T1), res("a", {"sessionId": APP, "cwd": pushed, "parentSessionId": "local_parent"}, T1)], "self", None, None, False, 2),
        ]
        bad = 0
        for name, recs, target, extra, raw, sub, want in cases:
            got = run(tmp, name, recs, target, extra, raw, sub)
            ok = got == want
            bad += not ok
            print(f"{'ok  ' if ok else 'FAIL'} exit {got} (want {want})  {name}")
        # A note folder that is a symlink is not trusted: the handed-over chat is checked as usual.
        real_notes = ENV["AGENTIC_GITHUB_FLOW_HANDOVER_STATE"]
        link = os.path.join(tmp, "handovers-link")
        try:
            os.symlink(real_notes, link, target_is_directory=True)
        except OSError:
            link = None  # Windows without the symlink privilege
        if link:
            ENV["AGENTIC_GITHUB_FLOW_HANDOVER_STATE"] = link
            got = run(tmp, "symlinked note folder", [use("a", "self", T1), res("a", me(cwd=inplace), T1)], "self")
            ENV["AGENTIC_GITHUB_FLOW_HANDOVER_STATE"] = real_notes
            ok = got == 2
            bad += not ok
            print(f"{'ok  ' if ok else 'FAIL'} exit {got} (want 2)  self not-ok: the note folder is a symlink")
        for problem in wiring():
            bad += 1
            print("FAIL " + problem)
        print(f"{len(cases) - bad}/{len(cases)} cases as expected; hooks.json wiring checked")
        return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
