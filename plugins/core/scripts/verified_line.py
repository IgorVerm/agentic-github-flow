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

It too starts at the beginning of a line outside a fence. A line meant as one that is not of this
form does not parse, so that no open part is missed: a line that opens with the words `check
open` in any case, with a colon or an issue's number right after them, whatever Markdown stands
before or around them (a list item, a quote, a table cell, a heading, bold, an indent), also in a
code block that never closes. In a code span it takes the issue's number: prose names the prefix
in one. Any other wording is prose, the reviewer's to read.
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
          does not parse, or when an issue with an open part would be closed: by a closing keyword
          in the body (outside code) and, with --pr, by one in the title or a commit message or
          by GitHub's own list of linked issues; exits 2 on a usage error, a body that is not
          UTF-8, or a pull request that cannot be read.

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
# a fence that opens a code block, also on the line of a list item (its first group)
FENCE = re.compile(r"\A\s*((?:(?:[-*+]|\d+[.)])\s+)*)(`{3,}|~{3,})(.*)\Z")
_KIND_ALT = "|".join(re.escape(k) for k in KINDS)
ITEM = re.compile(rf"\A({_KIND_ALT})\s*:\s*(.*)\Z", re.S)
KIND_HEAD = re.compile(rf"\A({_KIND_ALT})(?![\w-])")
SPLIT = re.compile(rf"\s*;\s*(?=(?:{_KIND_ALT})\s*:)")
COMMENT_URL = re.compile(
    r"https://github\.com/[\w.-]+/[\w.-]+/issues/\d+#issuecomment-\d+")
STANDING = re.compile(r"\A(.*?\S)\s+fails when\s+(\S.*)\Z", re.S)
OPEN = re.compile(r"\A#(\d+):\s*(\S.*?)\s*;\s*can show it:\s*(\S.*)\Z")
# a line meant as one, whatever the case or the Markdown before it; in a code span or without its
# colon only with an issue's number right after it, since prose names the line in one
OPEN_MEANT = re.compile(r"\A(?:[\s>*_~+#|\u2022-]|\d+[.)]\s|\[[ x]\])*"
                        r"(?:check\s+open[\s*_]*:|`*check\s+open[\W_]*#\d)", re.I)
CODE_SPAN = re.compile(r"(`+)(?!`).*?(?<!`)\1(?!`)")
# GitHub's closing keywords, before `#n`, `GH-n`, `owner/repo#n` or an issue's URL
CLOSES = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\b:?\s+"
                    r"(?:(?:[\w.-]+/[\w.-]+)?#|GH-|https://github\.com/[\w.-]+/[\w.-]+/issues/)"
                    r"(\d+)\b", re.I)
DISPUTED = re.compile(r"^\s*(?:\d+[.)]\s*)?(?:\*\*)?Verified line disputed:", re.M)


def fences(body: str | None) -> tuple:
    """(the lines of <body> outside fenced code blocks, those inside a block that never closes),
    as GitHub reads them: a block opened on a list item's line ends with that item too. A fence
    on a later line of an item, indented four columns or more, is not seen as one: a line in it
    counts, which refuses an example rather than missing an open part."""
    found, hidden, fence, column = [], [], None, 0
    for line in (body or "").splitlines():
        bare, indent = line.strip(), len(line) - len(line.lstrip())
        if fence and column and bare and indent < column:
            fence = None  # the list item ended, and its code block with it
        if fence:
            if bare and set(bare) == {fence[0]} and len(bare) >= len(fence) \
                    and (column or indent <= 3):
                fence = None
            else:
                hidden.append(line)
            continue
        m = FENCE.match(line)
        if m and (m.group(1) or indent <= 3) \
                and not (m.group(2)[0] == "`" and "`" in m.group(3)):  # else a code span
            fence, column, hidden = m.group(2), m.start(2) if m.group(1) else 0, []
        else:
            found.append(line)
    return found, hidden if fence else []


