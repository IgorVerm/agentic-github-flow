#!/usr/bin/env python3
"""Checks plugins/core/scripts/verify_report.py on a temporary repository: python3 tests/verify_report.py.

Protects: plugins/core/scripts/verify_report.py (gate)

A clone of a local bare origin holds a period of landings with fixed dates: two merges, a commit
reverted on its own branch (never landed: not counted), a merge that reverts a landed commit
(counted), and a squash-like commit naming a revert of a commit that never landed. gh is a stub (AGENTIC_GITHUB_FLOW_GH) that answers `pr list` from a fixture of
merged pull requests with bodies, review verdicts and a disputed line, and logs its arguments;
verify.py's record is written by hand in the git common directory. The report counts the revert,
the findings rounds and approvals per pull request, the `Verified:` kinds, and the fast and full
seconds of the period only; for a repository that lands on local main, the stub's closed issues
with landing comments (the newest is the landing, the older form counted as not parsing, the
landing comment no findings round, a line proposed in the hand-over no second line, a dispute on
the issue counted, with a commit only landings at commits of the period) give
the same counts without a pull request; with --since as a date or as a commit (a commit a
merge brought in stands for that merge); it asks gh only for the period, and refuses what it
cannot read. No network.

Measures checks verify_measures.py, the candidates of H1 and H2 of the verify evaluation, on one
stub repository of pull requests merged with merge commits and a stub gh (pull requests, issues,
issue events, Actions runs, with GitHub's limits), built once for the class: the periods (work
started before the transition, claimed in it, a W not elapsed, a bot, an excluded issue are left
out; the second split), a revert across landings as an escape candidate and one inside its issue as rework, a
reference with `Missed by:`, a candidate only `Missed by:` names, a reopen and a bug issue, fix-up
commits, findings items, a failed CI run, the control set, rework, strata, a landing on local
main, and aggregates only on stdout with `<5` for a cell under 5 landings. Its reading (#275):
more than 1,000 issues in the span, a query over the node limit, a row with more than 100
commits or comments, more Actions runs than GitHub counts and a renamed repository are each read whole and once, and an answer
that is cut off, or an issue's events that fail, is an error. No outcome data.
"""
import datetime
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
fail = os.environ.get('STUB_FAIL_' + sys.argv[1].upper()) or os.environ.get('STUB_FAIL')
if fail:
    sys.stderr.write(fail + '\n')
    sys.exit(1)
if sys.argv[1] == 'api':
    # the path after the flags, '/' and '?' as '_': a file in STUB_API, else an empty list
    path = [a for a in sys.argv[2:] if not a.startswith('-')][0].split('?')[0]
    answer = os.path.join(os.environ.get('STUB_API', ''), path.replace('/', '_') + '.json')
    if not os.path.exists(answer):
        sys.stdout.write('[]')
        sys.exit(0)
else:
    answer = os.environ.get('STUB_' + {'pr': 'PRS', 'issue': 'ISSUES'}[sys.argv[1]])
if answer:
    with open(answer, 'rb') as f:
        sys.stdout.buffer.write(f.read())
else:
    sys.stdout.write('[]')
'''


# GitHub as verify_measures.py meets it, over the same fixtures (in the shape `gh ... --json`
# gives): the GraphQL search and a row's nested lists, with the node limit, 1,000 rows at most per
# search or list of runs, and pages; and gh's own lists, which ask for commits with their authors.
MEASURES_STUB = r'''import datetime, json, os, re, sys
argv = sys.argv[1:]
with open(os.environ['STUB_LOG'], 'a', encoding='utf-8') as f:
    f.write(json.dumps(argv) + '\n')
CUT = os.environ.get('STUB_CUT', '')

def out(data):
    sys.stdout.write(json.dumps(data))
    sys.exit(0)

def refuse(why):
    sys.stderr.write(why + '\n')
    sys.exit(1)

def load(name):
    with open(os.environ[name], encoding='utf-8') as f:
        return json.load(f)

def fixture(path):
    name = os.path.join(os.environ['STUB_API'], path.replace('/', '_') + '.json')
    if os.path.exists(name):
        with open(name, encoding='utf-8') as f:
            return json.load(f)

def moment(text):
    return datetime.datetime.fromisoformat(text.replace('Z', '+00:00'))

def pages(rows, size):
    return [rows[i:i + size] for i in range(0, len(rows), size)] or [[]]

def person(one):
    who = one.get('author')
    return dict(one, author=who and {'login': who['login'],
                                     '__typename': 'Bot' if who.get('is_bot') else 'User'})

def connection(row, name, size):
    held = [person(x) if 'author' in x else x for x in row.get(name) or []]
    if name == 'commits':
        held = [{'commit': x} for x in held]
    return held[:size], len(held)

def nested(row, query):
    """The row with each list the query names as GraphQL's connection, cut at its page."""
    found = person(row) if 'author' in row else dict(row)
    for name in ('commits', 'files', 'comments', 'reviews', 'labels'):
        found.pop(name, None)
        m = re.search(name + r'\(first:(\d+)', query)
        if m:
            nodes, total = connection(row, name, int(m.group(1)))
            found[name] = {'totalCount': total, 'nodes': nodes}
    if 'timelineItems' in query:
        events = fixture('repos/o/r/issues/%d/events' % row['number']) or []
        again = [{'createdAt': e['created_at']} for page in events for e in page
                 if e['event'] == 'reopened']
        found['timelineItems'] = {'filteredCount': len(again), 'nodes': again}
    return found

