#!/usr/bin/env python3
"""The candidates and counts of H1 and H2 of the verify evaluation, read from git and gh.

Usage: python3 verify_measures.py --transition <start> <end> --length <days> --out <file>
       [--second-split <end>] [--areas <file>] [--as-of <time>] [--exclude-issues <n,...>]
       [-C <checkout>] [-R <owner>/<repo>]

docs/evaluations/verify-effect.md owns the definitions; its section numbers are named below.
This script is mechanical: it finds candidates and counts, it classifies nothing (the blind
classifier of §5 does, #234). It sits beside verify_report.py, whose readers it reuses, as a
script of its own, because its input (periods, an area map) and its output (a file per landing,
aggregates only on stdout) differ from that report's.

Times are UTC: a date (YYYY-MM-DD) is its midnight, or an ISO 8601 time with `Z` or an offset.

Periods (§2). --transition gives its start T0 and end T1, --length the window L in days. The
before-period is [T0 - L, T0), cut at the repository's first commit; the after-period
[T1, T1 + L). A landing belongs to the period in which its work started: the earlier of the
first commit of its branch (the oldest authored date among its commits) and its claim comment
(a signed comment `🤖 <model> (<role>): claimed ...` on its issue). Work started in the
before-period and landed at T0 or later belongs to the transition, as does work started in it;
both are left out. --second-split gives a second T1 (same T0, L and every other rule); each
landing's period under it is written to the --out file only (`period_second`), never to
stdout, where one table minus another would give a cell under 5 away. A landing's
status: `counted`, `transition` or `outside` (no split puts it in the before- or after-period),
`W not elapsed`, `excluded: bot` or `excluded: issue`.

Landings (§3). A merged pull request, or an issue closed with a landing comment (verify_report.py's
LANDED; the newest is the landing, at the commit its `Landed on local <branch> at <sha>` names).
A pull request's issues: the number of its branch (`<n>-` after the last `/`) and the issues its
body closes (`Closes|Fixes|Resolves #n`). Its commits: the ones gh lists, plus its merge commit.
A landing on local main's commits: those its landing commit reaches, committed in the periods'
span, whose subject names `(#n)`. A landing whose author is a bot (`is_bot`, a login
ending in `[bot]` or starting with `app/`), or whose issue --exclude-issues names (the
evaluation's own, #232 and its sub-issues), is excluded.

The observation window W = 14 days (§3): a landing counts only when its landing time plus W is
not after --as-of (default now); escape candidates are counted only within W after it.

Escape candidates (§3), per landing, each with its source and the signals that found it:
  revert       a commit that says `This reverts commit <sha>`, <sha> one of the landing's
               commits, landed within W. A revert inside the same landing, or whose own issues
               and the reverted commit's share one, is rework (`reverts_inside`), not a
               candidate. A commit's issues: those its landing has, and the `#n` in its message
               outside the quoted subject `Revert "..."` that git writes.
  reference    a later landing whose title, body or commit messages, with the `Missed by:` lines
               taken out, name the landing's issue, pull request or a commit of it (7 or more
               hex digits); not a landing whose revert of it was ruled rework.
  missed-by    the same, named only in a `Missed by: <stage>` line. A candidate whose only signal
               is this one is counted apart (§3, vocabulary asymmetry).
  reopen       the landing's issue reopened within W (GitHub's issue events; a number no issue
               has is named in `events_unread`).
  bug issue    an issue opened within W, with a label holding `bug` or `defect`, whose title or
               body names the landing.
Caught candidates (§3):
  fixups       commits of a pull request, after its first and not merges, whose subject starts
               with `fixup!`, `squash!` or `amend!` or names a fix, repair or correction.
  findings     the items of each findings verdict (review_verdict.py's format; its numbered lines,
               else its bullets, at the outermost level, at least one), and as many for a review
               that requests changes.
  ci_failures  the GitHub Actions runs on one of the pull request's commits, before its merge,
               that ended failure, timed_out or startup_failure.
The control set: counted landings with no findings item and no escape candidate.
Misses per stage: the stages of the `Missed by:` lines of the escape candidates, per period.
Rework: the commits (not merges) after the first head offered for review, which is the commit the
first review verdict names, or without one the head when the pull request was opened; the
findings rounds (merge_pr.py's count); the reverts inside.
Strata: size, the changed lines (additions and deletions) in `<=50`, `51-300`, `>300`; area, from
the --areas file, a JSON object of path prefix to area: a landing's area is the one holding most
of its changed lines (the longest prefix wins per file; none: `other`); without the file, `all`.

Output. --out names the per-landing candidates file (JSON), the input of #234; for a private
repository it stays on this machine. stdout gets aggregates only, per period and stratum: a cell
with fewer than 5 landings prints `<5` in every column, and so does the smallest other cell of
its dimension (sizes, or areas) while the hidden ones hold 1 to 4 landings together, so that the
`all` row minus the shown cells does not give them away.

Read only the span asked, from the before-period's start to --as-of: gh is asked for the pull
requests merged, the issues closed (with their comments), the issues opened (without them) and
the Actions runs created in it, under the repository's name today, and for the comments and
events of an issue a landing names that those lists do not hold; git for the commits since then.
An issue is a landing only when it is closed at --as-of: one that landed and was reopened, and
was still open then or closed again only later, drops out together with its reopening.

Nothing is cut short in silence. GitHub returns at most CAP rows for one search or list of runs,
whatever its total (which for runs stops at RUNS_CEILING), and refuses a query that could reach
too many nodes. So each list is asked for its total first, a span with more than SHARE rows
(RUNS_SHARE runs) is split in time, the parts are read in pages, READERS at a time, and the rows
read must equal each part's total; a row with more nested rows than a page holds (NESTED:
commits, files, comments, reviews) gets the rest in a call of its own, checked the same way.
Whatever does not add up is an error, never a smaller count. --out holds under `read` how many
pull requests merged and issues closed were read, in all and per period.

Inside the Claude Code sandbox gh cannot read its configuration: run the script outside it.
AGENTIC_GITHUB_FLOW_GH replaces gh (tests). Exit 0 with the file written and the aggregates
printed, 2 on a usage error or what cannot be read, the reason on stderr; an --out file of an
earlier run then stays as it was.
"""
from __future__ import annotations

