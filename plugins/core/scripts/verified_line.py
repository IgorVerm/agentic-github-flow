#!/usr/bin/env python3
"""Read the `Verified:` line of a landing and its `Check open:` lines: the owner of both formats.

Usage: python3 verified_line.py check --body-file <file|->
       python3 verified_line.py check --pr <n> [-C <checkout>] [-R <owner>/<repo>]

Whoever lands writes the line: the author in the pull request body (the ship-change skill's
step 4), in local-main mode the lander in the landing comment (local-main.md §1; on the
independent route the author proposes it in the hand-over as `Proposed Verified: ...`, which
is no line to this script, and the reviewer lands it confirmed or corrected, §2); the verify
skill says which evidence to choose, and the review-change skill's step 4 checks it. One line
per landing, never per commit:

  Verified: <kind>: <evidence>[; <kind>: <evidence>]...

The line starts at the beginning of a line of the body, outside a fenced code block (a fence
closes only on a bare fence of its own character, at least as long), and the body holds
exactly one. The kinds, in lower case:

  goal            the issue's check was run and met. A script or patch made for it is named by
                  the URL of its comment on the issue (task_checks() lists those URLs; a
                  comment on a pull request is no task check).
  tests           existing checks ran and passed.
  standing-check  a check added to those that run on every change, for a critical system; its
                  evidence reads `<test> fails when <defect>`, both named.
  run             the product or tool was run and its behaviour observed.
  seen            a screenshot or rendered result was looked at.
  none            nothing to run; the evidence is the reason, and it stands alone.

Several kinds are joined by `;`. A `;` that is not followed by a kind and a colon stays part of
the evidence. Every kind needs evidence after its colon.

A part of an issue's `Check:` that the landing does not show stands beside that line, one line
per part, so a landing with several issues names the issue of each (#283):

  Check open: #<n>: <part>; can show it: <who or what>

It too starts at the beginning of a line outside a fence; one that is malformed, or stands as a
bullet, bold, indented or in another case, does not parse, so that no open part is missed.
Without an open part there is no line, and a body from before the form parses as it did. With
one, `goal` speaks for the parts that were shown. An open part holds back the closing of its
issue, never the landing: the body says `Refs #<n>`, merge_pr.py refuses a merge that would
close it, and the cleanup-merged skill's step 4 says when the issue may close. In a hand-over the
line reads `Proposed Check open: ...`, which is no line to this script.

A reviewer who finds the line's evidence not real, not fitting the change, or proving another
check than the issue's, or a part of that check neither shown nor named open, says so in a
findings item that opens with `Verified line disputed:` (disputed() finds it in a review comment;
the report counts those).

  check   prints each kind and its evidence, the task-check URLs and the open parts, and
          exits 0; exits 1 with the reason when the body has no line, more than one, or one that
          does not parse, or when a closing keyword in it (outside code) names an issue with an
          open part; exits 2 on a usage error, a body that is not UTF-8, or a pull request whose
          body cannot be read.

The body is --body-file (`-` reads stdin), read as UTF-8, or with --pr the body of pull request
<n> as `gh pr view` gives it, so no shell redirection is needed (inside the Claude Code sandbox
gh runs only as a call of its own). -R must name the same repository as origin; without it,
origin on github.com. AGENTIC_GITHUB_FLOW_GH, a JSON list, replaces the `gh` command. With
--body-file it is offline. merge_pr.py, push_branch.py and promote_main.py (beside this file)
check the line by parse() where the row `verification gate` of HANDOFF.md's `## Verification`
says so (landing.py's verification_gate()).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

OPEN_PREFIX = "Check open:"
OPEN_FORM = "`Check open: #<n>: <part>; can show it: <who or what>`"
KINDS = ("goal", "tests", "standing-check", "run", "seen", "none")
PREFIX = "Verified:"
FENCE = re.compile(r"\A\s{0,3}(`{3,}|~{3,})(.*)\Z")
_KIND_ALT = "|".join(re.escape(k) for k in KINDS)
ITEM = re.compile(rf"\A({_KIND_ALT})\s*:\s*(.*)\Z", re.S)
KIND_HEAD = re.compile(rf"\A({_KIND_ALT})(?![\w-])")
SPLIT = re.compile(rf"\s*;\s*(?=(?:{_KIND_ALT})\s*:)")
COMMENT_URL = re.compile(
    r"https://github\.com/[\w.-]+/[\w.-]+/issues/\d+#issuecomment-\d+")
STANDING = re.compile(r"\A(.*?\S)\s+fails when\s+(\S.*)\Z", re.S)
OPEN = re.compile(r"\A#(\d+):\s*(\S.*?)\s*;\s*can show it:\s*(\S.*)\Z")
# a line meant as one: any case, indented, a list item or bold
OPEN_MEANT = re.compile(r"\A\s*(?:(?:[-*+]|\d+[.)])\s+)?(?:\*\*|__)?check open(?:\*\*|__)?\s*:",
                        re.I)
CODE_SPAN = re.compile(r"(`+)(?!`).*?(?<!`)\1(?!`)")
# GitHub's closing keywords, before `#n`, `GH-n`, `owner/repo#n` or an issue's URL
CLOSES = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\b:?\s+"
                    r"(?:(?:[\w.-]+/[\w.-]+)?#|GH-|https://github\.com/[\w.-]+/[\w.-]+/issues/)"
                    r"(\d+)\b", re.I)
DISPUTED = re.compile(r"^\s*(?:\d+[.)]\s*)?(?:\*\*)?Verified line disputed:", re.M)


def unfenced(body: str | None) -> list:
    """The lines of <body> outside fenced code blocks."""
    found, fence = [], None
    for line in (body or "").splitlines():
        m = FENCE.match(line)
        if m:
            mark = m.group(1)
            if fence is None:
                fence = mark
            elif mark[0] == fence[0] and len(mark) >= len(fence) and not m.group(2).strip():
                fence = None
            continue
        if fence is None:
            found.append(line)
    return found


def lines(body: str | None) -> list:
    """The `Verified:` lines of <body> outside fenced code blocks, without the prefix."""
    return [l[len(PREFIX):].strip() for l in unfenced(body) if l.startswith(PREFIX)]


def open_parts(body: str | None) -> list:
    """[(issue number, part of its Check, who or what can show it), ...] of the `Check open:`
    lines of <body>; ValueError when a line meant as one does not parse."""
    found = []
    for line in unfenced(body):
        if not OPEN_MEANT.match(line):
            continue
        m = OPEN.match(line[len(OPEN_PREFIX):].strip()) if line.startswith(OPEN_PREFIX) else None
        if not m:
            raise ValueError(f"{line.strip()[:80]!r} is not {OPEN_FORM}, plain at the start of "
                             "a line; without an open part leave it out")
        found.append((str(int(m.group(1))), m.group(2), m.group(3)))
    return found


def closes(text: str | None) -> set:
    """The numbers of the issues a closing keyword in <text> names, whatever their repository."""
    return {str(int(n)) for n in CLOSES.findall(text or "")}


def body_closes(body: str | None) -> set:
    """closes() of a pull request body, whose code blocks and code spans close nothing."""
    return closes(CODE_SPAN.sub("", "\n".join(unfenced(body))))


def parse_line(text: str) -> list:
    """[(kind, evidence), ...] for the text after `Verified:`; ValueError with the reason."""
    text = (text or "").strip()
    if not text:
        raise ValueError("the line is empty: write `Verified: <kind>: <evidence>`")
    items = []
    for part in SPLIT.split(text):
        m = ITEM.match(part.strip())
        bare = KIND_HEAD.match(part.strip())
        if not m and bare:
            kind = bare.group(1)
            what = "a reason" if kind == "none" else "evidence"
            raise ValueError(f"`{kind}` needs a colon after it, then {what}: "
                             f"`Verified: {kind}: <{what.split()[-1]}>`")
        if not m:
            head = part.strip().split(":", 1)[0][:40]
            raise ValueError(f"{head!r} is not a kind: one of {', '.join(KINDS)}, then a colon")
        kind, evidence = m.group(1), m.group(2).strip()
        if not evidence:
            what = "a reason" if kind == "none" else "evidence"
            raise ValueError(f"`{kind}:` needs {what} after the colon")
        if kind == "standing-check" and not STANDING.match(evidence):
            raise ValueError("`standing-check:` reads `<test> fails when <defect>`, both named")
        items.append((kind, evidence))
    if len(items) > 1 and any(k == "none" for k, _ in items):
        raise ValueError("`none` stands alone: nothing was run, so no other kind can be given")
    return items


def parse(body: str | None) -> list:
    """The one `Verified:` line of <body>, parsed; ValueError when it is missing, doubled or
    does not parse, or when a `Check open:` line beside it does not."""
    found = lines(body)
    if not found:
        raise ValueError("no `Verified:` line: one per landing, at the start of a line")
    if len(found) > 1:
        raise ValueError(f"{len(found)} `Verified:` lines: one per landing")
    items = parse_line(found[0])
    open_parts(body)
    return items


def task_checks(items: list) -> list:
    """The issue-comment URLs the `goal` items name: the task checks a reviewer runs."""
    return [u for k, e in items if k == "goal" for u in COMMENT_URL.findall(e)]


def disputed(review: str | None) -> bool:
    """Whether a review comment disputes the line it reviewed."""
    return bool(DISPUTED.search(review or ""))


def read_body(path: str) -> str | None:
    try:
        if path == "-":
            return sys.stdin.buffer.read().decode("utf-8-sig")
        with open(path, encoding="utf-8-sig") as f:
            return f.read()
    except (OSError, UnicodeDecodeError) as e:
        print(f"verified_line: cannot read {path} as UTF-8: {e}", file=sys.stderr)
        return None


def pr_body(number: str, path: str, repo: str | None) -> str | None:
    """The body of pull request <number>, read with gh; None (the reason printed) when it
    cannot be read."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from landing import GITHUB_URL, gh_command
    command = gh_command()
    url = subprocess.run(["git", "-C", path, "remote", "get-url", "origin"],
                         stdin=subprocess.DEVNULL, capture_output=True, text=True,
                         encoding="utf-8", errors="replace").stdout.strip()
    m = GITHUB_URL.match(url)
    origin_repo = f"{m.group(1)}/{m.group(2)}" if m else None
    if repo and origin_repo and repo.lower() != origin_repo.lower():
        print(f"verified_line: -R {repo} is not origin's repository {origin_repo}",
              file=sys.stderr)
        return None
    repo = repo or origin_repo
    if command is None or not repo:
        print("verified_line: --pr needs gh, and an origin on github.com or -R <owner>/<repo>",
              file=sys.stderr)
        return None
    try:
        r = subprocess.run(command + ["pr", "view", number, "-R", repo, "--json", "body"],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"verified_line: cannot read pull request {number}: gh did not finish: {e}",
              file=sys.stderr)
        return None
    try:
        pr = json.loads(r.stdout) if r.returncode == 0 else None
    except ValueError:
        pr = None
    if not isinstance(pr, dict) or not isinstance(pr.get("body"), str):
        why = r.stderr.strip()[:200] or "no body in gh's answer"
        print(f"verified_line: cannot read pull request {number}: {why}", file=sys.stderr)
        return None
    return pr["body"]


