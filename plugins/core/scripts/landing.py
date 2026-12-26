#!/usr/bin/env python3
"""How does finished work land in this repository: on local main, or through a pull request?

Usage: python3 landing.py [-C <checkout>] [--explain | --branch]

The ship-change skill runs it at every landing and follows its last line; promote_main.py and the
issue chats ask it too. It prints `landing branch: <name>` and last `landing: pull request`,
`landing: local main` or `landing: unknown`; --explain first prints one `check:` line per signal
it read, the lines `automatic merge: on` or `off` and `automatic push: on` or `off`, and the
line `verification gate: off`, `observe` or `enforce`. With --branch it prints
only the landing branch, which needs no GitHub. First match wins:

  1. setting   HANDOFF.md, section `## Landing settings`, row `landing`: `pull request` gives
               pull request; `local main` gives local main unless the server is seen to
               require pull requests (3); when the server cannot be read (5, 6) the setting
               holds, since a push the server rejects only stops there. `auto` or no row: go on.
               An unknown value gives pull request.
  2. no remote no remote at all: local main, there is no server to open a pull request on. Remotes
               without one named `origin` count as unknown (6).
  3. server    the landing branch on GitHub has an active ruleset rule that forbids a direct
               push (PUSH_RULES, or a type not in HARMLESS_RULES), or legacy branch protection
               with required reviews, required status checks, push restrictions or a lock (an
               unreadable protection of a branch GitHub calls protected counts too): pull
               request. HTTP 403 "Upgrade to GitHub Pro ..." means the plan offers no
               protection, which is not "unknown".
  4. team      the owner is an Organization, the repository is a fork, the user cannot push,
               a collaborator other than the user can write, a CODEOWNERS file is on the
               landing branch (unfetched: unknown), or someone else (not a bot) merged a pull
               request into it in the last 90 days: pull request.
  5. not asked GitHub could not be asked from here: no gh, gh cannot run or read its own
               configuration (inside the Claude Code sandbox ~/.config/gh is unreadable), gh is
               not signed in, or GitHub cannot be reached (no network, a sandbox's proxy, no
               answer in TIMEOUT_S). No decision: the mode is `unknown`, its check line (printed
               without --explain too, before `landing branch:`) names the cause and what to do,
               and the exit status is 3. A script that needs the mode refuses on it with that line
               (push_branch.py, merge_pr.py, promote_main.py, unpushed_landings() here); the
               landing branch and the settings need no GitHub and keep working.
  6. unknown   origin not on github.com (gh is not asked, so 5 cannot be told), or GitHub
               answered with an error (an HTTP status, no JSON, an unrecognised failure), or a
               signal could not be read (CODEOWNERS unfetched): pull request. Such a decision, and
               one for an unknown setting value, ends its check line with SAFE_DEFAULT: safe for a
               merge, not for a push without asking, which push_branch.py (beside this file)
               refuses on it.
  7. otherwise one writer, a User owner, no protection, no team signal: local main.

The settings are read from HANDOFF.md as the default branch holds it, as last fetched
(`refs/remotes/origin/HEAD`, else origin/main or origin/master, else local main or master); a
change to them counts once it has landed. The landing branch is the row `landing branch`, else
the remote's default branch (`origin/HEAD`), else `main`. The row `automatic merge` switches
automatic merging on for this repository when its value is `on`; missing or any other value is
off (the maintainer's ruling of 2026-11-11: off by default, switched on at will like the mode).
merge_pr.py (beside this file) reads it through automatic_merge() and refuses while it is off.
The row `automatic push` is the same switch for the push of the landing branch in local-main
mode (#281): push_landing.py reads it through automatic_push() and refuses while it is off.
The row `verification gate` of the section `## Verification` (its name may stand in backticks)
is `off`, `observe` or `enforce`; off when it is missing, enforce for any other value (an
empty cell too).
merge_pr.py, push_branch.py and promote_main.py read it through verification_gate() and check
the landing's `Verified:` line by it.
The scripts that count "merged" or
"landed" and the worktree tool read it through landing_setting() here; the worktree tool and
the overlap check start from the local landing branch while it holds unpushed landings in
local-main mode (unpushed_landings()).
It does not fetch. AGENTIC_GITHUB_FLOW_GH, a JSON list, replaces the `gh` command (tests use it).
A copy of this file lives in the issue-chats plugin (an installed plugin stands alone);
tools/sync_copies.py writes it from this one. Exit 0 with a decision, 3 for `unknown` (5), 2 for
a usage error, a checkout outside git, or an invalid `landing branch`.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import subprocess
import sys

PR, LOCAL, UNKNOWN = "pull request", "local main", "unknown"
AUTO_MERGE = "automatic merge"
AUTO_PUSH = "automatic push"
SAFE_DEFAULT = "the safe default"  # ends the check line of a pull request it could not tell
SECTION = re.compile(r"^## Landing settings[ \t]*$(.*?)(?=^## |\Z)", re.M | re.S)
VERIFICATION = re.compile(r"^## Verification[ \t]*$(.*?)(?=^## |\Z)", re.M | re.S)
GATE = "verification gate"
GATE_MODES = ("off", "observe", "enforce")
# Ruleset rule types that make a direct push of a reviewed commit fail: it needs a pull request,
# a merge queue, checks or a deployment first, or updates are blocked outright.
PUSH_RULES = {"pull_request", "update", "required_status_checks", "merge_queue",
              "required_deployments", "workflows", "code_scanning"}
# Types a fast-forward push of reviewed commits passes: they forbid force pushes, deletion or
# creation, or constrain what a commit contains. Any type in neither set counts as PUSH_RULES.
HARMLESS_RULES = {"non_fast_forward", "deletion", "creation", "required_linear_history",
                  "required_signatures", "commit_message_pattern", "commit_author_email_pattern",
                  "committer_email_pattern", "branch_name_pattern", "tag_name_pattern",
                  "file_path_restriction", "max_file_path_length", "file_extension_restriction",
                  "max_file_size", "copilot_code_review"}
PLAN_LIMIT = "upgrade to github pro"
GITHUB_URL = re.compile(r"^(?:https://(?:[^@/]+@)?github\.com/|git@github\.com:|"
                        r"ssh://git@github\.com(?::\d+)?/)([^/]+)/([^/]+?)(?:\.git)?/?$", re.I)
CODEOWNERS = ("CODEOWNERS", ".github/CODEOWNERS", "docs/CODEOWNERS")
RECENT_DAYS = 90
TIMEOUT_S = 20
SETTING_ADVICE = "set the `landing` row in HANDOFF.md \N{SECTION SIGN}Landing settings"
OUTSIDE = "run landing.py outside the sandbox, or " + SETTING_ADVICE
# gh's own failures before it asks GitHub, recognised in its error output (no HTTP status):
CONFIG_FAILURE = re.compile(r"failed to (?:read|load) config|failed to create root command", re.I)
SIGNED_OUT = re.compile(r"gh auth login", re.I)
# a request that got no HTTP answer: Go's `Get "https://...": <reason>`, gh's own wording
UNREACHABLE = re.compile(r'^(?:Get|Post|Patch|Put|Delete|Head) "https?://[^"]*": |'
                         r"error connecting to |proxyconnect|dial tcp|no such host|"
                         r"i/o timeout|connection refused|network is unreachable", re.I | re.M)


class SettingError(Exception):
    pass


class Unknown(Exception):
    """GitHub answered with an error: the decision falls to pull request (rule 6)."""


class NotAsked(Unknown):
    """GitHub could not be asked from here: no decision (rule 5). The message names the cause
    and what to do."""


class ModeUnknown(SettingError):
    """A script needs the mode, and landing.py could not decide it (rule 5)."""


def git(path: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", path, *args], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def out(path: str, *args: str) -> str | None:
    r = git(path, *args)
    return r.stdout.strip() if r.returncode == 0 else None


def verified(path: str, ref: str) -> bool:
    return bool(ref) and git(path, "rev-parse", "-q", "--verify",
                             ref + "^{commit}").returncode == 0


def settings_text(path: str) -> str | None:
    """HANDOFF.md as the default branch holds it, or None when there is none."""
    if out(path, "rev-parse", "--show-toplevel") is None:
        raise SettingError(f"{path} is not in a git repository")
    head = out(path, "symbolic-ref", "-q", "refs/remotes/origin/HEAD") or ""
    for ref in (head, "refs/remotes/origin/main", "refs/remotes/origin/master",
                "refs/heads/main", "refs/heads/master"):
        if verified(path, ref):
            return out(path, "show", f"{ref}:HANDOFF.md")
    return None


def cell(text: str | None, name: str, section: re.Pattern = SECTION) -> str | None:
    """The value cell of the row <name> of `## Landing settings` (or of the section <section>
    matches), backticks removed: "" for an empty cell, None without the row. The row's name
    stands bare in Landing settings, and may stand in backticks only in `## Verification`,
    whose skeleton writes it so: a name in backticks in Landing settings is no row."""
    sec = section.search(text or "")
    if not sec:
        return None
    for line in sec.group(1).splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        label = cells[0].replace("`", "").strip() if section is VERIFICATION else cells[0]
        if len(cells) >= 2 and label.lower() == name:
            return cells[1].replace("`", "").strip()
    return None


def row(text: str | None, name: str, section: re.Pattern = SECTION) -> str | None:
    """The value of the row <name>, as cell() reads it, or None when it is missing or empty."""
    return cell(text, name, section) or None


def verification_gate(path: str = ".") -> tuple[str, str]:
    """(mode, how it was read) of the row `verification gate` of `## Verification`: `off`,
    `observe` or `enforce`; `off` when the section or the row is missing, `enforce` for any
    other value, an empty cell included, since a gate that cannot be read fails closed."""
    value = cell(settings_text(path), GATE, VERIFICATION)
    if value is None:
        return "off", f"`{GATE}`: off (no row)"
    if value.lower() in GATE_MODES:
        return value.lower(), f"`{GATE}`: {value.lower()}"
    return "enforce", f"`{GATE}`: unknown value {value!r}, read as enforce"


def landing_setting(path: str = ".") -> str | None:
    """The row `landing branch` when it is set, else None; SettingError when it is no branch
    name. The other scripts call this and keep their own default without the row."""
    value = row(settings_text(path), "landing branch")
    if value and (value.startswith("-") or
                  git(path, "check-ref-format", "--branch", value).returncode != 0):
        raise SettingError(f"`landing branch` in HANDOFF.md is not a branch name: {value!r}")
    return value


def automatic_merge(path: str = ".") -> bool:
    """Whether the row `automatic merge` is `on`; off when it is missing or says anything else."""
    return (row(settings_text(path), AUTO_MERGE) or "").lower() == "on"


def automatic_push(path: str = ".") -> bool:
    """Whether the row `automatic push` is `on`; off when it is missing or says anything else."""
    return (row(settings_text(path), AUTO_PUSH) or "").lower() == "on"


def landing_branch(path: str = ".") -> str:
    """The branch work lands on: the setting, else origin's default branch, else main."""
    value = landing_setting(path)
    if value:
        return value
    head = out(path, "symbolic-ref", "-q", "refs/remotes/origin/HEAD") or ""
    if head.startswith("refs/remotes/origin/"):
        return head[len("refs/remotes/origin/"):]
    for name in ("main", "master"):
        if verified(path, "refs/remotes/origin/" + name) or verified(path, "refs/heads/" + name):
            return name
    return "main"


