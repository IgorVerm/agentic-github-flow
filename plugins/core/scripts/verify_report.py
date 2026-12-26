#!/usr/bin/env python3
"""Report how a repository's checks perform over a period: a first, small version.

Usage: python3 verify_report.py --since <YYYY-MM-DD|commit> [-C <checkout>] [-R <owner>/<repo>]

Run on demand, never on every run: the measurement the choice of the gates to enforce rests on
(docs/proposals/verification-gate.md, B.5 and Part D, stage 4). It reads only the period asked:
from the start of the day --since names (UTC), or from the commit --since names, which must be
an ancestor of the landing branch as last fetched (landing_ref() in landing.py, beside this file,
says which ref that is; nothing is fetched), up to that ref. A commit off the ref's first-parent
chain (one a merge brought in) stands for the first-parent commit that brought it, and the report
says so. It prints Markdown on stdout, to paste into an issue comment:

  reverts    merged changes reverted: a landing in the period (a commit on the ref's
             first-parent chain) that brings a commit whose message says `This reverts commit
             <sha>`, as `git revert` and GitHub's revert button write it, where <sha> was on the
             ref before that landing. A commit reverted on its own branch never landed: not
             counted.
  rounds     findings rounds per pull request merged in the period, counted as merge_pr.py's
             findings_rounds() counts them (the review verdict's format: review_verdict.py),
             here for every account that left a verdict, and the approvals beside them. A signed
             review body that approves counts as an approval here, though merge_pr.py never
             merges on one. For a landing on local main the same count over its issue's
             comments, landing comments left out: the findings the integrator sent back.
  kinds      the `Verified:` kinds of those pull requests' bodies and of those landing comments,
             parsed by verified_line.py: how many name each kind (a body may name several), how
             many have no line or one that does not parse, and how many a reviewer disputed (a
             review comment with an item `Verified line disputed:`, verified_line.py's
             disputed()). For a landing on local main the dispute is read from its issue's
             comments, the landing comments left out; the line the author proposed in the
             hand-over (`Proposed Verified: ...`, local-main.md §2) is not read.
  seconds    the runs of `fast` and `full` in verify.py's local record (record_path() there owns
             where it is and its header the format) dated in the period: runs, failed, median,
             longest and total seconds. The record is local, so it holds this machine's runs only.

Pull requests merged in the period: with a date, those merged at or after its start; with a
commit, those whose merge commit (or squash commit) lies between it and the ref.

Landings on local main (the ship-change skill's local-main.md, §1): the issues closed at or
after the period's start that hold a landing comment, a comment whose signature
`🤖 <model> (<role>):` is followed by `Landed on local`. The newest one is the issue's landing;
an issue closed with none is counted apart, as closed without one (in a repository that lands by
pull request, every closed issue is); a landing whose issue stays open for a part of its
`Check:` (`Check open:`, #283) counts once that issue closes. With a commit, an issue is closed
at the push, after its landing, so its landing counts only when the comment's `Landed on local
<branch> at <sha>` names a commit between --since and the ref, as a pull request's merge commit
must. The landing comment's line is read as a body's is. A landing comment (or body) of the older
form, which gave the line as a bullet or in bold (`- **Verified:** ...`), has no line
verified_line.py finds, but a `Verified` and a colon at the start of a line outside a fenced
block, after a bullet, `>` or emphasis marks: it counts as one that does not parse, not as one missing. Before #226 the
record a reviewer posted on landing it (local-main.md §2, step 4) had no prescribed opening, so a
landing recorded that way and not opened with `Landed on local` counts as closed without a
landing comment. The control set, `Missed by:` lines and misses per stage, over the periods of
the verify evaluation: verify_measures.py beside this file (#233).

gh is asked twice: `gh pr list --state merged --search merged:>=<day>` with bodies, comments and
reviews, and `gh issue list --state closed --search closed:>=<day>` with comments, each at most
LIMIT (a period that reaches the limit is reported as cut short). gh may list only the first 100
comments of an issue (not measured: no issue here had more), so a later landing comment is
missed.
Inside the Claude Code sandbox gh cannot read its configuration: run the script outside it. -R
must name the same repository as origin; without it, origin on github.com. AGENTIC_GITHUB_FLOW_GH,
a JSON list, replaces the `gh` command (tests use it). Exit 0 with the report printed, 2 on a
usage error or what cannot be read (the ref, --since, gh's answer), the reason on stderr.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import statistics
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from landing import GITHUB_URL, gh_command, landing_ref, not_asked  # noqa: E402
from merge_pr import findings_rounds  # noqa: E402
from review_verdict import verdict  # noqa: E402
from verified_line import KINDS, PREFIX, disputed, lines, parse  # noqa: E402
from verify import KINDS as CHECKS, record_path  # noqa: E402

LIMIT = 1000
TIMEOUT_S = 300
DAY = re.compile(r"\A\d{4}-\d{2}-\d{2}\Z")
REVERTS = re.compile(r"This reverts commit ([0-9a-f]{7,40})")
FIELDS = "number,title,mergedAt,mergeCommit,body,comments,reviews"
ISSUE_FIELDS = "number,title,closedAt,comments"
LANDED = re.compile(r"\A\s*\N{ROBOT FACE}[^\n(]*\([^)\n]*\):\s*(?:\*\*)?Landed on local\b")
LANDED_AT = re.compile(r"Landed on local \S+ at `?([0-9a-f]{7,40})\b")
OLD_LINE = re.compile(r"^[ \t]*(?:(?:[-*+]|>)[ \t]*)*(?:\*\*|__|`)?Verified(?:\*\*|__|`)?[ \t]*:",
                      re.M)
LATER = ("The control set, `Missed by:` lines and misses per stage, per period: "
         "verify_measures.py.")


class Unreadable(Exception):
    """What the report needs cannot be read: exit 2 with this message."""


def git(path: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", path, *args], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def utc(text: str) -> datetime.datetime:
    """An ISO 8601 date and time (`Z` or an offset), as an aware UTC datetime."""
    return datetime.datetime.fromisoformat(text.strip().replace("Z", "+00:00")) \
        .astimezone(datetime.timezone.utc)


def period(path: str, since: str, ref: str) -> tuple:
    """(start as a UTC datetime, the commit --since names or None, the ref's commit)."""
    tip = git(path, "rev-parse", "--verify", "--quiet", ref + "^{commit}").stdout.strip()
    if not tip:
        raise Unreadable(f"cannot read {ref}")
    if DAY.match(since):
        try:
            start = datetime.datetime.strptime(since, "%Y-%m-%d") \
                .replace(tzinfo=datetime.timezone.utc)
        except ValueError:
            raise Unreadable(f"--since {since} is not a date")
        return start, None, tip
    commit = git(path, "rev-parse", "--verify", "--quiet", since + "^{commit}").stdout.strip()
    if not commit:
        raise Unreadable(f"--since {since} is neither a date (YYYY-MM-DD) nor a commit here")
    if git(path, "merge-base", "--is-ancestor", commit, tip).returncode != 0:
        raise Unreadable(f"--since {since} is not on {ref}: the period starts on the landing "
                         "branch")
    # The oldest first-parent commit of the ref that descends from --since: --since itself
    # follows it as its first parent, or that commit is the merge that brought --since in.
    # (--first-parent with --ancestry-path in one walk would miss a merge whose second parent
    # is a later commit of --since's branch.)
    below = set(git(path, "rev-list", "--ancestry-path", f"{commit}..{tip}").stdout.split())
    chain = [c for c in git(path, "rev-list", "--first-parent", f"{commit}..{tip}").stdout.split()
             if c in below]
    if chain and git(path, "rev-parse", "--verify", "--quiet",
                     chain[-1] + "^1").stdout.strip() != commit:
        commit = chain[-1]  # --since came in through this merge's second parent
    when = git(path, "show", "-s", "--format=%cI", commit).stdout.strip()
    return utc(when), commit, tip


def span(start: datetime.datetime, commit: str | None, tip: str) -> list:
    return [f"{commit}..{tip}"] if commit else \
        [f"--since={start.strftime('%Y-%m-%dT%H:%M:%SZ')}", tip]


def messages(path: str, *args: str) -> list:
    """[(sha, message)] of `git log <args>`."""
    r = git(path, "log", "--format=%H%x00%B%x1e", *args)
    if r.returncode != 0:
        raise Unreadable("git log failed: " + r.stderr.strip()[:200])
    found = []
    for entry in r.stdout.split("\x1e"):
        sha, _, message = entry.strip("\n").partition("\x00")
        if sha:
            found.append((sha, message))
    return found


def landings(path: str, start: datetime.datetime, commit: str | None, tip: str) -> list:
    """[(sha, first parent or None)] of the ref's first-parent chain in the period."""
    r = git(path, "rev-list", "--first-parent", "--parents", *span(start, commit, tip))
    if r.returncode != 0:
        raise Unreadable("git rev-list failed: " + r.stderr.strip()[:200])
    return [(w[0], w[1] if len(w) > 1 else None) for w in map(str.split, r.stdout.splitlines())
            if w]


def reverts(path: str, chain: list) -> list:
    """[(reverting sha, reverted sha, reverted subject or '')]: reverts that landed in the
    period of a commit that was on the ref before them."""
    found = []
    for landing, before in chain:
        brought = messages(path, f"{before}..{landing}") if before else \
            messages(path, "-1", landing)
        for sha, message in brought:
            for reverted in REVERTS.findall(message):
                if not before or git(path, "merge-base", "--is-ancestor", reverted,
                                     before).returncode != 0:
                    continue
                subject = git(path, "show", "-s", "--format=%s", reverted).stdout.strip()
                found.append((sha, reverted, subject))
    return found


def repository(path: str, repo: str | None) -> str:
    url = git(path, "remote", "get-url", "origin").stdout.strip()
    m = GITHUB_URL.match(url)
    origin_repo = f"{m.group(1)}/{m.group(2)}" if m else None
    if repo and origin_repo and repo.lower() != origin_repo.lower():
        raise Unreadable(f"-R {repo} is not origin's repository {origin_repo}")
    if not (repo or origin_repo):
        raise Unreadable("needs an origin on github.com or -R <owner>/<repo>")
    return repo or origin_repo


def gh_list(what: list, what_name: str, shape: type = list):
    """gh's JSON list (or <shape>) for <what>, a gh call, or Unreadable with the reason."""
    command = gh_command()
    if command is None:
        raise Unreadable("needs gh")
    try:
        r = subprocess.run(command + what, stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Unreadable(f"gh did not finish: {e}")
    try:
        found = json.loads(r.stdout) if r.returncode == 0 else None
    except ValueError:
        found = None
    if not isinstance(found, shape):
        said = r.stderr.strip().splitlines()[0][:160] if r.stderr.strip() else \
            "no list in its answer"
        if not_asked(r.stderr):
            raise Unreadable("gh could not ask GitHub from here (a sandbox, signed out or no "
                             f"network): run {os.path.basename(sys.argv[0])} outside the sandbox; "
                             f"gh: {said}")
        raise Unreadable(f"cannot list {what_name}: gh: {said}")
    return found


def day_before(start: datetime.datetime) -> str:
    """The search's first day: one before the start, so no time zone loses a landing."""
    return (start - datetime.timedelta(days=1)).strftime("%Y-%m-%d")


def merged(path: str, repo: str, start: datetime.datetime, commit: str | None,
           log: list) -> tuple:
    """(the pull requests merged in the period, oldest first; whether LIMIT cut them short)."""
    prs = gh_list(["pr", "list", "-R", repo, "--state", "merged", "--search",
                   f"merged:>={day_before(start)}", "--limit", str(LIMIT), "--json", FIELDS],
                  "merged pull requests")
    in_range = {sha for sha, _ in log}
    kept = []
    for pr in prs:
        if not isinstance(pr, dict):
            continue
        if commit:
            sha = ((pr.get("mergeCommit") or {}).get("oid") or "")
            if sha not in in_range:
                continue
        else:
            try:
                if utc(str(pr.get("mergedAt") or "")) < start:
                    continue
            except ValueError:
                continue
        kept.append(pr)
    kept.sort(key=lambda p: str(p.get("mergedAt") or ""))
    return kept, len(prs) >= LIMIT


def closed(repo: str, start: datetime.datetime) -> tuple:
    """(the issues closed in the period, oldest first; whether LIMIT cut them short)."""
    issues = gh_list(["issue", "list", "-R", repo, "--state", "closed", "--search",
                      f"closed:>={day_before(start)}", "--limit", str(LIMIT), "--json",
                      ISSUE_FIELDS], "closed issues")
    kept = []
    for issue in issues:
        if not isinstance(issue, dict):
            continue
        try:
            if utc(str(issue.get("closedAt") or "")) < start:
                continue
        except ValueError:
            continue
        kept.append(issue)
    kept.sort(key=lambda i: str(i.get("closedAt") or ""))
    return kept, len(issues) >= LIMIT


def landing_comments(issue: dict) -> list:
    """The issue's landing comments, oldest first, as gh lists them."""
    return [c for c in issue.get("comments") or []
            if isinstance(c, dict) and LANDED.match(str(c.get("body") or ""))]


def reviewed(pr: dict) -> dict:
    """Findings rounds, approvals and whether the line was disputed, for one pull request."""
    logins = {((c or {}).get("author") or {}).get("login", "")
              for c in (pr.get("comments") or []) + (pr.get("reviews") or [])}
    rounds = sum(findings_rounds(pr, login) for login in logins if login)
    approvals, argued = 0, False
    for c in (pr.get("comments") or []) + (pr.get("reviews") or []):
        signed = verdict((c or {}).get("body"))
        if not signed:
            continue
        if signed[0]:
            approvals += 1
        elif disputed(signed[1]):
            argued = True
    return {"rounds": rounds, "approvals": approvals, "disputed": argued}


def in_range(comment: dict, shas: list) -> bool:
    """Whether the landing comment names a commit of the period (a prefix of one of <shas>)."""
    m = LANDED_AT.search(str(comment.get("body") or ""))
    return bool(m) and any(sha.startswith(m.group(1)) for sha in shas)


def kinds_of(body: str | None) -> tuple:
    """(the kinds the body's line names, in order, without repeats; or None and why not)."""
    if not lines(body):
        # the older form, rewritten as a plain line: lines() then finds it, outside fences
        old = lines(OLD_LINE.sub(PREFIX, body or ""))
        return None, "does not parse" if old else "no line"
    try:
        items = parse(body)
    except ValueError:
        return None, "does not parse"
    return list(dict.fromkeys(k for k, _ in items)), ""


def runs(path: str, start: datetime.datetime) -> tuple:
    """({"fast": [(seconds, passed)], "full": [...]}, lines that could not be read)."""
    found, bad = {k: [] for k in CHECKS}, 0
    where = record_path(path)
    if not where or not os.path.exists(where):
        return found, bad
    with open(where, encoding="utf-8", errors="replace") as f:
        for line in f:
            if not line.strip() or line.startswith("#"):
                continue
            fields = line.rstrip("\n").split("\t")
            try:
                when, kind, seconds, result = utc(fields[0]), fields[2], float(fields[3]), \
                    fields[4]
            except (IndexError, ValueError):
                bad += 1
                continue
            if when >= start and kind in found:
                found[kind].append((seconds, result == "passed"))
    return found, bad


def tally(changes: list) -> dict:
    """Counts over [(label, the thread its verdicts are in, the text holding its line)]: the
    kinds, lines missing or not parsing, disputes, and the findings rounds section's lines
    (`lines(column)`)."""
    rows, kinds, missing, broken, argued = [], {k: 0 for k in KINDS}, 0, 0, 0
    with_rounds, three, total, verdicts = 0, 0, 0, 0
    for label, thread, body in changes:
        seen = reviewed(thread)
        names, why = kinds_of(body)
        for k in names or []:
            kinds[k] += 1
        missing += why == "no line"
        broken += why == "does not parse"
        argued += seen["disputed"]
        with_rounds += seen["rounds"] > 0
        three += seen["rounds"] >= 3
        total += seen["rounds"]
        verdicts += seen["approvals"] > 0 or seen["rounds"] > 0
        rows.append(f"| {label} | {seen['rounds']} | {seen['approvals']} | "
                    f"{', '.join(names) if names else why} | "
                    f"{'yes' if seen['disputed'] else ''} |")

    def section(column: str) -> list:
        text = [f"{verdicts} of {len(changes)} reviewed; {with_rounds} with at least one "
                f"findings round, {three} with three or more; {total} findings rounds in all."]
        if rows:
            text += ["", f"| {column} | Findings rounds | Approvals | Verified | Disputed |",
                     "|---|---|---|---|---|"] + rows
        return text

    return {"kinds": kinds, "missing": missing, "broken": broken, "argued": argued,
            "lines": section}


def short(sha: str) -> str:
    return sha[:9]


def report(path: str, since: str, repo: str | None) -> str:
    ref = landing_ref(path)
    if ref is None:
        raise Unreadable("no landing branch here: fetch it first")
    start, commit, tip = period(path, since, ref)
    log = messages(path, *span(start, commit, tip))
    repo = repository(path, repo)
    prs, cut = merged(path, repo, start, commit, log)
    issues, cut_issues = closed(repo, start)
    landed = [(i, landing_comments(i)) for i in issues]
    without = sum(1 for _, found in landed if not found)
    landed = [(i, found) for i, found in landed if found]
    if commit:
        shas = [sha for sha, _ in log]
        landed = [(i, found) for i, found in landed if in_range(found[-1], shas)]
    name = ref.split("/", 2)[-1] if ref.startswith("refs/") else ref
    begin = f"commit {short(commit)}" if commit else start.strftime("%Y-%m-%d")
    out = [f"# How the checks performed: {repo}, since {begin}", "",
           f"Up to {name} at {short(tip)} as last fetched: {len(log)} commits, "
           f"{len(prs)} pull requests merged, {len(landed)} landings on local main (issues "
           f"closed with a landing comment); {without} issues closed without one."]
    named = git(path, "rev-parse", "--verify", "--quiet", since + "^{commit}").stdout.strip() \
        if commit else ""
    if named and named != commit:
        out.append(f"--since {since} is off the first-parent chain of {name}: the period starts "
                   f"at {short(commit)}, the commit that brought it in.")
    if cut:
        out.append(f"Cut short: gh listed {LIMIT} pull requests, the limit; ask a shorter "
                   "period.")
    if cut_issues:
        out.append(f"Cut short: gh listed {LIMIT} closed issues, the limit; ask a shorter "
                   "period.")

    found = reverts(path, landings(path, start, commit, tip))
    out += ["", "## Merged changes reverted", "", f"{len(found)} reverted."]
    for sha, reverted, subject in found:
        out.append(f"- {short(sha)} reverts {short(reverted)}"
                   + (f": {subject}" if subject else " (not in this clone)"))

    pulls = tally([(f"#{pr.get('number')}", pr, pr.get("body")) for pr in prs])
    out += ["", "## Findings rounds per pull request", ""] + pulls["lines"]("Pull request")
    local = tally([(f"#{i.get('number')}",
                       {"comments": [c for c in i.get("comments") or []
                                     if not any(c is f for f in found)]},
                       found[-1].get("body")) for i, found in landed])
    out += ["", "## Findings rounds per landing on local main", ""] + local["lines"]("Issue")

    out += ["", "## The `Verified:` kinds", "",
            "| Kind | Pull requests | Landings on local main |", "|---|---|---|"]
    out += [f"| `{k}` | {pulls['kinds'][k]} | {local['kinds'][k]} |" for k in KINDS]
    for label, key in (("no line", "missing"), ("does not parse", "broken"),
                       ("disputed by the reviewer", "argued")):
        out.append(f"| {label} | {pulls[key]} | {local[key]} |")

    checks, bad = runs(path, start)
    out += ["", "## Fast and full, this machine's record", "",
            "| Check | Runs | Failed | Median s | Longest s | Total s |", "|---|---|---|---|---|---|"]
    for kind in CHECKS:
        got = checks[kind]
        secs = [s for s, _ in got]
        out.append(f"| `{kind}` | {len(got)} | {sum(1 for _, ok in got if not ok)} | "
                   + (f"{statistics.median(secs):.1f} | {max(secs):.1f} | {sum(secs):.1f} |"
                      if secs else "- | - | - |"))
    if bad:
        out.append(f"\nLines of the record that could not be read: {bad}.")
    out += ["", LATER]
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
    while len(rest) >= 2 and rest[0] in ("--since", "-C", "-R") and rest[0] not in opts:
        opts[rest[0]] = rest[1]
        rest = rest[2:]
    if rest or "--since" not in opts:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    try:
        text = report(opts.get("-C", "."), opts["--since"], opts.get("-R"))
    except Unreadable as e:
        print(f"verify_report: {e}", file=sys.stderr)
        return 2
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
