#!/usr/bin/env python3
"""Land a checked candidate on the primary checkout's landing branch, guarded (local-main mode).

Usage: python3 promote_main.py [-C <path>] [--no-fetch] [--remote <name>] [--body-file <file>]
                              [--issue <n>]... [--no-issue <reason>] [-R <owner>/<repo>]
                              [--dry-run] [--post-only] <candidate>

The ship-change skill runs it in local-main mode ([local-main.md](../skills/ship-change/local-main.md)).
Run it from any checkout of the repository, the primary or a linked worktree, or name one with
-C <path>. The candidate is resolved there; then it finds the primary checkout (the worktree of
`git rev-parse --git-common-dir`, which must be on the landing branch) and runs every step there.
The landing branch and the mode come from landing.py: the row `landing branch` of HANDOFF.md's
`## Landing settings`, else origin's default branch; "main" below means that branch. It stops at
the first check that fails, changing nothing:

  0. landing.py decides local main for this repository; in pull-request mode it refuses, because
     the work lands through a pull request, and when landing.py cannot decide (GitHub cannot be
     asked from here, as inside the sandbox) it refuses with landing.py's reason. Then the
     verification gate: the row `verification gate` of HANDOFF.md's `## Verification` as the
     default branch holds it (landing.py's verification_gate(); off when missing), read with
     merge_pr.py's gate_reason(), as push_branch.py reads it. --body-file is the landing
     comment's body (read as UTF-8 before anything else, relative to the calling directory),
     which this script posts on each --issue once it landed; with the gate on it must hold one
     `Verified:` line that parses, and no `Check open:` line that does not (verified_line.py
     owns both formats). `off` does not read it; `observe` prints `OBSERVED, not refused` and
     lands; `enforce` refuses a body that fails this, and a landing without --body-file.
     Then the landing comment (#231). With --issue <n> (repeatable; it needs --body-file) the
     body's first line opens `🤖 <model> (<role>): Landed on local <landing branch>
     at <sha>`, as verify_report.py reads it (its LANDED and LANDED_AT), <sha> a prefix of the
     candidate, and the body holds an overlap result (`overlap: <result>`); any role may land.
     Each issue, open or closed, is read with `gh issue view` in -R <owner>/<repo>, else in the
     remote's repository on github.com: a gh that is missing, cannot run (the sandbox), is
     signed out or cannot reach GitHub refuses here, before anything changed, never after the
     landing. An issue that already has a comment of the signed-in account (gh's
     viewerDidAuthor) opening with this landing's line for the candidate is not posted again.
     --no-issue "<reason>" lands a change without an issue and prints the reason. Without
     either, the gate decides: `enforce` refuses, `observe` prints `OBSERVED, not refused` and
     lands, `off` says that no comment is posted and lands.
  1. HEAD is the branch main, no git operation is in progress, the index matches HEAD, and no
     index entry hides local edits (assume-unchanged, skip-worktree, sparse checkout).
  2. main is an ancestor of the candidate (a fast-forward), and the remote's main, fetched now,
     is in the candidate too (a repository without that remote has none to include; --no-fetch
     skips it only when fetching failed and the user made the exception).
  3. Every local modification, deletion, untracked and ignored path of the primary checkout is
     inventoried and compared with the FULL main-to-candidate tree diff, both sides of every
     rename and every directory prefix in both directions included, case-folded where
     core.ignorecase is on. Any overlap stops the landing: nothing is stashed, moved or deleted.
  4. The preserved paths' type, mode and content hash are recorded (contents are never printed;
     an ignored directory by its presence only). The hooks this merge runs are listed.
  5. `git merge --ff-only --no-autostash --no-overwrite-ignore <candidate>`; a refusal stops.
  6. HEAD equals the candidate, the index matches it, every preserved path is unchanged and no
     new local path appeared.
  7. With --issue: `gh issue comment <n> --body-file -` with the body checked in step 0, on each
     issue that does not have it yet. Also when the landing branch already is the candidate.

--dry-run runs steps 0 to 4, then prints what it would land and post, and changes nothing.
--post-only runs step 0 and, when the local landing branch holds the candidate, step 7 alone.

It does not replace the route's review, checks and evidence or reading the listed hooks: those
stay the agent's job. It needs no lock or claim: it is the compare-and-swap of the landing (of
two fast-forwards at once git lets one through), so a refusal because main moved means: merge
main into the candidate and run it again. gh's `issue view` lists at most 100 comments (not
measured), so an older landing comment beyond them is not seen. Exit 0 landed (or nothing to
do) and every comment posted, 1 refused or failed (the reason is printed; nothing is posted), 2
usage, 3 landed but a comment not posted: it prints the --post-only command that posts it.
"""
from __future__ import annotations

