#!/usr/bin/env python3
"""Checks plugins/core/scripts/promote_main.py in throwaway repositories: python3 tests/promote_main.py.

Protects: plugins/core/scripts/promote_main.py (loss)

Each repository has a bare `origin` on disk (not on GitHub, so the landing mode comes from the
setting `landing` in HANDOFF.md on origin's main, or, without a remote, from rule 2). The
candidate is a commit on a task branch in a linked worktree. Each case is a way a landing could
lose or bypass something: landing in pull-request mode, a landing branch that moved, a remote
commit the candidate lacks, a primary checkout on another branch, a git operation in progress,
staged changes, a local file of another session that the change would overwrite, the
landing branch setting, and a landing without its `Verified:` line under the verification
gate (#187). LandingComment (#231): a stand-in gh (AGENTIC_GITHUB_FLOW_GH) serves the issues
and records the comments; the landing comment is posted once per issue (open or closed) and a
rerun posts nothing; a wrong first line, another commit's sha or branch, no overlap result, an
unreadable issue, a gh that cannot reach GitHub or run, and no repository each refuse before the
landing branch moves; a post that fails after the landing exits 3 and --post-only posts it;
--no-issue, --dry-run, the gate's answer to a missing --issue, and output a cp1252 console
cannot encode (#239 review). Offline: no network, no real gh.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
TOOL = os.path.join(ROOT, 'plugins', 'core', 'scripts', 'promote_main.py')
LOCAL_MAIN = ('# Handoff\n\n## Landing settings\n\n| Setting | Value |\n|---|---|\n'
              '| landing | local main |\n%s')
GATE = '\n## Verification\n\n| Setting | Value |\n|---|---|\n| `verification gate` | `%s` |\n'
VERIFIED = '🤖 Test (author): Landed on local main.\n\nVerified: tests: promote_main.py, passes\n'


def git(cwd, *args, check=True):
    r = subprocess.run(['git', '-C', cwd, *args], capture_output=True, text=True,
                       env=dict(os.environ, GIT_TERMINAL_PROMPT='0'))
    if check and r.returncode:
        raise AssertionError('git %s: %s' % (' '.join(args), r.stderr))
    return r.stdout.strip()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


class Repo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = self.tmp.name
        self.bare = os.path.join(t, 'origin.git')
        self.primary = os.path.join(t, 'repo')
        self.wt = os.path.join(t, 'repo-worktrees', 'task')
        subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main', self.bare], check=True)
        os.makedirs(self.primary)
        git(self.primary, 'init', '-q', '-b', 'main')
        self.ident(self.primary)
        self.handoff('')

    def ident(self, where):
        git(where, 'config', 'user.email', 'test@example.com')
        git(where, 'config', 'user.name', 'Test')

    def handoff(self, extra_rows):
        write(os.path.join(self.primary, 'HANDOFF.md'), LOCAL_MAIN % extra_rows)
        write(os.path.join(self.primary, 'app.txt'), 'one\n')
        git(self.primary, 'add', '--', 'HANDOFF.md', 'app.txt')
        git(self.primary, 'commit', '-q', '-m', 'base')
        git(self.primary, 'remote', 'add', 'origin', self.bare)
        git(self.primary, 'push', '-q', 'origin', 'main')
        git(self.primary, 'fetch', '-q', 'origin')
        git(self.primary, 'remote', 'set-head', 'origin', 'main')

    def task(self, files, branch='agent/task', base='main'):
        git(self.primary, 'worktree', 'add', '-q', '-b', branch, self.wt, base)
        for name, text in files.items():
            write(os.path.join(self.wt, name), text)
            git(self.wt, 'add', '--', name)
        git(self.wt, 'commit', '-q', '-m', 'task')
        return git(self.wt, 'rev-parse', 'HEAD')

    def promote(self, *args, cwd=None, env=None):
        return subprocess.run([sys.executable, TOOL, *args], cwd=cwd or self.wt,
                              capture_output=True, text=True, env=dict(os.environ, **(env or {})))

    def assertRefused(self, r, text):
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(text, r.stderr)

    def gate(self, mode):
        write(os.path.join(self.primary, 'HANDOFF.md'), LOCAL_MAIN % '' + GATE % mode)
        git(self.primary, 'commit', '-q', '-am', 'gate ' + mode)
        git(self.primary, 'push', '-q', 'origin', 'main')
        git(self.primary, 'fetch', '-q', 'origin')
        return git(self.primary, 'rev-parse', 'main')

    def body(self, text, name='body.md'):
        path = os.path.join(self.tmp.name, name)
        write(path, text)
        return path


class Promote(Repo):
    def test_lands_by_fast_forward(self):
        sha = self.task({'app.txt': 'two\n'})
        r = self.promote(sha)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(git(self.primary, 'rev-parse', 'main'), sha)
        with open(os.path.join(self.primary, 'app.txt')) as f:
            self.assertEqual(f.read(), 'two\n')
        self.assertIn('landing mode local main', r.stdout)

    def test_refuses_in_pull_request_mode(self):
        write(os.path.join(self.primary, 'HANDOFF.md'), '# Handoff\n')
        git(self.primary, 'commit', '-q', '-am', 'no setting')
        git(self.primary, 'push', '-q', 'origin', 'main')
        git(self.primary, 'fetch', '-q', 'origin')
        before = git(self.primary, 'rev-parse', 'main')
        sha = self.task({'app.txt': 'two\n'})
        self.assertRefused(self.promote(sha), 'lands through pull requests')
        self.assertEqual(git(self.primary, 'rev-parse', 'main'), before)

    def test_refuses_when_the_mode_is_unknown(self):
        # origin on GitHub, no setting, and a gh that cannot read its configuration (the Claude
        # Code sandbox): landing.py cannot decide, so the landing waits; the setting still wins
        denied = {'AGENTIC_GITHUB_FLOW_GH': json.dumps([
            sys.executable, '-c', 'import sys; sys.stderr.write("failed to create root command: '
            'failed to read configuration: open ~/.config/gh/hosts.yml: operation not '
            'permitted"); sys.exit(1)'])}
        write(os.path.join(self.primary, 'HANDOFF.md'), '# Handoff\n')
        git(self.primary, 'commit', '-q', '-am', 'no setting')
        git(self.primary, 'push', '-q', 'origin', 'main')
        git(self.primary, 'fetch', '-q', 'origin')
        git(self.primary, 'remote', 'set-url', 'origin', 'https://github.com/acme/tool.git')
        before = git(self.primary, 'rev-parse', 'main')
        sha = self.task({'app.txt': 'two\n'})
        r = self.promote(sha, env=denied)
        self.assertRefused(r, 'landing mode unknown: gh could not run here')
        self.assertIn('outside the sandbox', r.stderr)
        self.assertEqual(git(self.primary, 'rev-parse', 'main'), before)

    def test_refuses_when_main_moved(self):
        sha = self.task({'new.txt': 'n\n'})
        write(os.path.join(self.primary, 'other.txt'), 'o\n')
        git(self.primary, 'add', '--', 'other.txt')
        git(self.primary, 'commit', '-q', '-m', 'moved')
        self.assertRefused(self.promote(sha), 'is not an ancestor')

    def test_refuses_when_the_remote_has_a_commit_the_candidate_lacks(self):
        other = os.path.join(self.tmp.name, 'other')
        subprocess.run(['git', 'clone', '-q', self.bare, other], check=True)
        self.ident(other)
        write(os.path.join(other, 'remote.txt'), 'r\n')
        git(other, 'add', '--', 'remote.txt')
        git(other, 'commit', '-q', '-m', 'remote')
        git(other, 'push', '-q', 'origin', 'main')
        sha = self.task({'new.txt': 'n\n'})
        self.assertRefused(self.promote(sha), 'is not in the candidate')

    def test_refuses_when_the_primary_is_off_the_landing_branch(self):
        git(self.primary, 'switch', '-q', '-c', 'elsewhere')
        sha = self.task({'new.txt': 'n\n'}, base='main')
        self.assertRefused(self.promote(sha), 'is not on main')

    def test_refuses_an_operation_in_progress(self):
        sha = self.task({'new.txt': 'n\n'})
        write(os.path.join(self.primary, '.git', 'MERGE_HEAD'), sha + '\n')
        self.assertRefused(self.promote(sha), 'in progress')

    def test_refuses_staged_changes(self):
        sha = self.task({'new.txt': 'n\n'})
        write(os.path.join(self.primary, 'staged.txt'), 's\n')
        git(self.primary, 'add', '--', 'staged.txt')
        self.assertRefused(self.promote(sha), 'staged changes')

    def test_refuses_a_local_file_the_change_overlaps(self):
        sha = self.task({'notes/plan.txt': 'p\n'})
        write(os.path.join(self.primary, 'notes', 'plan.txt'), 'someone else\n')
        self.assertRefused(self.promote(sha), 'overlap the change')
        with open(os.path.join(self.primary, 'notes', 'plan.txt')) as f:
            self.assertEqual(f.read(), 'someone else\n')

    def test_keeps_an_unrelated_local_file(self):
        sha = self.task({'app.txt': 'two\n'})
        write(os.path.join(self.primary, 'scratch.txt'), 'mine\n')
        r = self.promote(sha)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(os.path.join(self.primary, 'scratch.txt')) as f:
            self.assertEqual(f.read(), 'mine\n')

    def test_landing_branch_setting(self):
        git(self.primary, 'remote', 'remove', 'origin')
        subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main',
                        os.path.join(self.tmp.name, 'o2.git')], check=True)
        self.bare = os.path.join(self.tmp.name, 'o2.git')
        self.handoff('| landing branch | `editor` |\n')
        git(self.primary, 'branch', 'editor')
        git(self.primary, 'push', '-q', 'origin', 'editor')
        sha = self.task({'app.txt': 'two\n'}, base='editor')
        self.assertRefused(self.promote(sha), 'is not on editor')
        git(self.primary, 'switch', '-q', 'editor')
        r = self.promote(sha)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(git(self.primary, 'rev-parse', 'editor'), sha)
        self.assertNotEqual(git(self.primary, 'rev-parse', 'main'), sha)

    def test_repository_without_a_remote(self):
        git(self.primary, 'remote', 'remove', 'origin')
        write(os.path.join(self.primary, 'HANDOFF.md'), '# Handoff\n')
        git(self.primary, 'commit', '-q', '-am', 'no setting')
        sha = self.task({'app.txt': 'two\n'})
        r = self.promote(sha)
        self.assertIn("no remote 'origin': nothing to fetch", r.stdout)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(git(self.primary, 'rev-parse', 'main'), sha)


    # The verification gate (#187): read before the landing, from the default branch.
    def test_gate_off_lands_without_a_body(self):
        sha = self.task({'app.txt': 'two\n'})
        r = self.promote(sha)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('verification gate off', r.stdout)
        self.assertNotIn('OBSERVED', r.stdout + r.stderr)
        self.assertEqual(git(self.primary, 'rev-parse', 'main'), sha)

    def test_gate_observe_lands_and_reports_a_missing_line(self):
        self.gate('observe')
        sha = self.task({'app.txt': 'two\n'})
        r = self.promote(sha)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('verification gate observe', r.stdout)
        self.assertIn('OBSERVED, not refused: the verification gate (observe): no `Verified:`',
                      r.stdout)
        self.assertEqual(git(self.primary, 'rev-parse', 'main'), sha)

    def test_gate_enforce_refuses_without_a_valid_line_and_lands_with_one(self):
        before = self.gate('enforce')
        sha = self.task({'app.txt': 'two\n'})
        r = self.promote(sha)
        self.assertRefused(r, 'the verification gate (enforce): no `Verified:`')
        self.assertIn('--body-file', r.stderr)
        self.assertEqual(git(self.primary, 'rev-parse', 'main'), before)
        for text in ('Landed, checked by hand.\n', 'Verified: tests\n', VERIFIED + VERIFIED):
            r = self.promote('--body-file', self.body(text), sha)
            self.assertRefused(r, 'the verification gate (enforce)')
            self.assertEqual(git(self.primary, 'rev-parse', 'main'), before)
        r = self.promote('--body-file', self.body(VERIFIED), '--no-issue', 'a test', sha)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('verification gate enforce', r.stdout)
        self.assertEqual(git(self.primary, 'rev-parse', 'main'), sha)

    def test_gate_body_file_is_read_from_the_calling_directory(self):
        self.gate('enforce')
        sha = self.task({'app.txt': 'two\n'})
        # the calling directory: another worktree of the repository (#220: from outside it the
        # local-folder origin would be refused)
        caller = os.path.join(self.tmp.name, 'caller')
        git(self.primary, 'worktree', 'add', '-q', '--detach', caller)
        write(os.path.join(caller, 'body.md'), VERIFIED)
        r = self.promote('-C', self.wt, '--body-file', 'body.md', '--no-issue', 'a test', sha,
                         cwd=caller)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(git(self.primary, 'rev-parse', 'main'), sha)

    def test_gate_unreadable_body_file_is_a_usage_error(self):
        before = self.gate('enforce')
        sha = self.task({'app.txt': 'two\n'})
        missing = os.path.join(self.tmp.name, 'missing.md')
        bad = self.body('', name='latin1.md')
        with open(bad, 'wb') as f:
            f.write(b'Verified: tests: caf\xe9\n')
        for path in (missing, bad):
            r = self.promote('--body-file', path, sha)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn('cannot read --body-file', r.stderr)
        self.assertEqual(git(self.primary, 'rev-parse', 'main'), before)


# A stand-in gh (AGENTIC_GITHUB_FLOW_GH) for the landing comment (#231): `issue view` answers
# from the state file, `issue comment` records the body it reads from stdin as a comment of the
# signed-in account. `view_fails`/`comment_fails` make a call fail with the given error output.
STUB = r'''import json, os, sys
path = os.environ['STUB_GH']
s = json.load(open(path, encoding='utf-8'))
a = sys.argv[1:]
s.setdefault('log', []).append(a)
def done(code):
    json.dump(s, open(path, 'w', encoding='utf-8')); sys.exit(code)
issues = s.setdefault('issues', {})
if a[:2] == ['issue', 'view']:
    if s.get('view_fails'):
        sys.stderr.write(s['view_fails']); done(1)
    if a[2] not in issues:
        sys.stderr.write('GraphQL: Could not resolve to an issue or pull request with the '
                         'number of %s. (repository.issue)\n' % a[2]); done(1)
    print(json.dumps(dict(issues[a[2]], number=int(a[2])))); done(0)
if a[:2] == ['issue', 'comment']:
    if s.get('comment_fails'):
        sys.stderr.write(s['comment_fails']); done(1)
    assert a[a.index('--body-file') + 1] == '-', a
    issues[a[2]]['comments'].append({'body': sys.stdin.buffer.read().decode('utf-8'),
                                     'viewerDidAuthor': True,
                                     'author': {'login': 'me'}})
    print('https://github.com/acme/tool/issues/%s#issuecomment-1' % a[2]); done(0)
done(4)
'''
UNREACHABLE = ('Get "https://api.github.com/graphql": dial tcp: lookup api.github.com: '
               'no such host\n')
ROBOT = '\N{ROBOT FACE}'


class LandingComment(Repo):
    """promote_main.py --issue posts the landing comment, checked before the landing (#231)."""

    def setUp(self):
        super().setUp()
        self.stub = os.path.join(self.tmp.name, 'gh_stub.py')
        self.state = os.path.join(self.tmp.name, 'gh_state.json')
        write(self.stub, STUB)
        self.set_state(issues={'7': {'state': 'OPEN', 'comments': []},
                               '8': {'state': 'CLOSED', 'comments': [
                                   {'body': 'someone else', 'viewerDidAuthor': False,
                                    'author': {'login': 'other'}}]}})
        self.before = git(self.primary, 'rev-parse', 'main')

    def set_state(self, **values):
        try:
            with open(self.state, encoding='utf-8') as f:
                s = json.load(f)
        except OSError:
            s = {}
        s.update(values)
        with open(self.state, 'w', encoding='utf-8') as f:
            json.dump(s, f)

    def get_state(self):
        with open(self.state, encoding='utf-8') as f:
            return json.load(f)

    def calls(self, *head):
        return [a for a in self.get_state().get('log', []) if a[:len(head)] == list(head)]

    def promote(self, *args, cwd=None, env=None):
        stub = {'AGENTIC_GITHUB_FLOW_GH': json.dumps([sys.executable, self.stub]),
                'STUB_GH': self.state}
        return super().promote(*args, cwd=cwd, env=dict(stub, **(env or {})))

    def comment(self, sha, branch='main', role='author', overlap='overlap: none; '):
        return (ROBOT + ' Test (%s): Landed on local %s at %s: the change; checks: '
                'promote_main.py, passes; %sefficient design: n/a\n\n'
                'Verified: tests: tests/promote_main.py, passes\n' % (role, branch, sha, overlap))

    def land(self, sha, *extra, text=None, env=None):
        return self.promote('-R', 'acme/tool', '--body-file',
                            self.body(text if text is not None else self.comment(sha[:10])),
                            *extra, sha, env=env)

    def assertUnmoved(self, r):
        self.assertEqual(git(self.primary, 'rev-parse', 'main'), self.before, r.stdout + r.stderr)
        self.assertEqual(self.calls('issue', 'comment'), [], r.stdout + r.stderr)

    # (a) posted once per issue, and a rerun posts nothing
    def test_posts_the_comment_once_and_a_rerun_posts_nothing(self):
        sha = self.task({'app.txt': 'two\n'})
        r = self.land(sha, '--issue', '7', '--issue', '8')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(git(self.primary, 'rev-parse', 'main'), sha)
        posted = self.calls('issue', 'comment')
        self.assertEqual([a[2] for a in posted], ['7', '8'], r.stdout)
        self.assertIn('-R', posted[0])
        issues = self.get_state()['issues']
        self.assertEqual(issues['7']['comments'][-1]['body'], self.comment(sha[:10]))
        self.assertEqual(issues['8']['comments'][-1]['body'], self.comment(sha[:10]))
        self.assertIn('posted the landing comment on #7', r.stdout)
        r = self.land(sha, '--issue', '7', '--issue', '8')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.calls('issue', 'comment')), 2, r.stdout)
        self.assertIn('#7 already has this landing comment', r.stdout)

    def test_the_reviewer_lands_with_its_own_role_and_a_full_sha(self):
        sha = self.task({'app.txt': 'two\n'})
        text = self.comment(sha, role='reviewer')
        r = self.land(sha, '--issue', '7', text=text)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.get_state()['issues']['7']['comments'][-1]['body'], text)

    # (b) each refusal before anything changes
    def test_refuses_a_wrong_first_line_before_the_landing(self):
        sha = self.task({'app.txt': 'two\n'})
        wrong = {
            'unsigned': 'Landed on local main at %s: x; overlap: none\n' % sha[:10],
            'not opened with Landed': ROBOT + ' Test (author): landed it; overlap: none\n'
                                      'Landed on local main at %s\n' % sha[:10],
            "another commit's sha": self.comment(self.before[:10]),
            'another sha in the signature': self.comment(sha[:10]).replace(
                'Test (', 'Landed on local main at %s (' % ('0' * 10), 1),
            'the sha only further on': self.comment(sha[:10]).replace(
                'Landed on', 'Landed on local main; was Landed on', 1),
            'another branch': self.comment(sha[:10], branch='editor'),
            'no Overlap': self.comment(sha[:10], overlap=''),
            'an empty overlap result': self.comment(sha[:10], overlap='overlap: ; '),
            'the placeholder as overlap result': self.comment(sha[:10],
                                                               overlap='overlap: <result>; '),
        }
        for why, text in wrong.items():
            with self.subTest(why):
                r = self.land(sha, '--issue', '7', text=text)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn('REFUSED', r.stderr)
                self.assertIn('landing comment', r.stderr)
                self.assertUnmoved(r)

    def test_refuses_an_unreadable_issue_before_the_landing(self):
        sha = self.task({'app.txt': 'two\n'})
        r = self.land(sha, '--issue', '9')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('#9', r.stderr)
        self.assertUnmoved(r)
        self.set_state(view_fails=UNREACHABLE)
        r = self.land(sha, '--issue', '7')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('could not be reached', r.stderr)
        self.assertUnmoved(r)
        self.set_state(view_fails='failed to read configuration: open hosts.yml: operation '
                                  'not permitted\n')
        r = self.land(sha, '--issue', '7')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('outside the sandbox', r.stderr)
        self.assertUnmoved(r)

    def test_refuses_without_a_github_repository_or_gh(self):
        sha = self.task({'app.txt': 'two\n'})
        r = self.promote('--body-file', self.body(self.comment(sha[:10])), '--issue', '7', sha)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('-R <owner>/<repo>', r.stderr)
        self.assertUnmoved(r)
        r = self.land(sha, '--issue', '7', env={'AGENTIC_GITHUB_FLOW_GH': '[]'})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('gh', r.stderr)
        self.assertUnmoved(r)

    def test_usage_errors(self):
        sha = self.task({'app.txt': 'two\n'})
        body = self.body(self.comment(sha[:10]))
        for args, why in (
                (('--issue', '7', sha), '--issue needs --body-file'),
                (('--body-file', body, '--issue', 'x7', sha), '--issue takes an issue number'),
                (('--body-file', body, '--issue', '\N{SUPERSCRIPT TWO}', sha),
                 '--issue takes an issue number'),
                (('--body-file', body, '--issue', '7', '--no-issue', 'why', sha),
                 '--issue and --no-issue exclude each other'),
                (('--body-file', body, '--no-issue', ' ', sha), '--no-issue needs a reason'),
                (('--body-file', body, '--post-only', sha), '--post-only needs --issue')):
            with self.subTest(args):
                r = self.promote(*args)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn('promote: usage: ' + why, r.stderr)
                self.assertUnmoved(r)

    def test_output_a_console_cannot_encode_is_replaced(self):
        # a Windows console or pipe without UTF-8 mode encodes stdout as cp1252, which has no
        # robot face (in the header) and no check mark (in a --no-issue reason)
        cp1252 = {'PYTHONIOENCODING': 'cp1252', 'PYTHONUTF8': '0'}
        sha = self.task({'app.txt': 'two\n'})
        r = self.promote('-h', env=cp1252)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('--post-only', r.stdout)
        r = self.promote('--no-issue', 'fixtures \N{CHECK MARK}', sha, env=cp1252)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('no issue: fixtures ?', r.stdout)
        self.assertEqual(git(self.primary, 'rev-parse', 'main'), sha)

    # (c) gh failing after the landing
    def test_a_failed_post_exits_3_and_post_only_posts_it(self):
        sha = self.task({'app.txt': 'two\n'})
        self.set_state(comment_fails='GraphQL: was submitted too quickly\n')
        r = self.land(sha, '--issue', '7')
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertEqual(git(self.primary, 'rev-parse', 'main'), sha)
        self.assertIn('landed, comment not posted on #7', r.stderr)
        self.assertIn('--post-only', r.stderr)
        self.assertIn(sha, r.stderr)
        self.set_state(comment_fails=None)
        command = [line for line in r.stderr.splitlines() if '--post-only' in line][-1]
        self.assertIn('promote_main.py', command)
        r = self.land(sha, '--issue', '7', '--post-only')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.get_state()['issues']['7']['comments']), 1)
        r = self.land(sha, '--issue', '7', '--post-only')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.get_state()['issues']['7']['comments']), 1)

    def test_post_only_refuses_a_candidate_not_landed(self):
        sha = self.task({'app.txt': 'two\n'})
        r = self.land(sha, '--issue', '7', '--post-only')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('has not landed', r.stderr)
        self.assertUnmoved(r)

    # (d) --no-issue and --dry-run
    def test_no_issue_lands_and_prints_the_reason(self):
        sha = self.task({'app.txt': 'two\n'})
        r = self.promote('--no-issue', 'maintenance of the test fixtures', sha)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('no issue: maintenance of the test fixtures', r.stdout)
        self.assertEqual(git(self.primary, 'rev-parse', 'main'), sha)
        self.assertEqual(self.calls('issue'), [])

    def test_dry_run_checks_everything_and_changes_nothing(self):
        sha = self.task({'app.txt': 'two\n'})
        r = self.land(sha, '--issue', '7', '--dry-run')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('dry run', r.stdout)
        self.assertIn('would post the landing comment on #7', r.stdout)
        self.assertEqual(self.calls('issue', 'view')[0][2], '7')
        self.assertUnmoved(r)
        r = self.land(sha, '--issue', '7', '--dry-run', text=self.comment(sha[:10], overlap=''))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        write(os.path.join(self.primary, 'app.txt'), 'local edit\n')
        r = self.land(sha, '--issue', '7', '--dry-run')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('overlap the change', r.stderr)
        self.assertUnmoved(r)

    # (e) the gate decides what a missing --issue does
    def test_gate_enforce_refuses_without_an_issue(self):
        self.before = self.gate('enforce')
        sha = self.task({'app.txt': 'two\n'})
        r = self.promote('--body-file', self.body(self.comment(sha[:10])), sha)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('the verification gate (enforce): no --issue', r.stderr)
        self.assertUnmoved(r)
        r = self.land(sha, '--issue', '7')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.calls('issue', 'comment')), 1)

    def test_gate_observe_lands_without_an_issue(self):
        self.gate('observe')
        sha = self.task({'app.txt': 'two\n'})
        r = self.promote('--body-file', self.body(self.comment(sha[:10])), sha)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('OBSERVED, not refused: no --issue', r.stdout)
        self.assertEqual(git(self.primary, 'rev-parse', 'main'), sha)
        self.assertEqual(self.calls('issue'), [])


if __name__ == '__main__':
    unittest.main(verbosity=1)