def matches(row, q):
    if 'is:issue' in q and 'is:closed' in q and not row.get('closedAt') \
            or 'is:open' in q and row.get('closedAt'):
        return False
    for day in ('merged', 'closed', 'created'):
        at = row.get(day + 'At')
        m = re.search(day + r':(\S+?)\.\.(\S+)', q)
        if m and not (at and moment(m.group(1)) <= moment(at) <= moment(m.group(2))):
            return False
        m = re.search(day + r':>([^=\s]\S*)', q)
        if m and not (at and moment(at) > moment(m.group(1))):
            return False
    return True

if argv[0] in ('pr', 'issue'):  # gh's own lists
    limit = int(argv[argv.index('--limit') + 1])
    if 'commits' in argv[argv.index('--json') + 1]:
        refuse('GraphQL: By the time this query traverses to the authors connection, it is '
               'requesting up to 1,000,000 possible nodes which exceeds the maximum limit of '
               '500,000.')
    out(load('STUB_' + {'pr': 'PRS', 'issue': 'ISSUES'}[argv[0]])[:min(limit, 1000)])
if argv[1] == 'graphql':
    given = dict(a.split('=', 1) for flag, a in zip(argv, argv[1:]) if flag in ('-f', '-F'))
    query, once = given['query'], os.environ.get('STUB_FLAKY')
    if once and not os.path.exists(once):
        open(once, 'w').close()
        refuse('gh: HTTP 502')
    if 'nameWithOwner' in query:
        out([{'data': {'repository': {'nameWithOwner': os.environ.get('STUB_NAME', 'o/r')}}}])
    sizes = [int(n) for n in re.findall(r'first:(\d+)', query)]
    if sizes[0] * (1 + sum(sizes[1:])) > int(os.environ.get('STUB_NODES', '500000')):
        refuse('gh: This query requests up to %d possible nodes which exceeds the maximum limit '
               'of 500,000.' % (sizes[0] * (1 + sum(sizes[1:]))))
    if 'search(' not in query:
        kind, name, size = re.search(r'\{(pullRequest|issue)\(number:\$number\)\{(\w+)\('
                                     r'first:(\d+)', query).groups()
        rows = load('STUB_PRS' if kind == 'pullRequest' else 'STUB_ISSUES')
        row = next(r for r in rows if r['number'] == int(given['number']))
        held, total = connection(row, name, 10 ** 6)
        if CUT == 'nested':
            held = held[:-1]
        out([{'data': {'repository': {kind: {name: {'totalCount': total, 'nodes': page}}}}}
             for page in pages(held, int(size))])
    q = given['q']
    rows = [r for r in load('STUB_PRS' if 'is:pr' in q else 'STUB_ISSUES') if matches(r, q)]
    if 'repo:%s ' % os.environ.get('STUB_NAME', 'o/r') not in q:
        rows = []  # a name the repository had before: no rows and no error
    total = len(rows)
    if 'nodes' not in query:
        out([{'data': {'search': {'issueCount': total}}}])
    rows = rows[:1000][:-1] if CUT == 'search' else rows[:1000]
    out([{'data': {'search': {'nodes': [nested(r, query) for r in page]}}}
         for page in pages(rows, sizes[0])])
target = [a for a in argv[1:] if not a.startswith('-')][0]
path, _, asked = target.partition('?')
if path.endswith('/actions/runs'):
    runs = [r for page in fixture(path) or [] for r in page['workflow_runs']]
    m = re.search(r'created=([^.&]+)\.\.([^&]+)', asked)
    if m:
        runs = [r for r in runs
                if moment(m.group(1)) <= moment(r['created_at']) <= moment(m.group(2))]
    size = int(re.search(r'per_page=(\d+)', asked).group(1))
    found = [{'total_count': min(len(runs), 2500), 'workflow_runs': page}
             for page in pages(runs[:1000], size)]
    out(found if '--slurp' in argv else found[0])
if os.environ.get('STUB_REFUSE', '-') in path:
    refuse('gh: API rate limit exceeded (HTTP 403)')
found = fixture(path)
if found is None:
    refuse('gh: Not Found (HTTP 404)')