def main(argv: list) -> int:
    try:
        sys.stdout.reconfigure(errors="replace", newline="\n")
        sys.stderr.reconfigure(errors="replace")
    except AttributeError:
        pass
    if argv[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return 0
    opts, rest = {}, argv[1:]
    while len(rest) >= 2 and rest[0] in ("--body-file", "--pr", "-C", "-R") \
            and rest[0] not in opts:
        opts[rest[0]] = rest[1]
        rest = rest[2:]
    source = [k for k in ("--body-file", "--pr") if k in opts]
    if argv[:1] != ["check"] or rest or len(source) != 1 or \
            ("--pr" in opts and not opts["--pr"].isdigit()) or \
            ("--body-file" in opts and ({"-C", "-R"} & set(opts))):
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import repo_trust  # beside this file: may git run in another repository (#220)
    repo_trust.apply(opts.get("-C", "."))
    if "--pr" in opts:
        body = pr_body(opts["--pr"], opts.get("-C", "."), opts.get("-R"))
    else:
        body = read_body(opts["--body-file"])
    if body is None:
        return 2
    try:
        items, left = parse(body), open_parts(body)
    except ValueError as e:
        print(f"verified_line: {e}", file=sys.stderr)
        return 1
    early = sorted({n for n, _, _ in left} & body_closes(body), key=int)
    if early:
        print(f"verified_line: the body closes #{', #'.join(early)}, whose Check has an open "
              "part: write `Refs` in place of the closing keyword", file=sys.stderr)
        return 1
    for kind, evidence in items:
        print(f"{kind}: {evidence}")
    for url in task_checks(items):
        print(f"task check: {url}")
    for n, part, who in left:
        print(f"open: #{n}: {part} (can show it: {who})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
