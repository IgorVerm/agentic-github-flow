#!/usr/bin/env python3
"""Push the landing branch without asking in local-main mode, only where the repository switched
that on and every outgoing commit is proven to have landed.

Usage: python3 push_landing.py [--dry-run] [-C <checkout>] [-R <owner>/<repo>]

The push of the landing branch is the user's word (local-main.md §5 of the ship-change skill),
unless the repository switched automatic pushing on: the row `automatic push` with the value `on`
in HANDOFF.md's `## Landing settings`, as origin's default branch holds it; off when it is
missing (landing.py, beside this file, owns the setting). No overlay switches it on. It is for
local-main mode what merge_pr.py is for pull-request mode. The script fetches, then checks,
reading git and `gh` only, and pushes only when all hold; what it cannot read refuses:

  switch    automatic pushing is on. HANDOFF.md is read as origin's default branch holds it,
            fetched now; the default branch is the one GitHub reports (`gh repo view`), and a
            local origin/HEAD that leads landing.py to another branch refuses;
  mode      landing.py decides local main. Under the setting `local main` it lets the setting
            stand when the server cannot be read; here that refuses: the script asks
            server_requires() itself, and an unreadable answer or a rule that forbids a direct
            push refuses;
  ref       the local landing branch holds origin's as fetched now (a fast-forward). A landing
            branch that origin does not have yet is the user's to push. origin pushes to the
            one URL it fetches from;
  landed    every outgoing commit came in through a landing. The reflog of the local landing
            branch gives its moves since it last stood at a commit origin has; each must be a
            fast-forward, and each is one landing. The proof of one is a landing comment
            (landing_comment.py) for exactly the commit the move ended on, on an issue that the
            subject of a commit in that move names as `#n`: the newest comment there for that
            commit, by the signed-in account, never edited, that passes promote_main.py's own
            check (branch, sha, overlap result) and holds one `Verified:` line that parses
            (verified_line.py), whatever the row `verification gate` says, since here it is the
            evidence. A move of merge commits alone (origin's newer commits brought in and landed
            again) names no issue of its own, so its comment is looked for on the issues the
            other outgoing commits name. So a landing with `--no-issue`, a commit on the landing
            branch that no landing comment names, and a reflog that is missing or starts too late
            refuse. What the comment attests it cannot see: that the change landed through
            promote_main.py, or whether it should have had an independent review;
  paths     no outgoing commit changes a path that leaves only on the user's word (push_paths.py
            decides, here and again in the hook), and none changes what merge_pr.py's
            handoff_reasons() guards in HANDOFF.md, the sections that hold the switch among them
            (a merge only when it differs so from every parent). The same two hold for origin's
            commit against the outgoing one, as merge_pr.py judges a pull request: a merge that
            drops what origin gained shows only there, and so does the list of critical systems
            changed beside other work. What goes out removes no check that waits for the user
            (merge_pr.py's removal_reasons());
  hook      the agentic-github-flow pre-push hook is installed where git runs it
            (push_branch.py's hook_reason()); it runs with AGENTIC_GITHUB_FLOW_UNASKED_PUSH=1, so
            the secret and personal-data scans run on every outgoing commit and fail closed.

One landing that is held back holds the whole push: nothing goes out, the refusal names it, and
the user's word then covers the range. Then `git push --no-follow-tags --recurse-submodules=no
origin <the checked commit>:refs/heads/<landing>`: that commit and that ref alone, no force, never
--no-verify. A landing that came in meanwhile stays for the next run. Afterwards `git ls-remote`
must give the pushed commit, or one that holds it (someone pushed on top). A bare `git push`
stays an ask rule in the guards; this script is the one route around it for the landing branch.

The cost grows with what goes out: one `gh issue view` per issue its commits name, at most
MOVES moves. -R must name the same repository as origin (it exists for a checkout whose origin
is not on github.com, as in the tests). AGENTIC_GITHUB_FLOW_GH, a JSON list, replaces the `gh`
command. Exit 0 pushed and verified, or nothing to push (with --dry-run: would push), 1 refused
with every reason printed, nothing pushed (ask the user), 2 usage error or unreadable state
(GitHub gave no answer, or none in time), nothing pushed and nothing judged by it (run it again),
3 pushed, but `git ls-remote` does not show the commit (report it).
"""
from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from landing import (AUTO_PUSH, GITHUB_URL, LOCAL, OUTSIDE, UNKNOWN, NotAsked,  # noqa: E402
                     SettingError, Unknown, automatic_push, decide, gh_command, gh_json,
                     landing_setting, out, row, server_requires, settings_text)
from landing_comment import comment_reason, landed_sha  # noqa: E402
from merge_pr import (excluded, handoff_reasons, name_status, removal_reasons,  # noqa: E402
                      removed_checks, version_only)
