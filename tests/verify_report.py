#!/usr/bin/env python3
"""Checks plugins/core/scripts/verify_report.py on a temporary repository: python3 tests/verify_report.py.

Protects: none: plugins/core/scripts/verify_report.py is not in HANDOFF.md's `critical paths`
  row yet (its category `gate` names the report; listing it is an audit's change)

A clone of a local bare origin holds a period of landings with fixed dates: two merges, a commit
reverted on its own branch (never landed: not counted), a merge that reverts a landed commit
(counted), and a squash-like commit naming a revert of a commit that never landed. gh is a stub (AGENTIC_GITHUB_FLOW_GH) that answers `pr list` from a fixture of
merged pull requests with bodies, review verdicts and a disputed line, and logs its arguments;
verify.py's record is written by hand in the git common directory. The report counts the revert,
the findings rounds and approvals per pull request, the `Verified:` kinds, and the fast and full
seconds of the period only, with --since as a date or as a commit (a commit a merge brought in
stands for that merge); it asks gh only for the period, and refuses what it cannot read. No
network.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
TOOL = os.path.join(ROOT, 'plugins', 'core', 'scripts', 'verify_report.py')
ROBOT = '\N{ROBOT FACE}'
LATE = '2026-02-01T10:00:00Z'

STUB = r'''import json, os, sys
with open(os.environ['STUB_LOG'], 'a', encoding='utf-8') as f:
    f.write(json.dumps(sys.argv[1:]) + '\n')
if os.environ.get('STUB_FAIL'):
    sys.stderr.write(os.environ['STUB_FAIL'] + '\n')
    sys.exit(1)
with open(os.environ['STUB_PRS'], 'rb') as f:
    sys.stdout.buffer.write(f.read())
'''


def comment(login, body):
    return {'author': {'login': login}, 'body': body}


class Report(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@example.com',
                        GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@example.com',
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')
        origin = os.path.join(self.tmp, 'origin.git')
        self.repo = os.path.join(self.tmp, 'repo')
        self.git(self.tmp, 'init', '-q', '--bare', '-b', 'main', origin)
        self.git(self.tmp, 'clone', '-q', origin, self.repo)
        self.git(self.repo, 'checkout', '-q', '-b', 'main')
        self.start = self.commit('start', 'a.txt', '2026-01-01T10:00:00Z')
        self.git(self.repo, 'checkout', '-q', '-b', 'one')
        self.a = self.commit('feature one (#1)', 'b.txt', LATE)
        self.m1 = self.merge('one', 'Merge pull request #1 from x/one')
        self.git(self.repo, 'checkout', '-q', '-b', 'two')
        self.b = self.commit('feature two (#2)', 'c.txt', LATE)
        self.git(self.repo, 'revert', '--no-edit', 'HEAD', env=LATE)  # on its own branch
        self.on_branch = self.git(self.repo, 'rev-parse', 'HEAD')
        self.m2 = self.merge('two', 'Merge pull request #2 from x/two')
        self.git(self.repo, 'checkout', '-q', '-b', 'three')
        self.git(self.repo, 'revert', '--no-edit', self.a, env=LATE)  # a landed with m1
        self.revert = self.git(self.repo, 'rev-parse', 'HEAD')
        self.m3 = self.merge('three', 'Merge pull request #6 from x/three')
        self.git(self.repo, 'checkout', '-q', '-b', 'four')
        never = self.commit('never landed', 'e.txt', LATE)
        self.git(self.repo, 'checkout', '-q', 'main')
        self.squash = self.commit('squashed (#7)\n\n* never landed\n\nThis reverts commit %s.'
                                  % never, 'f.txt', LATE)
        self.git(self.repo, 'push', '-q', 'origin', 'main')
        self.git(self.repo, 'fetch', '-q', 'origin')

        self.stub = os.path.join(self.tmp, 'gh_stub.py')
        self.prs = os.path.join(self.tmp, 'prs.json')
        self.log = os.path.join(self.tmp, 'gh.log')
        with open(self.stub, 'w', encoding='utf-8') as f:
            f.write(STUB)
        sha = self.m1
        pulls = [
            {'number': 1, 'mergedAt': LATE, 'mergeCommit': {'oid': self.m1},
             'body': 'Change.\n\nVerified: goal: the check of #1 passes; tests: verify.py fast, 3 s\n',
             'comments': [
                 comment('reviewer', f'{ROBOT} Claude (review): Findings at {sha}\n\n'
                                 '1. Verified line disputed: the check was not run.\n'),
                 comment('reviewer', f'{ROBOT} Claude (review): Approved {sha}\n'),
                 comment('reviewer', 'thanks')],
             'reviews': [{'author': {'login': 'other'}, 'state': 'CHANGES_REQUESTED',
                          'submittedAt': LATE, 'body': ''}]},
            {'number': 2, 'mergedAt': LATE, 'mergeCommit': {'oid': self.m2},
             'body': 'Verified: none: documentation only\n',
             'comments': [comment('reviewer', f'{ROBOT} Claude (review): Approved {self.m2}\n')],
             'reviews': []},
            {'number': 3, 'mergedAt': LATE, 'mergeCommit': {'oid': self.a},
             'body': 'No line here.\n', 'comments': [], 'reviews': []},
            {'number': 4, 'mergedAt': LATE, 'mergeCommit': {'oid': self.b},
             'body': 'Verified: maybe: something\n', 'comments': [], 'reviews': []},
            {'number': 5, 'mergedAt': '2026-01-02T10:00:00Z', 'mergeCommit': {'oid': self.start},
             'body': 'Verified: tests: before the period\n', 'comments': [], 'reviews': []},
        ]
        with open(self.prs, 'w', encoding='utf-8') as f:
            json.dump(pulls, f, ensure_ascii=False)

        common = self.git(self.repo, 'rev-parse', '--path-format=absolute', '--git-common-dir')
        with open(os.path.join(common, 'verify-record.tsv'), 'w', encoding='utf-8',
                  newline='\n') as f:
            f.write('# date\tbranch\tcheck\tseconds\tresult\tcommand\n'
                    '2025-12-20T10:00:00Z\tx\tfast\t99.0\tpassed\tc\n'
                    '2026-02-01T10:00:00Z\tx\tfast\t10.0\tpassed\tc\n'
                    '2026-02-02T10:00:00Z\tx\tfast\t20.0\tfailed: exit 1: boom\tc\n'
                    '2026-02-03T10:00:00Z\tx\tfull\t100.0\tpassed\tc\n'
                    'garbage\n')

    def git(self, cwd, *args, env=None):
        e = dict(self.env)
        if env:
            e.update(GIT_AUTHOR_DATE=env, GIT_COMMITTER_DATE=env)
        r = subprocess.run(['git', '-C', cwd, *args], capture_output=True, text=True, env=e)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def commit(self, message, name, when):
        with open(os.path.join(self.repo, name), 'w', encoding='utf-8') as f:
            f.write(message + '\n')
        self.git(self.repo, 'add', name)
        self.git(self.repo, 'commit', '-q', '-m', message, env=when)
        return self.git(self.repo, 'rev-parse', 'HEAD')

    def merge(self, branch, message):
        self.git(self.repo, 'checkout', '-q', 'main')
        self.git(self.repo, 'merge', '-q', '--no-ff', '-m', message, branch, env=LATE)
        return self.git(self.repo, 'rev-parse', 'HEAD')

    def run_report(self, *args, fail=None):
        env = dict(self.env, AGENTIC_GITHUB_FLOW_GH=json.dumps([sys.executable, self.stub]),
                   STUB_PRS=self.prs, STUB_LOG=self.log)
        if fail:
            env['STUB_FAIL'] = fail
        return subprocess.run([sys.executable, TOOL, '-C', self.repo, '-R', 'o/r', *args],
                              capture_output=True, text=True, encoding='utf-8', env=env)

    def gh_calls(self):
        with open(self.log, encoding='utf-8') as f:
            return [json.loads(line) for line in f]

    def check_period(self, out):
        """What both forms of --since report for the same landings."""
        self.assertIn('## Merged changes reverted\n\n1 reverted.', out)
        self.assertIn(f'- {self.revert[:9]} reverts {self.a[:9]}: feature one (#1)', out)
        # #1: a signed findings comment, and a review requesting changes: two rounds
        self.assertIn('| #1 | 2 | 1 | goal, tests | yes |', out)
        self.assertIn('| #2 | 0 | 1 | none |  |', out)
        self.assertIn('| #4 | 0 | 0 | does not parse |  |', out)
        self.assertNotIn('| #5 |', out)
        for kind, n in (('goal', 1), ('tests', 1), ('none', 1), ('standing-check', 0)):
            self.assertIn(f'| `{kind}` | {n} |', out)
        self.assertIn('| does not parse | 1 |', out)
        self.assertIn('| disputed by the reviewer | 1 |', out)
        # the record from the period's start on: 2026-02-01 and later
        self.assertIn('| `fast` | 2 | 1 | 15.0 | 20.0 | 30.0 |', out)
        self.assertIn('| `full` | 1 | 0 | 100.0 | 100.0 | 100.0 |', out)
        self.assertIn('Lines of the record that could not be read: 1.', out)
        self.assertIn('later, when #162 needs them', out)

    def test_since_a_date(self):
        r = self.run_report('--since', '2026-01-15')
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout
        self.check_period(out)
        self.assertIn('# How the checks performed: o/r, since 2026-01-15', out)
        self.assertIn(': 8 commits, 4 pull requests merged.', out)
        self.assertIn('| #3 | 0 | 0 | no line |  |', out)
        self.assertIn('| no line | 1 |', out)
        self.assertIn('2 of 4 reviewed; 1 with at least one findings round, 0 with three or '
                      'more; 2 findings rounds in all.', out)
        call = self.gh_calls()[-1]
        self.assertEqual(call[:2], ['pr', 'list'])
        self.assertIn('merged:>=2026-01-14', call)
        self.assertEqual(call[call.index('-R') + 1], 'o/r')

    def test_since_a_commit(self):
        r = self.run_report('--since', self.start)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout
        self.check_period(out)
        self.assertIn(f'since commit {self.start[:9]}', out)
        self.assertNotIn('off the first-parent chain', out)
        # every commit after start; #5's merge commit is start itself
        self.assertIn(': 8 commits, 4 pull requests merged.', out)
        self.assertIn('2 of 4 reviewed', out)
        self.assertIn('merged:>=2025-12-31', self.gh_calls()[-1])

    def test_a_commit_a_merge_brought_stands_for_the_merge(self):
        # a came in through m1's second parent: the period starts at m1, and gh is asked
        # from m1's date, so no landing after m1 is missed
        r = self.run_report('--since', self.a)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout
        self.assertIn(f'since commit {self.m1[:9]}', out)
        self.assertIn(f'--since {self.a} is off the first-parent chain of origin/main: the '
                      f'period starts at {self.m1[:9]}, the commit that brought it in.', out)
        self.assertIn(': 6 commits, 2 pull requests merged.', out)
        self.assertIn('| #2 |', out)
        self.assertIn('| #4 |', out)
        self.assertNotIn('| #1 |', out)
        self.assertIn('merged:>=2026-01-31', self.gh_calls()[-1])
        # b is not its branch's tip (its revert follows it there): m2 still stands for it
        r = self.run_report('--since', self.b)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f'since commit {self.m2[:9]}', r.stdout)
        self.assertIn(f'--since {self.b} is off the first-parent chain of origin/main: the '
                      f'period starts at {self.m2[:9]}, the commit that brought it in.', r.stdout)
        self.assertIn(': 3 commits, 0 pull requests merged.', r.stdout)

    def test_a_short_period(self):
        # after m2: the revert of a lands with m3 (a was on main before it): counted
        r = self.run_report('--since', self.m2)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(': 3 commits, 0 pull requests merged.', r.stdout)
        self.assertIn('1 reverted.', r.stdout)
        self.assertIn('0 of 0 reviewed', r.stdout)
        r = self.run_report('--since', self.m3)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(': 1 commits, 0 pull requests merged.', r.stdout)
        self.assertIn('0 reverted.', r.stdout)

    def test_reverts_that_never_landed_are_not_counted(self):
        out = self.run_report('--since', '2026-01-15').stdout
        # b was reverted on its own branch; the squashed commit names a commit never on main
        self.assertNotIn(f'reverts {self.b[:9]}', out)
        self.assertNotIn(f'{self.squash[:9]} reverts', out)
        self.assertNotIn(f'{self.on_branch[:9]} reverts', out)

    def test_refused(self):
        side = self.git(self.repo, 'rev-parse', 'one')
        self.git(self.repo, 'checkout', '-q', '-b', 'side', self.start)
        off = self.commit('off the branch', 'd.txt', LATE)
        for args, why in ((['--since', 'yesterday'], 'neither a date'),
                          (['--since', '2026-13-40'], 'is not a date'),
                          (['--since', off], 'is not on refs/remotes/origin/main'),
                          ([], 'Usage'), (['--since', side, 'extra'], 'Usage')):
            r = self.run_report(*args)
            self.assertEqual(r.returncode, 2, (args, r.stdout))
            self.assertIn(why, r.stderr, args)
            self.assertEqual(r.stdout, '', args)
        r = self.run_report('--since', '2026-01-15',
                            fail='failed to load config: open hosts.yml: operation not permitted')
        self.assertEqual(r.returncode, 2)
        self.assertIn('run verify_report.py outside the sandbox', r.stderr)
        r = self.run_report('--since', '2026-01-15', fail='HTTP 404: Not Found')
        self.assertEqual(r.returncode, 2)
        self.assertIn('cannot list merged pull requests: gh: HTTP 404', r.stderr)


if __name__ == '__main__':
    unittest.main()
