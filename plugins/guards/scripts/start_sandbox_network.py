#!/usr/bin/env python3
"""SessionStart and SubagentStart hook (Claude Code), opt-in with the sandbox-network guard: one
sentence of fact, before the first call, on which commands leave the sandbox only alone (#135).

A trial: every session starts with a chained network call, the model's own default, and learns the
lone form only from the guard's first refusal. The measure is the share of sessions whose first
network call is lone with the sandbox on (7% before the guard, 25% with it, `refusals.md` of
#123); if a week with this sentence does not raise it, the hook goes (`DESIGN_DECISIONS.md`).

It names only the commands the user's `sandbox.excludedCommands` match, read as
`pre_tool_sandbox_network.py` beside it reads them, and prints nothing with the sandbox off, no
such entry, or on native Windows. It adds context and decides nothing. Faults: exit 0, silent.
Installed by `install.sh --guards sandbox` in `~/.claude/settings.json`.

Usage as a hook: JSON on stdin. Test: `python3 tests/sandbox_network_guard.py`.
"""
import importlib.util
import json
import os
import re
import sys

EVENTS = ("SessionStart", "SubagentStart")


MAX_NAMED = 8  # entries the sentence spells out


def sentence(guard) -> str:
    entries = [e for e in guard.excluded_patterns()
               if re.match(r"(gh|git)\b", e) and not re.match(r"git\s+-", e)]
    if not entries:
        return ""
    named = ", ".join(f"`{e}`" for e in entries[:MAX_NAMED]) + (
        "" if len(entries) <= MAX_NAMED else ", and more")
    return (f"In this setup a Bash call leaves the sandbox by itself only when every part of it "
            f"matches an excluded command ({named}); beside `cd`, a pipe to another command, "
            "`$(...)`, a redirection to a file or another command, or as `git -C`, a `gh` or git "
            "ssh command runs inside, where ~/.ssh and the gh login are hidden, and fails: that is "
            "the sandbox, not a missing key or login.")


def main() -> int:
    try:
        event = json.load(sys.stdin).get("hook_event_name")
        spec = importlib.util.spec_from_file_location("guard", os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "pre_tool_sandbox_network.py"))
        guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(guard)
        text = sentence(guard) if event in EVENTS else ""
    except Exception:  # a fault here never disturbs a session's start
        return 0
    if text:
        json.dump({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}},
                  sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