def landing_ref(path: str = ".", remote: str = "origin") -> str | None:
    """The ref "landed" counts against: <remote>/<landing branch> as last fetched, else the local
    landing branch in a repository without that remote-tracking branch; None when neither is."""
    branch = landing_branch(path)
    for ref in (f"refs/remotes/{remote}/{branch}", f"refs/heads/{branch}"):
        if verified(path, ref):
            return ref
    return None


def unpushed_landings(path: str, ref: str) -> str:
    """The local branch in place of the remote-tracking <ref> (refs/remotes/origin/<branch>) when
    it holds landings not pushed yet (strictly ahead of <ref>) and the repository lands on local
    main; else <ref>. A new worktree and the overlap check then start from what has landed. The
    GitHub calls of decide() run only when the local branch is ahead; ModeUnknown when they
    cannot decide (rule 5), since either base could be wrong."""
    prefix = "refs/remotes/origin/"
    if not ref.startswith(prefix):
        return ref
    local = "refs/heads/" + ref[len(prefix):]
    if not verified(path, local) or out(path, "rev-parse", local) == out(path, "rev-parse", ref) \
            or git(path, "merge-base", "--is-ancestor", ref, local).returncode != 0:
        return ref
    try:
        mode, _, checks = decide(path)
    except SettingError:
        return ref
    if mode == UNKNOWN:
        raise ModeUnknown(f"local {local[len('refs/heads/'):]} holds commits origin lacks, and "
                          f"the landing mode decides whether they are the base: landing mode "
                          f"unknown: {checks[-1]}; then run this outside the sandbox too, or "
                          f"name the base")
    return local if mode == LOCAL else ref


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


