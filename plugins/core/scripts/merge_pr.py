#!/usr/bin/env python3
"""Merge an agent's own pull request, only where the repository switched automatic merging on and
every check holds.

Usage: python3 merge_pr.py <number> [--ready] [--method merge|squash] [--dry-run]
                           [-C <checkout>] [-R <owner>/<repo>] [--grant "<text>"]

Merging, and marking a draft ready, is the user's word for each pull request, unless the
repository switched automatic merging on (the core rules): the row `automatic merge` with the
value `on` in HANDOFF.md's `## Landing settings`, next to the landing mode, as the default branch
holds it; off when it is missing (landing.py, beside this file, owns the setting; the
maintainer's rulings of 2026-11-11, DESIGN_DECISIONS.md). An overlay cannot switch it on: while
it is off this script refuses, whatever a grant says. --grant is still accepted from older
callers and only printed. The script fetches, then checks, reading git and `gh` only, and merges
only when all hold:

  switch    automatic merging is on (landing.py's automatic_merge());
  mode      landing.py (beside this file) decides pull request for the repository (a mode it
            could not decide, GitHub unaskable from here, refuses with its reason), and the pull
            request's base is the landing branch;
  state     open, not a draft, merge state CLEAN (GitHub's own rules and checks satisfied), and
            no review decision CHANGES_REQUESTED. With --ready a draft passes (merge state DRAFT
            or CLEAN) when every other condition holds: the script then marks it ready
            (`gh pr ready`), reads the pull request again until GitHub has computed its merge
            state, and merges only when it is CLEAN at the same head; otherwise it reports, and
            the pull request stays ready for the user;
  checks    every required check is on the head commit and SUCCESS (a skipped one is not; one
            GitHub ties to an app only as a check run), and no other check failed or is
            unfinished. Required: the checks GitHub requires on the landing branch (ruleset or
            branch protection, as far as readable) and the names, separated by `;`, in the row
            `required checks` of HANDOFF.md's `## Landing settings`; none named at all refuses,
            since "every platform" cannot be checked then;
  review    the newest signed review by the signed-in account (agents post under the user's
            account; a stranger's or a pending review never counts), with the role `review` or
            `reviewer` (`🤖 <agent> (review): Approved <sha>`), approves: it opens with
            `Approved` and the SHA. review_verdict.py (beside this file, posted by the
            review-change skill) owns that format; this script reads it through its verdict().
            That the reviewer did not write the change is its attestation. Only a pull request
            comment approves, and not once it was edited after posting (`includesCreatedEdit`;
            missing counts as edited): anyone signed in as the account can edit it, the
            author's session too. A GitHub review's body never approves, since gh does not
            report whether it was edited; it still blocks. A SHA prefix counts only where git
            resolves it to one commit that starts with it (a ref named like the prefix does
            not). <sha> is the head commit, or an earlier commit on the head's own line
            followed only by two-parent merges of the base branch whose tree is git's own merge
            result (no conflict resolved, nothing edited), so a merge of the default branch
            after the review needs only green checks again. A newer review of that account
            with state CHANGES_REQUESTED refuses, and so does the latest review of anyone with
            write access (owner, member, collaborator) that requests changes;
  overlap   the body holds the overlap check's result: a line starting with `Overlap` (the
            ship-change skill's step 5); what it says stays the reviewer's to judge;
  paths     no changed path (both sides of a rename; compared without case, since macOS and
            Windows do not tell case apart) is one that merges only on the user's word: EXCLUDED
            below (a plugin manifest whose versions alone changed excepted: MANIFESTS), and the
            patterns (comma-separated, `*` matches across `/`) of the row `merge on the user's
            word`; and the sections `## Standing permissions` and `## Landing settings` of
            HANDOFF.md (any case of its name), which hold the switch and these settings, are
            unchanged, as is every line that names either. Its `## Verification` section is
            guarded in two halves (verification_halves()): the commands and the gate (the rows
            `fast`, `full`, `drive`, `check paths`, `verification gate`, `removed checks`,
            every other row and line, and a heading naming the section) merge only on the
            user's word; the list of critical systems (the row `critical paths` and the reason
            lines under the table that open with one of its patterns in backticks) merges here
            only as an audit change, a change of those lines
            and nothing else, no other path and no other line of HANDOFF.md. That such a change
            comes from an audit is the reviewer's to establish: every agent posts under one
            account;
  verified  under the row `verification gate` of `## Verification` (landing.py's
            verification_gate(), as the default branch holds it; off when missing): the body
            holds one `Verified:` line that parses (verified_line.py beside this file owns the
            format). With `observe` a body without one is reported as `OBSERVED, not refused`
            and merges; with `enforce` it is refused. Off, it is not read;
  removed   the change removes no check, or the row `removed checks` of `## Verification`
            lets the reviewer approve it (removed_checks(), removal_reasons()). A change removes
            a check when it deletes a file under the row `check paths`, moves one out of them,
            or leaves any one file with fewer test definitions than it had: lines that open,
            after indentation, with `def test_`, `async def test_`, `#[test]`, `it(` or `test(`,
            or with the openings in backticks of the row `test definitions`. `maintainer` (also
            a missing row or another value) holds every removal for the user. `reviewer` holds
            only the removal of a check whose trigger paths match `critical paths`, or whose
            trigger paths cannot be told: the row `check triggers` names a JSON file on the
            landing branch, {"<check path pattern>": ["<trigger path pattern>", ...]}, and a
            check's trigger paths are the landing branch's files those patterns match (a
            pattern without a wildcard names a file or a folder). No such row, file or entry, an entry
            that matches no path, or no `critical paths`, is "cannot tell";
  rounds    fewer than three findings verdicts (FINDINGS_ROUNDS): a signed review comment or
            review of the signed-in account that does not approve, or a review of it that
            requests changes. After the third a person decides; the ship-change skill stops
            there. Both these conditions refuse whatever the verification gate says;
  open      the merge closes no issue whose `Check:` has an open part: a `Check open:` line in
            the body (verified_line.py owns the format) names the issue, and the issues the merge
            would close are GitHub's own list (`closingIssuesReferences`) and those a closing
            keyword names in the body, the title or a commit message. A `Check open:` line that
            does not parse, or a list GitHub does not give, refuses. It refuses whatever the
            verification gate says; a body without such a line is not judged here, that is the
            reviewer's.

Then `gh pr merge <n> --match-head-commit <sha> --delete-branch --merge` (or --squash), so a
commit pushed after the checks makes GitHub refuse. Afterwards the cleanup-merged skill. A bare
`gh pr merge` stays an ask rule; this script is the one route around it. -R must name the same
repository as origin (it exists for a checkout whose origin is not on github.com, as in the
tests). AGENTIC_GITHUB_FLOW_GH, a JSON list, replaces the `gh` command. Exit 0 merged (or, with
--dry-run, would merge), 1 refused with every reason printed, 2 usage error or unreadable state.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from landing import (AUTO_MERGE, PR, GITHUB_URL, UNKNOWN, SettingError, Unknown,  # noqa: E402
                     automatic_merge, decide, gh_command, gh_json, row, settings_text,
                     verification_gate)
from review_verdict import verdict  # noqa: E402
from verified_line import early_closes, open_parts  # noqa: E402
from verified_line import parse as parse_verified  # noqa: E402

# Paths that merge only on the user's word: the always-loaded rules and a repository's own
# rules, this gate itself, guards, permission settings, hooks and plugin manifests (which can
# declare hooks), the installer, CI and repository configuration, deployment configuration.
EXCLUDED = (
    "rules/core.md", "AGENTS.md", "*/AGENTS.md", "AGENTS.override.md", "*/AGENTS.override.md",
    "CLAUDE.md", "*/CLAUDE.md",
    "*/merge_pr.py", "*/landing.py", "*/review_verdict.py", "*/push_branch.py", "*/push_paths.py",
    "*/push_landing.py", "*/landing_comment.py", "*/verified_line.py", "*/repo_trust.py",
    "plugins/guards/*", "*/settings.json", "*/settings.local.json", ".claude/*", ".codex/*",
    "*.claude-plugin/*", "*.codex-plugin/*", ".agents/*",  # but see MANIFESTS
    "hooks/*", "plugins/*/hooks/*", "hooks.json", "*/hooks.json", "templates/pre-push",
    ".githooks/*", ".husky/*", ".pre-commit-config.yaml", "lefthook.yml", "lefthook.yaml",
    "install.sh", "install.ps1", "tools/installer.py",
    ".secret-scan-allow", "*/.secret-scan-allow",  # the secret scan's exceptions (#180)
    ".github/*", ".gitlab-ci.yml", ".circleci/*",
    "vercel.json", "netlify.toml", "fly.toml", "render.yaml", "app.yaml", "Procfile",
    "Dockerfile", "*/Dockerfile", "docker-compose*.yml", "supabase/config.toml",
    ".vercel/*", "deploy/*", "infra/*", "terraform/*", "*.tf",
)
# Plugin manifests and marketplace files: a change of `version` alone (every plugin change
# raises it) passes; any other change, such as a hook a manifest declares, is held.
MANIFESTS = ("*.claude-plugin/*.json", "*.codex-plugin/*.json", ".agents/plugins/*.json")
GUARDED_SECTIONS = ("Standing permissions", "Landing settings")
VERIFICATION = "Verification"  # guarded in two halves: verification_halves()
CRITICAL = "critical paths"
CHECK_PATHS, REMOVED, DEFINITIONS, TRIGGERS = \
    "check paths", "removed checks", "test definitions", "check triggers"
DEFAULT_DEFINITIONS = ("def test_", "async def test_", "#[test]", "it(", "test(")
FINDINGS_ROUNDS = 3
REASON_LINE = re.compile(r"\A[-*+][ \t]+`([^`]+)`")
VERIFICATION_HEADING = re.compile(r"^[+-]?\s*#+\s*verification\b", re.I)
READY_WAIT_S, READY_POLL_S = 60, 5
GUARDED_LINE = re.compile(r"standing permission|landing setting", re.I)
PASSED_RUNS = {"SUCCESS", "NEUTRAL", "SKIPPED"}
OVERLAP = re.compile(r"^\s*(?:[-*]\s*)?(?:\*\*)?overlap", re.I | re.M)


def git(path: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", path, *args], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def gh(command: list, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(command + list(args), stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=120)


def excluded(path: str, extra: list) -> bool:
    folded = path.casefold()
    return any(fnmatch.fnmatchcase(folded, p.casefold()) for p in EXCLUDED + tuple(extra))


def without_versions(value):
    if isinstance(value, dict):
        return {k: without_versions(v) for k, v in value.items() if k != "version"}
    if isinstance(value, list):
        return [without_versions(v) for v in value]
    return value


def version_only(path: str, before: str, after: str, name: str) -> bool:
    """Whether the manifest <name> changed between the two commits in its versions alone."""
    if not any(fnmatch.fnmatchcase(name.casefold(), p) for p in MANIFESTS):
        return False
    old, new = git(path, "show", f"{before}:{name}"), git(path, "show", f"{after}:{name}")
    if old.returncode or new.returncode:
        return False  # added or removed: held
    try:
        return without_versions(json.loads(old.stdout)) == without_versions(json.loads(new.stdout))
    except ValueError:
        return False


def section(text: str | None, title: str) -> str:
    m = re.search(r"^## %s[ \t]*$(.*?)(?=^## |\Z)" % re.escape(title), text or "", re.M | re.S)
    return m.group(1).strip() if m else ""


def verification_halves(text: str | None) -> tuple:
    """(the commands and the gate, the list of critical systems) of HANDOFF.md's
    `## Verification`, each as its lines. The list is the row `critical paths` and the reason
    lines under the table: a list item that opens with one of that row's patterns in backticks
    (`- `<pattern>`: <reason>`), with the indented lines that directly follow it. Every other
    line of the section, blank lines aside, is in the first half, a list item that names no
    pattern of the row included."""
    lines = section(text, VERIFICATION).splitlines()
    patterns = set()
    for line in lines:
        cells = line.strip().strip("|").split("|") if line.strip().startswith("|") else []
        if len(cells) >= 2 and cells[0].replace("`", "").strip().lower() == CRITICAL:
            patterns = set(re.findall(r"`([^`]+)`", cells[1]))
    rest, listed, seen_table, in_item = [], [], False, False
    for line in lines:
        bare = line.strip()
        reason = REASON_LINE.match(bare)
        if bare.startswith("|"):
            seen_table, in_item = True, False
            name = bare.strip("|").split("|")[0].replace("`", "").strip().lower()
            (listed if name == CRITICAL else rest).append(line)
        elif seen_table and reason and reason.group(1) in patterns:
            listed.append(line)
            in_item = True
        elif in_item and bare and line[:1] in " \t":
            listed.append(line)
        else:
            in_item = False
            if bare:
                rest.append(line)
    return rest, listed


def without_list(text: str | None) -> str:
    """<text> with the list of critical systems taken out of its `## Verification` section."""
    m = re.search(r"^## %s[ \t]*$(.*?)(?=^## |\Z)" % VERIFICATION, text or "", re.M | re.S)
    if not m:
        return text or ""
    rest, _ = verification_halves(text)
    return text[:m.start(1)] + "\n".join(rest) + "\n" + text[m.end(1):]


def changed_lines(path: str, before: str, after: str, name: str) -> list:
    """The lines of <name> that differ between two commits, each with its `+` or `-`: everything
    after the diff's first `@@`, so that a line whose own text opens with `++` or `--` is not taken
    for the header above it. Read as bytes, since text mode would cut a line at a lone carriage
    return and leave its second half without a sign (#288). What stands behind such a return in
    the text git shows after an `@@` counts too: refused before, it stays refused."""
    r = subprocess.run(["git", "-C", path, "diff", "--no-relative", "--no-color", "--no-ext-diff",
                        "--no-textconv", "--text", "-U0", before, after, "--",
                        f":(top,literal){name}"], stdin=subprocess.DEVNULL, capture_output=True)
    lines = r.stdout.decode("utf-8", "replace").split("\n")
    first = next((i for i, l in enumerate(lines) if l.startswith("@@")), len(lines))
    return [part for l in lines[first:]
            for part in ([l] if l[:1] in ("+", "-") else l.splitlines()[1:])]


def handoff_reasons(path: str, merge_base: str, head: str, name: str, changed: list) -> list:
    """The reasons a change of HANDOFF.md (<name>) merges only on the user's word."""
    before = git(path, "show", f"{merge_base}:{name}").stdout
    after = git(path, "show", f"{head}:{name}").stdout
    lines = changed_lines(path, merge_base, head, name)
    reasons = []
    if any(GUARDED_LINE.search(l) for l in lines) or \
            any(section(before, t) != section(after, t) for t in GUARDED_SECTIONS):
        reasons.append(f"{name}: §Standing permissions, §Landing settings or a line naming "
                       "them changes: that merges only on the user's word")
    (rest_before, list_before), (rest_after, list_after) = \
        verification_halves(before), verification_halves(after)
    # a heading may stand behind a carriage return or another separator inside a changed line
    if rest_before != rest_after or any(VERIFICATION_HEADING.match(part) for l in lines
                                        for part in l.splitlines()):
        reasons.append(f"{name}: §Verification's commands, gate or rows other than "
                       f"`{CRITICAL}` change: that merges only on the user's word")
    elif list_before != list_after:
        others = sorted(p for p in changed if p != name)
        if others or without_list(before) != without_list(after):
            reasons.append(f"{name}: the list of critical systems (`{CRITICAL}` and its reason "
                           "lines) changes together with other work"
                           + (f" ({', '.join(others[:4])})" if others else "")
                           + ": an audit change holds those lines and nothing else")
    return reasons


def gate_reason(path: str, body: str | None) -> tuple:
    """(mode, reason or None) of the verification gate for a landing whose body is <body>:
    the reason the `Verified:` line is missing or does not parse, under a gate that is on."""
    mode, how = verification_gate(path)
    if mode == "off":
        return mode, None
    try:
        parse_verified(body)
    except ValueError as e:
        label = f"{mode}; {how}" if "unknown value" in how else mode
        return mode, f"the verification gate ({label}): {e}"
    return mode, None


def verification_cell(text: str | None, name: str) -> str | None:
    """The value cell of the row <name> of `## Verification` as written, backticks kept; None
    without the row."""
    for line in section(text, VERIFICATION).splitlines():
        bare = line.strip()
        cells = [c.strip() for c in bare.strip("|").split("|")] if bare.startswith("|") else []
        if len(cells) >= 2 and cells[0].replace("`", "").strip().lower() == name:
            return cells[1]
    return None


def name_status(path: str, before: str, after: str) -> tuple | None:
    """(the changed paths, both sides of a rename; [(status, old, new)]) between two commits, or
    None when git cannot list them."""
    names = git(path, "diff", "--no-relative", "--name-status", "-z", "--find-renames", before,
                after)
    if not before or names.returncode != 0:
        return None
    parts = [p for p in names.stdout.split("\0") if p]
    changed, entries, j = [], [], 0
    while j < len(parts):
        n = 2 if parts[j][:1] in ("R", "C") else 1
        pair = parts[j + 1:j + 1 + n]
        changed += pair
        entries.append((parts[j], pair[0], pair[-1]))
        j += 1 + n
    return changed, entries


def items(value: str | None) -> list:
    """The entries of a cell: those in backticks, or else those separated by commas or space."""
    quoted = re.findall(r"`([^`]+)`", value or "")
    return quoted or [p for p in re.split(r"[,\s]+", value or "") if p]


def matches(name: str, patterns) -> bool:
    folded = name.casefold()
    return any(fnmatch.fnmatchcase(folded, p.casefold()) for p in patterns)


def definitions(text: str, openings: tuple) -> int:
    """How many lines of <text> open, after indentation, with one of <openings>."""
    return sum(1 for line in text.splitlines() if line.lstrip().startswith(openings))


def removed_checks(path: str, merge_base: str, head: str, entries: list, text: str | None) -> list:
    """(path, how) for each check the change removes; <entries> are (status, old, new) of
    `git diff --name-status`. A file deleted under `check paths` or moved out of them, or one
    left with fewer test definitions than it had."""
    patterns = items(verification_cell(text, CHECK_PATHS))
    openings = tuple(items(verification_cell(text, DEFINITIONS))) or DEFAULT_DEFINITIONS
    removed = []
    for status, old, new in entries:
        if status[:1] in ("A", "C"):
            continue
        if patterns and matches(old, patterns) and \
                (status[:1] == "D" or (status[:1] == "R" and not matches(new, patterns))):
            removed.append((old, "deleted" if status[:1] == "D" else f"moved to {new}"))
            continue
        before = definitions(git(path, "show", f"{merge_base}:{old}").stdout, openings)
        after = 0 if status[:1] == "D" else \
            definitions(git(path, "show", f"{head}:{new}").stdout, openings)
        if after < before:
            removed.append((old, f"test definitions {before} to {after}"))
    return removed


def trigger_map(path: str, base_ref: str, text: str | None) -> tuple:
    """({check path pattern: [trigger path patterns]}, None), or (None, why it cannot be read),
    from the JSON file the row `check triggers` names, as <base_ref> holds it."""
    named = items(verification_cell(text, TRIGGERS))
    if not named:
        return None, f"no row `{TRIGGERS}` in §Verification"
    shown = git(path, "show", f"{base_ref}:{named[0]}")
    try:
        data = json.loads(shown.stdout) if shown.returncode == 0 else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        return None, f"`{named[0]}` is not a JSON object on the landing branch"
    return {str(k): [v] if isinstance(v, str) else [str(t) for t in v or []]
            for k, v in data.items() if isinstance(v, (str, list))}, None


def removal_reasons(path: str, base_ref: str, text: str | None, removed: list) -> list:
    """The reasons the removal of the checks <removed> merges only on the user's word, by the
    row `removed checks`."""
    if not removed:
        return []
    who = (verification_cell(text, REMOVED) or "").replace("`", "").strip().lower()
    if who != "reviewer":
        listed = "; ".join(f"{p} ({how})" for p, how in removed[:6])
        return [f"removes checks: {listed}; under `{REMOVED}` "
                f"`{who or 'maintainer (no row)'}` that merges only on the user's word"]
    critical = items(verification_cell(text, CRITICAL))
    triggers, unreadable = trigger_map(path, base_ref, text)
    tree, reasons = None, []
    for check, how in removed:
        pats = [t for k, ts in (triggers or {}).items() if matches(check, [k]) for t in ts]
        if not critical:
            why = f"no `{CRITICAL}` in §Verification"
        elif triggers is None:
            why = unreadable
        elif not pats:
            why = "no entry for it in the trigger map"
        else:
            if tree is None:
                tree = [f for f in git(path, "ls-tree", "--full-tree", "-r", "-z",
                                       "--name-only", base_ref).stdout.split("\0") if f]
            # a pattern without a wildcard is a file or a folder of the landing branch
            pats += [t.rstrip("/") + "/*" for t in pats if not any(c in t for c in "*?[")]
            paths = {f for f in tree if matches(f, pats)}
            hit = sorted(f for f in paths if matches(f, critical))
            if hit:
                reasons.append(f"removes {check} ({how}), whose trigger paths are critical "
                               f"({', '.join(hit[:3])}): that merges only on the user's word")
            why = None if paths else "its trigger patterns match no path"
        if why:
            reasons.append(f"removes {check} ({how}) and cannot tell which paths trigger it "
                           f"({why}): that merges only on the user's word")
    return reasons


def findings_rounds(pr: dict, login: str) -> int:
    """How many findings verdicts the account <login> gave: a signed review comment or review
    that does not approve, or a review that requests changes."""
    count = 0
    for c in pr.get("comments") or []:
        signed = verdict((c or {}).get("body"))
        if ((c or {}).get("author") or {}).get("login", "").lower() == login.lower() \
                and signed and not signed[0]:
            count += 1
    for r in pr.get("reviews") or []:
        state = str((r or {}).get("state") or "").upper()
        signed = verdict((r or {}).get("body"))
        if ((r or {}).get("author") or {}).get("login", "").lower() == login.lower() \
                and (r or {}).get("submittedAt") and state != "PENDING" \
                and (state == "CHANGES_REQUESTED" or (signed and not signed[0])):
            count += 1
    return count


def open_part_reasons(command: list, repo: str, number: str, body: str | None,
                      commits: list) -> tuple:
    """(the reasons the merge would close an issue with an open part, the open parts);
    <commits> are those the merge brings in, as (sha, message). GitHub is asked only when <body>
    names an open part."""
    try:
        left = open_parts(body)
    except ValueError as e:
        return [str(e)], []
    if not left:
        return [], []
    r = gh(command, "pr", "view", number, "-R", repo, "--json", "closingIssuesReferences,title")
    try:
        said = json.loads(r.stdout) if r.returncode == 0 else {}
        linked = [i["number"] for i in said["closingIssuesReferences"]]
        return early_closes(left, body, said["title"], linked, commits), left
    except (ValueError, KeyError, TypeError):
        return ["cannot read which issues the merge closes, and the body names an open part: "
                + (r.stderr.strip()[:200] or "no closingIssuesReferences in gh's answer")], left


def required_checks(command: list, repo: str, branch: str, named: list) -> set:
    """The check names required on <branch>: the ruleset's and branch protection's, as far as
    readable, and the names HANDOFF.md lists. A name GitHub ties to an app (integration_id) is
    returned as "app:<name>": only a check run, not a status anyone can post, satisfies it."""
    required = set(named)
    try:
        status, rules = gh_json(command, "api", f"repos/{repo}/rules/branches/{branch}")
        for rule in rules if status == 200 and isinstance(rules, list) else []:
            if isinstance(rule, dict) and rule.get("type") == "required_status_checks":
                for c in (rule.get("parameters") or {}).get("required_status_checks") or []:
                    required.add(("app:" if c.get("integration_id") else "")
                                 + str(c.get("context")))
        status, prot = gh_json(command, "api",
                               f"repos/{repo}/branches/{branch}/protection/required_status_checks")
        if status == 200 and isinstance(prot, dict):
            required |= {str(c) for c in prot.get("contexts") or []}
            required |= {("app:" if c.get("app_id") else "") + str(c.get("context"))
                         for c in prot.get("checks") or []}
    except Unknown:
        pass
    return {r for r in required if r and not r.endswith("None")}


def check_reasons(rollup, required: set) -> list:
    """The reasons the checks do not pass; empty when they do."""
    if not required:
        return ["no required checks are named (a ruleset or branch protection on the landing "
                "branch, or the row `required checks` in Landing settings)"]
    bad, passed, runs = [], set(), set()
    for c in rollup or []:
        name = str(c.get("name") or c.get("context") or "?")
        if c.get("__typename") == "StatusContext" or ("state" in c and "conclusion" not in c):
            state = str(c.get("state")).upper()
            if state == "SUCCESS":
                passed.add(name)
            else:
                bad.append(f"status {name}: {state}")
        elif str(c.get("status")).upper() != "COMPLETED":
            bad.append(f"check {name}: {c.get('status')}")
        else:
            conclusion = str(c.get("conclusion")).upper()
            if conclusion == "SUCCESS":
                passed.add(name)
                runs.add(name)
            elif conclusion not in PASSED_RUNS:
                bad.append(f"check {name}: {conclusion}")
    missing = sorted(r for r in required if (r[4:] not in runs if r.startswith("app:")
                                             else r not in passed))
    if missing:
        bad.append("required checks not passed on the head: " + ", ".join(missing))
    return bad


def clean_base_merges(path: str, reviewed: str, head: str, base_ref: str) -> str | None:
    """None when every commit after <reviewed> up to <head> is a merge of the base branch that
    git resolves without conflict; else the reason."""
    if git(path, "merge-base", "--is-ancestor", reviewed, head).returncode != 0:
        return f"the reviewed commit {reviewed[:10]} is not in the head"
    chain = git(path, "rev-list", "--first-parent", head).stdout.split()
    if reviewed not in chain:
        return f"the reviewed commit {reviewed[:10]} is not on the head's own line of commits"
    commits = git(path, "rev-list", "--first-parent", "--parents",
                  f"{reviewed}..{head}").stdout.split("\n")
    for line in filter(None, commits):
        sha, *parents = line.split()
        if len(parents) != 2:
            return f"{sha[:10]} after the review is not a merge of the base branch"
        if git(path, "merge-base", "--is-ancestor", parents[1], base_ref).returncode != 0:
            return f"{sha[:10]} after the review merges something other than the base branch"
        tree = git(path, "merge-tree", "--write-tree", parents[0], parents[1])
        own = git(path, "rev-parse", f"{sha}^{{tree}}").stdout.strip()
        if tree.returncode != 0 or tree.stdout.split("\n")[0].strip() != own:
            return f"{sha[:10]} after the review is a merge with a conflict or an edit"
    return None


MEMBERS = {"OWNER", "MEMBER", "COLLABORATOR"}


def changes_requested(pr: dict) -> list:
    """The people with write access (owner, member, collaborator) whose latest submitted review
    requests changes."""
    latest = {}
    for r in sorted(pr.get("reviews") or [], key=lambda r: str((r or {}).get("submittedAt"))):
        state = str((r or {}).get("state") or "").upper()
        who = str(((r or {}).get("author") or {}).get("login") or "")
        if state in ("PENDING", "COMMENTED", "") or not (r or {}).get("submittedAt") or not who:
            continue
        if str((r or {}).get("authorAssociation") or "").upper() in MEMBERS:
            latest[who] = state
    return sorted(w for w, s in latest.items() if s == "CHANGES_REQUESTED")


def review_reason(path: str, pr: dict, login: str, head: str, base_ref: str) -> tuple:
    """(reason or None, what was found), from the comments and submitted reviews of <login>."""
    events = []  # (time, kind, state, body, edited)
    for c in pr.get("comments") or []:
        if ((c or {}).get("author") or {}).get("login", "").lower() == login.lower():
            events.append((str(c.get("createdAt") or ""), "comment", "", c.get("body") or "",
                           c.get("includesCreatedEdit") is not False))
    for r in pr.get("reviews") or []:
        state = str((r or {}).get("state") or "").upper()
        if state == "PENDING" or not (r or {}).get("submittedAt"):
            continue
        if ((r or {}).get("author") or {}).get("login", "").lower() == login.lower():
            events.append((str(r.get("submittedAt")), "review", state, r.get("body") or "",
                           True))  # gh does not fetch includesCreatedEdit for reviews
    events.sort(key=lambda e: e[0])  # ISO 8601 strings sort by time
    verdicts = []  # (time, approved sha or None, text)
    for when, kind, state, body, edited in events:
        signed = verdict(body)
        if kind == "review" and state == "CHANGES_REQUESTED":
            verdicts.append((when, None, "changes requested"))
        elif signed and kind == "review":
            verdicts.append((when, None, "a GitHub review, which never approves: post the "
                             "approval as a comment (the review-change skill)"))
        elif signed and edited:
            verdicts.append((when, None, "edited after it was posted; post a new review"))
        elif signed:
            verdicts.append((when, *signed))
    if not verdicts:
        return ("no signed review by this account (`🤖 <agent> (review): Approved <sha>`)", "")
    _, token, text = verdicts[-1]
    if not token:
        return f"the newest review does not approve: {text[:80]!r}", ""
    resolved = head if token == head else \
        git(path, "rev-parse", "-q", "--verify", token + "^{commit}").stdout.strip()
    if not resolved or not resolved.startswith(token):
        return f"the approved commit {token} is not in this repository (or not unique)", ""
    if resolved == head:
        return None, f"approved at the head {head[:10]}"
    why = clean_base_merges(path, resolved, head, base_ref)
    if why:
        return f"approved {resolved[:10]}, but {why}: review the head again", ""
    return None, f"approved {resolved[:10]}; since then only conflict-free merges of the base"


def mark_ready(command: list, repo: str, number: str, head: str) -> str | None:
    """Mark the draft ready and wait until GitHub has computed its merge state: None when it is
    CLEAN at <head>, else the reason."""
    r = gh(command, "pr", "ready", number, "-R", repo)
    if r.returncode != 0:
        return f"gh pr ready failed: {(r.stderr or r.stdout).strip()[:200]}"
    state, waited = "UNKNOWN", 0
    while True:
        r = gh(command, "pr", "view", number, "-R", repo, "--json",
               "isDraft,mergeStateStatus,headRefOid")
        try:
            now = json.loads(r.stdout) if r.returncode == 0 else {}
        except ValueError:
            now = {}
        if not isinstance(now, dict):
            now = {}
        if now.get("headRefOid") and now.get("headRefOid") != head:
            return f"the head moved to {str(now.get('headRefOid'))[:10]}"
        state = str(now.get("mergeStateStatus") or "UNKNOWN")
        if not now.get("isDraft") and state not in ("UNKNOWN", "DRAFT"):
            break
        if waited >= READY_WAIT_S:
            break
        time.sleep(READY_POLL_S)
        waited += READY_POLL_S
    return None if state == "CLEAN" else f"merge state {state}, not CLEAN"


def main(argv: list) -> int:
    try:
        sys.stdout.reconfigure(errors="replace")
        sys.stderr.reconfigure(errors="replace")
    except AttributeError:
        pass
    number, grant, method, path, repo, i = None, "", "merge", ".", None, 0
    dry = ready = False
    while i < len(argv):
        a = argv[i]
        if a in ("--grant", "--method", "-C", "-R") and i + 1 < len(argv) \
                and not argv[i + 1].startswith("-"):
            value = argv[i + 1]
            if a == "--grant":
                grant = value
            elif a == "--method":
                method = value
            elif a == "-R":
                repo = value
            else:
                path = value
            i += 2
            continue
        if a == "--dry-run":
            dry = True
        elif a == "--ready":
            ready = True
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
        elif a.isdigit() and number is None:
            number = a
        else:
            print(__doc__, file=sys.stderr)
            return 2
        i += 1
    if number is None or method not in ("merge", "squash"):
        print("merge_pr: usage: merge_pr.py <number> [--ready] [--method merge|squash] "
              "[--dry-run]", file=sys.stderr)
        return 2

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import repo_trust  # beside this file: may git run in another repository (#220)
    repo_trust.apply(path)
    path = git(path, "rev-parse", "--show-toplevel").stdout.strip() or path  # not a subfolder
    command = gh_command()
    m = GITHUB_URL.match(git(path, "remote", "get-url", "origin").stdout.strip())
    origin_repo = f"{m.group(1)}/{m.group(2)}" if m else None
    if repo and origin_repo and repo.lower() != origin_repo.lower():
        print(f"merge_pr: -R {repo} is not origin's repository {origin_repo}", file=sys.stderr)
        return 2
    repo = repo or origin_repo
    if command is None or not repo:
        print("merge_pr: needs gh, and an origin on github.com or -R <owner>/<repo>",
              file=sys.stderr)
        return 2

    fields = ("number,state,isDraft,mergeStateStatus,reviewDecision,headRefOid,baseRefName,"
              "body,comments,reviews,statusCheckRollup")
    r = gh(command, "pr", "view", number, "-R", repo, "--json", fields)
    try:
        pr = json.loads(r.stdout) if r.returncode == 0 else None
    except ValueError:
        pr = None
    if not isinstance(pr, dict):
        print(f"merge_pr: cannot read pull request {number}: {r.stderr.strip()[:200]}",
              file=sys.stderr)
        return 2
    head, base = str(pr.get("headRefOid") or ""), str(pr.get("baseRefName") or "")

    fetched = git(path, "fetch", "--quiet", "origin", f"refs/pull/{number}/head")
    fetched_all = git(path, "fetch", "--quiet", "origin")
    if fetched.returncode != 0 or fetched_all.returncode != 0 or \
            git(path, "rev-parse", "-q", "--verify", head + "^{commit}").returncode != 0:
        print(f"merge_pr: cannot fetch the head {head[:10]}: "
              f"{(fetched.stderr + fetched_all.stderr).strip()[:200]}", file=sys.stderr)
        return 2
    try:
        mode, landing, mode_checks = decide(path)
        text = settings_text(path)
    except SettingError as e:
        print(f"merge_pr: {e}", file=sys.stderr)
        return 2
    refreshed = git(path, "fetch", "--quiet", "origin",
                    f"+refs/heads/{landing}:refs/remotes/origin/{landing}")
    if refreshed.returncode != 0:
        print(f"merge_pr: cannot fetch the landing branch {landing}: "
              f"{refreshed.stderr.strip()[:200]}", file=sys.stderr)
        return 2
    split = lambda v: [p for p in re.split(r"[,\s]+", v or "") if p]  # noqa: E731
    extra = split(row(text, "merge on the user's word"))
    named = [p.strip() for p in (row(text, "required checks") or "").split(";") if p.strip()]

    reasons = []
    if not automatic_merge(path):
        reasons.append("automatic merging is off in this repository: the user switches it on "
                       f"with the row `{AUTO_MERGE}` | `on` in HANDOFF.md §Landing settings")
    if mode == UNKNOWN:
        reasons.append(f"landing mode unknown: {mode_checks[-1]}")
    elif mode != PR:
        reasons.append(f"the repository lands on {mode}, not through pull requests")
    if pr.get("state") != "OPEN":
        reasons.append(f"state {pr.get('state')}")
    draft = bool(pr.get("isDraft"))
    if draft and not ready:
        reasons.append("a draft (--ready marks it ready when everything else holds)")
    if pr.get("mergeStateStatus") != "CLEAN" and not (
            draft and ready and pr.get("mergeStateStatus") == "DRAFT"):
        reasons.append(f"merge state {pr.get('mergeStateStatus')}, not CLEAN")
    if str(pr.get("reviewDecision") or "").upper() == "CHANGES_REQUESTED":
        reasons.append("a review requests changes")
    for who in changes_requested(pr):
        reasons.append(f"{who} requests changes")
    if base != landing:
        reasons.append(f"its base is {base}, not the landing branch {landing}")
    reasons += check_reasons(pr.get("statusCheckRollup"),
                             required_checks(command, repo, landing, named))
    if not OVERLAP.search(pr.get("body") or ""):
        reasons.append("the body has no overlap check result (a line starting with `Overlap`)")

    base_ref = f"refs/remotes/origin/{landing}"
    try:
        status, me = gh_json(command, "api", "user")
    except Unknown as e:
        status, me = 0, {"message": str(e)}
    login = me.get("login") if status == 200 and isinstance(me, dict) else None
    if not login:
        print("merge_pr: cannot read the signed-in account", file=sys.stderr)
        return 2
    why, found = review_reason(path, pr, login, head, base_ref)
    if why:
        reasons.append(why)

    merge_base = git(path, "merge-base", base_ref, head).stdout.strip()
    listed = name_status(path, merge_base, head)
    if listed is None:
        reasons.append("cannot list the changed paths")
    else:
        changed, entries = listed
        held = sorted({p for p in changed if excluded(p, extra)
                       and not version_only(path, merge_base, head, p)})
        if held:
            reasons.append("paths that merge only on the user's word: " + ", ".join(held[:8]))
        for name in sorted({p for p in changed if p.casefold() == "handoff.md"}):
            reasons += handoff_reasons(path, merge_base, head, name, changed)
        reasons += removal_reasons(path, base_ref, text, removed_checks(
            path, merge_base, head, entries, text))
    log = git(path, "log", "--no-show-signature", "--format=%H%n%B%x00", head, "--not", base_ref)
    why, left = open_part_reasons(command, repo, number, pr.get("body"), [
        tuple(c.strip().split("\n", 1)) for c in log.stdout.split("\0") if "\n" in c.strip()])
    reasons += why
    rounds = findings_rounds(pr, login)
    if rounds >= FINDINGS_ROUNDS:
        reasons.append(f"{rounds} reviews with findings (limit {FINDINGS_ROUNDS}): a person "
                       "decides from here (the ship-change skill, step 8)")
    gate, observed = gate_reason(path, pr.get("body"))
    if observed and gate == "enforce":
        reasons.append(observed)

    print(f"merge_pr: #{number} in {repo}, head {head[:10]}, switch: HANDOFF.md §Landing "
          f"settings, {AUTO_MERGE}" + (f"; grant named: {grant.strip()}" if grant.strip() else ""))
    print(f"merge_pr: mode {mode}; verification gate {gate}; {found or 'no approved review'}")
    if observed and gate == "observe":
        print(f"merge_pr: OBSERVED, not refused: {observed}")
    for n, part, who in left:
        print(f"merge_pr: #{n} stays open: {part} (can show it: {who})")
    if reasons:
        for reason in reasons:
            print(f"merge_pr: REFUSED: {reason}")
        return 1
    if dry:
        print(f"merge_pr: would {'mark ready and ' if draft else ''}merge #{number} at "
              f"{head[:10]} (--{method})")
        return 0
    if draft:
        why = mark_ready(command, repo, number, head)
        if why:
            print(f"merge_pr: REFUSED after marking #{number} ready: {why}; it stays ready for "
                  "the user")
            return 1
    r = gh(command, "pr", "merge", number, "-R", repo, f"--{method}", "--match-head-commit",
           head, "--delete-branch")
    if r.returncode != 0:
        after = gh(command, "pr", "view", number, "-R", repo, "--json", "state")
        if '"MERGED"' in after.stdout:
            print(f"merge_pr: merged #{number} at {head[:10]}, but GitHub reported: "
                  f"{(r.stderr or r.stdout).strip()[:200]} (the branch may still exist); next: "
                  "the cleanup-merged skill")
            return 0
        print(f"merge_pr: REFUSED by GitHub: {(r.stderr or r.stdout).strip()[:300]}")
        return 1
    print(f"merge_pr: merged #{number} at {head[:10]}; next: the cleanup-merged skill")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