import concurrent.futures
import datetime
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from landing import landing_ref  # noqa: E402
from merge_pr import findings_rounds  # noqa: E402
from review_verdict import verdict  # noqa: E402
from verify_report import (LANDED, LANDED_AT, REVERTS, Unreadable, gh_list,  # noqa: E402
                           git, landing_comments, repository, utc)

W_DAYS = 14
MIN_CELL = 5
STAGES = ("author", "review", "gate-ci")
SIZES = ("<=50", "51-300", ">300")
CAP = 1000    # the rows GitHub returns at most for one search, or one list of runs
SHARE = 100   # the rows of one part: under CAP, and small enough to read parts side by side
PAGE = 25     # the rows of one page of a search, each with its nested rows: 50 pull requests
              # took GitHub over its 10 seconds (HTTP 502), 25 about 2 seconds (measured, #275)
LIGHT = 100   # the same for rows without nested rows, GitHub's most
RUNS_SHARE = 500     # SHARE for the Actions runs, whose rows are light
RUNS_CEILING = 2500  # where GitHub's count of runs created in a span stops (measured, #278)
NESTED = 100  # the nested rows of one page, GitHub's most
READERS = 4   # the gh or git calls that run at once
TRIES = 3     # how often a call is made that GitHub answers with a 502, 503 or 504
PERSON = "author{login __typename}"
THREAD = {"comments": PERSON + " body createdAt",
          "reviews": PERSON + " body state submittedAt"}
PR_NESTED = dict(THREAD, files="path additions deletions",
                 commits="commit{oid authoredDate committedDate messageHeadline messageBody}")
ISSUE_NESTED = {"comments": THREAD["comments"]}
PR_FIELDS = ("number title body " + PERSON + " createdAt mergedAt mergeCommit{oid} headRefName "
             "additions deletions")
ISSUE_FIELDS = ("number title body createdAt closedAt labels(first:100){totalCount nodes{name}} "
                "timelineItems(first:100,itemTypes:REOPENED_EVENT){filteredCount "
                "nodes{...on ReopenedEvent{createdAt}}}")
CLAIM = re.compile(r"\A\s*\N{ROBOT FACE}[^\n(]*\([^)\n]*\):\s*(?:\*\*)?claim", re.I)
BRANCH_ISSUE = re.compile(r"(?:\A|/)(\d+)-")
CLOSES = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s+#(\d+)\b", re.I)
NUMBER = re.compile(r"#(\d+)\b")
SHA = re.compile(r"\b[0-9a-f]{7,40}\b")
MISSED = re.compile(r"^[ \t]*(?:[-*+>][ \t]*)*(?:\*\*)?Missed by(?:\*\*)?[ \t]*:(.*)$", re.M | re.I)
QUOTED_REVERT = re.compile(r'^[ \t]*(?:[-*+][ \t]+)?Revert ".*"', re.M)
FIXUP = re.compile(r"\A(?:fixup!|squash!|amend!)|\b(?:fix(?:es|ed)?|repair(?:s|ed)?|"
                   r"correct(?:s|ed)?)\b", re.I)
MERGE_SUBJECT = re.compile(r"\AMerge (?:branch|remote-tracking branch|pull request|"
                           r"commit|'|[0-9a-f]{7,40}\b|origin/)", re.I)
VERDICT_SHA = re.compile(r"\A(?:\*\*)?(?:Findings at|Approved)(?:\*\*)?\s*:?\s*`?([0-9a-f]{7,40})",
                         re.I)
NUMBERED = re.compile(r"^\d+[.)][ \t]+\S", re.M)  # the outermost level only:
BULLET = re.compile(r"^[-*+][ \t]+\S", re.M)       # indented sub-items are not items
BUG = re.compile(r"bug|defect", re.I)
FAILED = {"failure", "timed_out", "startup_failure"}
# printed with the aggregates: what a count falls back to where the data leave it open
DEFAULTS = (
    "no claim comment: work starts at the first commit",
    "no review verdict: rework counts the commits after the pull request was opened, and 0 on "
    "local main",
    "a first verdict whose commit is not on the branch (a rebase): no rework commits",
    "no --areas: one area, `all`",
    "a landing's area: the one holding most of its changed lines, the first by name on a tie",
    "a `Missed by:` stage outside author, review and gate-ci: `other`",
)


def when(text: str) -> datetime.datetime:
    """A date (its midnight) or an ISO 8601 time, as UTC."""
    text = text.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return datetime.datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=datetime.timezone.utc)
    moment = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=datetime.timezone.utc)
    return moment.astimezone(datetime.timezone.utc)


def iso(moment: datetime.datetime | None) -> str | None:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ") if moment else None


def stamp(text) -> datetime.datetime | None:
    try:
        return utc(str(text)) if text else None
    except ValueError:
        return None


class Periods:
    """The before-period, the transition and the after-period of one split (§2)."""

    def __init__(self, t0, t1, length, first_commit):
        self.t0, self.t1 = t0, t1
        self.before = (max(t0 - length, first_commit) if first_commit else t0 - length, t0)
        self.after = (t1, t1 + length)

    def of(self, started, landed) -> str | None:
        """'before', 'after', 'transition' or None (outside both windows)."""
        if started is None:
            return None
        if self.before[0] <= started < self.before[1]:
            return "before" if landed < self.t0 else "transition"
        if self.t0 <= started < self.t1:
            return "transition"
        if self.after[0] <= started < self.after[1]:
            return "after"
        return None