def not_asked(stderr: str) -> NotAsked | None:
    """NotAsked when gh's error output says it never got an answer from GitHub, else None."""
    if CONFIG_FAILURE.search(stderr):
        return NotAsked("gh could not run here (its configuration is unreadable, as inside a "
                        f"sandbox): {OUTSIDE}")
    if SIGNED_OUT.search(stderr):
        return NotAsked(f"gh is not signed in: run `gh auth login`, or {SETTING_ADVICE}")
    m = UNREACHABLE.search(stderr)
    if m:
        line = stderr[m.start():].splitlines()[0].strip()[:160]
        return NotAsked(f"GitHub could not be reached from here (no network, or a sandbox's "
                        f"proxy: {line}): {OUTSIDE}")
    return None


def gh_json(gh: list[str], *args: str):
    """(status, JSON) of a gh call; status 200 on success, else the HTTP status gh reports (0
    when it reports none). Raises NotAsked when gh cannot run or GitHub cannot be reached
    (rule 5), Unknown when gh fails otherwise without an HTTP status or answers no JSON."""
    try:
        r = subprocess.run(gh + list(args), stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_S)
    except OSError as e:
        raise NotAsked(f"gh could not run here ({e}): {OUTSIDE}")
    except subprocess.TimeoutExpired:
        raise NotAsked(f"GitHub could not be reached from here (no answer in {TIMEOUT_S} s): "
                       f"{OUTSIDE}")
    try:
        body = json.loads(r.stdout) if r.stdout.strip() else None
    except ValueError:
        body = None
    if r.returncode == 0:
        if body is None:
            raise Unknown(f"gh {' '.join(args[:2])} answered no JSON")
        return 200, body
    m = re.search(r"\(HTTP (\d{3})\)", r.stderr)
    if not m and body is None:
        raise not_asked(r.stderr) or \
            Unknown(f"gh {' '.join(args[:2])}: {r.stderr.strip()[:200] or 'failed'}")
    return (int(m.group(1)) if m else 0), body