from push_branch import default_branch, git, hook_reason  # noqa: E402
from push_paths import held  # noqa: E402
from verified_line import parse as parse_verified  # noqa: E402
import repo_trust  # noqa: E402  (may git run in another repository, #220)

MOVES = 500  # moves of the landing branch read from its reflog
NUMBER = re.compile(r"#(\d+)\b")


def ancestor(path: str, old: str, new: str) -> bool:
    return git(path, "merge-base", "--is-ancestor", old, new).returncode == 0


def cause(e) -> str:
    """Why GitHub gave no answer, without landing.py's advice, which is for landing.py."""
    return str(e).replace(f": {OUTSIDE}", "")


def moves(path: str, landing: str, tip: str, remote_tip: str) -> tuple:
    """([(before, after)] oldest first, None): the moves of the local landing branch since it
    last stood at a commit of origin's; or ([], why they cannot be told)."""
    r = git(path, "log", "-g", "--no-show-signature", f"--max-count={MOVES + 1}",
            "--format=%H", f"refs/heads/{landing}", "--")
    stood = r.stdout.split() if r.returncode == 0 else []
    if tip in stood and ancestor(path, tip, stood[0]):
        stood = stood[stood.index(tip):]  # what landed since this run read <tip> waits
    else:
        return [], f"the reflog of {landing} cannot be read, so its landings cannot be told"
    found = []
    for after, before in zip(stood, stood[1:] + [""]):
        if ancestor(path, after, remote_tip):
            return found[::-1], None
        if not before:
            break
        if before == after:
            continue
        if not ancestor(path, before, after):
            return [], (f"{landing} moved from {before[:10]} to {after[:10]}, which is no "
                        "fast-forward")
        found.append((before, after))
    return [], (f"the reflog of {landing} does not reach back to a commit origin has, so its "
                "landings cannot be told")


def proof(path: str, command: list, repo: str, landing: str, before: str, after: str,
          remote_tip: str, read: dict) -> tuple:
    """(the issue whose landing comment proves the move <before> to <after>, None), or (None,
    why there is no proof). <read> keeps each issue's comments, or why it was not read.
    Raises NotAsked when GitHub gave no answer, which says nothing about the comment."""
    def named(*commits: str) -> list:
        r = git(path, "log", "--no-show-signature", "--format=%s", *commits)
        return list(dict.fromkeys(NUMBER.findall(r.stdout))) if r.returncode == 0 else []

    move = (after, "--not", before, remote_tip)
    numbers = named(*move)
    own_work = git(path, "rev-list", "--no-merges", "--max-count=1", *move)
    if not numbers and own_work.returncode == 0 and not own_work.stdout.strip():
        numbers = named(after, "--not", remote_tip)
    if not numbers:
        return None, "no subject of its commits names an issue as `#n`"
    why = []
    for n in numbers:
        if n not in read:
            try:
                status, data = gh_json(command, "issue", "view", n, "-R", repo, "--json",
                                       "comments")
                comments = data.get("comments") if status == 200 and isinstance(data, dict) \
                    else None
                read[n] = comments if isinstance(comments, list) else f"HTTP {status}"
            except NotAsked as e:
                raise NotAsked(f"the comments of #{n} could not be read ({cause(e)}), which says "
                               "nothing about its landing comment")
            except Unknown as e:
                read[n] = str(e)
        if isinstance(read[n], str):
            why.append(f"#{n} cannot be read: {read[n]}")
            continue
        own = [c for c in read[n] if isinstance(c, dict) and c.get("viewerDidAuthor") is True
               and after.startswith(landed_sha(str(c.get("body") or "")) or "-")]
        if not own:
            why.append(f"#{n} has no landing comment for it")
            continue
        newest = max(own, key=lambda c: str(c.get("createdAt") or ""))
        body = str(newest.get("body") or "")
        reason = comment_reason(body, landing, after)
        if not reason and newest.get("includesCreatedEdit") is not False:
            reason = "the landing comment was edited after it was posted"
        if not reason:
            try:
                parse_verified(body)
            except ValueError as e:
                reason = f"the landing comment: {e}"
        if not reason:
            return n, None
        why.append(f"#{n}: {reason}")
    return None, "; ".join(why)


