#!/usr/bin/env python3
"""Runs the offline tests: python3 tests/run_all.py [--require-all] [--changed [--dry-run] [<path> ...]].

Protects: none: the runner of `fast` and `full`, itself the critical path tests/run_all.py, which
  tests/run_all_changed.py checks

A test that needs a client command it cannot find exits 77 and counts as skipped; with
--require-all (CI) a skip is a failure. The live skill-choice probe (skill_triggers.py) spends
tokens and is not part of this gate.

Without --changed every test in TESTS runs: the `full` row of HANDOFF.md's `## Verification`.
--changed runs the tests a change triggers: the `fast` row. The changed paths are those named
after the options, else those in the file VERIFY_CHANGED names (verify.py writes it, one path per
line), else what git lists since the merge base with the landing branch, as verify.py lists them.
The trigger map is check_triggers.json beside this file (the row `check triggers` names it, and
merge_pr.py reads it too): {"tests/<file>": ["<path pattern>", ...]}, one entry per file of
TESTS. Its patterns match as merge_pr.py's header says: case folded, `*` across `/`, a pattern
without a wildcard names a file or a folder. A test runs when a changed path is its own file or
matches one of its patterns; an entry holding the pattern `*` runs on every change. Everything
runs, so that the selection can cost speed and never a check, when a changed path matches no
pattern but `*` (a path the map does not know), when this file or the map changed, or when the
map or the changed paths cannot be read; a file of TESTS without an entry runs on every change.
With no changed path only the `*` entries run. --dry-run prints the selection and runs nothing.
"""
import fnmatch
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TESTS = ['skills_format.py', 'repo_checks.py', 'claude_permissions.py', 'git_guard.py',
         'claude_git_rules.py', 'personal_data_guard.py', 'delete_guard.py',
         'sandbox_network_guard.py', 'delete_guard_differential.py', 'scan_secrets.py',
         'audit_dependencies.py', 'worktree_tools.py', 'new_worktree.py', 'installer.py',
         'codex_policy.py', 'overview_state.py', 'start_issue_chat.py', 'chat_archivable.py',
         'merge_landing.py', 'merge_guard.py', 'archive_guard.py', 'landing.py', 'promote_main.py',
         'merge_pr.py', 'review_verdict.py', 'repo_trust.py', 'pre_push_checks.py', 'push_branch.py',
         'push_landing.py',
         'gh_read.py', 'codex_worker.py', 'codex_tools.py', 'maint_tools.py', 'remove_reaching_rules.py',
         'plugin_validate.py', 'verify.py', 'verify_report.py', 'run_all_changed.py']
MAP = 'tests/check_triggers.json'
SELECTION = ('tests/run_all.py', MAP)  # a change to either runs everything
EVERY = '*'


def matches(path, patterns):
    """Whether <path> matches one of <patterns>, as merge_pr.py's trigger map is read."""
    folded = path.casefold()
    for pattern in patterns:
        p = pattern.casefold()
        if fnmatch.fnmatchcase(folded, p):
            return True
        if not any(c in p for c in '*?[') and folded.startswith(p.rstrip('/') + '/'):
            return True
    return False


def load_map(path=os.path.join(ROOT, *MAP.split('/'))):
    """({"tests/<file>": [patterns]}, None), or (None, why it cannot be read)."""
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        return None, '%s cannot be read: %s' % (MAP, e)
    if not isinstance(data, dict) or not all(
            isinstance(v, list) and all(isinstance(t, str) for t in v) for v in data.values()):
        return None, '%s is not an object of pattern lists' % MAP
    return data, None


def select(names, triggers, paths):
    """(the files of <names> to run, None) or (all of <names>, why all of them run)."""
    if triggers is None:
        return list(names), 'no trigger map'
    always = {k for k, v in triggers.items() if EVERY in v}
    chosen = set()
    for path in paths:
        if path in SELECTION:
            return list(names), '%s changed: the selection itself' % path
        hit = {k for k, v in triggers.items()
               if matches(path, [k]) or matches(path, [t for t in v if t != EVERY])}
        if not hit:
            return list(names), '%s triggers no check by name' % path
        chosen |= hit
    return [n for n in names
            if 'tests/' + n in chosen | always or 'tests/' + n not in triggers], None


def changed(named):
    """(the changed paths, None) or (None, why they cannot be listed)."""
    if named:
        found = named
    elif os.environ.get('VERIFY_CHANGED'):
        try:
            with open(os.environ['VERIFY_CHANGED'], encoding='utf-8') as f:
                found = f.read().splitlines()
        except OSError as e:
            return None, 'VERIFY_CHANGED cannot be read: %s' % e
    else:
        sys.path.insert(0, os.path.join(ROOT, 'plugins', 'core', 'scripts'))
        try:
            import landing
            import verify
            ref = landing.landing_ref(ROOT)
            base = ref and subprocess.run(['git', '-C', ROOT, 'merge-base', 'HEAD', ref],
                                          capture_output=True, text=True).stdout.strip()
            if not base:
                return None, 'no merge base with the landing branch (fetch it)'
            found = verify.changed_paths(ROOT, base)
        except Exception as e:  # a listing that fails runs everything
            return None, 'git could not list the changed paths: %s' % e
    paths = []
    for p in found:
        p = p.strip().replace('\\', '/')
        while p.startswith('./'):
            p = p[2:]
        if p:
            paths.append(p)
    return paths, None


def main(argv):
    require_all = '--require-all' in argv
    names = TESTS
    if '--changed' in argv:
        named = [a for a in argv if not a.startswith('--')]
        paths, why = changed(named)
        if paths is not None:
            triggers, unread = load_map()
            names, why = select(TESTS, triggers, paths)
            why = unread or why
        print('changed: %s; running %s of %d%s' % (
            'unknown' if paths is None else '%d path(s)' % len(paths), len(names), len(TESTS),
            ' (%s)' % why if why else ': ' + ', '.join(names)), flush=True)
        if '--dry-run' in argv:
            return 0
    results = []
    for name in names:
        started = time.time()
        r = subprocess.run([sys.executable, os.path.join(HERE, name)], capture_output=True,
                           text=True)
        status = {0: 'ok', 77: 'skip'}.get(r.returncode, 'FAIL')
        results.append((name, status))
        lines = (r.stdout + r.stderr).strip().splitlines()
        print('%-4s %-28s %5.1fs  %s' % (status, name, time.time() - started,
                                         lines[-1] if lines else ''), flush=True)
        if status == 'FAIL':
            print('     ' + '\n     '.join(lines[-30:]))
    failed = [n for n, s in results if s == 'FAIL' or (s == 'skip' and require_all)]
    skipped = [n for n, s in results if s == 'skip']
    print('%d of %d passed%s%s' % (
        sum(s == 'ok' for _, s in results), len(results),
        '; skipped: ' + ', '.join(skipped) if skipped else '',
        '; FAILED: ' + ', '.join(failed) if failed else ''))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
