#!/usr/bin/env python3
"""Run a repository's fast or full check and keep a local record of it.

Usage: python3 verify.py [-C <checkout>] [--base <commit>] [--record <file>] fast|full
       python3 verify.py [-C <checkout>] import <file>

The `verify` skill runs it while working and before every push. It reads the row `fast` or
`full` of the `## Verification` section of HANDOFF.md as the default branch holds it, as last
fetched (settings_text() in landing.py, beside this file, owns which ref that is), never from
the working tree or the branch, so a change cannot rewrite the command it is judged by. It does
not fetch.

The value cell holds the command in backticks; several code spans (`a`, `b`) are run one after
another, from the checkout's top folder, through the shell, stopping at the first that fails; a
cell without backticks is one command. `\\|` in the cell is a pipe. A missing section, a
missing row, or a row whose value is `none` is refused with exit 2 and nothing is run or
recorded: the `verify` skill's `writing-the-section.md` says how to write the section.

`fast` gets what changed, for its command to select by (the selection belongs to the command;
a path it does not know runs everything): VERIFY_BASE is the merge base of HEAD and the
landing branch as last fetched (landing_ref() in landing.py), and VERIFY_CHANGED names a file listing the changed paths one per line,
relative to the top folder, sorted: committed since VERIFY_BASE, staged, unstaged and untracked
but not ignored, deleted ones included. The file is removed after the run. A command that
ignores both selects by itself. `full` gets neither. When they cannot be listed (the landing
branch not fetched, no merge base in a shallow clone, a git error), nothing is run (exit 2):
a list that missed the committed work would select too little and pass.

Every run appends one line to the record, `verify-record.tsv` in the git common directory
(shared by all worktrees of the repository, never committed; record_path() gives it), under a
header line starting with `#`. Tab-separated: the date (UTC, `YYYY-MM-DDTHH:MM:SSZ`), the
branch (`detached <sha>` without one), `fast` or `full`, the seconds, `passed` or `failed:
exit <n>: <the last line of output>` (`failed: interrupted` on Ctrl-C), and the command
(several joined by ` && `). Tabs and line breaks in a field become spaces. The record measures
how long the checks take and what they caught before a push; it decides nothing. A record that
cannot be written is reported and does not change the exit status.

A staged tree (a detached checkout without a remote that a repository's own staging script
makes, often on another machine) has no landing branch and no default branch as fetched. There
`--base <commit>` names the base, computed where the landing branch is fetched (the machine that
pushes: `git merge-base HEAD <landing ref>`) and passed in: the rows are read from HANDOFF.md as
<commit> holds it, never from the working tree, and `fast` lists the changed paths against it
as above. Refused (exit 2) in a checkout with a remote or the landing branch, where the base
is computed as above, and when <commit> is not a commit here or not an ancestor of HEAD. Its
record line's branch field ends with ` base <short sha>`. `--record <file>` appends the line to
<file> in place of the git common directory (a staged tree whose git directory is not the
pushing machine's). `import <file>`, run on the machine that pushes once <file> is back there,
appends to this checkout's record every line of <file> it does not hold yet, so a second import
adds nothing; a line of <file> that does not parse as a record line refuses the whole file
(exit 2, nothing appended).

Output of the command passes through as bytes, whatever the encoding of this process's own
output. A reader that leaves early (`verify.py fast | head -1`) ends only the output: the command
runs on and the run is recorded (a closed pipe gives EPIPE, on Windows EINVAL). Exit 0 when it passed, 1 when it failed, 130 when
interrupted, 2 for a usage error, a checkout outside git, or no command to run.
"""
from __future__ import annotations

import datetime
import errno
import math
import os
import re
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from landing import SettingError, landing_ref, settings_text  # noqa: E402

SECTION = re.compile(r"^## Verification[ \t]*$(.*?)(?=^## |\Z)", re.M | re.S)
RECORD = "verify-record.tsv"
HEADER = "# date\tbranch\tcheck\tseconds\tresult\tcommand\n"
KINDS = ("fast", "full")
USAGE = ("usage: verify.py [-C <checkout>] [--base <commit>] [--record <file>] fast|full\n"
         "       verify.py [-C <checkout>] import <file>")
DATE = "%Y-%m-%dT%H:%M:%SZ"


class Refused(Exception):
    """Nothing can be run: exit 2 with this message."""


def git(path: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", path, *args], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def out(path: str, *args: str) -> str | None:
    r = git(path, *args)
    return r.stdout.strip() if r.returncode == 0 else None


def cells(line: str) -> list:
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip()[1:])]