def handoff_held(path: str, tip: str, remote_tip: str) -> list:
    """The reasons an outgoing commit's change of HANDOFF.md leaves only on the user's word; a
    merge counts only when it has such a reason against every parent."""
    r = git(path, "-c", "log.follow=false", "log", "--no-show-signature", "--full-history",
            "--format=%H %P", tip, "--not", remote_tip, "--", ":(top,icase)HANDOFF.md")
    if r.returncode != 0:
        raise RuntimeError("cannot list the commits that change HANDOFF.md")
    empty = git(path, "hash-object", "-t", "tree", os.devnull).stdout.strip()
    found = []
    for line in r.stdout.splitlines():
        commit, *parents = line.split()
        against = []
        for parent in parents or [empty]:
            listed = name_status(path, parent, commit)
            if listed is None:
                raise RuntimeError(f"cannot list the paths of {commit[:10]}")
            names = sorted({p for p in listed[0] if p.casefold() == "handoff.md"})
            against.append([why for name in names
                            for why in handoff_reasons(path, parent, commit, name, listed[0])])
        if all(against):
            found += [f"{commit[:10]}: {why}" for why in against[0]]
    return found


def path_reasons(path: str, top: str, landing: str, tip: str, remote_tip: str) -> list:
    """The reasons what goes out waits for the user because of what it changes."""
    reasons = []
    try:
        outgoing = git(path, "rev-list", tip, "--not", remote_tip)
        if outgoing.returncode != 0:
            raise RuntimeError("cannot list the outgoing commits")
        listed = name_status(path, remote_tip, tip)
        if listed is None:
            raise RuntimeError("cannot list the changed paths")
        text = settings_text(path)
        extra = [p for p in re.split(r"[,\s]+", row(text, "merge on the user's word") or "") if p]
        found = held(top, outgoing.stdout.split())
        by_commit = {p for p, _ in found}
        # against origin's commit too: a merge that drops what origin gained shows only there
        whole = sorted({p for p in listed[0] if p not in by_commit and excluded(p, extra)
                        and not version_only(path, remote_tip, tip, p)})
        if found or whole:
            reasons.append("paths that leave only on the user's word: " + ", ".join(
                (sorted({f"{p} ({c})" for p, c in found})
                 + [f"{p} (differs from origin's)" for p in whole])[:8]))
        by_commit = handoff_held(path, tip, remote_tip)
        reasons += by_commit
        for name in sorted({p for p in listed[0] if p.casefold() == "handoff.md"}):
            reasons += [f"against origin's commit: {why}"
                        for why in handoff_reasons(path, remote_tip, tip, name, listed[0])
                        if not any(r.endswith(why) for r in by_commit)]
        reasons += removal_reasons(path, f"refs/remotes/origin/{landing}", text,
                                   removed_checks(path, remote_tip, tip, listed[1], text))
    except (RuntimeError, SettingError, OSError) as e:
        reasons.append(f"the check of the changed paths could not run: {e}")
    return reasons