def message(body) -> str:
    return str(body.get("message", "")) if isinstance(body, dict) else ""


def server_requires(gh, repo: str, branch: str, checks: list) -> bool:
    """Rule 3. True when GitHub would reject a direct push to the landing branch."""
    status, body = gh_json(gh, "api", f"repos/{repo}/rules/branches/{branch}")
    if status == 200 and isinstance(body, list):
        types = sorted({str(r.get("type")) for r in body if isinstance(r, dict)})
        forbidding = [t for t in types if t in PUSH_RULES or t not in HARMLESS_RULES]
        checks.append(f"rulesets on {branch}: {', '.join(types) or 'none'}"
                      + (f" ({', '.join(forbidding)} forbids a direct push)" if forbidding else ""))
        if forbidding:
            return True
    elif status == 403 and PLAN_LIMIT in message(body).lower():
        checks.append("rulesets: not available on this plan (HTTP 403): no protection possible")
    else:
        raise Unknown(f"rulesets: HTTP {status} {message(body)}".strip())

    status, body = gh_json(gh, "api", f"repos/{repo}/branches/{branch}/protection")
    if status == 200 and isinstance(body, dict):
        reasons = []
        if body.get("required_pull_request_reviews"):
            reasons.append("required reviews")
        checks_cfg = body.get("required_status_checks") or {}
        if checks_cfg.get("contexts") or checks_cfg.get("checks"):
            reasons.append("required status checks")
        if body.get("restrictions"):
            reasons.append("push restrictions")
        if (body.get("lock_branch") or {}).get("enabled"):
            reasons.append("locked branch")
        checks.append(f"branch protection on {branch}: " + (", ".join(reasons) or
                                                            "nothing that forbids a direct push"))
        return bool(reasons)
    if status == 403 and PLAN_LIMIT in message(body).lower():
        checks.append("branch protection: not available on this plan (HTTP 403): "
                      "no protection possible")
        return False
    if status == 404 and "not protected" in message(body).lower():
        checks.append(f"branch protection on {branch}: none")
        return False
    # Without admin rights the protection itself is unreadable; the branch still says whether
    # it is protected, and an unreadable protection counts as requiring.
    status2, body2 = gh_json(gh, "api", f"repos/{repo}/branches/{branch}")
    if status2 == 200 and isinstance(body2, dict):
        protected = bool(body2.get("protected"))
        checks.append(f"branch protection on {branch}: unreadable (HTTP {status}), "
                      + ("branch is protected" if protected else "branch is not protected"))
        return protected
    raise Unknown(f"branch protection: HTTP {status} {message(body)}; "
                  f"branch: HTTP {status2} {message(body2)}".strip())


