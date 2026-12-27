#!/usr/bin/env python3
"""Read a landing comment of local-main mode: the one owner of its format.

A module, not a command. The ship-change skill's local-main.md §1 shows the form; whoever lands
writes it and promote_main.py posts it on the landing's issue:

  🤖 <model> (<role>): Landed on local <landing branch> at <sha>: <what>; ...; overlap: <result>

promote_main.py checks it before a landing, push_landing.py takes it as the proof that an
outgoing commit landed, and verify_report.py and verify_measures.py count landings by it.
merge_pr.py's EXCLUDED holds this file for the user's word, since a gate reads it.
"""
from __future__ import annotations

import re

LANDED = re.compile(r"\A\s*\N{ROBOT FACE}[^\n(]*\([^)\n]*\):\s*(?:\*\*)?(Landed on local)\b")
LANDED_AT = re.compile(r"Landed on local \S+ at `?([0-9a-f]{7,40})\b")
# the landing comment's overlap result: `; overlap: <result>` in its first line (local-main.md
# §1), or a line `Overlap check: <result>` as a pull request body has it; a result,
# not an empty label or the template's `<result>`
OVERLAP_RESULT = re.compile(r"\boverlap(?: check)?[ \t]*:[ \t]*[^\s;<]", re.I)


def first_line(body: str) -> str:
    stripped = body.lstrip()
    return stripped.splitlines()[0] if stripped else ""


def landed_at(line: str) -> re.Match | None:
    """LANDED_AT where the first line <line> opens as a landing comment (LANDED), and nowhere
    else: a commit the line mentions further on is not the one that landed (#288), and a line
    whose signature names one already is refused."""
    opening, m = LANDED.match(line), LANDED_AT.search(line)
    return m if opening and m and m.start() == opening.start(1) else None


def landed_sha(body: str) -> str | None:
    """The first sha the first line of a landing comment names as landed, or None when it does
    not open as one. This only picks a commit's comment, so a line of the wrong form counts too:
    comment_reason() then refuses it, where skipping it would let an older comment stand (#288)."""
    line = first_line(body)
    m = LANDED_AT.search(line) if LANDED.match(line) else None
    return m.group(1) if m else None


def comment_reason(body: str, lb: str, cand: str) -> str | None:
    """Why <body> is not the landing comment of <cand> on <lb>, or None."""
    line = first_line(body)
    form = (f"`\N{ROBOT FACE} <model> (<role>): Landed on local {lb} at <sha>: ...` "
            "(local-main.md \N{SECTION SIGN}1)")
    if not LANDED.match(line):
        return f"the landing comment's first line must open with {form}; it is {line[:80]!r}"
    m = landed_at(line)
    if not m:
        return f"the landing comment's first line names no `at <sha>` where it opens: {form}"
    branch = m.group(0)[len("Landed on local "):].split(" at ")[0].strip("`")
    if branch != lb:
        return f"the landing comment names the branch {branch}, not the landing branch {lb}"
    if not cand.startswith(m.group(1)):
        return f"the landing comment names {m.group(1)}, which is not the candidate {cand[:10]}"
    if not OVERLAP_RESULT.search(body):
        return ("the landing comment has no overlap result (`overlap: <result>`, "
                "local-main.md \N{SECTION SIGN}1)")
    return None