def commit_index(path: str, ref: str, since: datetime.datetime) -> dict:
    """{sha: {subject, message, committed, authored}} of the commits on <ref> committed since
    <since>."""
    r = git(path, "log", f"--since={iso(since)}", "--format=%H%x00%cI%x00%aI%x00%B%x1e", ref)
    if r.returncode != 0:
        raise Unreadable("git log failed: " + r.stderr.strip()[:200])
    found = {}
    for entry in r.stdout.split("\x1e"):
        sha, _, rest = entry.strip("\n").partition("\x00")
        committed, _, rest = rest.partition("\x00")
        authored, _, message = rest.partition("\x00")
        if sha:
            found[sha] = {"message": message.strip("\n"),
                          "subject": message.strip("\n").split("\n", 1)[0],
                          "committed": stamp(committed), "authored": stamp(authored)}
    return found


def own_issues(message: str) -> set:
    """The `#n` a commit message names, outside git's quoted `Revert "..."` subject and its
    `This reverts commit` line."""
    text = QUOTED_REVERT.sub("", message)
    text = REVERTS.sub("", text)
    return {int(n) for n in NUMBER.findall(text)}


def from_pull(pr: dict) -> dict:
    commits = []
    for c in pr.get("commits") or []:
        if isinstance(c, dict) and c.get("oid"):
            head = str(c.get("messageHeadline") or "")
            body = str(c.get("messageBody") or "")
            commits.append({"oid": c["oid"], "subject": head,
                            "message": head + ("\n\n" + body if body else ""),
                            "authored": stamp(c.get("authoredDate")),
                            "committed": stamp(c.get("committedDate"))})
    merge = ((pr.get("mergeCommit") or {}).get("oid") or "")
    issues = {int(n) for n in BRANCH_ISSUE.findall(str(pr.get("headRefName") or ""))[-1:]}
    issues |= {int(n) for n in CLOSES.findall(str(pr.get("body") or ""))}
    files = {}
    for f in pr.get("files") or []:
        if isinstance(f, dict) and f.get("path"):
            files[f["path"]] = int(f.get("additions") or 0) + int(f.get("deletions") or 0)
    author = pr.get("author") or {}
    return {"id": f"pr#{pr.get('number')}", "kind": "pull-request", "number": pr.get("number"),
            "title": str(pr.get("title") or ""), "body": str(pr.get("body") or ""),
            "issues": issues, "landed": stamp(pr.get("mergedAt")),
            "opened": stamp(pr.get("createdAt")), "commits": commits, "merge": merge,
            "thread": {"comments": pr.get("comments") or [], "reviews": pr.get("reviews") or []},
            "lines": int(pr.get("additions") or 0) + int(pr.get("deletions") or 0),
            "files": files,
            "bot": bool(author.get("is_bot")) or str(author.get("login") or "").endswith("[bot]")
            or str(author.get("login") or "").startswith("app/")}


def from_issue(path: str, issue: dict, comment: dict, index: dict) -> dict | None:
    m = LANDED_AT.search(str(comment.get("body") or ""))
    full = git(path, "rev-parse", "--verify", "--quiet",
               (m.group(1) if m else "") + "^{commit}").stdout.strip() if m else ""
    n = issue.get("number")
    commits, files, lines = [], {}, 0
    if full:
        oldest = min((c["committed"] for c in index.values() if c["committed"]), default=None)
        reached = git(path, "rev-list", "--reverse", "--topo-order",
                      *([f"--since={iso(oldest)}"] if oldest else []), full).stdout.split()
        mark = f"(#{n})"
        picked = [s for s in reached if s in index and mark in index[s]["subject"]]
        # by time; within one second a parent stays before its child
        picked.sort(key=lambda s: index[s]["committed"] or datetime.datetime.min
                    .replace(tzinfo=datetime.timezone.utc))
        for sha in picked:
            c = index[sha]
            commits.append({"oid": sha, "subject": c["subject"], "message": c["message"],
                             "authored": c["authored"], "committed": c["committed"]})
        shown = git(path, "show", "--numstat", "--format=", *picked) if picked else None
        if shown and shown.returncode != 0:
            raise Unreadable("git show failed: " + shown.stderr.strip()[:200])
        for row in shown.stdout.splitlines() if shown else []:
            parts = row.split("\t")
            if len(parts) == 3:
                changed = sum(int(x) for x in parts[:2] if x.isdigit())
                files[parts[2]] = files.get(parts[2], 0) + changed
                lines += changed
    others = [c for c in issue.get("comments") or [] if c is not comment
              and not LANDED.match(str((c or {}).get("body") or ""))]
    author = comment.get("author") or {}
    return {"id": f"issue#{n}", "kind": "local-main", "number": n,
            "title": str(issue.get("title") or ""), "body": str(comment.get("body") or ""),
            "issues": {int(n)}, "landed": stamp(comment.get("createdAt")), "opened": None,
            "commits": commits, "merge": full, "thread": {"comments": others, "reviews": []},
            "lines": lines, "files": files,
            "bot": bool(author.get("is_bot"))}


def size_of(lines: int) -> str:
    return SIZES[0] if lines <= 50 else SIZES[1] if lines <= 300 else SIZES[2]