def team_signal(gh, path: str, repo: str, branch: str, ref: str | None, checks: list) -> bool:
    """Rule 4. True when the repository is worked on by a team."""
    status, info = gh_json(gh, "api", f"repos/{repo}")
    if status != 200 or not isinstance(info, dict):
        raise Unknown(f"repository: HTTP {status} {message(info)}".strip())
    owner = str((info.get("owner") or {}).get("type", ""))
    checks.append(f"owner: {owner or 'unknown'}")
    if owner != "User":
        return True
    if info.get("fork"):
        parent = str(((info.get("parent") or {}).get("full_name")) or "another repository")
        checks.append(f"a fork of {parent}: its work goes upstream through pull requests")
        return True
    can_push = bool((info.get("permissions") or {}).get("push"))
    checks.append(f"your push permission: {'yes' if can_push else 'no'}")
    if not can_push:
        return True

    status, me = gh_json(gh, "api", "user")
    login = me.get("login") if status == 200 and isinstance(me, dict) else None
    if not login:
        raise Unknown(f"signed-in user: HTTP {status} {message(me)}".strip())

    status, people = gh_json(gh, "api", f"repos/{repo}/collaborators?per_page=100")
    if status != 200 or not isinstance(people, list):
        raise Unknown(f"collaborators: HTTP {status} {message(people)}".strip())
    writers = sorted(str(p.get("login")) for p in people
                     if isinstance(p, dict) and (p.get("permissions") or {}).get("push"))
    others = [w for w in writers if w.lower() != str(login).lower()]
    checks.append(f"collaborators with write access: {len(writers)} ({', '.join(writers)})")
    if others:  # whether or not GitHub lists the owner itself
        return True

    if not ref:
        raise Unknown(f"CODEOWNERS: origin/{branch} is not fetched")
    found = [p for p in CODEOWNERS if git(path, "cat-file", "-e", f"{ref}:{p}").returncode == 0]
    checks.append(f"CODEOWNERS on {branch}: {', '.join(found) or 'none'}")
    if found:
        return True
    status, pulls = gh_json(gh, "pr", "list", "-R", repo, "--state", "merged", "--base", branch,
                            "--limit", "50", "--json", "author,mergedAt")
    if status != 200 or not isinstance(pulls, list):
        raise Unknown(f"merged pull requests: HTTP {status} {message(pulls)}".strip())
    since = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=RECENT_DAYS)
    others = set()
    for p in pulls:
        author = (p or {}).get("author") or {}
        who = str(author.get("login") or "")
        merged = str((p or {}).get("mergedAt") or "")
        try:
            when = datetime.datetime.fromisoformat(merged.replace("Z", "+00:00"))
        except ValueError:
            continue
        if when >= since and who and who.lower() != login.lower() and not author.get("is_bot") \
                and not who.startswith("app/") and not who.endswith("[bot]"):
            others.add(who)
    checks.append(f"pull requests merged by others in {RECENT_DAYS} days: "
                  + (", ".join(sorted(others)) or "none"))
    return bool(others)