def main(argv: list) -> int:
    try:
        sys.stdout.reconfigure(errors="replace")
        sys.stderr.reconfigure(errors="replace")
    except AttributeError:
        pass
    dry, path, repo, i = False, ".", None, 0
    while i < len(argv):
        a = argv[i]
        if a in ("-C", "-R") and i + 1 < len(argv) and not argv[i + 1].startswith("-"):
            if a == "-R":
                repo = argv[i + 1]
            else:
                path = argv[i + 1]
            i += 2
            continue
        if a == "--dry-run":
            dry = True
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
        else:
            print(__doc__, file=sys.stderr)
            return 2
        i += 1
    repo_trust.apply(path, push=True)

    def unreadable(why: str) -> int:
        print(f"push_landing: {why}; nothing pushed", file=sys.stderr)
        return 2

    top = git(path, "rev-parse", "--show-toplevel").stdout.strip()
    path = top or path  # a subfolder would narrow what some git commands list
    url = git(path, "remote", "get-url", "origin").stdout.strip()
    command = gh_command()
    m = GITHUB_URL.match(url)
    origin_repo = f"{m.group(1)}/{m.group(2)}" if m else None
    if repo and origin_repo and repo.lower() != origin_repo.lower():
        return unreadable(f"-R {repo} is not origin's repository {origin_repo}")
    repo = repo or origin_repo
    if not top or command is None or not repo:
        return unreadable("needs a git checkout, gh, and an origin on github.com or "
                          "-R <owner>/<repo>")
    default = default_branch(command, repo)
    if not default:
        return unreadable(f"cannot read {repo}'s default branch from GitHub")
    fetched = git(path, "fetch", "--quiet", "origin")
    if fetched.returncode == 0:  # whatever remote.origin.fetch says
        fetched = git(path, "fetch", "--quiet", "origin",
                      f"+refs/heads/{default}:refs/remotes/origin/{default}")
    if fetched.returncode != 0:
        return unreadable(f"cannot fetch origin: {fetched.stderr.strip()[:200]}")
    try:
        mode, landing, checks = decide(path)
        named = landing_setting(path)
        text, switched = settings_text(path), automatic_push(path)
    except SettingError as e:
        return unreadable(str(e))
    if text != out(path, "show", f"refs/remotes/origin/{default}:HANDOFF.md") or \
            (not named and landing != default):
        return unreadable(f"the settings here are not read from {default}, the default branch on "
                          "GitHub: refs/remotes/origin/HEAD is stale (the user sets it with "
                          "`git remote set-head origin -a`)")
    if landing != default:
        fetched = git(path, "fetch", "--quiet", "origin",
                      f"+refs/heads/{landing}:refs/remotes/origin/{landing}")
        if fetched.returncode != 0:
            return unreadable(f"cannot fetch origin's {landing}: {fetched.stderr.strip()[:200]}")
    commit = "^{commit}"
    tip = git(path, "rev-parse", "-q", "--verify", f"refs/heads/{landing}{commit}").stdout.strip()
    remote_tip = git(path, "rev-parse", "-q", "--verify",
                     f"refs/remotes/origin/{landing}{commit}").stdout.strip()
    if not tip or not remote_tip:
        return unreadable(f"no {landing} {'here' if not tip else 'on origin'}")
    print(f"push_landing: {landing} {remote_tip[:10]} -> {tip[:10]} to {repo}, mode {mode}, "
          f"{AUTO_PUSH} {'on' if switched else 'off'}")

    reasons, unread = [], []
    if not switched:
        reasons.append("automatic pushing is off in this repository: the user switches it on "
                       f"with the row `{AUTO_PUSH}` | `on` in HANDOFF.md §Landing settings")
    if mode == UNKNOWN:
        unread.append(f"landing mode unknown: {cause(checks[-1])}")
    elif mode != LOCAL:
        reasons.append(f"the repository lands through a {mode} ({checks[-1]}), not on local main")
    else:
        try:
            if server_requires(command, repo, landing, checks):
                reasons.append(f"GitHub forbids a direct push to {landing} ({checks[-1]})")
        except NotAsked as e:
            unread.append(f"cannot read whether GitHub allows a direct push to {landing}: "
                          f"{cause(e)}")
        except Unknown as e:
            reasons.append(f"cannot read whether GitHub allows a direct push to {landing}: {e}")
    targets = git(path, "remote", "get-url", "--push", "--all", "origin").stdout.splitlines()
    if targets != [url]:
        reasons.append("origin pushes elsewhere than it fetches from (pushurl)")
    why = hook_reason(path, top)
    if why:
        reasons.append(why)

    landed = []
    if not ancestor(path, remote_tip, tip):
        reasons.append(f"origin/{landing} has commits the local {landing} lacks: bring them in "
                       "through a task branch, never force")
    elif tip != remote_tip:
        steps, why = moves(path, landing, tip, remote_tip)
        if why:
            reasons.append(why)
        read: dict = {}
        for before, after in steps:
            try:
                issue, why = proof(path, command, repo, landing, before, after, remote_tip, read)
            except NotAsked as e:
                unread.append(str(e))
                break
            if why:
                reasons.append(f"the landing of {after[:10]} is not proven: {why}")
            else:
                landed.append(f"{after[:10]} (#{issue})")
        reasons += path_reasons(path, top, landing, tip, remote_tip)
    if landed:
        print(f"push_landing: proven landings: {', '.join(landed)}")
    if reasons:
        for reason in reasons + unread:
            print(f"push_landing: REFUSED: {reason}")
        return 1
    if unread:
        return unreadable("; ".join(unread) + ": run push_landing.py again, outside the sandbox")
    if tip == remote_tip:
        print(f"push_landing: origin has {landing} at {tip[:10]}; nothing to push")
        return 0
    if dry:
        print(f"push_landing: would push {landing} at {tip[:10]}")
        return 0
    env = dict(repo_trust.push_env(), AGENTIC_GITHUB_FLOW_UNASKED_PUSH="1")
    pushed = git(path, "push", "--no-follow-tags", "--recurse-submodules=no", "origin",
                 f"{tip}:refs/heads/{landing}", env=env)
    if pushed.returncode != 0:
        print("push_landing: REFUSED by the push (ask the user):")
        print("\n".join("  " + line for line in (pushed.stderr or pushed.stdout).strip()
                        .splitlines()[:30]))
        return 1
    seen = git(path, "ls-remote", "origin", f"refs/heads/{landing}").stdout.split()
    if seen and seen[0] != tip:  # someone pushed on top since: fetch that, to compare
        git(path, "fetch", "--quiet", "origin",
            f"+refs/heads/{landing}:refs/remotes/origin/{landing}")
    if not seen or not (seen[0] == tip or ancestor(path, tip, seen[0])):
        print(f"push_landing: pushed {tip[:10]}, but origin's {landing} reads "
              f"{seen[0][:10] if seen else 'nothing'}: report it")
        return 3
    print(f"push_landing: pushed {landing} at {tip[:10]}, verified on origin; next: the "
          "cleanup-merged skill")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