def commands(text: str | None, kind: str, where: str = "the default branch") -> list:
    """The commands of the row <kind> of `## Verification`; Refused when there are none."""
    sec = SECTION.search(text or "")
    if not sec:
        raise Refused(f"HANDOFF.md on {where} has no `## Verification` section; "
                      "the verify skill's writing-the-section.md says how to write it")
    for line in sec.group(1).splitlines():
        if not line.strip().startswith("|"):
            continue
        row = cells(line)
        if len(row) >= 2 and row[0].replace("`", "").strip().lower() == kind:
            value = row[1]
            spans = [s.strip() for s in re.findall(r"`([^`]+)`", value) if s.strip()]
            found = spans or ([value] if value else [])
            if found and found[0].lower() not in ("none", "-"):
                return found
            break
    raise Refused(f"the `## Verification` section on {where} has no command in "
                  f"its `{kind}` row")


def record_path(path: str = ".") -> str | None:
    common = out(path, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return os.path.join(common, RECORD) if common else None


def branch_name(path: str) -> str:
    name = out(path, "branch", "--show-current")
    if name:
        return name
    return "detached " + (out(path, "rev-parse", "--short", "HEAD") or "?")


def changed_paths(top: str, base: str) -> list:
    tracked = git(top, "diff", "--name-only", "-z", "--no-renames", base)
    untracked = git(top, "ls-files", "-z", "--others", "--exclude-standard")
    for r in (tracked, untracked):
        if r.returncode != 0:
            raise Refused("git could not list the changed paths: " + flat(r.stderr))
    return sorted({p for r in (tracked, untracked) for p in r.stdout.split("\0") if p})


def flat(text: str) -> str:
    return re.sub(r"[\t\r\n]+", " ", text).strip()


def append_record(path: str, fields: list) -> None:
    new = not os.path.exists(path)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        if new:
            f.write(HEADER)
        f.write("\t".join(flat(str(x)) for x in fields) + "\n")


def gone(e: OSError) -> bool:
    """Whether <e> says the reader of the output left: EPIPE, or EINVAL as Windows gives it."""
    return isinstance(e, BrokenPipeError) or e.errno in (errno.EPIPE, errno.EINVAL)


def reader_left() -> None:
    """The reader of the output left (`| head`): run on and record, show no more."""
    os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


def say(text: str) -> None:
    """Print a line of this script's own, flushed; after the reader left, nothing."""
    try:
        print(text, flush=True)
    except OSError as e:
        if not gone(e):
            raise
        reader_left()


def run(command: str, top: str, env: dict) -> tuple:
    """Run one command, its output passing through as bytes; (exit code, last line of output)."""
    last, shown = b"", True
    try:
        sys.stdout.flush()
    except OSError as e:
        if not gone(e):
            raise
        reader_left()
    proc = subprocess.Popen(command, shell=True, cwd=top, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        for line in proc.stdout:
            if shown:
                try:
                    sys.stdout.buffer.write(line)
                    sys.stdout.buffer.flush()
                except OSError as e:
                    if not gone(e):
                        raise
                    shown = False
                    reader_left()
            if line.strip():
                last = line.strip()
        return proc.wait(), last.decode("utf-8", "replace")
    except KeyboardInterrupt:
        proc.kill()
        proc.wait()
        raise


def parse_args(argv: list) -> dict | None:
    """The options and the kind, or None for a usage error."""
    opts = {"path": ".", "base": None, "record": None, "kind": None, "file": None}
    flags = {"-C": "path", "--base": "base", "--record": "record"}
    seen = set()
    while argv and argv[0] in flags:
        if len(argv) < 2 or argv[0] in seen:
            return None
        seen.add(argv[0])
        opts[flags[argv[0]]], argv = argv[1], argv[2:]
    if len(argv) == 1 and argv[0] in KINDS:
        opts["kind"] = argv[0]
    elif len(argv) == 2 and argv[0] == "import" and not seen - {"-C"}:
        opts["kind"], opts["file"] = "import", argv[1]
    else:
        return None
    return opts


def given_base(top: str, base: str) -> str:
    """The full sha of --base <base>; Refused where it cannot stand for the merge base."""
    if out(top, "remote") or landing_ref(top):
        raise Refused("--base is for a staged tree without a remote or a landing branch; this "
                      "checkout has one, so the base is the merge base with the landing branch "
                      "(fetch it)")
    sha = out(top, "rev-parse", "-q", "--verify", base + "^{commit}")
    if not sha:
        raise Refused(f"--base {base} is not a commit here: the staged tree lacks its history")
    if git(top, "merge-base", "--is-ancestor", sha, "HEAD").returncode != 0:
        raise Refused(f"--base {base} is not an ancestor of HEAD")
    return sha


def record_line(line: str) -> bool:
    """Whether <line> (without its line break) parses as a line of the record."""
    fields = line.split("\t")
    if len(fields) != 6 or fields[2] not in KINDS:
        return False
    try:
        datetime.datetime.strptime(fields[0], DATE)
        if not math.isfinite(float(fields[3])):
            return False
    except ValueError:
        return False
    return fields[4] == "passed" or fields[4].startswith("failed")


def as_written(line: str) -> str:
    """<line> as append_record() writes it, so a line differing only in spacing is held."""
    return "\t".join(flat(x) for x in line.split("\t"))


def import_record(top: str, source: str) -> int:
    """Append the lines of <source> that this checkout's record does not hold yet."""
    record = record_path(top)
    if record is None:
        raise Refused("git gave no common directory")
    try:
        with open(source, encoding="utf-8") as f:
            lines = [x.rstrip("\r\n") for x in f]
    except (OSError, UnicodeDecodeError) as e:
        raise Refused(f"cannot read {source}: {e}")
    lines = [(n, x) for n, x in enumerate(lines, 1) if x.strip() and not x.startswith("#")]
    bad = [str(n) for n, x in lines if not record_line(x)]
    if bad:
        raise Refused(f"{source}: line {', '.join(bad)} does not parse as a record line; "
                      "nothing imported")
    held = set()
    if os.path.exists(record):
        with open(record, encoding="utf-8", errors="replace") as f:
            held = {as_written(x.rstrip("\r\n")) for x in f}
    new = list(dict.fromkeys(as_written(x) for _, x in lines if as_written(x) not in held))
    for x in new:
        append_record(record, x.split("\t"))
    say(f"verify: imported {len(new)} lines into {record} "
        f"({len(lines) - len(new)} already there or repeated)")
    return 0


def main(argv: list) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # its own lines; the command's pass as bytes
    opts = parse_args(argv)
    if opts is None:
        print(USAGE, file=sys.stderr)
        return 2
    path, kind = opts["path"], opts["kind"]
    try:
        top = out(path, "rev-parse", "--show-toplevel")
        if top is None:
            raise Refused(f"{path} is not in a git repository")
        if kind == "import":
            return import_record(top, opts["file"])
        given = given_base(top, opts["base"]) if opts["base"] is not None else None
        if given:
            text, source = out(top, "show", f"{given}:HANDOFF.md"), f"{given[:12]}'s"
        else:
            text, source = settings_text(top), "the default branch's"
            if text is None and not landing_ref(top):
                raise Refused("neither the default branch nor the landing branch is here "
                              "(fetch them; in a staged tree without a remote: --base)")
        found = commands(text, kind, f"--base {given[:12]}" if given else "the default branch")
        command = " && ".join(found)
        env = dict(os.environ)
        env.pop("VERIFY_CHANGED", None)
        env.pop("VERIFY_BASE", None)
        if kind == "fast":
            base = given
            if not base:
                ref = landing_ref(top)
                if not ref:
                    raise Refused("the landing branch is not here (fetch it): the changed "
                                  "paths need it as their base (in a staged tree without a "
                                  "remote: --base)")
                base = out(top, "merge-base", "HEAD", ref)
                if not base:
                    raise Refused(f"HEAD and {ref} have no merge base here (a shallow clone, "
                                  "or unrelated histories): the changed paths cannot be listed")
            paths = changed_paths(top, base)
    except (Refused, SettingError) as e:
        print(f"verify.py: {e}", file=sys.stderr)
        return 2
    listing = None
    say(f"verify: {kind} from {source} HANDOFF.md: {command}")
    if kind == "fast":
        fd, listing = tempfile.mkstemp(prefix="verify-changed-", suffix=".txt")
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write("".join(p + "\n" for p in paths))
        env["VERIFY_BASE"], env["VERIFY_CHANGED"] = base, listing
        say(f"verify: {len(paths)} changed paths since {base[:12]}")
    started = time.monotonic()
    result, code = "passed", 0
    try:
        for one in found:
            status, last = run(one, top, env)
            if status != 0:
                result = f"failed: exit {status}" + (f": {last[:200]}" if last else "")
                code = 1
                break
    except KeyboardInterrupt:
        result, code = "failed: interrupted", 130
    finally:
        if listing and os.path.exists(listing):
            os.unlink(listing)
    seconds = time.monotonic() - started
    date = datetime.datetime.now(datetime.timezone.utc).strftime(DATE)
    record = os.path.abspath(opts["record"]) if opts["record"] else record_path(top)
    branch = branch_name(top) + (f" base {given[:12]}" if given else "")
    try:
        if record is None:
            raise OSError("git gave no common directory")
        append_record(record, [date, branch, kind, f"{seconds:.1f}", result, command])
        where = f"recorded in {record}"
    except OSError as e:
        where = f"not recorded: {e}"
    say(f"verify: {kind} {result} in {seconds:.1f}s ({where})")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