def decide(path: str = ".") -> tuple[str, str, list]:
    """(mode, landing branch, check lines). Raises SettingError for a usage problem. The mode is
    UNKNOWN when GitHub could not be asked (rule 5); the last check line then names the cause
    and what to do, and a caller that needs the mode refuses with it."""
    text = settings_text(path)
    branch = landing_branch(path)
    checks: list = []
    setting = (row(text, "landing") or "auto").lower()
    checks.append(f"setting `landing`: {setting}" + ("" if row(text, "landing") else " (no row)"))
    if setting not in (PR, LOCAL, "auto"):
        checks.append(f"unknown value {setting!r}: {SAFE_DEFAULT}")
        return PR, branch, checks
    if setting == PR:
        return PR, branch, checks

    url = out(path, "remote", "get-url", "origin")
    if not url and not (out(path, "remote") or "").split():
        checks.append("remote: none, so no server to open a pull request on")
        return LOCAL, branch, checks
    if not url:
        if setting == LOCAL:
            checks.append("remote origin: none (other remotes), server not checked: the setting "
                          "holds")
            return LOCAL, branch, checks
        checks.append(f"remote origin: none, but other remotes: unknown, {SAFE_DEFAULT}")
        return PR, branch, checks
    m = GITHUB_URL.match(url)
    if not m:
        if setting == LOCAL:
            checks.append("remote origin: not on github.com, server not checked: the setting "
                          "holds, and a push the server rejects stops there")
            return LOCAL, branch, checks
        checks.append(f"remote origin: not on github.com: unknown, {SAFE_DEFAULT}")
        return PR, branch, checks
    repo = f"{m.group(1)}/{m.group(2)}"
    checks.append(f"remote origin: github.com/{repo}")
    gh = gh_command()
    try:
        if gh is None:
            raise NotAsked(f"gh is not installed: install it and sign in, or {SETTING_ADVICE}")
        if server_requires(gh, repo, branch, checks):
            if setting == LOCAL:
                checks.append("the server requires pull requests, which overrules the setting")
            return PR, branch, checks
        if setting == LOCAL:
            return LOCAL, branch, checks
        ref = f"refs/remotes/origin/{branch}" if verified(path, f"refs/remotes/origin/{branch}") \
            else None
        if team_signal(gh, path, repo, branch, ref, checks):
            return PR, branch, checks
    except Unknown as e:
        if setting == LOCAL:
            checks.append(f"server not checked ({e}): the setting holds, and a push the server "
                          "rejects stops there")
            return LOCAL, branch, checks
        if isinstance(e, NotAsked):
            checks.append(str(e))
            return UNKNOWN, branch, checks
        checks.append(f"unknown: {e}: {SAFE_DEFAULT}")
        return PR, branch, checks
    return LOCAL, branch, checks


def main(argv: list) -> int:
    path, branch_only, explain, i = ".", False, False, 0
    while i < len(argv):
        if argv[i] == "-C" and i + 1 < len(argv):
            path, i = argv[i + 1], i + 2
            continue
        if argv[i] == "--branch":
            branch_only = True
        elif argv[i] == "--explain":
            explain = True
        elif argv[i] in ("-h", "--help"):
            print(__doc__)
            return 0
        else:
            print(__doc__, file=sys.stderr)
            return 2
        i += 1
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import repo_trust  # beside this file: may git run in another repository (#220)
    repo_trust.apply(path)
    try:
        if branch_only:
            print(landing_branch(path))
            return 0
        mode, branch, checks = decide(path)
    except SettingError as e:
        print(f"landing: error: {e}", file=sys.stderr)
        return 2
    for line in checks if explain else checks[-1:] if mode == UNKNOWN else ():
        print(f"check: {line}")
    if explain:
        print(f"automatic merge: {'on' if automatic_merge(path) else 'off'}")
        print(f"automatic push: {'on' if automatic_push(path) else 'off'}")
        gate, how = verification_gate(path)
        print(f"verification gate: {gate}" + (f" ({how})" if "unknown value" in how else ""))
    print(f"landing branch: {branch}")
    print(f"landing: {mode}")
    return 3 if mode == UNKNOWN else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