def area_of(files: dict, areas: dict | None) -> str:
    if areas is None:
        return "all"
    held = {}
    for path, changed in files.items():
        prefixes = [p for p in areas if path.startswith(p)]
        name = areas[max(prefixes, key=len)] if prefixes else "other"
        held[name] = held.get(name, 0) + changed
    if not held:
        return "other"
    return sorted(held.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def items(text: str) -> int:
    """The findings in a verdict's text: its numbered items, else its bullets, at least one."""
    return len(NUMBERED.findall(text)) or len(BULLET.findall(text)) or 1


def findings_items(thread: dict) -> int:
    count = 0
    for c in thread.get("comments") or []:
        signed = verdict((c or {}).get("body"))
        if signed and not signed[0]:
            count += items(signed[1])
    for r in thread.get("reviews") or []:
        state = str((r or {}).get("state") or "").upper()
        signed = verdict((r or {}).get("body"))
        if signed and not signed[0]:
            count += items(signed[1])
        elif state == "CHANGES_REQUESTED":
            count += items(str((r or {}).get("body") or ""))
    return count


def rounds_of(thread: dict) -> int:
    logins = {((c or {}).get("author") or {}).get("login", "")
              for c in (thread.get("comments") or []) + (thread.get("reviews") or [])}
    return sum(findings_rounds(thread, login) for login in logins if login)


def first_offered(landing: dict) -> int:
    """How many of the landing's commits came after the first head offered for review."""
    shas = []
    for c in landing["thread"].get("comments") or []:
        signed = verdict((c or {}).get("body"))
        m = VERDICT_SHA.match(signed[1].strip()) if signed else None
        if m:
            shas.append((stamp((c or {}).get("createdAt")) or landing["landed"], m.group(1)))
    commits = [c for c in landing["commits"] if not MERGE_SUBJECT.match(c["subject"])]
    if shas:
        sha = min(shas, key=lambda x: x[0])[1]
        for i, c in enumerate(commits):
            if c["oid"].startswith(sha):
                return len(commits) - i - 1
        return 0
    if landing["opened"]:
        return sum(1 for c in commits if c["committed"] and c["committed"] > landing["opened"])
    return 0


def fixups(landing: dict) -> list:
    if landing["kind"] != "pull-request":
        return []
    commits = landing["commits"]
    return [c["oid"] for c in commits[1:]
            if not MERGE_SUBJECT.match(c["subject"]) and FIXUP.search(c["subject"])]


def strip_missed(text: str) -> tuple:
    """(the text without its `Missed by:` lines, [those lines' contents])."""
    found = MISSED.findall(text)
    return MISSED.sub("", text), found


def names(text: str) -> tuple:
    """({numbers}, [hex tokens]) a text names."""
    return {int(n) for n in NUMBER.findall(text)}, SHA.findall(text)


def stages_in(lines: list) -> list:
    found = []
    for line in lines:
        words = re.findall(r"[a-z][a-z-]*", line.lower())
        hit = [s for s in STAGES if s in words]
        found += hit or ["other"]
    return found


class Index:
    """Which landing a number or a commit names."""

    def __init__(self, landings: list):
        self.by_number, self.by_sha = {}, {}
        for x in landings:
            for n in x["issues"] | ({x["number"]} if x["kind"] == "pull-request" else set()):
                self.by_number.setdefault(n, []).append(x)
            for sha in [c["oid"] for c in x["commits"]] + ([x["merge"]] if x["merge"] else []):
                self.by_sha[sha] = x

    def named(self, numbers: set, tokens: list) -> list:
        found = []
        for n in numbers:
            found += self.by_number.get(n, [])
        for t in tokens:
            hit = self.by_sha.get(t) if len(t) == 40 else next(
                (x for sha, x in self.by_sha.items() if sha.startswith(t)), None)
            if hit:
                found.append(hit)
        unique = {}
        for x in found:
            unique[x["id"]] = x
        return list(unique.values())

    def holding(self, sha: str) -> dict | None:
        if sha in self.by_sha:
            return self.by_sha[sha]
        return next((x for s, x in self.by_sha.items() if s.startswith(sha)), None)


def within(landing: dict, moment: datetime.datetime | None) -> bool:
    return bool(moment and landing["landed"]
                and landing["landed"] < moment <= landing["landed"] + datetime.timedelta(W_DAYS))


def add(landing: dict, source: str, moment, signal: str, missed: list = ()):
    found = landing["escapes"].setdefault(source, {"source": source, "at": iso(moment),
                                                   "signals": [], "missed_by": []})
    if signal not in found["signals"]:
        found["signals"].append(signal)
    found["missed_by"] += [s for s in missed if s not in found["missed_by"]]


def escapes(landings: list, index: Index, commits: dict, issues: list, events: dict):
    for x in landings:
        x["escapes"], x["reverts_inside"] = {}, 0
    # reverts: every commit on the ref in the span, and every commit a landing lists
    seen = dict((sha, c["message"]) for sha, c in commits.items())
    for x in landings:
        for c in x["commits"]:
            seen.setdefault(c["oid"], c["message"])
    done = set()  # a squash commit repeats its branch's messages: one revert counts once
    rework = set()  # (carrier, target) pairs a revert made rework: no reference candidate
    for sha, message in seen.items():
        for reverted in REVERTS.findall(message):
            target = index.holding(reverted)
            carrier = index.holding(sha)
            key = (carrier["id"] if carrier else sha, reverted[:7])
            if not target or key in done:
                continue
            done.add(key)
            if carrier is target:
                target["reverts_inside"] += 1
                continue
            pair = (carrier["id"] if carrier else sha, target["id"])
            mine = own_issues(message) | (carrier["issues"] if carrier else set())
            theirs = target["issues"] | own_issues(
                next((c["message"] for c in target["commits"] if c["oid"].startswith(reverted)),
                     ""))
            if mine & theirs:
                target["reverts_inside"] += 1
                rework.add(pair)
                continue
            moment = carrier["landed"] if carrier else (commits.get(sha) or {}).get("committed")
            if within(target, moment):
                add(target, carrier["id"] if carrier else f"commit {sha[:9]}", moment, "revert")
    # references and Missed by: in later landings' texts
    for y in landings:
        text = "\n".join([y["title"], y["body"]] + [c["message"] for c in y["commits"]])
        plain, missed_lines = strip_missed(text)
        for x in index.named(*names(plain)):
            if x is not y and within(x, y["landed"]) and (y["id"], x["id"]) not in rework:
                add(x, y["id"], y["landed"], "reference", stages_in(missed_lines))
        for line in missed_lines:
            for x in index.named(*names(line)):
                if x is not y and within(x, y["landed"]) and (y["id"], x["id"]) not in rework:
                    add(x, y["id"], y["landed"], "missed-by", stages_in([line]))
    # reopened issues
    for x in landings:
        for n in sorted(x["issues"]):
            for e in events.get(n) or []:
                moment = stamp(e.get("created_at"))
                if e.get("event") == "reopened" and within(x, moment):
                    add(x, f"issue#{n} reopened", moment, "reopen")
    # bug issues
    for issue in issues:
        labels = [str((label or {}).get("name") or "") for label in issue.get("labels") or []]
        if not any(BUG.search(label) for label in labels):
            continue
        moment = stamp(issue.get("createdAt"))
        text = str(issue.get("title") or "") + "\n" + str(issue.get("body") or "")
        for x in index.named(*names(text)):
            if within(x, moment) and issue.get("number") not in x["issues"]:
                add(x, f"issue#{issue.get('number')}", moment, "bug issue")


def events_of(raw: list) -> list:
    found = []
    for page in raw:
        if isinstance(page, list):
            found += [e for e in page if isinstance(e, dict)]
        elif isinstance(page, dict):
            found.append(page)
    return found


def missing(e: Unreadable) -> bool:
    """Whether gh's answer was that the thing asked for does not exist."""
    return bool(re.search(r"HTTP (?:404|410)\b", str(e)))


def ask(what: list, what_name: str, shape: type = list):
    """gh_list(), asked again when GitHub itself failed: every call here only reads."""
    for left in range(TRIES - 1, -1, -1):
        try:
            return gh_list(what, what_name, shape)
        except Unreadable as e:
            if not left or not re.search(r"HTTP 50[234]\b", str(e)):
                raise
            time.sleep(1)


def side_by_side(work, jobs: list) -> list:
    """[work(job)] in the order of <jobs>, READERS at a time; the first error is raised."""
    with concurrent.futures.ThreadPoolExecutor(READERS) as pool:
        return list(pool.map(work, jobs))


def spans(count, first, last, share: int, ceiling: int | None) -> list:
    """[(from, to, rows)]: <first> to <last> (whole seconds, both included) in parts of at most
    <share> rows by GitHub's own count, the empty ones left out. A single second is not split.
    From <ceiling> on GitHub's count stops, so it is not held against its halves."""
    n = count(first, last)
    if n <= share or first == last:
        return [(first, last, n)] if n else []
    middle = first + datetime.timedelta(seconds=int((last - first).total_seconds()) // 2)
    halves = spans(count, first, middle, share, ceiling) + \
        spans(count, middle + datetime.timedelta(seconds=1), last, share, ceiling)
    if (ceiling is None or n < ceiling) and sum(part[2] for part in halves) != n:
        raise Unreadable(f"GitHub counts {n} rows from {iso(first)} to {iso(last)} and another "
                         "number in its two halves: they changed meanwhile, run it again")
    return halves


def whole(what: str, count, rows, key: str, first, last, share: int,
          ceiling: int | None = None) -> list:
    """Every row <rows>(from, to) lists between <first> and <last>, each once, or Unreadable."""
    def part(span: tuple) -> list:
        begin, end, n = span
        found = {row[key]: row for row in rows(begin, end)}
        if len(found) != n:
            raise Unreadable(f"read {len(found)} of the {n} {what} from {iso(begin)} to "
                             f"{iso(end)}: " + (f"GitHub returns at most {CAP}" if n > CAP else
                                                "cut short or changed meanwhile, run it again"))
        return list(found.values())
    found = {}
    for rows_of_part in side_by_side(part, spans(count, first, last, share, ceiling)):
        found.update((row[key], row) for row in rows_of_part)
    return list(found.values())


def graphql(query: str, what: str, **variables) -> list:
    """The `data` of each page of a GraphQL query, which pages on $endCursor when it has one."""
    given = [word for name, value in variables.items()
             for word in ("-F" if isinstance(value, int) else "-f", f"{name}={value}")]
    pages = ask(["api", "graphql", "--paginate", "--slurp", "-f", f"query={query}", *given],
                what)
    return [(page or {}).get("data") or {} for page in pages if isinstance(page, dict)]


def nested_query(name: str, fields: str, after: str = "") -> str:
    # pageInfo before the nodes: gh pages on the first one it meets
    page = "pageInfo{hasNextPage endCursor} " if after else ""
    return f"{name}(first:{NESTED}{after}){{totalCount {page}nodes{{{fields}}}}}"


def complete(repo: str, kind: str, row: dict, nested: dict) -> dict:
    """<row> with the lists of <nested> in place of GraphQL's connections, each whole."""
    owner, _, name = repo.partition("/")
    for field, fields in nested.items():
        held = row.get(field) or {}
        nodes, total = held.get("nodes") or [], held.get("totalCount")
        if len(nodes) != total:
            what = f"the {field} of #{row.get('number')}"
            pages = graphql(
                "query($owner:String!,$name:String!,$number:Int!,$endCursor:String){"
                f"repository(owner:$owner,name:$name){{{kind}(number:$number){{"
                + nested_query(field, fields, ",after:$endCursor") + "}}}",
                what, owner=owner, name=name, number=row["number"])
            lists = [((page.get("repository") or {}).get(kind) or {}).get(field) or {}
                     for page in pages]
            nodes = [node for page in lists for node in page.get("nodes") or []]
            total = lists[-1].get("totalCount") if lists else None
            if len(nodes) != total:
                raise Unreadable(f"read {len(nodes)} of {total} rows of {what}")
        row[field] = [node.get("commit") or {} for node in nodes] if field == "commits" \
            else nodes
    for one in [row] + [c for field in THREAD if field in nested for c in row[field]]:
        if "author" in one:
            who = one["author"] or {}  # null: a deleted account
            one["author"] = {"login": who.get("login") or "",
                             "is_bot": who.get("__typename") == "Bot"}
    return row


def search(repo: str, what: str, words: str, day: str, kind: str, fields: str, nested: dict,
           first, last) -> list:
    """Every pull request or issue (<kind>) <words> finds whose <day> qualifier (`merged`,
    `closed`, `created`) lies between <first> and <last>."""
    def asked(begin, end) -> str:
        return f"repo:{repo} {words} {day}:{iso(begin)}..{iso(end)} sort:created-asc"

    def count(begin, end) -> int:
        pages = graphql("query($q:String!){search(type:ISSUE,query:$q,first:1){issueCount}}",
                        what, q=asked(begin, end))
        n = (pages[0].get("search") or {}).get("issueCount") if pages else None
        if not isinstance(n, int):
            raise Unreadable(f"cannot count {what}: no total in gh's answer")
        return n

    def rows(begin, end) -> list:
        lists = " ".join(nested_query(name, inner) for name, inner in nested.items())
        page = PAGE if nested else LIGHT
        pages = graphql(
            f"query($q:String!,$endCursor:String){{search(type:ISSUE,query:$q,first:{page},"
            "after:$endCursor){pageInfo{hasNextPage endCursor} "
            f"nodes{{...on {kind[0].upper() + kind[1:]}{{{fields} {lists}}}}}}}}}",
            what, q=asked(begin, end))
        return [complete(repo, kind, node, nested) for page in pages
                for node in (page.get("search") or {}).get("nodes") or [] if node]

    return whole(what, count, rows, "number", first, last, SHARE)


def current_name(repo: str) -> str:
    """The repository's name today: a search under a name it had before finds nothing, without
    an error, where GitHub's other answers follow the rename."""
    owner, _, name = repo.partition("/")
    pages = graphql("query($owner:String!,$name:String!){repository(owner:$owner,name:$name)"
                    "{nameWithOwner}}", f"the repository {repo}", owner=owner, name=name)
    now = (pages[0].get("repository") or {}).get("nameWithOwner") if pages else None
    if not now:
        raise Unreadable(f"GitHub knows no repository {repo}")
    return now


def issue_row(issue: dict) -> dict:
    """An issue as read, with its labels as a list and its reopenings as events."""
    labels, again = issue.get("labels") or {}, issue.pop("timelineItems", None) or {}
    for held, total, name in ((labels, "totalCount", "labels"),
                              (again, "filteredCount", "reopenings")):
        if len(held.get("nodes") or []) != held.get(total):
            raise Unreadable(f"issue #{issue.get('number')} has more {name} than one page holds")
    issue["labels"] = labels["nodes"]
    issue["events"] = [{"event": "reopened", "created_at": e.get("createdAt")}
                       for e in again["nodes"]]
    return issue


def issues_of(repo: str, first, as_of) -> dict:
    """{number: issue} of the issues closed in the span, with their comments, and of those opened
    in it, open or closed: an issue in both keeps its row with comments. The second list asks for
    no state, so an issue closed or reopened while it is read cannot fall between two lists."""
    found = {}
    for words, day, nested in (("is:issue is:closed", "closed", ISSUE_NESTED),
                               ("is:issue", "created", {})):
        for row in search(repo, "issues", words, day, "issue", ISSUE_FIELDS, nested, first,
                          as_of):
            found.setdefault(row["number"], issue_row(row))
    return found


def runs_of(repo: str, first, last) -> list:
    """Every Actions run created between <first> and <last>."""
    def asked(begin, end, size: int) -> str:
        return (f"repos/{repo}/actions/runs?created={iso(begin)}..{iso(end)}"
                f"&per_page={size}")

    def count(begin, end) -> int:
        page = ask(["api", asked(begin, end, 1)], "Actions runs", dict)
        if not isinstance(page.get("total_count"), int):
            raise Unreadable("cannot count the Actions runs: no total in gh's answer")
        return page["total_count"]

    def rows(begin, end) -> list:
        pages = ask(["api", "--paginate", "--slurp", asked(begin, end, 100)], "Actions runs")
        return [run for page in pages for run in (page or {}).get("workflow_runs") or []]

    return whole("Actions runs", count, rows, "id", first, last, RUNS_SHARE, RUNS_CEILING)


def of_issue(repo: str, number: int, what: str) -> list | None:
    """The rows of repos/<repo>/issues/<number>/<what>, or None when no issue has the number."""
    try:
        return events_of(ask(["api", "--paginate", "--slurp",
                              f"repos/{repo}/issues/{number}/{what}?per_page=100"],
                             f"the {what} of issue #{number}"))
    except Unreadable as e:
        if missing(e):
            return None
        raise


def collect(path: str, repo: str, t0, t1, length, second, as_of, areas, excluded) -> dict:
    ref = landing_ref(path)
    if ref is None:
        raise Unreadable("no landing branch here: fetch it first")
    # the before-period is cut at the first commit: only a repository with no commit before
    # T0 - L needs its first one, and then its whole history lies in the span read anyway
    commits = commit_index(path, ref, t0 - length - datetime.timedelta(days=1))
    older = git(path, "rev-list", "-1", f"--until={iso(t0 - length)}", ref).stdout.strip()
    first = None if older else min((c["committed"] for c in commits.values()
                                    if c["committed"]), default=None)
    primary = Periods(t0, t1, length, first)
    split = Periods(t0, second, length, first) if second else None
    start = primary.before[0]

    repo = current_name(repo)
    first_second, last_second = (t.replace(microsecond=0) for t in (start, as_of))
    if first_second > last_second:
        raise Unreadable(f"--as-of {iso(as_of)} is before the before-period's start {iso(start)}")
    pulls = search(repo, "merged pull requests", "is:pr is:merged", "merged", "pullRequest",
                   PR_FIELDS, PR_NESTED, first_second, last_second)
    by_issue = issues_of(repo, first_second, last_second)
    issues = list(by_issue.values())

    landings = [from_pull(p) for p in pulls]
    landed = [(i, landing_comments(i)[-1]) for i in issues
              if i.get("closedAt") and landing_comments(i)]
    landings += side_by_side(lambda one: from_issue(path, *one, commits), landed)
    landings = [x for x in landings if x["landed"] and x["landed"] <= as_of]
    landings.sort(key=lambda x: x["landed"])

    # an issue a landing names that no list above holds with its comments, for its claim
    merged = {p["number"] for p in pulls}
    named = sorted({n for x in landings for n in x["issues"]
                    if "comments" not in by_issue.get(n, {})} - merged)
    claims = dict(zip(named, side_by_side(lambda n: of_issue(repo, n, "comments"), named)))

    for x in landings:
        started = [c["authored"] for c in x["commits"] if c.get("authored")]
        for n in x["issues"]:
            for c in claims.get(n) or (by_issue.get(n) or {}).get("comments") or []:
                moment = stamp(c.get("createdAt") or c.get("created_at"))
                if CLAIM.match(str(c.get("body") or "")) and moment:
                    started.append(moment)
        x["started"] = min(started) if started else None
        x["period"] = primary.of(x["started"], x["landed"])
        x["period_second"] = split.of(x["started"], x["landed"]) if split else None
        if x["bot"]:
            x["status"] = "excluded: bot"
        elif x["issues"] & excluded:
            x["status"] = "excluded: issue"
        elif not {x["period"], x["period_second"]} & {"before", "after"}:
            x["status"] = "transition" if "transition" in (x["period"], x["period_second"]) \
                else "outside"
        elif x["landed"] + datetime.timedelta(W_DAYS) > as_of:
            x["status"] = "W not elapsed"
        else:
            x["status"] = "counted"

    counted_issues = sorted({n for x in landings if x["status"] == "counted"
                             for n in x["issues"]})
    asked = [n for n in counted_issues if n not in by_issue]
    events = {n: by_issue[n]["events"] for n in counted_issues if n in by_issue}
    events.update(zip(asked, side_by_side(lambda n: of_issue(repo, n, "events"), asked)))
    # no such issue (a branch number that names none): no reopen
    unread = [n for n in asked if events[n] is None]
    runs = runs_of(repo, first_second, last_second)
    index = Index(landings)
    escapes(landings, index, commits, issues, events)
    failed = {}
    for r in runs:
        if r.get("conclusion") in FAILED and r.get("head_sha"):
            failed.setdefault(r["head_sha"], []).append(r)

    out = []
    for x in landings:
        found = sorted(x["escapes"].values(), key=lambda e: (e["at"] or "", e["source"]))
        items = findings_items(x["thread"])
        ci = sorted({r.get("id") for c in x["commits"] for r in failed.get(c["oid"], [])
                     if (stamp(r.get("created_at")) or x["landed"]) <= x["landed"]}, key=str)
        out.append({
            "id": x["id"], "kind": x["kind"], "number": x["number"],
            "issues": sorted(x["issues"]), "title": x["title"],
            "work_started": iso(x["started"]), "landed": iso(x["landed"]),
            "period": x["period"], "period_second": x["period_second"], "status": x["status"],
            "lines": x["lines"], "size": size_of(x["lines"]), "area": area_of(x["files"], areas),
            "commits": [c["oid"] for c in x["commits"]],
            "escape_candidates": found,
            "caught_candidates": {"fixups": fixups(x), "findings_items": items,
                                  "ci_failures": ci},
            "rework": {"commits_after_first_review": first_offered(x),
                       "findings_rounds": rounds_of(x["thread"]),
                       "reverts_inside": x["reverts_inside"]},
            "control": x["status"] == "counted" and items == 0 and not found,
        })
    window = {"before": primary.before, "after": primary.after}
    read = {}
    for what, times in (("merged_pull_requests", [stamp(p["mergedAt"]) for p in pulls]),
                        ("closed_issues", [stamp(i["closedAt"]) for i in issues
                                           if "comments" in i])):
        read[what] = {"all": len(times)}
        for name, (begin, end) in window.items():
            read[what][name] = sum(1 for t in times if begin <= t < end)
    return {"repository": repo, "as_of": iso(as_of), "w_days": W_DAYS,
            "length_days": length.days,
            "transition": {"start": iso(t0), "end": iso(t1)},
            "before": {"start": iso(window["before"][0]), "end": iso(window["before"][1])},
            "after": {"start": iso(window["after"][0]), "end": iso(window["after"][1])},
            "second_split": ({"transition_end": iso(second), "after": {
                "start": iso(split.after[0]), "end": iso(split.after[1])}} if split else None),
            "read": dict(read, start=iso(first_second), end=iso(last_second)),
            "events_unread": unread, "landings": out}


def masked(n: int, value) -> str:
    return "<5" if n < MIN_CELL else str(value)


def suppressed(cells: list) -> set:
    """The names of the cells of one dimension (the sizes, or the areas) to print as `<5`: those
    under 5 landings, and, while the hidden ones hold 1 to 4 landings together, the smallest
    shown one too, so that the `all` row minus the shown cells does not give them away."""
    hidden = {name for name, cell in cells if len(cell) < MIN_CELL}
    while 0 < sum(len(c) for n, c in cells if n in hidden) < MIN_CELL:
        shown = [(len(c), n) for n, c in cells if n not in hidden]
        if not shown:
            break
        hidden.add(min(shown)[1])
    return hidden


def aggregates(data: dict, key: str, title: str) -> list:
    counted = [x for x in data["landings"] if x["status"] == "counted"
               and x[key] in ("before", "after")]
    head = ["| Period | Stratum | Landings | Escape candidates | of which only `Missed by:` | "
            "Landings with an escape candidate | Fix-up commits | Findings items | Failed CI runs "
            "| Control set | Rework commits | Findings rounds | Reverts inside |",
            "|---" * 13 + "|"]
    rows = []
    for period in ("before", "after"):
        mine = [x for x in counted if x[key] == period]
        cells = [("all", mine)] + [(s, [x for x in mine if x["size"] == s]) for s in SIZES]
        for area in sorted({x["area"] for x in counted} - {"all"}):
            cells.append((f"area: {area}", [x for x in mine if x["area"] == area]))
        hidden = suppressed(cells[1:1 + len(SIZES)]) | suppressed(cells[1 + len(SIZES):])
        if len(mine) < MIN_CELL:
            hidden |= {name for name, _ in cells}
        for name, cell in cells:
            n = len(cell)
            if name in hidden:
                rows.append(f"| {period} | {name} | " + " | ".join(["<5"] * 11) + " |")
                continue
            esc = [e for x in cell for e in x["escape_candidates"]]
            values = [n, len(esc), sum(1 for e in esc if e["signals"] == ["missed-by"]),
                      sum(1 for x in cell if x["escape_candidates"]),
                      sum(len(x["caught_candidates"]["fixups"]) for x in cell),
                      sum(x["caught_candidates"]["findings_items"] for x in cell),
                      sum(len(x["caught_candidates"]["ci_failures"]) for x in cell),
                      sum(1 for x in cell if x["control"]),
                      sum(x["rework"]["commits_after_first_review"] for x in cell),
                      sum(x["rework"]["findings_rounds"] for x in cell),
                      sum(x["rework"]["reverts_inside"] for x in cell)]
            rows.append(f"| {period} | {name} | " + " | ".join(map(str, values)) + " |")
    misses = ["", "Misses per stage, from the `Missed by:` lines of the escape candidates:", "",
              "| Period | " + " | ".join(STAGES) + " | other |", "|---" * 5 + "|"]
    for period in ("before", "after"):
        mine = [x for x in counted if x[key] == period]
        tally = {s: 0 for s in STAGES + ("other",)}
        for x in mine:
            for e in x["escape_candidates"]:
                for s in e["missed_by"]:
                    tally[s] += 1
        misses.append(f"| {period} | " + " | ".join(masked(len(mine), tally[s]) for s in tally)
                      + " |")
    return ["", f"## {title}", ""] + head + rows + misses


def summary(data: dict) -> str:
    left = {}
    for x in data["landings"]:
        left[x["status"]] = left.get(x["status"], 0) + 1
    out = [f"# H1 and H2 candidates: {data['repository']}", "",
           f"Report day {data['as_of']}; W = {data['w_days']} days; L = {data['length_days']} "
           f"days. Before-period {data['before']['start']} to {data['before']['end']}, "
           f"transition {data['transition']['start']} to {data['transition']['end']}, "
           f"after-period {data['after']['start']} to {data['after']['end']}.",
           "Landings by status: " + ", ".join(f"{k} {masked(v, v)}"
                                             for k, v in sorted(left.items())) + ".",
           "", "Defaults where the data leave a count open: " + "; ".join(DEFAULTS) + "."]
    if data["events_unread"]:
        out.append(f"Numbers a landing names that no issue has, counted as never reopened: "
                   f"{masked(len(data['events_unread']), len(data['events_unread']))}.")
    out += aggregates(data, "period", "Primary split")
    if data["second_split"]:
        s = data["second_split"]
        out += ["", f"The second split (transition end {s['transition_end']}, after-period "
                f"{s['after']['start']} to {s['after']['end']}) is in the --out file only, as "
                "each landing's `period_second`: a second table here, minus this one, would "
                "give groups under 5 landings away."]
    return "\n".join(out) + "\n"


def main(argv: list) -> int:
    try:
        sys.stdout.reconfigure(errors="replace", newline="\n")
        sys.stderr.reconfigure(errors="replace")
    except AttributeError:
        pass
    if argv[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return 0
    opts, rest = {}, list(argv)
    while rest and rest[0] in ("--transition", "--length", "--out", "--second-split", "--areas",
                               "--as-of", "--exclude-issues", "-C", "-R") \
            and rest[0] not in opts:
        width = 3 if rest[0] == "--transition" else 2
        if len(rest) < width:
            break
        opts[rest[0]] = rest[1:width]
        rest = rest[width:]
    if rest or not {"--transition", "--length", "--out"} <= set(opts):
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    try:
        try:
            t0, t1 = (when(t) for t in opts["--transition"])
            second = when(opts["--second-split"][0]) if "--second-split" in opts else None
            as_of = when(opts["--as-of"][0]) if "--as-of" in opts else \
                datetime.datetime.now(datetime.timezone.utc)
            length = datetime.timedelta(days=int(opts["--length"][0]))
            excluded = {int(n) for n in (opts.get("--exclude-issues") or [""])[0]
                        .replace("#", "").split(",") if n.strip()}
        except ValueError as e:
            raise Unreadable(f"cannot read a time, a length or an issue number: {e}")
        if not (t0 <= t1 and (second is None or second >= t0) and length.days > 0):
            raise Unreadable("needs a transition start before its end and a length of whole "
                             "days, one or more")
        areas = None
        if "--areas" in opts:
            try:
                with open(opts["--areas"][0], encoding="utf-8") as f:
                    areas = json.load(f)
            except (OSError, ValueError) as e:
                raise Unreadable(f"cannot read the area map: {e}")
            if not isinstance(areas, dict):
                raise Unreadable("the area map is a JSON object of path prefix to area")
        path = opts.get("-C", ["."])[0]
        repo = repository(path, (opts.get("-R") or [None])[0])
        data = collect(path, repo, t0, t1, length, second, as_of, areas, excluded)
        out = opts["--out"][0]
        try:
            os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
            with open(out, "w", encoding="utf-8", newline="\n") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
                f.write("\n")
        except OSError as e:
            raise Unreadable(f"cannot write {out}: {e}")
    except Unreadable as e:
        print(f"verify_measures: {e}", file=sys.stderr)
        return 2
    sys.stdout.write(summary(data))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