def lines(body: str | None) -> list:
    """The `Verified:` lines of <body> outside fenced code blocks, without the prefix."""
    return [l[len(PREFIX):].strip() for l in fences(body)[0] if l.startswith(PREFIX)]


def open_parts(body: str | None) -> list:
    """[(issue number, part of its Check, who or what can show it), ...] of the `Check open:`
    lines of <body>; ValueError when a line meant as one does not parse."""
    outside, unclosed = fences(body)
    if any(OPEN_MEANT.match(line) for line in unclosed):
        raise ValueError(f"{OPEN_FORM} stands in a code block that is never closed")
    found = []
    for line in outside:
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


def commit_message(headline: str, body: str) -> str:
    """A commit's message from the two halves gh gives. GitHub cuts a long subject, in the middle
    of a word too: the headline then ends in an ellipsis and the body opens with one."""
    if headline.endswith("\u2026") and body.startswith("\u2026"):
        return headline[:-1] + body[1:]
    return f"{headline}\n\n{body}"


def early_closes(left: list, body: str | None, title: str = "", linked: list = (),
                 commits: list = ()) -> list:
    """The reasons a merge would close an issue of <left> (open_parts()), each with what names
    the issue and the way out. <body> is the pull request's, whose code closes nothing; <linked>
    the issue numbers GitHub lists as closed by it (closingIssuesReferences, which follows the
    body and the links made by hand); <commits> its commits as (sha, message)."""
    named = closes(CODE_SPAN.sub("", "\n".join(fences(body)[0])))
    reasons = []
    for n in sorted({n for n, _, _ in left}, key=int):
        ways = []
        if n in named:
            ways.append(f"write `Refs #{n}` in the body in place of the closing keyword")
        elif n in {str(i) for i in linked}:
            ways.append(f"unlink #{n} under Development on the pull request")
        if n in closes(title):
            ways.append("take the closing keyword out of the title")
        shas = [sha[:10] for sha, message in commits if n in closes(message)]
        if shas:
            ways.append(f"commit {', '.join(shas)} holds a closing keyword, and a pushed message "
                        "cannot be reworded: merge only on the user's word, then reopen "
                        f"#{n} (the cleanup-merged skill, step 4)")
        if ways:
            parts = "; ".join(part for m, part, _ in left if m == n)
            reasons.append(f"the merge would close #{n}, whose Check has an open part ({parts}): "
                           + "; ".join(ways))
    return reasons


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


def pr_read(number: str, path: str, repo: str | None, fields: str) -> dict | None:
    """The <fields> of pull request <number>, its body among them, read with gh; None (the
    reason printed) when they cannot be read."""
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
        r = subprocess.run(command + ["pr", "view", number, "-R", repo, "--json", fields],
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
    if not isinstance(pr, dict) or not isinstance(pr.get("body"), str) \
            or any(pr.get(f) is None for f in fields.split(",")):
        why = r.stderr.strip()[:200] or f"gh's answer lacks one of {fields}"
        print(f"verified_line: cannot read pull request {number}: {why}", file=sys.stderr)
        return None
    return pr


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
        where = (opts["--pr"], opts.get("-C", "."), opts.get("-R"))
        body = (pr_read(*where, "body") or {}).get("body")
    else:
        body = read_body(opts["--body-file"])
    if body is None:
        return 2
    try:
        items, left = parse(body), open_parts(body)
    except ValueError as e:
        print(f"verified_line: {e}", file=sys.stderr)
        return 1
    said = {}
    if left and "--pr" in opts:
        said = pr_read(*where, "body,title,closingIssuesReferences,commits")
        if said is None:
            return 2
    early = early_closes(left, body, said.get("title", ""),
                         [i["number"] for i in said.get("closingIssuesReferences", [])],
                         [(c["oid"], commit_message(c["messageHeadline"], c["messageBody"]))
                          for c in said.get("commits", [])])
    if early:
        print("\n".join(f"verified_line: {why}" for why in early), file=sys.stderr)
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