import hashlib
import os
import re
import shlex
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from landing import (LOCAL, UNKNOWN, GITHUB_URL, OUTSIDE, SETTING_ADVICE, NotAsked,  # noqa: E402
                     SettingError, Unknown, decide, gh_command, gh_json, message)
from merge_pr import gate_reason  # noqa: E402  (the gate as push_branch.py and merge_pr.py read it)
from verify_report import LANDED, LANDED_AT  # noqa: E402  (the reader of the landing comment)

# the landing comment's overlap result: `; overlap: <result>` in its first line (local-main.md
# §1), or a line `Overlap check: <result>` as a pull request body has it; a result,
# not an empty label or the template's `<result>`
OVERLAP_RESULT = re.compile(r"\boverlap(?: check)?[ \t]*:[ \t]*[^\s;<]", re.I)
GH_TIMEOUT_S = 120


def git(*args: str, check: bool = True) -> str:
    r = subprocess.run(["git", *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise SystemExit(f"promote: git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout


def refuse(msg: str) -> None:
    print(f"promote: REFUSED: {msg}", file=sys.stderr)
    raise SystemExit(1)


def z(out: str) -> list[str]:
    return [p for p in out.split("\0") if p]


def state_of(path: str) -> str:
    """Type, mode and content hash of a path, without its contents."""
    if os.path.islink(path):
        return "link:" + os.readlink(path)
    if not os.path.lexists(path):
        return "absent"
    if os.path.isdir(path):
        return "dir"
    st = os.stat(path)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return f"file:{oct(st.st_mode & 0o777)}:{h.hexdigest()}"


def local_paths() -> set[str]:
    """Local modifications/deletions against HEAD, untracked paths and ignored paths."""
    s = set(z(git("diff", "--name-only", "-z", "HEAD")))
    s |= set(z(git("ls-files", "-z", "--others", "--exclude-standard")))
    s |= set(z(git("ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory")))
    return s


def first_line(body: str) -> str:
    stripped = body.lstrip()
    return stripped.splitlines()[0] if stripped else ""


def landed_sha(body: str) -> str | None:
    """The sha the first line of a landing comment names, or None when it does not open as
    one (verify_report.py's LANDED and LANDED_AT, on the first line alone)."""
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
    m = LANDED_AT.search(line)
    if not m:
        return f"the landing comment's first line names no `at <sha>`: {form}"
    branch = m.group(0)[len("Landed on local "):].split(" at ")[0].strip("`")
    if branch != lb:
        return f"the landing comment names the branch {branch}, not the landing branch {lb}"
    if not cand.startswith(m.group(1)):
        return f"the landing comment names {m.group(1)}, which is not the candidate {cand[:10]}"
    if not OVERLAP_RESULT.search(body):
        return ("the landing comment has no overlap result (`overlap: <result>`, "
                "local-main.md \N{SECTION SIGN}1)")
    return None


def gh_said(e: Exception) -> str:
    """landing.py's words for a gh that did not answer, without its advice on the setting."""
    text = str(e)
    for advice in (OUTSIDE, SETTING_ADVICE):
        text = text.replace(": " + advice, "").replace(", or " + advice, "")
    return text


def read_issues(command: list, repo: str, issues: list, cand: str) -> dict:
    """{issue: True when it already holds this landing comment}; refuses when one is unreadable."""
    already = {}
    for n in issues:
        try:
            status, data = gh_json(command, "issue", "view", n, "-R", repo, "--json",
                                   "number,state,comments")
        except NotAsked as e:
            refuse(f"cannot read issue #{n} in {repo}: {gh_said(e)}. Nothing landed: run "
                   "promote_main.py again once gh can reach GitHub (inside the sandbox: as a call "
                   "of its own, which runs outside the sandbox)")
        except Unknown as e:
            refuse(f"cannot read issue #{n} in {repo}: {gh_said(e)}")
        if status != 200 or not isinstance(data, dict):
            refuse(f"cannot read issue #{n} in {repo}: HTTP {status}: {message(data)}")
        already[n] = any(isinstance(c, dict) and c.get("viewerDidAuthor") is True
                         and cand.startswith(landed_sha(str(c.get("body") or "")) or "-")
                         for c in data.get("comments") or [])
        print(f"promote: issue #{n} ({str(data.get('state') or '?').lower()}) is readable; "
              + ("it already has this landing comment" if already[n]
                 else "the landing comment goes there once landed"))
    return already


def post(command: list, repo: str, already: dict, body: str, rerun: list, cand: str) -> int:
    """Step 7: post the landing comment where it is not yet; 3 when one was not posted, with
    <rerun>, the --post-only command, completed by the issues not posted and <cand>."""
    failed = []
    for n, done in already.items():
        if done:
            print(f"promote: #{n} already has this landing comment; not posted again")
            continue
        try:  # the body as bytes: a text pipe would turn its line ends into CRLF on Windows
            r = subprocess.run(command + ["issue", "comment", n, "-R", repo, "--body-file", "-"],
                               input=body.encode("utf-8"), capture_output=True,
                               timeout=GH_TIMEOUT_S)
            out = r.stdout.decode("utf-8", "replace").strip()
            ok, said = r.returncode == 0, (r.stderr.decode("utf-8", "replace").strip() or out)[:200]
        except (OSError, subprocess.TimeoutExpired) as e:
            ok, said, out = False, str(e), ""
        if ok:
            print(f"promote: posted the landing comment on #{n}: {out}")
        else:
            failed.append(n)
            print(f"promote: landed, comment not posted on #{n}: {said or 'gh failed'}",
                  file=sys.stderr)
    if not failed:
        return 0
    print("promote: the landing stands. Post the comment with this command (a call of its own; "
          "it skips an issue that already has it; when it fails again, stop and report gh's "
          "error above):\n  "
          + shlex.join(rerun + [a for n in failed for a in ("--issue", n)] + [cand]),
          file=sys.stderr)
    return 3


def ancestors(p: str) -> set[str]:
    segs = p.split("/")
    return {"/".join(segs[:k]) for k in range(1, len(segs))}


def main(argv: list[str]) -> int:
    # keep progress and refusals in order; a console that cannot encode a character (cp1252 on
    # Windows without UTF-8 mode) gets `?`, not a traceback
    sys.stdout.reconfigure(line_buffering=True, errors="replace")
    sys.stderr.reconfigure(errors="replace")
    fetch, remote, where, body_file, rest = True, "origin", ".", None, []
    issues, no_issue, repo, dry_run, post_only = [], None, None, False, False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--no-fetch":
            fetch = False
        elif a == "--remote":
            i += 1
            remote = argv[i] if i < len(argv) else ""
        elif a == "-C":
            i += 1
            where = argv[i] if i < len(argv) else ""
        elif a == "--body-file":
            i += 1
            body_file = argv[i] if i < len(argv) else ""
        elif a == "--issue":
            i += 1
            issues.append(argv[i] if i < len(argv) else "")
        elif a == "--no-issue":
            i += 1
            no_issue = argv[i] if i < len(argv) else ""
        elif a == "-R":
            i += 1
            repo = argv[i] if i < len(argv) else ""
        elif a == "--dry-run":
            dry_run = True
        elif a == "--post-only":
            post_only = True
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
        else:
            rest.append(a)
        i += 1
    if len(rest) != 1 or not remote or not where or body_file == "" or repo == "":
        print(__doc__, file=sys.stderr)
        return 2
    wrong = next((f"--issue takes an issue number, not {n!r}" for n in issues
                  if not re.fullmatch(r"[0-9]+", n)), None)
    if not wrong and issues and no_issue is not None:
        wrong = "--issue and --no-issue exclude each other"
    elif not wrong and no_issue is not None and not no_issue.strip():
        wrong = "--no-issue needs a reason"
    elif not wrong and issues and body_file is None:
        wrong = "--issue needs --body-file, the landing comment it posts"
    elif not wrong and post_only and not issues:
        wrong = "--post-only needs --issue"
    if wrong:
        print(f"promote: usage: {wrong}", file=sys.stderr)
        return 2
    issues = list(dict.fromkeys(str(int(n)) for n in issues))
    body = None
    if body_file is not None:  # read before -C moves the working directory
        try:
            with open(body_file, encoding="utf-8") as f:
                body = f.read()
        except (OSError, UnicodeDecodeError) as e:
            print(f"promote: cannot read --body-file {body_file} as UTF-8: {e}", file=sys.stderr)
            return 2
        body_file = os.path.abspath(body_file)

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import repo_trust  # beside this file: may git run in another repository (#220)
    repo_trust.apply(where)
    try:
        caller = os.getcwd()  # whose repository is the own one, after the chdir below too
    except OSError:  # a deleted folder: no repository is the own one
        caller = os.path.abspath(os.sep)
    try:
        os.chdir(where)
    except OSError as e:
        refuse(f"cannot enter {where}: {e.strerror}")
    # The candidate is resolved in the calling checkout (HEAD there is the caller's HEAD).
    cand = git("rev-parse", "--verify", rest[0] + "^{commit}").strip()
    # The primary checkout is the worktree that owns the common git directory: the calling
    # checkout itself when its git directory is the common one (also a --separate-git-dir
    # checkout, whose git directory lies elsewhere), otherwise the common directory's parent.
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    own = git("rev-parse", "--path-format=absolute", "--git-dir").strip()
    top = git("rev-parse", "--show-toplevel", check=False).strip()
    if os.path.realpath(own) == os.path.realpath(common) and top:
        primary = top
    else:
        primary = os.path.dirname(common)
        if os.path.basename(common) != ".git" or not os.path.isdir(primary):
            refuse(f"cannot locate the primary checkout from the common git directory {common}")
    untrusted = repo_trust.worktree_problem(primary, os.curdir, start=caller)
    if untrusted:
        refuse(f"{primary}: {untrusted}")
    os.chdir(primary)
    if (os.path.realpath(git("rev-parse", "--show-toplevel").strip()) != os.path.realpath(primary)
            or os.path.realpath(git("rev-parse", "--path-format=absolute", "--git-common-dir").strip())
            != os.path.realpath(common)):
        refuse(f"{primary} is not the primary checkout of {common}")
    try:
        mode, lb, checks = decide(primary)
    except SettingError as e:
        refuse(str(e))
    print(f"promote: primary checkout {primary}")
    if mode == UNKNOWN:
        refuse(f"landing mode unknown: {checks[-1]}; then run promote_main.py outside the "
               "sandbox too")
    if mode != LOCAL:
        refuse("this repository lands through pull requests (landing.py: "
               + "; ".join(checks[-2:]) + "): use ship-change's pull-request steps")
    print(f"promote: landing mode local main ({checks[-1]})")
    gate, observed = gate_reason(primary, body)
    print(f"promote: verification gate {gate}")
    if observed and gate == "enforce":
        refuse(observed + ("" if body_file else ": pass the landing comment's body with --body-file"))
    if observed:
        print(f"promote: OBSERVED, not refused: {observed}")

    # 0. the landing comment (#231): checked and its issues read before anything changes.
    already, command = {}, []
    if issues:
        why = comment_reason(body, lb, cand)
        if why:
            refuse(why)
        url = git("remote", "get-url", remote, check=False).strip()
        m = GITHUB_URL.match(url)
        remote_repo = f"{m.group(1)}/{m.group(2)}" if m else None
        if repo and remote_repo and repo.lower() != remote_repo.lower():
            refuse(f"-R {repo} is not the repository of {remote}, {remote_repo}")
        repo = repo or remote_repo
        if not repo:
            refuse(f"the issues' repository is unknown: {remote} is not on github.com; name it "
                   "with -R <owner>/<repo>")
        command = gh_command() or []
        if not command:
            refuse("posting the landing comment needs gh, which is not found here")
        already = read_issues(command, repo, issues, cand)
    elif no_issue is not None:
        print(f"promote: no issue: {no_issue.strip()}; no landing comment is posted")
    else:
        missing = ("no --issue: no landing comment is posted (name its issue with --issue <n>, "
                   'or a change without one with --no-issue "<reason>")')
        if gate == "enforce":
            refuse(f"the verification gate (enforce): {missing}")
        print(f"promote: {'OBSERVED, not refused: ' if gate != 'off' else ''}{missing}")
    rerun = ["python3", os.path.abspath(__file__), "-C", primary, "--post-only", "-R", repo or "",
             "--body-file", body_file or ""] + (["--remote", remote] if remote != "origin" else [])
    if post_only:
        if subprocess.run(["git", "merge-base", "--is-ancestor", cand,
                           f"refs/heads/{lb}"]).returncode != 0:
            refuse(f"{cand[:10]} has not landed on {lb}: --post-only posts only the comment of "
                   "a landed candidate")
        print(f"promote: {cand[:10]} is on {lb}")
        if dry_run:
            return would_post(already)
        return post(command, repo, already, body, rerun, cand)

    # 1. the landing branch checked out, nothing in progress, index == HEAD, nothing hidden.
    if git("symbolic-ref", "-q", "HEAD", check=False).strip() != f"refs/heads/{lb}":
        refuse(f"the primary checkout {primary} is not on {lb}")
    gitdir = git("rev-parse", "--git-dir").strip()
    for op in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "REBASE_HEAD", "rebase-merge",
               "rebase-apply", "BISECT_LOG"):
        if os.path.exists(os.path.join(gitdir, op)):
            refuse(f"a git operation is in progress ({op})")
    if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode != 0:
        refuse(f"the index has staged changes: it must match {lb}")
    if git("ls-files", "-u"):
        refuse("the index has unresolved entries")
    hidden = [l[2:] for l in git("ls-files", "-v").splitlines() if l[:1].islower() or l[:1] == "S"]
    if hidden:
        refuse(f"{len(hidden)} index entries hide local edits (assume-unchanged/skip-worktree), e.g. {hidden[0]}")
    if git("config", "--bool", "core.sparseCheckout", check=False).strip() == "true":
        refuse("sparse checkout is on: the inventory cannot be trusted")
    base = git("rev-parse", "HEAD").strip()

    # 2. fast-forward, and the remote's landing branch is in the candidate.
    if subprocess.run(["git", "merge-base", "--is-ancestor", base, cand]).returncode != 0:
        refuse(f"{lb} {base[:10]} is not an ancestor of {cand[:10]}: merge {lb} into the candidate first")
    if fetch and remote not in git("remote").split():
        print(f"promote: no remote '{remote}': nothing to fetch, no remote commit to include")
        fetch = False
    elif fetch:
        if subprocess.run(["git", "fetch", "-q", remote]).returncode != 0:
            refuse(f"fetching {remote} failed: promotion waits for a fresh check (or --no-fetch on the user's exception)")
        r = git("rev-parse", "-q", "--verify", f"refs/remotes/{remote}/{lb}", check=False).strip()
        if not r:
            if git("ls-remote", "--heads", remote, f"refs/heads/{lb}").strip():
                refuse(f"{remote} has a {lb}, but the fetch did not update refs/remotes/{remote}/{lb}: "
                       "fetch it and retry")
            print(f"promote: {remote} has no {lb} branch; no remote commit to include")
        elif subprocess.run(["git", "merge-base", "--is-ancestor", r, cand]).returncode != 0:
            refuse(f"{remote}/{lb} {r[:10]} is not in the candidate: merge it into the candidate first")
        else:
            print(f"promote: {remote}/{lb} {r[:10]} is in the candidate")
    else:
        print("promote: remote not checked (--no-fetch)")
    if base == cand:
        print(f"promote: {lb} is already {cand[:10]}; nothing to land")
        if dry_run:
            return would_post(already)
        return post(command, repo, already, body, rerun, cand)

    # 3. inventory of preserved paths against the full tree diff.
    changed = set()
    parts = z(git("diff", "--name-status", "-z", "--find-renames", base, cand))
    j = 0
    while j < len(parts):
        status = parts[j]; j += 1
        n = 2 if status[:1] in ("R", "C") else 1
        changed.update(parts[j:j + n]); j += n
    # On a case-insensitive file system Foo.txt and foo.txt are one path.
    icase = git("config", "--bool", "core.ignorecase", check=False).strip() == "true"
    fold = (lambda s: s.casefold()) if icase else (lambda s: s)
    changed_f = {fold(c) for c in changed}
    prefixes_f = set().union(*(ancestors(c) for c in changed_f)) if changed_f else set()
    preserved = local_paths()
    overlap = []
    for p in sorted(preserved):
        q = fold(p.rstrip("/"))
        # the path itself changes, a changed path lies below it, or a changed path is a
        # file/directory where one of its parent directories stands.
        if q in changed_f or q in prefixes_f or ancestors(q) & changed_f:
            overlap.append(p.rstrip("/"))
    if overlap:
        refuse(f"{len(overlap)} local path(s) overlap the change, e.g. {overlap[:5]}: nothing is moved for you")

    # 4. record the preserved paths (ignored directories by their presence only).
    before = {p: state_of(p.rstrip("/")) for p in preserved}
    print(f"promote: {lb} {base[:10]} -> {cand[:10]}, {len(changed)} paths change, "
          f"{len(preserved)} local paths preserved, no overlap")
    hooks_dir = git("rev-parse", "--git-path", "hooks").strip()
    hooks = [h for h in ("reference-transaction", "post-index-change", "post-merge")
             if os.access(os.path.join(hooks_dir, h), os.X_OK)]
    if repo_trust.hooks_off():
        print("promote: the hooks of this other repository are not run (#220)")
    if hooks:
        print(f"promote: hooks that run on this merge: {', '.join(hooks)} (in {hooks_dir}); "
              "they are not disabled, step 6 checks their effect on preserved paths")
    if dry_run:
        print(f"promote: dry run: would fast-forward {lb} {base[:10]} -> {cand[:10]}; "
              "nothing landed")
        return would_post(already)

    # 5. the fast-forward itself.
    r = subprocess.run(["git", "merge", "--ff-only", "--no-autostash", "--no-overwrite-ignore", cand],
                       capture_output=True, text=True)
    if r.returncode != 0:
        refuse(f"git refused the fast-forward: {r.stderr.strip() or r.stdout.strip()} (do not retry with weaker flags)")

    # 6. verify.
    head = git("rev-parse", "HEAD").strip()
    problems = []
    if head != cand:
        problems.append(f"HEAD is {head[:10]}, not {cand[:10]}")
    if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode != 0:
        problems.append("the index does not match the candidate")
    after = {p: state_of(p.rstrip("/")) for p in preserved}
    moved = [p for p in preserved if before[p] != after[p]]
    if moved:
        problems.append(f"{len(moved)} preserved path(s) changed, e.g. {moved[:5]}")
    dirs = [p for p in preserved if p.endswith("/")]

    def covered(p: str) -> bool:
        # an ignore rule changed by the candidate may list a directory's files or the directory
        return (p in preserved or any(p.startswith(d) for d in dirs)
                or (p.endswith("/") and any(q.startswith(p) for q in preserved)))

    new = sorted(p for p in local_paths() if not covered(p))
    if new:
        problems.append(f"{len(new)} new local path(s) appeared, e.g. {new[:5]}")
    if problems:
        print("promote: PROMOTED BUT VERIFY FAILED: " + "; ".join(problems)
              + ". Stop and report; do not reset or restore anything. No landing comment was "
              "posted.", file=sys.stderr)
        return 1
    print(f"promote: {lb} is now {cand[:10]}; index matches; {len(preserved)} preserved paths unchanged")

    # 7. the landing comment.
    return post(command, repo, already, body, rerun, cand)


def would_post(already: dict) -> int:
    for n, done in already.items():
        print(f"promote: dry run: #{n} already has this landing comment" if done
              else f"promote: dry run: would post the landing comment on #{n}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