out(found)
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

    def run_report(self, *args, fail=None, issues=None, prs=True, fail_issues=None):
        env = dict(self.env, AGENTIC_GITHUB_FLOW_GH=json.dumps([sys.executable, self.stub]),
                   STUB_LOG=self.log)
        if prs:
            env['STUB_PRS'] = self.prs
        if issues:
            env['STUB_ISSUES'] = issues
        if fail:
            env['STUB_FAIL'] = fail
        if fail_issues:
            env['STUB_FAIL_ISSUE'] = fail_issues
        return subprocess.run([sys.executable, TOOL, '-C', self.repo, '-R', 'o/r', *args],
                              capture_output=True, text=True, encoding='utf-8', env=env)

    def gh_calls(self, what='pr'):
        with open(self.log, encoding='utf-8') as f:
            return [c for c in map(json.loads, f) if c[0] == what]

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
            self.assertIn(f'| `{kind}` | {n} | 0 |', out)
        self.assertIn('| does not parse | 1 | 0 |', out)
        self.assertIn('| disputed by the reviewer | 1 | 0 |', out)
        # the record from the period's start on: 2026-02-01 and later
        self.assertIn('| `fast` | 2 | 1 | 15.0 | 20.0 | 30.0 |', out)
        self.assertIn('| `full` | 1 | 0 | 100.0 | 100.0 | 100.0 |', out)
        self.assertIn('Lines of the record that could not be read: 1.', out)
        self.assertIn('misses per stage, per period: verify_measures.py', out)

    def test_since_a_date(self):
        r = self.run_report('--since', '2026-01-15')
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout
        self.check_period(out)
        self.assertIn('# How the checks performed: o/r, since 2026-01-15', out)
        self.assertIn(': 8 commits, 4 pull requests merged, 0 landings on local main', out)
        self.assertIn('| #3 | 0 | 0 | no line |  |', out)
        self.assertIn('| no line | 1 | 0 |', out)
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
        self.assertIn(': 8 commits, 4 pull requests merged, 0 landings on local main', out)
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
        self.assertIn(': 6 commits, 2 pull requests merged, 0 landings on local main', out)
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
        self.assertIn(': 3 commits, 0 pull requests merged, 0 landings on local main', r.stdout)

    def test_a_short_period(self):
        # after m2: the revert of a lands with m3 (a was on main before it): counted
        r = self.run_report('--since', self.m2)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(': 3 commits, 0 pull requests merged, 0 landings on local main', r.stdout)
        self.assertIn('1 reverted.', r.stdout)
        self.assertIn('0 of 0 reviewed', r.stdout)
        r = self.run_report('--since', self.m3)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(': 1 commits, 0 pull requests merged, 0 landings on local main', r.stdout)
        self.assertIn('0 reverted.', r.stdout)

    def test_reverts_that_never_landed_are_not_counted(self):
        out = self.run_report('--since', '2026-01-15').stdout
        # b was reverted on its own branch; the squashed commit names a commit never on main
        self.assertNotIn(f'reverts {self.b[:9]}', out)
        self.assertNotIn(f'{self.squash[:9]} reverts', out)
        self.assertNotIn(f'{self.on_branch[:9]} reverts', out)

    def landing_issues(self):
        """Closed issues of a repository that lands on local main: no pull requests."""
        sha = self.m3
        landed = f'{ROBOT} Claude (reviewer): Landed on local main at {sha[:9]}: the change; ' \
                 'checks: fast passed; overlap: none; efficient design: holds'
        issues = [
            {'number': 10, 'closedAt': LATE, 'comments': [
                # the author's proposed line (#274) is no second line of the landing
                comment('author', f'{ROBOT} Claude (implementer): handed over at {sha}\n\n'
                                  'Proposed Verified: seen: a screenshot\n'),
                comment('reviewer', f'{ROBOT} Claude (review): Findings at {sha}\n\n'
                                    '1. Verified line disputed: the evidence is another check.\n'),
                comment('reviewer', f'{ROBOT} Claude (review): Findings at {sha}\n\n1. a bug\n'),
                comment('reviewer', landed + '\n\nVerified: goal: https://github.com/example/'
                                    'repo/issues/10#issuecomment-1; tests: fast passed\n')]},
            {'number': 11, 'closedAt': LATE, 'comments': [
                comment('author', landed + '\n\nVerified: none: an earlier landing\n'),
                comment('author', f'{ROBOT} Claude (review): Approved {sha}\n'),
                comment('author', landed + '\n\nVerified: run: the tool was run\n')]},
            # the older form: the line as a bold bullet, which verified_line.py does not read
            {'number': 12, 'closedAt': LATE, 'comments': [
                comment('author', landed.replace('(reviewer)', '(implementer)')
                        + '\n- **Verified:** tests: fast passed\n')]},
            {'number': 13, 'closedAt': LATE, 'comments': [comment('author', landed + '\n')]},
            # closed without a landing comment: the words alone, unsigned, do not make one
            {'number': 14, 'closedAt': LATE, 'comments': [
                comment('someone', 'Landed on local main at abc, Verified: tests: x')]},
            {'number': 15, 'closedAt': '2026-01-02T10:00:00Z', 'comments': [
                comment('author', landed + '\n\nVerified: seen: before the period\n')]},
        ]
        path = os.path.join(self.tmp, 'issues.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(issues, f, ensure_ascii=False)
        return path

    def test_landings_on_local_main_without_pull_requests(self):
        sys.path.insert(0, os.path.join(ROOT, 'plugins', 'core', 'scripts'))
        from verified_line import lines
        issues = self.landing_issues()
        r = self.run_report('--since', '2026-01-15', prs=False, issues=issues)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout
        self.assertIn(': 8 commits, 0 pull requests merged, 4 landings on local main (issues '
                      'closed with a landing comment); 1 issues closed without one.', out)
        local = out.split('## Findings rounds per landing on local main', 1)[1]
        # #10: two findings comments before the landing; the landing comment, signed by the
        # reviewer, is no findings round
        self.assertIn('2 of 4 reviewed; 1 with at least one findings round, 0 with three or '
                      'more; 2 findings rounds in all.', local)
        self.assertIn('| #10 | 2 | 0 | goal, tests | yes |', local)
        # one line among all of #10's comments: what the landing claims, not what was proposed
        with open(issues, encoding='utf-8') as f:
            ten = json.load(f)[0]['comments']
        self.assertEqual(sum(len(lines(c['body'])) for c in ten), 1)
        # #11: the newest landing comment is the landing
        self.assertIn('| #11 | 0 | 1 | run |  |', local)
        self.assertIn('| #12 | 0 | 0 | does not parse |  |', local)
        self.assertIn('| #13 | 0 | 0 | no line |  |', local)
        self.assertNotIn('| #14 |', out)
        self.assertNotIn('| #15 |', out)
        for kind, n in (('goal', 1), ('tests', 1), ('run', 1), ('none', 0), ('seen', 0)):
            self.assertIn(f'| `{kind}` | 0 | {n} |', out)
        self.assertIn('| no line | 0 | 1 |', out)
        self.assertIn('| does not parse | 0 | 1 |', out)
        self.assertIn('| disputed by the reviewer | 0 | 1 |', out)
        call = self.gh_calls('issue')[-1]
        self.assertEqual(call[:2], ['issue', 'list'])
        self.assertIn('closed:>=2026-01-14', call)
        self.assertEqual(call[call.index('--state') + 1], 'closed')
        self.assertEqual(call[call.index('-R') + 1], 'o/r')

    def test_landings_since_a_commit_name_a_commit_of_the_period(self):
        # all closed at the push, after the --since commit; only landings at commits after it
        # count, as a pull request's merge commit must lie in the range
        def landing(n, at):
            return {'number': n, 'closedAt': LATE, 'comments': [comment(
                'author', f'{ROBOT} Claude (implementer): Landed on local main at {at}: x\n\n'
                          'Verified: tests: fast passed\n')]}
        issues = [landing(20, self.m1[:9]), landing(21, self.m2), landing(22, self.m3[:7]),
                  landing(23, self.squash), landing(24, 'not-a-sha')]
        path = os.path.join(self.tmp, 'issues.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(issues, f, ensure_ascii=False)
        r = self.run_report('--since', self.m2, prs=False, issues=path)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout
        self.assertIn(': 3 commits, 0 pull requests merged, 2 landings on local main', out)
        self.assertIn('| #22 |', out)
        self.assertIn('| #23 |', out)
        for n in (20, 21, 24):
            self.assertNotIn(f'| #{n} |', out)
        self.assertIn('| `tests` | 0 | 2 |', out)
        # with a date, the same issues all count: closed in the period
        r = self.run_report('--since', '2026-01-15', prs=False, issues=path)
        self.assertIn(': 8 commits, 0 pull requests merged, 5 landings on local main', r.stdout)

    def test_old_form_in_a_body_does_not_parse(self):
        # what tells the older form from a missing line: `Verified` and a colon opening a line
        # after a bullet, quote or emphasis; a line that only mentions the word stays missing
        sys.path.insert(0, os.path.join(ROOT, 'plugins', 'core', 'scripts'))
        from verify_report import kinds_of
        for body in ('- **Verified:** tests: x', '* Verified: tests: x', '**Verified**: run: y',
                     '> Verified: none: z', '  Verified: tests: indented'):
            self.assertEqual(kinds_of(body), (None, 'does not parse'), body)
        for body in ('', 'nothing verified here', 'The check was Verified: later.',
                     'An example:\n```\n- **Verified:** tests: x\n```\n'):
            self.assertEqual(kinds_of(body), (None, 'no line'), body)
        self.assertEqual(kinds_of('Verified: tests: x'), (['tests'], ''))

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
        r = self.run_report('--since', '2026-01-15', fail_issues='HTTP 502: Bad Gateway')
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, '')
        self.assertIn('cannot list closed issues: gh: HTTP 502', r.stderr)


MEASURES = os.path.join(ROOT, 'plugins', 'core', 'scripts', 'verify_measures.py')


def at(day, hour=10):
    return f'2026-{day}T{hour:02d}:00:00Z'


class Measures(unittest.TestCase):
    """verify_measures.py: the candidates of H1 and H2 (docs/evaluations/verify-effect.md §2-§4)
    on a stub repository and a stub gh. The transition runs 03-01 to 03-05, L is 20 days (the
    before-period 02-09 to 03-01, the after-period 03-05 to 03-25), the report's day 04-20."""

    ARGS = ('--transition', '2026-03-01', '2026-03-05', '--length', '20',
            '--as-of', '2026-04-20')
    SHARED = ('tmp', 'env', 'repo', 'pulls', 'c2', 'c3', 'c34', 'issues', 'api', 'areas')

    @classmethod
    def setUpClass(cls):
        # one stub repository for every case: none of them changes it
        fixture = cls('test_strata')
        fixture.tmp = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, fixture.tmp, ignore_errors=True)
        fixture.build()
        for name in cls.SHARED:
            setattr(cls, name, getattr(fixture, name))

    def build(self):
        self.env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@example.com',
                        GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@example.com',
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')
        origin = os.path.join(self.tmp, 'origin.git')
        self.repo = os.path.join(self.tmp, 'repo')
        self.git(self.tmp, 'init', '-q', '--bare', '-b', 'main', origin)
        self.git(self.tmp, 'clone', '-q', origin, self.repo)
        self.git(self.repo, 'checkout', '-q', '-b', 'main')
        self.commit('start', 'a.txt', '2026-01-01T10:00:00Z')
        self.pulls, self.oids = [], {}

        one = self.land(1, 11, [('one (#11)', at('02-10'))], at('02-12'), lines=10,
                        path='plugins/core/x.py')
        c1, c2, c3 = self.land(2, 12, [('two (#12)', at('02-13')),
                                       ('debug logging (#12)', at('02-13', 14)),
                                       ('revert', at('02-13', 15))], at('02-14'), lines=100,
                               path='tests/t.py', created=at('02-13', 12))
        self.pulls[-1]['comments'] = [comment('reviewer', f'{ROBOT} Claude (review): Findings at '
                                              f'{c1}\n\n1. one\n2. two\n')]
        self.c2, self.c3 = c2, c3  # c3 reverts c2 on the same branch
        self.land(3, 13, [('revert', at('02-15'), one[0])], at('02-15', 12), lines=10)
        self.land(4, 14, [('four (#14)', at('02-26'))], at('03-02'))
        self.land(5, 15, [('five (#15)', at('03-06'))], at('03-07'), lines=400,
                  path='plugins/core/y.py')
        six = self.land(6, 16, [('six (#16)', at('03-09'))], at('03-10'),
                        body='Fixes what #15 broke.\n\nMissed by: review\n')
        self.land(7, 17, [('seven (#17)', at('03-10', 12))], at('03-11'),
                  body='Missed by: gate-ci (#5)\n')
        self.land(8, 18, [('eight (#18)', at('03-12')), ('fixup! eight (#18)', at('03-12', 11))],
                  at('03-13'))
        self.land(9, 19, [('nine (#19)', at('03-14'))], at('04-15'))
        self.land(10, 20, [('ten (#20)', at('03-16'))], at('03-17'))
        self.land(31, 21, [('bump (#21)', at('03-18'))], at('03-18', 12))
        self.pulls[-1]['author'] = {'login': 'dependabot', 'is_bot': True}
        self.land(32, 23, [('thirty-two (#23)', at('03-06'))], at('03-07', 12))
        # two landings of one issue, the second reverting the first: rework, not an escape
        self.c34 = self.land(34, 24, [('thirty-four (#24)', at('03-19'))], at('03-19', 12))[0]
        self.land(35, 24, [('revert', at('03-20'), self.c34)], at('03-20', 12))
        self.git(self.repo, 'push', '-q', 'origin', 'main')
        self.git(self.repo, 'fetch', '-q', 'origin')

        self.issues = [
            {'number': 18, 'title': 'eight', 'body': '', 'labels': [], 'createdAt': at('03-11'),
             'closedAt': at('03-13'), 'comments': []},
            {'number': 30, 'title': 'eight breaks', 'body': 'Caused by #8.',
             'labels': [{'name': 'type: bug'}], 'createdAt': at('03-15'), 'closedAt': None,
             'comments': []},
            {'number': 31, 'title': 'not a bug', 'body': 'About #10.', 'labels': [],
             'createdAt': at('03-18'), 'closedAt': None, 'comments': []},
            {'number': 23, 'title': 'claimed early', 'body': '', 'labels': [],
             'createdAt': at('03-01'), 'closedAt': at('03-07', 12), 'comments': [
                 {'author': {'login': 'o'}, 'createdAt': at('03-04'),
                  'body': f'{ROBOT} Claude Opus 5.5 (overview): claimed for chat "#23 · x"'}]},
        ]
        self.api = os.path.join(self.tmp, 'api')
        os.mkdir(self.api)
        self.write(os.path.join(self.api, 'repos_o_r_issues_18_events.json'),
                   [[{'event': 'closed', 'created_at': at('03-13')},
                     {'event': 'reopened', 'created_at': at('03-20')}]])
        self.write(os.path.join(self.api, 'repos_o_r_actions_runs.json'), [{'workflow_runs': [
            {'id': 1, 'head_sha': six[0], 'conclusion': 'failure', 'created_at': at('03-09', 11)},
            {'id': 2, 'head_sha': six[0], 'conclusion': 'success', 'created_at': at('03-09', 12)},
            {'id': 3, 'head_sha': 'f' * 40, 'conclusion': 'failure',
             'created_at': at('03-09', 12)}]}])
        self.areas = os.path.join(self.tmp, 'areas.json')
        self.write(self.areas, {'plugins/core/': 'core', 'tests/': 'tests and tools'})

    def write(self, path, data):
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False)

    def git(self, cwd, *args, env=None):
        e = dict(self.env)
        if env:
            e.update(GIT_AUTHOR_DATE=env, GIT_COMMITTER_DATE=env)
        r = subprocess.run(['git', '-C', cwd, *args], capture_output=True, text=True, env=e)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def commit(self, message, name, when):
        with open(os.path.join(self.repo, name), 'a', encoding='utf-8') as f:
            f.write(message + '\n')
        self.git(self.repo, 'add', name)
        self.git(self.repo, 'commit', '-q', '-m', message, env=when)
        return self.git(self.repo, 'rev-parse', 'HEAD')

    def land(self, number, issue, commits, merged, lines=10, path='docs/d.md', body='',
             created=None):
        """A pull request from agent/<issue>-x, merged with a merge commit; returns its oids.
        A commit given as ('revert', when[, sha]) reverts sha, or the branch's previous one."""
        branch = f'agent/{issue}-pr{number}'
        self.git(self.repo, 'checkout', '-q', '-b', branch, 'main')
        oids, listed = [], []
        for c in commits:
            if c[0] == 'revert':
                self.git(self.repo, 'revert', '--no-edit', c[2] if len(c) > 2 else oids[-1],
                         env=c[1])
                oid = self.git(self.repo, 'rev-parse', 'HEAD')
            else:
                oid = self.commit(c[0], f'f{number}.txt', c[1])
            oids.append(oid)
            message = self.git(self.repo, 'show', '-s', '--format=%B', oid)
            head, _, rest = message.partition('\n')
            listed.append({'oid': oid, 'authoredDate': c[1], 'committedDate': c[1],
                           'messageHeadline': head, 'messageBody': rest.strip()})
        self.git(self.repo, 'checkout', '-q', 'main')
        self.git(self.repo, 'merge', '-q', '--no-ff', '-m',
                 f'Merge pull request #{number} from x/{branch}', branch, env=merged)
        merge = self.git(self.repo, 'rev-parse', 'HEAD')
        self.pulls.append({
            'number': number, 'title': f'pull {number}', 'body': body,
            'author': {'login': 'author', 'is_bot': False},
            'createdAt': created or commits[0][1], 'mergedAt': merged,
            'mergeCommit': {'oid': merge}, 'headRefName': branch, 'commits': listed,
            'comments': [], 'reviews': [], 'additions': lines, 'deletions': 0,
            'files': [{'path': path, 'additions': lines, 'deletions': 0}]})
        return oids

    def run_measures(self, *extra, issues=None, prs=None, exits=0, api=None, **stub):
        prs_path = os.path.join(self.tmp, 'prs.json')
        issues_path = os.path.join(self.tmp, 'issues.json')
        self.write(prs_path, self.pulls if prs is None else prs)
        self.write(issues_path, self.issues if issues is None else issues)
        self.out = os.path.join(self.tmp, 'out', 'candidates.json')
        env = dict(self.env, AGENTIC_GITHUB_FLOW_GH=json.dumps([sys.executable, self.stub()]),
                   STUB_LOG=os.path.join(self.tmp, 'gh.log'), STUB_PRS=prs_path,
                   STUB_ISSUES=issues_path, STUB_API=api or self.api, **stub)
        r = subprocess.run([sys.executable, MEASURES, '-C', self.repo, '-R', 'o/r', *self.ARGS,
                            '--out', self.out, *extra],
                           capture_output=True, text=True, encoding='utf-8', env=env)
        self.assertEqual(r.returncode, exits, r.stderr)
        if exits:
            self.assertEqual(r.stdout, '')
            return r.stderr
        with open(self.out, encoding='utf-8') as f:
            data = json.load(f)
        return r.stdout, {x['id']: x for x in data['landings']}, data

    def stub(self):
        path = os.path.join(self.tmp, 'gh_stub.py')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(MEASURES_STUB)
        return path

    def many_issues(self, n):
        """The class's issues and <n> closed ones; the first and the last are bug issues that
        name pull request 10, so a list that loses either end loses a candidate."""
        start = datetime.datetime(2026, 3, 18, tzinfo=datetime.timezone.utc)
        found = []
        for i in range(n):
            opened = (start + datetime.timedelta(minutes=i)).strftime('%Y-%m-%dT%H:%M:%SZ')
            found.append({'number': 1000 + i, 'title': 'x', 'labels': [], 'createdAt': opened,
                          'closedAt': opened, 'comments': [], 'body': ''})
        for i in (0, n - 1):
            found[i].update(labels=[{'name': 'bug'}], body='Caused by #10.')
        return self.issues + found

    def test_more_than_1000_issues_are_each_read_once(self):
        _, found, data = self.run_measures(issues=self.many_issues(1100))
        self.assertEqual([e['source'] for e in found['pr#10']['escape_candidates']],
                         ['issue#1000', 'issue#2099'])
        # 18 and 23 of the class's own issues are closed in the after-period too
        self.assertEqual(data['read']['closed_issues'],
                         {'all': 1102, 'before': 0, 'after': 1102})
        self.assertEqual(data['read']['merged_pull_requests'],
                         {'all': 14, 'before': 3, 'after': 9})

    def test_a_row_with_more_than_a_page_of_nested_rows(self):
        # 150 commits, the last a fix-up; 130 comments, the last with the findings
        prs = [dict(p) for p in self.pulls]
        ten = next(p for p in prs if p['number'] == 10)
        ten['commits'] = ten['commits'] + [
            {'oid': f'{i:040x}', 'authoredDate': at('03-16', 11), 'committedDate':
             at('03-16', 11), 'messageHeadline': 'fixup! ten' if i == 149 else 'more',
             'messageBody': ''} for i in range(1, 150)]
        ten['comments'] = [comment('o', 'x') | {'createdAt': at('03-16')}] * 129 + [
            comment('r', f'{ROBOT} Claude (review): Findings at {"a" * 40}\n\n1. one\n')
            | {'createdAt': at('03-16', 12)}]
        _, found, _ = self.run_measures(prs=prs)
        self.assertEqual(len(found['pr#10']['commits']), 150)
        self.assertEqual(found['pr#10']['caught_candidates'],
                         {'fixups': [f'{149:040x}'], 'findings_items': 1, 'ci_failures': []})
        why = self.run_measures(prs=prs, exits=2, STUB_CUT='nested')
        self.assertIn('read 129 of 130 rows of the comments of #10', why)

    def test_more_runs_than_github_counts(self):
        # a list stops at 1,000 runs and its total at 2,500
        api = os.path.join(self.tmp, 'many-runs')
        shutil.copytree(self.api, api)
        six = next(p for p in self.pulls if p['number'] == 6)['commits'][0]['oid']
        first = datetime.datetime(2026, 3, 9, tzinfo=datetime.timezone.utc)
        runs = [{'id': i, 'head_sha': six if i in (0, 2600) else 'f' * 40,
                 'conclusion': 'failure', 'created_at':
                 (first + datetime.timedelta(seconds=i)).strftime('%Y-%m-%dT%H:%M:%SZ')}
                for i in range(2601)]
        self.write(os.path.join(api, 'repos_o_r_actions_runs.json'), [{'workflow_runs': runs}])
        _, found, _ = self.run_measures(api=api)
        self.assertEqual(found['pr#6']['caught_candidates']['ci_failures'], [0, 2600])

    def test_what_is_cut_off_or_refused_is_an_error(self):
        self.assertIn('read 13 of the 14 merged pull requests',
                      self.run_measures(exits=2, STUB_CUT='search'))
        # the same second holds more than one search returns: no window can split it
        same = [dict(i, createdAt=at('03-18'), closedAt=at('03-18'))
                for i in self.many_issues(1100)]
        self.assertIn('GitHub returns at most 1000', self.run_measures(issues=same, exits=2))
        self.assertIn('exceeds the maximum limit', self.run_measures(exits=2, STUB_NODES='900'))
        # events that fail are no "never reopened"; an issue that does not exist is
        self.assertIn('cannot list the events of issue #11: gh: gh: API rate limit',
                      self.run_measures(exits=2, STUB_REFUSE='issues/11/events'))
        _, _, data = self.run_measures(STUB_FLAKY=os.path.join(self.tmp, 'flaky'))  # one 502
        self.assertIn(11, data['events_unread'])
        self.assertNotIn(18, data['events_unread'])

    def test_a_renamed_repository_is_read_under_its_name_today(self):
        _, _, data = self.run_measures(STUB_NAME='new/name')
        self.assertEqual(data['read']['merged_pull_requests']['all'], 14)
        self.assertEqual(data['repository'], 'new/name')

    def test_an_issue_opened_in_the_span_is_read_in_any_state(self):
        # open, closed in the span, closed after the report's day: each is a candidate
        for closed in (None, at('03-20'), at('04-25')):
            bug = {'number': 40, 'title': 'x', 'body': 'Caused by #10.', 'closedAt': closed,
                   'labels': [{'name': 'bug'}], 'createdAt': at('03-19'), 'comments': []}
            _, found, _ = self.run_measures(issues=self.issues + [bug])
            self.assertEqual([e['source'] for e in found['pr#10']['escape_candidates']],
                             ['issue#40'], closed)

    def test_commits_of_one_second_keep_their_order(self):
        # from a set they came in another order each run, and the commits after the first
        # review are counted by that order
        sys.path.insert(0, os.path.join(ROOT, 'plugins', 'core', 'scripts'))
        from verify_measures import commit_index, from_issue
        repo = os.path.join(self.tmp, 'one-second')
        self.git(self.tmp, 'init', '-q', '-b', 'main', repo)
        oids = []
        for i in range(8):
            self.git(repo, 'commit', '-q', '--allow-empty', '-m', f'{i} (#50)', env=at('03-10'))
            oids.append(self.git(repo, 'rev-parse', 'HEAD'))
        index = commit_index(repo, 'main', datetime.datetime(2026, 3, 1,
                                                             tzinfo=datetime.timezone.utc))
        landed = comment('r', f'{ROBOT} Claude (reviewer): Landed on local main at {oids[-1]}: x')
        found = from_issue(repo, {'number': 50}, landed, index)
        self.assertEqual([c['oid'] for c in found['commits']], oids)

    def test_a_claim_on_an_issue_opened_before_the_span(self):
        # still open, or closed later: not in the closed list, so asked by its number
        for closed in (None, at('04-21')):
            issues = [i for i in self.issues if i['number'] != 23] + [
                {'number': 23, 'title': 'old', 'body': '', 'labels': [],
                 'createdAt': '2026-01-05T10:00:00Z', 'closedAt': closed, 'comments': []}]
            api = os.path.join(self.tmp, f'claims-{bool(closed)}')
            shutil.copytree(self.api, api)
            self.write(os.path.join(api, 'repos_o_r_issues_23_comments.json'), [[
                {'user': {'login': 'o'}, 'created_at': at('03-04'),
                 'body': f'{ROBOT} Claude (overview): claimed for chat "#23 · x"'}]])
            _, found, _ = self.run_measures(issues=issues, api=api)
            self.assertEqual(found['pr#32']['work_started'], at('03-04'))

    def test_periods_and_what_is_left_out(self):
        _, found, data = self.run_measures()
        self.assertEqual((data['before']['start'], data['after']['end']),
                         ('2026-02-09T00:00:00Z', '2026-03-25T00:00:00Z'))
        period = {k: (v['period'], v['status']) for k, v in found.items()}
        for n in (1, 2, 3):
            self.assertEqual(period[f'pr#{n}'], ('before', 'counted'), n)
        for n in (5, 6, 7, 8, 10, 34, 35):
            self.assertEqual(period[f'pr#{n}'], ('after', 'counted'), n)
        # work started before the transition, landed after its start
        self.assertEqual(period['pr#4'], ('transition', 'transition'))
        # its claim comment (03-04) is earlier than its first commit (03-06)
        self.assertEqual(found['pr#32']['work_started'], '2026-03-04T10:00:00Z')
        self.assertEqual(period['pr#32'], ('transition', 'transition'))
        # landed 04-15: W has not elapsed on 04-20
        self.assertEqual(period['pr#9'], ('after', 'W not elapsed'))
        self.assertEqual(period['pr#31'], ('after', 'excluded: bot'))

    def test_a_revert_across_landings_is_an_escape_candidate(self):
        _, found, _ = self.run_measures()
        escapes = found['pr#1']['escape_candidates']
        self.assertEqual([e['source'] for e in escapes], ['pr#3'])
        self.assertIn('revert', escapes[0]['signals'])

    def test_a_revert_inside_the_same_issue_is_rework(self):
        _, found, _ = self.run_measures()
        # across two landings of one issue: rework of the reverted one, and no reference
        self.assertEqual(found['pr#34']['escape_candidates'], [])
        self.assertEqual(found['pr#34']['rework']['reverts_inside'], 1)
        two = found['pr#2']
        self.assertEqual(two['escape_candidates'], [])
        self.assertEqual(two['rework'], {'commits_after_first_review': 2, 'findings_rounds': 1,
                                         'reverts_inside': 1})
        self.assertEqual(two['caught_candidates']['findings_items'], 2)

    def test_missed_by_a_reopen_and_a_bug_issue_are_found(self):
        _, found, data = self.run_measures()
        five = {e['source']: e for e in found['pr#5']['escape_candidates']}
        self.assertEqual(sorted(five), ['pr#6', 'pr#7'])
        self.assertEqual(five['pr#6']['signals'], ['reference'])
        self.assertEqual(five['pr#6']['missed_by'], ['review'])
        self.assertEqual(five['pr#7']['signals'], ['missed-by'])
        self.assertEqual(five['pr#7']['missed_by'], ['gate-ci'])
        eight = {e['source']: e['signals'] for e in found['pr#8']['escape_candidates']}
        self.assertEqual(eight, {'issue#18 reopened': ['reopen'], 'issue#30': ['bug issue']})
        # issue 31 names #10 but is no bug
        self.assertEqual(found['pr#10']['escape_candidates'], [])

    def test_caught_candidates_and_the_control_set(self):
        _, found, _ = self.run_measures()
        self.assertEqual(found['pr#8']['caught_candidates']['fixups'],
                         [found['pr#8']['commits'][1]])
        self.assertEqual(found['pr#6']['caught_candidates']['ci_failures'], [1])
        control = sorted(k for k, v in found.items() if v['control'])
        self.assertEqual(control, ['pr#10', 'pr#3', 'pr#34', 'pr#35', 'pr#6', 'pr#7'])

    def test_strata(self):
        _, found, _ = self.run_measures('--areas', self.areas)
        self.assertEqual((found['pr#1']['size'], found['pr#1']['area']), ('<=50', 'core'))
        self.assertEqual((found['pr#2']['size'], found['pr#2']['area']),
                         ('51-300', 'tests and tools'))
        self.assertEqual((found['pr#5']['size'], found['pr#5']['area']), ('>300', 'core'))
        self.assertEqual(found['pr#6']['area'], 'other')

    def test_aggregates_only_and_a_cell_under_5(self):
        out, _, _ = self.run_measures('--second-split', '2026-03-10')
        self.assertIn('| before | all | <5 |', out)
        self.assertIn('| after | all | 7 | 4 | 1 | 2 | 1 | 0 | 1 | 5 | 1 | 0 | 1 |', out)
        # 6 landings of at most 50 lines, but the one over 300 would be the `all` row minus
        # them: both print <5
        self.assertIn('| after | >300 | <5 |', out)
        self.assertIn('| after | <=50 | <5 |', out)
        # the second split stays in the --out file: one table on stdout, none to subtract
        self.assertEqual(out.count('| Period | Stratum |'), 1)
        self.assertNotIn('Second split', out)
        self.assertIn('is in the --out file only', out)
        self.assertIn('| after | 0 | 1 | 1 | 0 |', out)  # misses per stage
        self.assertNotIn('pr#', out)
        self.assertNotIn('#15', out)
        self.assertIn('Defaults where the data leave a count open: no claim comment', out)

    def test_the_second_split(self):
        _, found, _ = self.run_measures('--second-split', '2026-03-10',
                                        '--exclude-issues', '#20,99')
        self.assertEqual(found['pr#10']['status'], 'excluded: issue')
        self.assertEqual(found['pr#6']['period_second'], 'transition')
        self.assertEqual(found['pr#7']['period_second'], 'after')
        self.assertEqual(found['pr#6']['period'], 'after')

    def test_a_revert_names_its_own_issues_outside_the_quoted_subject(self):
        # git quotes the reverted subject, a squash commit repeats it as a bullet: neither is
        # the reverting change's own issue
        sys.path.insert(0, os.path.join(ROOT, 'plugins', 'core', 'scripts'))
        from verify_measures import own_issues
        self.assertEqual(own_issues('Revert "one (#11)"\n\nThis reverts commit abc1234.'), set())
        self.assertEqual(own_issues('squashed (#13)\n\n* Revert "one (#11)"\n\n'
                                    'This reverts commit abc1234.'), {13})
        # the core rules end a subject with its own issue
        self.assertEqual(own_issues('Revert "one (#11)" (#13)\n\nThis reverts commit '
                                    'abc1234.'), {13})

    def test_findings_items_are_the_outermost_items(self):
        sys.path.insert(0, os.path.join(ROOT, 'plugins', 'core', 'scripts'))
        from verify_measures import findings_items
        body = (f'{ROBOT} Claude (review): Findings at {"a" * 40}\n\n1. one\n   - scenario\n'
                '   - fix\n2. two\n   - fix\n')
        self.assertEqual(findings_items({'comments': [comment('r', body)]}), 2)
        self.assertEqual(findings_items({'comments': [comment(
            'r', f'{ROBOT} Claude (review): Findings at {"a" * 40}\n\nno list\n')]}), 1)

    def test_a_landing_on_local_main(self):
        # issue 12 landed on local main: its commits are those naming (#12) up to the
        # landing's commit
        landed = f'{ROBOT} Claude (reviewer): Landed on local main at {self.c3[:9]}: x'
        issues = [{'number': 12, 'title': 'two', 'body': '', 'labels': [],
                   'createdAt': at('02-12'), 'closedAt': at('02-14'), 'comments': [
                       comment('reviewer', f'{ROBOT} Claude (review): Findings at {self.c2}\n\n'
                                           '1. one\n') | {'createdAt': at('02-13', 16)},
                       comment('reviewer', landed) | {'createdAt': at('02-14')}]}]
        _, found, _ = self.run_measures(prs=[], issues=issues)
        twelve = found['issue#12']
        self.assertEqual((twelve['kind'], twelve['period'], twelve['status']),
                         ('local-main', 'before', 'counted'))
        self.assertEqual(len(twelve['commits']), 3)
        self.assertEqual(twelve['rework'], {'commits_after_first_review': 1,
                                            'findings_rounds': 1, 'reverts_inside': 1})


if __name__ == '__main__':
    unittest.main()
