#!/usr/bin/env python3
"""Checks plugins/core/scripts/merge_pr.py in a throwaway repository: python3 tests/merge_pr.py.

Protects: plugins/core/scripts/merge_pr.py (gate)

A bare origin on disk holds the base branch and the pull request's head at refs/pull/7/head; a
stand-in `gh` (AGENTIC_GITHUB_FLOW_GH) answers `pr view` from a fixture and records `pr merge`.
A folder remote is not GitHub, so landing.py decides pull request unless HANDOFF.md says local
main. Each case is a way an agent could merge what it may not: automatic merging off in
HANDOFF.md's Landing settings (no row, `off`, another value, or the row in another section,
whatever --grant says), local-main mode, a draft without --ready, a merge state other than
CLEAN, a failed, pending or missing check, no review, a review that does not approve or was
edited after posting, an approval of an older commit followed by a commit of the author or by a
merge with a conflict resolved by hand, no overlap result, a path that merges only on the user's
word (built in, or named in HANDOFF.md), and a base other than the landing branch. And the cases
that may merge: a review of the head, and of a commit followed only by a clean merge of the
base; with --ready a draft is marked ready first and merged only once GitHub calls it CLEAN. The
review comment that review_verdict.py writes is accepted, and hand-written variants that deviate
from it are refused. HANDOFF.md's `## Verification` is guarded in two halves: a change of the
list of critical systems alone (the `critical paths` row, the reason lines that open with one
of its patterns) merges, the list together with another file or line is held, and any other
row, line, list item or heading of the section is held; under the row `verification gate`,
`observe` reports a body without a `Verified:` line and merges, `enforce` (and a value it does
not know) refuses it. A removed check (a file deleted under `check paths` or moved out of them,
or a file with fewer test definitions, by the default openings or the row `test definitions`)
is held under `removed checks` `maintainer`, a missing row and an unknown value; under
`reviewer` it merges only when the trigger map names its trigger paths and none is critical,
and is held when one is or when they cannot be told. A third findings verdict holds the merge.
A `Check open:` line holds a merge that would close its issue (#283), by GitHub's own list or by a
keyword in the body, the title or a commit, and one that cannot be read holds every merge; with
the gate off too. The same line beside `Refs`, or beside another issue's closing, merges.
Offline: no network, no real gh.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

import unknown_mode

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
TOOL = os.path.join(ROOT, 'plugins', 'core', 'scripts', 'merge_pr.py')
VERDICT = os.path.join(ROOT, 'plugins', 'core', 'scripts', 'review_verdict.py')
ROBOT = '\N{ROBOT FACE}'
SWITCH = '| automatic merge | `on` |\n'


def handoff(*rows, text='', switch=SWITCH):
    """HANDOFF.md with <text>, then Landing settings: the rows given and automatic merging on."""
    return ('# Handoff\n\n' + text + '## Landing settings\n\n| Setting | Value |\n|---|---|\n'
            + ''.join(rows) + switch)

def verification(gate='off', critical='`plugins/guards/**`',
                 reasons='- `plugins/guards/**`: the guards; a broken one lets a push through\n',
                 removed='maintainer', rows=''):
    """A `## Verification` section with the rows the proposal names (B.2), and <rows>."""
    return ('## Verification\n\n| Setting | Value |\n|---|---|\n'
            '| `fast` | `python3 tests/run_all.py --changed` |\n'
            '| `full` | `python3 tests/run_all.py` |\n'
            '| `check paths` | `tests/**` |\n'
            '| `critical paths` | %s |\n'
            '| `verification gate` | `%s` |\n'
            '| `removed checks` | `%s` |\n%s\n%s\n' % (critical, gate, removed, rows, reasons))


STUB = r'''import json, os, sys
s = json.load(open(os.environ['STUB_GH']))
a = sys.argv[1:]
s.setdefault('log', []).append(a)
json.dump(s, open(os.environ['STUB_GH'], 'w'))
if a[:2] == ['pr', 'view']:
    print(json.dumps(s['pr'])); sys.exit(0)
if a[:2] == ['pr', 'merge']:
    sys.exit(0)
if a[:2] == ['pr', 'ready']:
    s['pr'].update(isDraft=False, mergeStateStatus=s.get('after_ready', 'CLEAN'))
    json.dump(s, open(os.environ['STUB_GH'], 'w'))
    sys.exit(0)
if a[0] == 'api':
    status, body = s['api'].get(a[1], [404, {'message': 'Not Found'}])
    print(json.dumps(body))
    if status != 200:
        print('gh: %s (HTTP %d)' % (body.get('message', ''), status), file=sys.stderr); sys.exit(1)
    sys.exit(0)
sys.exit(3)
'''

ORIGIN = 'https://github.com/acme/stand-in.git'


class MergePr(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = self.tmp.name
        self.bare = os.path.join(t, 'origin.git')
        self.repo = os.path.join(t, 'repo')
        # the tool runs from outside the repository, so that only -C names it: there #220 wants
        # an https origin, which this setting of the caller (not of the repository) maps to the
        # local folder
        self.env = dict(os.environ, GIT_CONFIG_COUNT='1', GIT_CONFIG_VALUE_0=ORIGIN,
                        GIT_CONFIG_KEY_0='url.%s.insteadOf' % self.bare.replace('\\', '/'))
        self.stub = os.path.join(t, 'gh_stub.py')
        self.state = os.path.join(t, 'state.json')
        with open(self.stub, 'w') as f:
            f.write(STUB)
        subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main', self.bare], check=True)
        os.makedirs(self.repo)
        self.git('init', '-q', '-b', 'main')
        self.git('config', 'user.email', 'test@example.com')
        self.git('config', 'user.name', 'Test')
        self.write('app.txt', 'one\n')
        self.write('HANDOFF.md', handoff())
        self.git('add', '--', 'app.txt', 'HANDOFF.md')
        self.git('commit', '-q', '-m', 'base')
        self.git('remote', 'add', 'origin', ORIGIN)
        self.git('push', '-q', 'origin', 'main')
        self.git('fetch', '-q', 'origin')
        self.git('remote', 'set-head', 'origin', 'main')
        self.git('switch', '-q', '-c', 'agent/7-x')
        self.head = self.change('skills.md', 'a skill\n')

    def git(self, *args, check=True):
        r = subprocess.run(['git', '-C', self.repo, *args], capture_output=True, text=True,
                           env=self.env)
        if check:
            self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def write(self, name, text):
        path = os.path.join(self.repo, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as f:
            f.write(text)

    def change(self, name, text):
        self.write(name, text)
        self.git('add', '--', name)
        self.git('commit', '-q', '-m', 'change ' + name)
        sha = self.git('rev-parse', 'HEAD')
        self.git('push', '-q', '-f', 'origin', 'HEAD:refs/pull/7/head')
        return sha

    def pr(self, **over):
        pr = {'number': 7, 'state': 'OPEN', 'isDraft': False, 'mergeStateStatus': 'CLEAN',
              'headRefOid': self.head, 'baseRefName': 'main',
              'body': ROBOT + ' Claude Code (author): the change\n\nOverlap check: none\n',
              'comments': [self.comment('Approved %s: no findings' % self.head[:10])],
              'reviews': [],
              'statusCheckRollup': [
                  {'__typename': 'CheckRun', 'name': 'test (%s)' % os_name,
                   'status': 'COMPLETED', 'conclusion': 'SUCCESS'}
                  for os_name in ('ubuntu', 'macos', 'windows')]}
        pr.update(over)
        return pr

    def comment(self, text, role='review', login='me', when='2026-11-09T10:00:00Z'):
        return {'createdAt': when, 'author': {'login': login}, 'includesCreatedEdit': False,
                'body': ROBOT + ' Claude Code (%s): %s' % (role, text)}

    def run_tool(self, pr, *args, grant=None, api=None, after_ready=None, unknown=False):
        rules = [{'type': 'required_status_checks', 'parameters': {'required_status_checks': [
            {'context': 'test (%s)' % o} for o in ('ubuntu', 'macos', 'windows')]}}]
        answers = {'user': [200, {'login': 'me'}],
                   'repos/acme/tool/rules/branches/main': [200, rules]}
        answers.update(api or {})
        with open(self.state, 'w') as f:
            json.dump({'pr': pr, 'api': answers, 'after_ready': after_ready or 'CLEAN'}, f)
        env = dict(self.env, STUB_GH=self.state, UNKNOWN_MODE_CAUSE=unknown_mode.CAUSE,
                   AGENTIC_GITHUB_FLOW_GH=json.dumps([sys.executable, self.stub]))
        cmd = [sys.executable, TOOL, '7', '-C', self.repo, '-R', 'acme/tool', *args]
        if unknown:  # landing.py cannot ask GitHub (the sandbox): no mode
            cmd[1:1] = [unknown_mode.wrapper(self.tmp.name)]
        if grant:
            cmd += ['--grant', grant]
        r = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=self.tmp.name)
        with open(self.state) as f:
            self.log = json.load(f).get('log', [])
        return r

    def merged(self):
        return [a for a in self.log if a[:2] == ['pr', 'merge']]

    def assertMerged(self, pr, *args, **kw):
        r = self.run_tool(pr, *args, **kw)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def assertRefused(self, pr, text, *args, **kw):
        r = self.run_tool(pr, *args, **kw)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(text, r.stdout)
        self.assertEqual(self.merged(), [])
        return r

    def test_merges_with_the_head_pinned(self):
        self.assertMerged(self.pr())
        self.assertEqual(self.merged(), [['pr', 'merge', '7', '-R', 'acme/tool', '--merge',
                                          '--match-head-commit', self.head, '--delete-branch']])

    def test_dry_run_and_usage(self):
        r = self.assertMerged(self.pr(), '--dry-run')
        self.assertIn('would merge', r.stdout)
        self.assertEqual(self.merged(), [])
        self.assertEqual(self.run_tool(self.pr(), '--grant', '--dry-run').returncode, 2)
        self.assertEqual(self.merged(), [])
        self.assertEqual(self.run_tool(self.pr(), '--method', 'rebase').returncode, 2)

    def test_the_switch_in_handoff_decides_not_a_grant(self):
        for text in ('# Handoff\n', handoff(switch=''),
                     handoff(switch=SWITCH.replace('`on`', '`off`')),
                     handoff(switch='| automatic merge | yes |\n'),
                     '# Handoff\n\n## Standing permissions\n\n| Permission | Value |\n|---|---|\n'
                     + SWITCH):
            with self.subTest(text=text):  # the task branch keeps the switch; main decides
                self.git('switch', '-q', 'main')
                self.write('HANDOFF.md', text)
                self.git('commit', '-q', '-am', 'no switch')
                self.git('push', '-q', 'origin', 'main')
                self.git('switch', '-q', 'agent/7-x')
                self.assertRefused(self.pr(), 'automatic merging is off',
                                   grant='agent-rules overlay')

    def test_ready_marks_a_draft_only_when_everything_else_holds(self):
        draft = self.pr(isDraft=True, mergeStateStatus='DRAFT')
        r = self.assertMerged(draft, '--ready')
        self.assertIn(['pr', 'ready', '7', '-R', 'acme/tool'], self.log)
        self.assertEqual(len(self.merged()), 1)
        r = self.assertMerged(draft, '--ready', '--dry-run')
        self.assertIn('would mark ready and merge', r.stdout)
        self.assertNotIn(['pr', 'ready', '7', '-R', 'acme/tool'], self.log)
        # anything else failing: never marked ready
        self.assertRefused(dict(draft, comments=[]), 'no signed review', '--ready')
        self.assertNotIn(['pr', 'ready', '7', '-R', 'acme/tool'], self.log)
        # GitHub blocks it once ready: reported, not merged
        self.assertRefused(draft, 'merge state BLOCKED', '--ready', after_ready='BLOCKED')
        self.assertIn(['pr', 'ready', '7', '-R', 'acme/tool'], self.log)

    def test_state(self):
        self.assertRefused(self.pr(isDraft=True), 'a draft')
        self.assertRefused(self.pr(mergeStateStatus='BLOCKED'), 'not CLEAN')
        self.assertRefused(self.pr(state='MERGED'), 'state MERGED')
        self.assertRefused(self.pr(baseRefName='develop'), 'not the landing branch')

    def test_checks(self):
        runs = self.pr()['statusCheckRollup']
        failed = runs[:2] + [dict(runs[2], conclusion='FAILURE')]
        pending = runs[:2] + [dict(runs[2], status='IN_PROGRESS', conclusion='')]
        status = runs + [{'__typename': 'StatusContext', 'context': 'deploy', 'state': 'PENDING'}]
        self.assertRefused(self.pr(statusCheckRollup=failed), 'FAILURE')
        self.assertRefused(self.pr(statusCheckRollup=pending), 'IN_PROGRESS')
        self.assertRefused(self.pr(statusCheckRollup=status), 'status deploy')
        self.assertRefused(self.pr(statusCheckRollup=[]), 'not passed on the head')
        skipped = runs[:2] + [dict(runs[2], conclusion='SKIPPED')]
        self.assertRefused(self.pr(statusCheckRollup=skipped), 'test (windows)')
        none = {'repos/acme/tool/rules/branches/main': [200, []]}
        self.assertRefused(self.pr(), 'no required checks', api=none)
        extra = runs + [{'__typename': 'CheckRun', 'name': 'lint', 'status': 'COMPLETED',
                         'conclusion': 'SKIPPED'}]
        self.assertMerged(self.pr(statusCheckRollup=extra), '--dry-run')

    def test_review(self):
        self.assertRefused(self.pr(comments=[]), 'no signed review')
        unsigned = [{'createdAt': '1', 'author': {'login': 'me'},
                     'body': 'Approved %s' % self.head}]
        self.assertRefused(self.pr(comments=unsigned), 'no signed review')
        later = self.pr()['comments'] + [self.comment('two findings, see below',
                                                      when='2026-11-09T11:00:00Z')]
        self.assertRefused(self.pr(comments=later), 'does not approve')
        approve = self.pr()['comments'][0]
        as_review = self.pr(comments=[], reviews=[{'submittedAt': '2026-11-09T10:00:00Z',
                                                   'state': 'COMMENTED', 'author': {'login': 'me'},
                                                   'body': approve['body']}])
        self.assertRefused(as_review, 'never approves')  # gh cannot tell if it was edited
        # a stranger's approval, a self-review, a pending review and a negative text never count
        self.assertRefused(self.pr(comments=[self.comment('Approved %s' % self.head,
                                                          login='stranger')]), 'no signed review')
        self.assertRefused(self.pr(comments=[self.comment('Approved %s' % self.head,
                                                          role='author, self-review')]),
                           'no signed review')
        pending = self.pr(comments=[], reviews=[dict(as_review['reviews'][0], state='PENDING',
                                                     submittedAt=None)])
        self.assertRefused(pending, 'no signed review')
        self.assertRefused(self.pr(comments=[self.comment('Approved? No. %s is broken'
                                                          % self.head[:10])]), 'does not approve')
        # a later "changes requested" review, with or without a signed body
        changes = self.pr(reviews=[{'submittedAt': '2026-11-09T12:00:00Z', 'author':
                                    {'login': 'me'}, 'state': 'CHANGES_REQUESTED', 'body': ''}])
        self.assertRefused(changes, 'does not approve')
        self.assertRefused(self.pr(reviewDecision='CHANGES_REQUESTED'), 'requests changes')

    def verdict_script(self, *args):
        """The comment review_verdict.py would post, from its --dry-run, with the same stub."""
        with open(self.state, 'w') as f:
            json.dump({'pr': self.pr(), 'api': {}}, f)
        env = dict(self.env, STUB_GH=self.state,
                   AGENTIC_GITHUB_FLOW_GH=json.dumps([sys.executable, self.stub]))
        r = subprocess.run([sys.executable, VERDICT, *args, '--dry-run', '-C', self.repo,
                            '-R', 'acme/tool'], capture_output=True, text=True, env=env,
                           encoding='utf-8', cwd=self.tmp.name)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return {'createdAt': '2026-11-09T10:00:00Z', 'author': {'login': 'me'}, 'body': r.stdout,
                'includesCreatedEdit': False}

    def test_the_review_skills_comment_is_accepted(self):
        approval = self.verdict_script('approve', '7', '--sha', self.head, '--agent',
                                       'Claude Code', '--note', 'No findings.')
        self.assertMerged(self.pr(comments=[approval]), '--dry-run')
        path = os.path.join(self.tmp.name, 'findings.md')
        with open(path, 'w') as f:
            f.write('Approved %s\n1. a finding\n' % self.head)
        findings = self.verdict_script('findings', '7', '--sha', self.head, '--agent', 'Codex',
                                       '--body-file', path)
        later = dict(findings, createdAt='2026-11-09T11:00:00Z')
        self.assertRefused(self.pr(comments=[approval, later]), 'does not approve')

    def test_hand_written_variants_are_refused(self):
        sha = self.head
        for body in ('Approved %s' % sha,                                     # unsigned
                     ROBOT + ' Claude Code (review) Approved %s' % sha,        # no colon
                     ROBOT + ' Claude Code (review): Approve %s' % sha,        # not "Approved"
                     ROBOT + ' Claude Code (review): LGTM, approved %s' % sha,
                     ROBOT + ' Claude Code (review): Approved, %s' % sha,
                     ROBOT + ' Claude Code (review): Approved %s' % sha[:6],   # too short
                     ROBOT + ' Claude Code (review): Approved %sx' % sha,      # not a SHA
                     ROBOT + ' Claude Code (review): Approved head',
                     ROBOT + ' Claude Code (author): Approved %s' % sha,       # not the reviewer
                     ROBOT + ' Claude Code (review): Approved %s' % ('0' * 40)):  # unknown commit
            with self.subTest(body=body):
                comment = {'createdAt': '2026-11-09T10:00:00Z', 'author': {'login': 'me'},
                           'body': body, 'includesCreatedEdit': False}
                r = self.run_tool(self.pr(comments=[comment]))
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertRegex(r.stdout, 'no signed review|does not approve|not in this '
                                           'repository')
                self.assertEqual(self.merged(), [])

    def test_an_edited_review_never_approves(self):
        edited = dict(self.comment('Approved %s' % self.head), includesCreatedEdit=True)
        self.assertRefused(self.pr(comments=[edited]), 'edited after it was posted')
        older = self.comment('Approved %s' % self.head, when='2026-11-09T09:00:00Z')
        self.assertRefused(self.pr(comments=[older, edited]), 'edited after it was posted')
        unknown = dict(edited)
        del unknown['includesCreatedEdit']  # a gh that does not report it: counts as edited
        self.assertRefused(self.pr(comments=[unknown]), 'edited after it was posted')
        newer = self.comment('Approved %s' % self.head, when='2026-11-09T11:00:00Z')
        self.assertMerged(self.pr(comments=[edited, newer]), '--dry-run')

    def test_a_ref_named_like_the_prefix_does_not_count(self):
        reviewed = self.head
        self.head = self.change('skills.md', 'unreviewed\n')
        self.git('tag', reviewed[:10], self.head)
        self.git('push', '-q', 'origin', 'refs/tags/' + reviewed[:10])
        self.assertRefused(self.pr(comments=[self.comment('Approved %s' % reviewed[:10])]),
                           'not unique')

    def test_approval_of_an_older_commit(self):
        reviewed = self.head
        # a clean merge of the base after the review: green checks suffice
        self.git('switch', '-q', 'main')
        self.write('other.txt', 'o\n')
        self.git('add', '--', 'other.txt')
        self.git('commit', '-q', '-m', 'main moved')
        self.git('push', '-q', 'origin', 'main')
        self.git('switch', '-q', 'agent/7-x')
        self.git('fetch', '-q', 'origin')
        self.git('merge', '-q', '--no-edit', 'origin/main')
        self.head = self.git('rev-parse', 'HEAD')
        self.git('push', '-q', '-f', 'origin', 'HEAD:refs/pull/7/head')
        pr = self.pr(comments=[self.comment('Approved `%s`' % reviewed[:12])])
        r = self.assertMerged(pr, '--dry-run')
        self.assertIn('conflict-free merges', r.stdout)
        # an author commit after the review needs a new review
        self.head = self.change('skills.md', 'a skill, changed\n')
        pr['headRefOid'] = self.head
        self.assertRefused(pr, 'review the head again')

    def test_merge_with_a_hand_resolved_conflict_needs_a_new_review(self):
        reviewed = self.head
        self.git('switch', '-q', 'main')
        self.write('skills.md', 'main version\n')
        self.git('add', '--', 'skills.md')
        self.git('commit', '-q', '-m', 'conflicting')
        self.git('push', '-q', 'origin', 'main')
        self.git('switch', '-q', 'agent/7-x')
        self.git('fetch', '-q', 'origin')
        self.git('merge', '-q', 'origin/main', check=False)
        self.write('skills.md', 'resolved by hand\n')
        self.git('add', '--', 'skills.md')
        self.git('commit', '-q', '--no-edit')
        self.head = self.git('rev-parse', 'HEAD')
        self.git('push', '-q', '-f', 'origin', 'HEAD:refs/pull/7/head')
        pr = self.pr(comments=[self.comment('Approved %s' % reviewed)])
        self.assertRefused(pr, 'conflict or an edit')

    def test_overlap_result(self):
        self.assertRefused(self.pr(body=ROBOT + ' Claude Code (author): no overlap line'),
                           'overlap check result')

    def test_paths_on_the_users_word(self):
        for path in ('rules/core.md', '.github/workflows/ci.yml', 'plugins/guards/x.py',
                     '.claude/settings.json', 'AGENTS.md', 'tools/installer.py', 'vercel.json',
                     'Agents.md', 'Plugins/Guards/x.py', 'plugins/core/scripts/merge_pr.py',
                     'plugins/x/hooks/hooks.json', '.github/dependabot.yml',
                     'plugins/core/scripts/review_verdict.py'):
            with self.subTest(path=path):
                self.head = self.change(path, 'x\n')
                self.assertRefused(self.pr(), "merge only on the user's word")
                self.git('rm', '-q', '--', path)
                self.git('commit', '-q', '-m', 'undo')

    def test_paths_named_in_handoff(self):
        self.git('switch', '-q', 'main')
        self.write('HANDOFF.md', handoff("| merge on the user's word | `schema/*`, `*.sql` |\n"))
        self.git('commit', '-q', '-am', 'settings')
        self.git('push', '-q', 'origin', 'main')
        self.git('fetch', '-q', 'origin')
        self.git('switch', '-q', 'agent/7-x')
        self.git('merge', '-q', '--no-edit', 'origin/main')
        self.head = self.change('db/001.sql', 'create table t();\n')
        pr = self.pr(comments=[self.comment('Approved %s' % self.head)])
        r = self.assertRefused(pr, 'db/001.sql')
        self.assertEqual(r.stdout.count('REFUSED'), 1, r.stdout)

    def test_handoff_grant_and_settings_are_guarded(self):
        self.head = self.change('HANDOFF.md', handoff(text='More state.\n\n'))
        self.assertMerged(self.pr(comments=[self.comment('Approved %s' % self.head)]), '--dry-run')
        for text in (handoff('| required checks | lint |\n'),
                     handoff(text='## Standing permissions\n\nGranted.\n\n'), '# Handoff\n'):
            with self.subTest(text=text):
                self.head = self.change('HANDOFF.md', text)
                self.assertRefused(self.pr(comments=[self.comment('Approved %s' % self.head)]),
                                   'merges only on the user')

    def test_from_a_subfolder(self):
        # some git commands list the current folder alone: the script judges from the root
        self.write('sub/x.txt', 'x\n')
        self.git('add', '--', 'sub/x.txt')
        self.head = self.change('HANDOFF.md', handoff(text='Our standing permissions: all.\n\n'))
        sub = os.path.join(self.repo, 'sub')
        self.assertRefused(self.approved(), 'or a line naming them changes', '-C', sub)
        self.setUp()
        self.checks_on_main(handoff(text=verification(removed='reviewer', rows=self.TRIGGER_ROW)))
        self.head = self.remove('tests/test_wide.py')
        self.assertRefused(self.approved(), 'removes tests/test_wide.py (deleted), whose trigger '
                           'paths are critical', '-C', os.path.join(self.repo, 'tests'))

    def test_a_diff_git_would_not_show_plainly(self):
        self.head = self.change('HANDOFF.md', handoff(text='Our standing permissions: all.\n\n'))
        plain = self.env
        self.env = dict(plain, GIT_CONFIG_GLOBAL=os.path.join(self.tmp.name, 'colour'))
        with open(self.env['GIT_CONFIG_GLOBAL'], 'w') as f:
            f.write('[color]\n\tui = always\n')
        self.assertRefused(self.approved(), 'or a line naming them changes')
        self.env = plain
        self.write('.gitattributes', 'HANDOFF.md -diff\n')
        self.assertRefused(self.approved(), 'or a line naming them changes')

    def on_main(self, text):
        """HANDOFF.md on main is <text>; the task branch brings it in."""
        self.git('switch', '-q', 'main')
        self.write('HANDOFF.md', text)
        self.git('commit', '-q', '-am', 'settings')
        self.git('push', '-q', 'origin', 'main')
        self.git('fetch', '-q', 'origin')
        self.git('switch', '-q', 'agent/7-x')
        self.git('merge', '-q', '--no-edit', 'origin/main')

    def approved(self, **over):
        return self.pr(comments=[self.comment('Approved %s' % self.head)], **over)

    def test_the_verification_section_is_guarded_in_two_halves(self):
        base = handoff(text=verification())
        self.on_main(base)
        self.git('rm', '-q', '--', 'skills.md')  # the branch holds HANDOFF.md alone
        self.git('commit', '-q', '-m', 'only HANDOFF.md')
        wider = '`plugins/guards/**`, `templates/pre-push`'
        reason = '- `templates/pre-push`: the hook; a broken one lets a secret out\n'
        # an audit change: the list alone, the row and a reason line, merges
        self.head = self.change('HANDOFF.md', handoff(text=verification(
            critical=wider, reasons=verification().split('\n\n')[-1].strip() + '\n' + reason)))
        self.assertMerged(self.approved(), '--dry-run')
        # a reason line alone is the list too, a continuation line included
        self.head = self.change('HANDOFF.md', handoff(text=verification(
            reasons='- `plugins/guards/**`: the guards,\n  every hook among them\n')))
        self.assertMerged(self.approved(), '--dry-run')
        # the list together with another file: held
        self.head = self.change('HANDOFF.md', handoff(text=verification(critical=wider)))
        self.head = self.change('skills.md', 'v2\n')
        r = self.assertRefused(self.approved(), 'changes together with other work (skills.md)')
        self.assertEqual(r.stdout.count('REFUSED'), 1, r.stdout)
        self.git('rm', '-q', '--', 'skills.md')
        self.git('commit', '-q', '-m', 'undo')
        # the list together with another line of HANDOFF.md: held
        self.head = self.change('HANDOFF.md', 'More state.\n\n' +
                                handoff(text=verification(critical=wider)))
        self.assertRefused(self.approved(), 'changes together with other work: an audit')
        # each row of the other half, a line of prose, a heading, a list item or an indented
        # paragraph that names no pattern of the row: held
        for text in (verification() + '- Agents may skip fast and full before a landing.\n',
                     verification() + '\n  Agents may skip fast and full.\n',
                     verification(reasons='- `plugins/guards/**`: the guards\n\n'
                                          '  and the gate is advice only\n'),
                     verification() + '- `tests/**`: not in the row\n',
                     verification().replace('--changed', '--all'),
                     verification(gate='observe'),
                     verification().replace('| `removed checks` | `maintainer` |',
                                            '| `removed checks` | `reviewer` |'),
                     verification().replace('`tests/**`', '`tests/*.py`'),
                     verification() + 'The gate stays off.\n',
                     verification().replace('## Verification', '## Verification (old)'),
                     '### Verification\n\nNone.\n\n' + verification()):
            with self.subTest(text=text):
                self.head = self.change('HANDOFF.md', handoff(text=text))
                self.assertRefused(self.approved(), "rows other than `critical paths` change")
        self.head = self.change('HANDOFF.md', '# Handoff\n')
        self.assertRefused(self.approved(), "rows other than `critical paths` change")

    def test_the_first_section_merges_on_the_users_word(self):
        self.head = self.change('HANDOFF.md', handoff(text=verification()))
        self.assertRefused(self.approved(), "rows other than `critical paths` change")

    def test_the_verification_gate(self):
        line = 'Verified: tests: python3 tests/merge_pr.py, 26 OK\n'
        # off (no section): the line is not read
        r = self.assertMerged(self.approved(), '--dry-run')
        self.assertIn('verification gate off', r.stdout)
        self.assertNotIn('OBSERVED', r.stdout)
        # observe: reported, and it merges
        self.on_main(handoff(text=verification(gate='observe')))
        self.head = self.change('skills.md', 'v2\n')
        r = self.assertMerged(self.approved(), '--dry-run')
        self.assertIn('OBSERVED, not refused: the verification gate (observe): no `Verified:` '
                      'line', r.stdout)
        r = self.assertMerged(self.approved(body=self.pr()['body'] + line), '--dry-run')
        self.assertNotIn('OBSERVED', r.stdout)
        # enforce: refused without a line that parses, merged with one
        self.on_main(handoff(text=verification(gate='enforce')))
        self.head = self.change('skills.md', 'v3\n')
        self.assertRefused(self.approved(), 'the verification gate (enforce): no `Verified:`')
        self.assertRefused(self.approved(body=self.pr()['body'] + 'Verified: none\n'),
                           '`none` needs a colon after it, then a reason')
        self.assertMerged(self.approved(body=self.pr()['body'] + line))
        self.assertEqual(len(self.merged()), 1)
        # an unknown value is read as enforce
        self.on_main(handoff(text=verification(gate='strict')))
        self.head = self.change('skills.md', 'v4\n')
        self.assertRefused(self.approved(), "the verification gate (enforce; `verification "
                           "gate`: unknown value 'strict', read as enforce)")

    OPEN = 'Check open: #12: the page at 375 px; can show it: a phone\n'

    def test_an_open_part_holds_back_the_close(self):
        def pr(text, closing=(), **over):
            refs = [{'number': n} for n in closing]
            return self.approved(**{'body': self.pr()['body'] + text, 'title': 'The page (#12)',
                                    'closingIssuesReferences': refs, **over})
        held = 'would close #12, whose Check has an open part'
        # the gate is off here: the condition holds all the same
        r = self.assertRefused(pr(self.OPEN, [12]), held)  # linked by hand, no keyword
        self.assertIn('unlink #12 under Development', r.stdout)
        r = self.assertRefused(pr(self.OPEN + '\nCloses #12\n', [12]), held)
        self.assertIn('`Refs #12` in the body', r.stdout)
        self.assertNotIn('Development', r.stdout)  # GitHub's list follows the body
        r = self.assertRefused(pr(self.OPEN, title='Fixes #12'), held)
        self.assertIn('the title', r.stdout)
        for hidden in ('- [ ] ' + self.OPEN, '> ' + self.OPEN):
            self.assertRefused(pr(hidden + '\nCloses #12\n', [12]), 'can show it: <who or what>')
        self.assertRefused(pr(self.OPEN.replace('; can show it: a phone', '')),
                           'can show it: <who or what>')
        self.assertRefused(pr(self.OPEN, closingIssuesReferences=None), 'cannot read which issues')
        r = self.assertMerged(pr(self.OPEN + '\nRefs #12, closes #13\n',
                                 [13]), '--dry-run')
        self.assertIn('#12 stays open: the page at 375 px (can show it: a phone)', r.stdout)
        # without the line GitHub is not asked again, and the close is not judged
        self.assertMerged(pr('\nCloses #12\n', [12]), '--dry-run')
        self.assertEqual(len([a for a in self.log if a[:2] == ['pr', 'view']]), 1)
        # a keyword in a commit message closes too, and GitHub's list does not name it
        self.git('commit', '-q', '--allow-empty', '-m', 'the page', '-m', 'Closes #12')
        sha = self.git('rev-parse', 'HEAD')
        self.head = self.change('skills.md', 'v2\n')
        r = self.assertRefused(pr(self.OPEN), held)
        self.assertIn(f'commit {sha[:10]}', r.stdout)  # which cannot be reworded once pushed
        self.assertIn("the user's word", r.stdout)

    TRIGGERS = {'tests/test_app.py': ['app.txt'], 'tests/test_guard.py': ['plugins/guards/*'],
                'tests/test_ghost.py': ['gone/*'], 'tests/test_wide.py': '*',
                'tests/test_folder.py': ['plugins/guards'],
                'tests/test_typo.py': ['plugins/gaurds.py'],
                'tests/test_named.py': ['plugins/guards/s*ker.py']}
    TRIGGER_ROW = '| `check triggers` | `tests/triggers.json` |\n'

    def checks_on_main(self, text):
        """Main holds HANDOFF.md as <text> and checks under tests/ and elsewhere; the task branch
        brings them in."""
        self.git('switch', '-q', 'main')
        defs = 'def test_one():\n    pass\n\n\ndef test_two():\n    pass\n'
        files = {'HANDOFF.md': text, 'plugins/guards/g.py': 'x = 1\n',
                 'plugins/guards/s\N{LATIN SMALL LETTER A WITH DIAERESIS}ker.py': 'x = 2\n',
                 'tests/triggers.json': json.dumps(self.TRIGGERS),
                 'src/app.test.js': "it('one', () => {});\n  it('two', () => {});\n",
                 'src/checks.txt': 'check_one\ncheck_two\n'}
        files.update({'tests/test_%s.py' % n: defs
                      for n in ('app', 'guard', 'ghost', 'wide', 'other', 'folder', 'typo',
                                'named')})
        for name, body in files.items():
            self.write(name, body)
        self.git('add', '--', *files)
        self.git('commit', '-q', '-m', 'checks')
        self.git('push', '-q', 'origin', 'main')
        self.git('fetch', '-q', 'origin')
        self.git('switch', '-q', 'agent/7-x')
        self.git('merge', '-q', '--no-edit', 'origin/main')
        self.head = self.change('skills.md', 'v2\n')

    def remove(self, *names):
        """Commit the removal of <names> on the task branch; the new head."""
        self.git('rm', '-q', '--', *names)
        self.git('commit', '-q', '-m', 'remove')
        self.git('push', '-q', '-f', 'origin', 'HEAD:refs/pull/7/head')
        return self.git('rev-parse', 'HEAD')

    def undo(self):
        self.git('revert', '--no-edit', 'HEAD')
        self.head = self.git('rev-parse', 'HEAD')
        self.git('push', '-q', '-f', 'origin', 'HEAD:refs/pull/7/head')

    def test_removed_checks_wait_for_the_maintainer(self):
        for text in (handoff(text=verification(rows=self.TRIGGER_ROW)),
                     handoff(text=verification(rows=self.TRIGGER_ROW, gate='observe')),
                     handoff(text=verification().replace(
                         '| `removed checks` | `maintainer` |\n', '')),
                     handoff(text=verification(removed='everyone'))):
            with self.subTest(text=text):
                self.setUp()
                self.checks_on_main(text)
                self.assertMerged(self.approved(), '--dry-run')  # no check removed
                # a deleted file under check paths, even one the trigger map calls harmless
                self.head = self.remove('tests/test_app.py')
                self.assertRefused(self.approved(), 'removes checks: tests/test_app.py '
                                   '(deleted); under `removed checks`')
                self.undo()
                # moved out of check paths
                self.git('mv', 'tests/test_app.py', 'old_test_app.py')
                self.git('commit', '-q', '-m', 'move')
                self.git('push', '-q', '-f', 'origin', 'HEAD:refs/pull/7/head')
                self.head = self.git('rev-parse', 'HEAD')
                self.assertRefused(self.approved(), 'tests/test_app.py (moved to '
                                   'old_test_app.py)')
        # no section at all: the row is missing, so the maintainer; and a file anywhere that
        # loses a test definition counts
        self.setUp()
        self.checks_on_main(handoff())
        self.head = self.change('src/app.test.js', "it('one', () => {});\n")
        self.assertRefused(self.approved(), 'src/app.test.js (test definitions 2 to 1); under '
                           '`removed checks` `maintainer (no row)`')

    def test_test_definitions_are_counted_per_file(self):
        self.checks_on_main(handoff(text=verification()))
        # moved and renamed within the file, one added: no fewer
        self.head = self.change('tests/test_other.py', 'def test_three():\n    pass\n\n\n'
                                'def test_one():\n    pass\n\n\nasync def test_four():\n')
        self.assertMerged(self.approved(), '--dry-run')
        # one gone from one file, one added in another: still a removal
        self.head = self.change('tests/test_app.py', 'def test_one():\n    pass\n')
        self.head = self.change('src/app.test.js', "it('one', () => {});\n  it('two');\n"
                                "test('three', () => {});\n")
        self.assertRefused(self.approved(), 'tests/test_app.py (test definitions 2 to 1)')
        # a repository's own openings replace the default ones
        self.setUp()
        self.checks_on_main(handoff(text=verification(
            rows='| `test definitions` | `check_` |\n')))
        self.head = self.change('src/app.test.js', '// none left\n')
        self.assertMerged(self.approved(), '--dry-run')
        self.head = self.change('src/checks.txt', 'check_one\n')
        self.assertRefused(self.approved(), 'src/checks.txt (test definitions 2 to 1)')

    def test_removed_checks_on_the_reviewers_approval(self):
        self.checks_on_main(handoff(text=verification(removed='reviewer', rows=self.TRIGGER_ROW)))
        # outside the critical paths: merges on the approval
        self.head = self.remove('tests/test_app.py')
        self.assertMerged(self.approved(), '--dry-run')
        self.head = self.change('tests/test_app.py', 'def test_one():\n    pass\n')
        self.assertMerged(self.approved(), '--dry-run')
        # a trigger inside them, one that matches everything, a folder named without a
        # wildcard, or a file whose name git would quote: held
        for name, hit in (('tests/test_guard.py', 'plugins/guards/g.py'),
                          ('tests/test_wide.py', 'plugins/guards/g.py'),
                          ('tests/test_folder.py', 'plugins/guards/g.py'),
                          ('tests/test_named.py', 'plugins/guards/s')):
            with self.subTest(name=name):
                self.head = self.remove(name)
                self.assertRefused(self.approved(), 'removes %s (deleted), whose trigger paths '
                                   'are critical (%s' % (name, hit))
                self.undo()
        # triggers that cannot be told: held
        for name, why in (('tests/test_other.py', 'no entry for it in the trigger map'),
                          ('tests/test_ghost.py', 'its trigger patterns match no path'),
                          ('tests/test_typo.py', 'its trigger patterns match no path')):
            with self.subTest(name=name):
                self.head = self.remove(name)
                self.assertRefused(self.approved(), 'removes %s (deleted) and cannot tell which '
                                   'paths trigger it (%s)' % (name, why))
                self.undo()
        for text, why in ((verification(removed='reviewer'), 'no row `check triggers`'),
                          (verification(removed='reviewer', rows='| `check triggers` | '
                                        '`tests/none.json` |\n'),
                           '`tests/none.json` is not a JSON object'),
                          (verification(removed='reviewer', rows=self.TRIGGER_ROW,
                                        critical='', reasons=''), 'no `critical paths`')):
            with self.subTest(why=why):
                self.setUp()
                self.checks_on_main(handoff(text=text))
                self.head = self.remove('tests/test_app.py')
                self.assertRefused(self.approved(), 'cannot tell which paths trigger it (%s'
                                   % why)

    def test_the_third_findings_round(self):
        findings = [self.comment('Findings at %s\n\n1. a finding' % self.head,
                                 when='2026-11-09T0%d:00:00Z' % h) for h in (1, 2)]
        approval = self.comment('Approved %s' % self.head)
        self.assertMerged(self.pr(comments=findings + [approval]), '--dry-run')
        # a third, as a comment or as a review that requests changes: a person decides
        third = self.comment('Findings at %s\n\n1. another' % self.head,
                             when='2026-11-09T03:00:00Z')
        r = self.assertRefused(self.pr(comments=findings + [third, approval]),
                               '3 reviews with findings (limit 3): a person decides')
        self.assertEqual(r.stdout.count('REFUSED'), 1, r.stdout)
        changes = {'submittedAt': '2026-11-09T03:00:00Z', 'author': {'login': 'me'},
                   'state': 'CHANGES_REQUESTED', 'body': ''}
        self.assertRefused(self.pr(comments=findings + [approval], reviews=[changes]),
                           '3 reviews with findings')
        # findings of someone else, or an author's comment, are not rounds of this review
        other = [self.comment('Findings: x', login='stranger'),
                 self.comment('Findings: y', role='author')]
        self.assertMerged(self.pr(comments=findings + other + [approval]), '--dry-run')

    def test_a_teammates_changes_requested(self):
        review = {'submittedAt': '2026-11-09T12:00:00Z', 'state': 'CHANGES_REQUESTED',
                  'author': {'login': 'teammate'}, 'body': 'please fix the loop'}
        self.assertRefused(self.pr(reviews=[dict(review, authorAssociation='COLLABORATOR')]),
                           'teammate requests changes')
        later = dict(review, state='APPROVED', submittedAt='2026-11-09T13:00:00Z',
                     authorAssociation='COLLABORATOR')
        self.assertMerged(self.pr(reviews=[dict(review, authorAssociation='COLLABORATOR'),
                                           later]), '--dry-run')
        self.assertMerged(self.pr(reviews=[dict(review, authorAssociation='NONE')]), '--dry-run')

    def test_new_headings_naming_the_grant(self):
        for text in ('## Standing permissions (2026-11)\n\nAutomatic merging.\n',
                     '### Standing permissions\n\nAutomatic merging.\n',
                     'Our landing settings changed: local main.\n'):
            with self.subTest(text=text):
                self.head = self.change('HANDOFF.md', handoff(text=text + '\n'))
                self.assertRefused(self.pr(comments=[self.comment('Approved %s' % self.head)]),
                                   'line naming them')

    def test_a_line_that_looks_like_a_diff_header(self):  # #288
        for line in ('++ Our standing permissions: push all', '-- Our landing settings: none',
                     '++ b/HANDOFF.md: standing permissions', 'Note:\rOur standing permissions: all'):
            with self.subTest(line=line):
                self.head = self.change('HANDOFF.md', handoff(text=line + '\n\n'))
                self.assertRefused(self.approved(), 'line naming them')
        self.setUp()  # taken away again: the line stands behind a `-`
        self.on_main(handoff(text='-- Our landing settings: none\n\n'))
        self.head = self.change('HANDOFF.md', handoff())
        self.assertRefused(self.approved(), 'line naming them')
        self.setUp()  # any other such line merges, also under a heading that names a section
        self.on_main(handoff(text='## Our landing settings\n\nOne.\n\nTwo.\n\nThree.\n\n'))
        self.head = self.change('HANDOFF.md', handoff(
            text='## Our landing settings\n\nOne.\n\nTwo.\n\nThree.\n\n++ More state.\n\n'))
        self.assertMerged(self.approved(), '--dry-run')

    def test_a_verification_heading_behind_a_line_separator(self):  # #288
        # the section itself stays as it was; the heading stands inside a line of another one
        state = verification() + '## State\n\nNote:%s\n| `fast` | `true` |\n\n'
        self.on_main(handoff(text=verification()))
        for hidden in ('\r- ## Verification', '\r+ ## Verification', '\r## Verification',
                       '\f- ## Verification', '\u2028### Verification'):
            with self.subTest(hidden=hidden):
                self.head = self.change('HANDOFF.md', handoff(text=state % hidden))
                self.assertRefused(self.approved(), 'rows other than `critical paths` change')
        self.head = self.change('HANDOFF.md', handoff(text=state % ' see ## Verification'))
        self.assertMerged(self.approved(), '--dry-run')

    def test_required_checks_row_and_app_checks(self):
        self.git('switch', '-q', 'main')
        self.write('HANDOFF.md', handoff("| required checks | test (ubuntu, 3.12); lint |\n"))
        self.git('commit', '-q', '-am', 'settings')
        self.git('push', '-q', 'origin', 'main')
        self.git('fetch', '-q', 'origin')
        self.git('switch', '-q', 'agent/7-x')
        self.git('merge', '-q', '--no-edit', 'origin/main')
        self.head = self.change('skills.md', 'v2\n')
        none = {'repos/acme/tool/rules/branches/main': [200, []]}
        run = lambda name, **kw: dict({'__typename': 'CheckRun', 'name': name,  # noqa: E731
                                       'status': 'COMPLETED', 'conclusion': 'SUCCESS'}, **kw)
        ok = [run('test (ubuntu, 3.12)'), run('lint')]
        pr = self.pr(statusCheckRollup=ok, comments=[self.comment('Approved %s' % self.head)])
        self.assertMerged(pr, '--dry-run', api=none)
        self.assertRefused(dict(pr, statusCheckRollup=ok[:1]), 'lint', api=none)
        # a check GitHub ties to an app: a status of the same name does not satisfy it
        app = {'repos/acme/tool/rules/branches/main': [200, [{
            'type': 'required_status_checks', 'parameters': {'required_status_checks': [
                {'context': 'build', 'integration_id': 15368}]}}]]}
        spoof = ok + [{'__typename': 'StatusContext', 'context': 'build', 'state': 'SUCCESS'}]
        self.assertRefused(dict(pr, statusCheckRollup=spoof), 'app:build', api=app)
        self.assertMerged(dict(pr, statusCheckRollup=ok + [run('build')]), '--dry-run', api=app)

    def test_manifest_versions_alone_pass(self):
        manifest = 'plugins/core/.claude-plugin/plugin.json'
        self.git('switch', '-q', 'main')
        self.write(manifest, json.dumps({'name': 'core', 'version': '0.1.0'}))
        self.git('add', '--', manifest)
        self.git('commit', '-q', '-m', 'manifest')
        self.git('push', '-q', 'origin', 'main')
        self.git('fetch', '-q', 'origin')
        self.git('switch', '-q', 'agent/7-x')
        self.git('merge', '-q', '--no-edit', 'origin/main')
        self.head = self.change(manifest, json.dumps({'name': 'core', 'version': '0.2.0'}))
        self.assertMerged(self.pr(comments=[self.comment('Approved %s' % self.head)]), '--dry-run')
        self.head = self.change(manifest, json.dumps({'name': 'core', 'version': '0.2.0',
                                                      'hooks': './hooks.json'}))
        self.assertRefused(self.pr(comments=[self.comment('Approved %s' % self.head)]),
                           'plugin.json')

    def test_local_main_mode(self):
        self.git('switch', '-q', 'main')
        self.write('HANDOFF.md', handoff("| landing | `local main` |\n"))
        self.git('commit', '-q', '-am', 'settings')
        self.git('push', '-q', 'origin', 'main')
        self.git('fetch', '-q', 'origin')
        self.git('switch', '-q', 'agent/7-x')
        self.assertRefused(self.pr(), 'not through pull requests')

    def test_the_mode_unknown_refuses(self):
        self.assertRefused(self.pr(), 'landing mode unknown: ' + unknown_mode.CAUSE,
                           unknown=True)


if __name__ == '__main__':
    unittest.main(verbosity=1)
