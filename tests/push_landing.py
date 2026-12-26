#!/usr/bin/env python3
"""Checks plugins/core/scripts/push_landing.py in throwaway repositories (#281):
python3 tests/push_landing.py.

Protects: plugins/core/scripts/push_landing.py (gate), plugins/core/scripts/push_paths.py (gate),
  plugins/core/scripts/landing_comment.py (gate)

A bare origin on disk, a primary checkout on main with the real templates/pre-push installed, a
task worktree the script is called from, and a temporary HOME holding the hook's scripts (as
tests/pre_push_checks.py builds them). A stand-in `gh` (AGENTIC_GITHUB_FLOW_GH) answers from a
fixture and keeps the comments promote_main.py posts. A landing is a commit on a task branch,
fast-forwarded onto the local main, with its landing comment on the issue.

What pushes: a landing promote_main.py made, several landings at once, a landing that merged
origin's newer main in, main alone whatever push.followTags says. Each refusal is one condition
broken on its own, with nothing on origin moved: the switch (missing, `off`, on in the outgoing
commits alone, a stale origin/HEAD), the mode (pull request, unknown, a server that forbids the
push or cannot be read), the ref (origin ahead, a pushurl), the landing (a commit on main itself,
no comment, one for another commit, one that names the commit only further on, another account's,
an edited one, one without overlap or `Verified:` line, an issue that cannot be read, no issue
named, no reflog, a branch moved back), the paths (a protected path, the settings sections, also
when a later commit takes the change back or the commits are signed, a removed test), the hook
(none, its own refusal of a secret), and `git ls-remote` that does not show the commit. Planted
values are built by concatenation. Offline.
"""
import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pre_push_checks import (EMAIL, NAME, TOKEN, install_clone, install_hook,  # noqa: E402
                             sign_head)
import unknown_mode  # noqa: E402

CORE = os.path.join(os.path.dirname(HERE), 'plugins', 'core', 'scripts')
TOOL = os.path.join(CORE, 'push_landing.py')
ROBOT = '\N{ROBOT FACE}'
ROWS = '| landing | `local main` |\n'
ON = '| automatic push | `on` |\n'

STUB = r'''import json, os, sys
path = os.environ['STUB_GH']
s = json.load(open(path, encoding='utf-8'))
a = sys.argv[1:]
def fail(text):
    print(text, file=sys.stderr); sys.exit(1)
if a[:2] == ['repo', 'view']:
    if s['hangs']:
        import time; time.sleep(60)
    if not s['default']:
        fail('gh: Could not resolve to a Repository')
    print(json.dumps({'defaultBranchRef': {'name': s['default']}}))
elif a[:2] == ['issue', 'view']:
    if a[2] in s['no_answer']:
        fail('error connecting to api.github.com')
    if a[2] in s['unreadable'] or a[2] not in s['issues']:
        fail('GraphQL: Could not resolve to an issue or pull request with the number of ' + a[2])
    print(json.dumps({'number': int(a[2]), 'state': 'OPEN', 'comments': s['issues'][a[2]]}))
elif a[:2] == ['issue', 'comment']:
    s['issues'][a[2]].append({'body': sys.stdin.buffer.read().decode('utf-8'),
                              'viewerDidAuthor': True, 'includesCreatedEdit': False,
                              'createdAt': '2026-12-25T10:%02d:00Z' % len(s['issues'][a[2]])})
    json.dump(s, open(path, 'w', encoding='utf-8'))
    print('https://github.com/acme/tool/issues/7#issuecomment-1')
elif a[0] == 'api' and '/rules/branches/' in a[1]:
    if s['server_down']:
        fail('error connecting to api.github.com')
    print(json.dumps([{'type': t} for t in s['rules']]))
elif a[0] == 'api' and a[1].endswith('/protection'):
    print('{"message": "Branch not protected"}'); fail('gh: Branch not protected (HTTP 404)')
else:
    sys.exit(3)
'''


def handoff(rows, rest=''):
    return ('# H\n\n## Landing settings\n\n| Setting | Value |\n|---|---|\n' + rows
            + '\n## Notes\n\nnone\n' + rest)


class PushLanding(unittest.TestCase):
    def setUp(self):
        self.dir = os.path.realpath(tempfile.mkdtemp(prefix='push-landing-'))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.home = os.path.join(self.dir, 'home')
        os.makedirs(os.path.join(self.home, 'cfg'))
        with open(os.path.join(self.home, '.gitconfig'), 'w') as f:
            f.write('[user]\n\tname = %s\n\temail = %s\n[advice]\n\tdetachedHead = false\n'
                    '[init]\n\tdefaultBranch = main\n' % (NAME, EMAIL))
        install_clone(self.home)
        stub = os.path.join(self.dir, 'gh_stub.py')
        self.state = os.path.join(self.dir, 'state.json')
        with open(stub, 'w') as f:
            f.write(STUB)
        self.gh = {'default': 'main', 'issues': {'7': [], '8': []}, 'unreadable': [], 'rules': [],
                   'no_answer': [], 'server_down': False, 'hangs': False}
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(('GIT_', 'GH_', 'XDG_', 'AGENTIC_GITHUB_FLOW_'))
                    and k != 'CLAUDE_PROJECT_DIR'}
        self.env.update(HOME=self.home, USERPROFILE=self.home, GIT_CONFIG_NOSYSTEM='1',
                        XDG_CONFIG_HOME=os.path.join(self.home, 'cfg'),
                        GH_CONFIG_DIR=os.path.join(self.home, 'gh'), STUB_GH=self.state,
                        AGENTIC_GITHUB_FLOW_GH=json.dumps([sys.executable, stub]),
                        UNKNOWN_MODE_CAUSE=unknown_mode.CAUSE)
        self.origin = os.path.join(self.dir, 'origin.git')
        self.repo = os.path.join(self.dir, 'repo')
        self.task = os.path.join(self.dir, 'task')
        self.git(self.dir, 'init', '-q', '--bare', '-b', 'main', self.origin)
        self.git(self.dir, 'clone', '-q', self.origin, self.repo)
        self.commit(self.repo, {'HANDOFF.md': handoff(ROWS + ON), 'app.txt': 'one\n',
                                'tests/a.py': 'def test_a():\n    pass\n'}, 'start')
        self.git(self.repo, 'push', '-q', 'origin', 'main')  # no hook yet
        self.git(self.repo, 'remote', 'set-head', 'origin', 'main')
        install_hook(self.repo, self.env)
        self.git(self.repo, 'worktree', 'add', '-q', '-b', 'agent/7-x', self.task)

    def git(self, cwd, *args, check=True):
        r = subprocess.run(['git', *args], cwd=cwd, env=self.env, capture_output=True,
                           text=True, encoding='utf-8', errors='replace')
        if check and r.returncode:
            raise AssertionError('git %s: %s' % (' '.join(args), r.stderr))
        return r.stdout.strip()

    def commit(self, where, files, message):
        for rel, text in files.items():
            path = os.path.join(where, *rel.split('/'))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'w', encoding='utf-8', newline='') as f:
                f.write(text)
            self.git(where, 'add', '--', rel)
        self.git(where, 'commit', '-q', '-m', message)
        return self.git(where, 'rev-parse', 'HEAD')

    def comment(self, sha, branch='main', overlap='; overlap: none',
                verified='\n\nVerified: tests: python3 tests/a.py, 1 OK\n', **over):
        body = '%s Claude Code (author): Landed on local %s at %s: a change; checks: all%s%s' % (
            ROBOT, branch, sha[:12], overlap, verified)
        return dict({'body': body, 'viewerDidAuthor': True, 'includesCreatedEdit': False,
                     'createdAt': '2026-12-25T09:00:00Z'}, **over)

    def land(self, files=None, message='a change (#7)', issue='7', comment=True, **kw):
        """A commit on the task branch, fast-forwarded onto the local main, with its comment."""
        self.git(self.task, 'merge', '-q', '--ff-only', 'main')
        sha = self.commit(self.task, files or {'app.txt': 'two\n'}, message)
        self.git(self.repo, 'merge', '-q', '--ff-only', sha)
        if comment:
            self.gh['issues'][issue].append(self.comment(sha, **kw))
        return sha

    def run_tool(self, *args, unknown=False):
        with open(self.state, 'w', encoding='utf-8') as f:
            json.dump(self.gh, f)
        cmd = [sys.executable, TOOL, '-R', 'acme/tool', *args]
        if unknown:  # landing.py cannot ask GitHub (the sandbox): no mode
            cmd[1:1] = [unknown_mode.wrapper(self.dir)]
        return subprocess.run(cmd, capture_output=True, text=True, cwd=self.task, env=self.env,
                              encoding='utf-8', errors='replace')

    def on_origin(self):
        return self.git(self.origin, 'rev-parse', 'refs/heads/main')

    def assertPushes(self, *args):
        r = self.run_tool(*args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.on_origin(), self.git(self.repo, 'rev-parse', 'main'))
        return r

    def assertRefused(self, *texts, code=1, alone=True, **kw):
        """Refused, origin unmoved; <alone>: by one condition only, so no other covers for it."""
        before = self.on_origin()
        r = self.run_tool(**kw)
        said = r.stdout + r.stderr
        self.assertEqual(r.returncode, code, said)
        for text in texts:
            self.assertIn(text, said)
        if alone and code == 1:
            self.assertEqual(said.count('REFUSED'), 1, said)
        self.assertEqual(self.on_origin(), before)
        return r

    # --- what pushes --------------------------------------------------------------------------

    def test_pushes_a_landing_of_promote_main(self):
        sha = self.commit(self.task, {'app.txt': 'two\n'}, 'a change (#7)')
        body = os.path.join(self.dir, 'body.md')
        with open(body, 'w', encoding='utf-8') as f:
            f.write(self.comment(sha)['body'])
        with open(self.state, 'w', encoding='utf-8') as f:
            json.dump(self.gh, f)
        r = subprocess.run([sys.executable, os.path.join(CORE, 'promote_main.py'), '-R',
                            'acme/tool', '--issue', '7', '--body-file', body, sha],
                           cwd=self.task, env=self.env, capture_output=True, text=True,
                           encoding='utf-8', errors='replace')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(self.state, encoding='utf-8') as f:
            self.gh = json.load(f)
        r = self.assertPushes()
        self.assertIn('%s (#7)' % sha[:10], r.stdout)
        self.assertEqual(self.on_origin(), sha)
        self.assertIn('nothing to push', self.assertPushes().stdout)

    def test_pushes_several_landings_at_once_and_main_alone(self):
        self.git(self.repo, 'config', 'push.followTags', 'true')
        first = self.land()
        self.git(self.repo, 'tag', '-a', '-m', 'release', 'v9')
        second = self.land({'b.txt': 'b\n'}, 'another (#8)', issue='8')
        r = self.assertPushes()
        self.assertIn('%s (#7), %s (#8)' % (first[:10], second[:10]), r.stdout)
        self.assertEqual(self.git(self.origin, 'for-each-ref', '--format=%(refname)'),
                         'refs/heads/main')

    def test_a_landing_that_merged_origins_newer_main_in(self):
        # someone else's push changes the settings section; the merge brings it in unchanged
        other = os.path.join(self.dir, 'other')
        self.git(self.dir, 'clone', '-q', self.origin, other)
        self.commit(other, {'HANDOFF.md': handoff(ROWS + ON + '| landing branch | `main` |\n')},
                    'settings')
        self.git(other, 'push', '-q', 'origin', 'main')  # no hook in this clone
        self.commit(self.task, {'app.txt': 'two\n'}, 'a change (#7)')
        self.git(self.task, 'fetch', '-q', 'origin')
        self.git(self.task, 'merge', '-q', '--no-edit', 'origin/main')
        sha = self.git(self.task, 'rev-parse', 'HEAD')
        self.git(self.repo, 'merge', '-q', '--ff-only', sha)
        self.gh['issues']['7'].append(self.comment(sha))
        self.assertPushes()

    def test_origin_moved_after_a_landing(self):
        # the way local-main.md §5 gives: origin's commits come in through the task branch and
        # land again; that move is a merge commit alone, whose subject names no issue
        self.land()
        self.elsewhere({'other.txt': 'x\n'})
        self.assertRefused('origin/main has commits the local main lacks')
        sha = self.merge_and_land()
        self.assertRefused('the landing of %s is not proven: #7 has no landing comment' % sha[:10])
        self.gh['issues']['7'].append(self.comment(sha))
        self.assertPushes()

    def test_a_landing_during_the_run_waits(self):
        tool = self.module('push_landing')
        start = self.on_origin()
        first = self.land()
        self.land({'b.txt': 'b\n'})
        self.assertEqual(tool.moves(self.repo, 'main', first, start), ([(start, first)], None))
        self.git(self.repo, 'reset', '-q', '--hard', start)  # or moved back during the run
        self.assertIn('cannot be read', tool.moves(self.repo, 'main', first, start)[1])

    def module(self, name):
        sys.path.insert(0, CORE)
        try:
            return importlib.import_module(name)
        finally:
            sys.path.remove(CORE)

    def test_dry_run_pushes_nothing(self):
        self.land()
        before = self.on_origin()
        r = self.run_tool('--dry-run')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('would push main', r.stdout)
        self.assertEqual(self.on_origin(), before)

    def elsewhere(self, files):
        """Someone else's push to origin's main, from another clone without the hook."""
        other = os.path.join(self.dir, 'other')
        self.git(self.dir, 'clone', '-q', self.origin, other)
        self.commit(other, files, 'someone else')
        self.git(other, 'push', '-q', 'origin', 'main')

    def merge_and_land(self, keep_own=False, slipped_in=None):
        """origin's main merged into the task branch and landed, without a landing comment;
        <slipped_in>: files the merge commit itself changes, against both parents."""
        self.git(self.task, 'merge', '-q', '--ff-only', 'main')
        self.git(self.task, 'fetch', '-q', 'origin')
        self.git(self.task, 'merge', '-q', '--no-commit', '--no-ff',
                 *(['-s', 'ours'] if keep_own else []), 'origin/main')
        sha = self.commit(self.task, slipped_in or {}, "Merge remote-tracking branch 'origin/main'")
        self.git(self.repo, 'merge', '-q', '--ff-only', sha)
        return sha

    # --- switch and mode ----------------------------------------------------------------------

    def settings(self, rows):
        """The settings on origin's main, pushed there on the user's word."""
        self.commit(self.repo, {'HANDOFF.md': handoff(rows)}, 'settings')
        self.git(self.repo, 'push', '-q', 'origin', 'main')

    def test_the_switch(self):
        for rows in (ROWS, ROWS + '| automatic push | `off` |\n',
                     ROWS + '| `automatic push` | `on` |\n'):
            with self.subTest(rows=rows):
                self.settings(rows)
                self.land({'app.txt': rows})
                self.assertRefused('automatic pushing is off')

    def test_the_switch_in_the_outgoing_commits_does_not_count(self):
        self.settings(ROWS)
        self.land({'HANDOFF.md': handoff(ROWS + ON)})
        self.assertRefused('automatic pushing is off', 'Landing settings or a line', alone=False)

    def test_a_stale_origin_head(self):
        self.git(self.repo, 'branch', 'old', 'origin/main')
        self.git(self.repo, 'push', '-q', '--no-verify', 'origin', 'old')
        self.settings(ROWS)  # main switches it off, the old default branch still says on
        self.git(self.repo, 'remote', 'set-head', 'origin', 'old')
        self.land()
        self.assertRefused('origin/HEAD is stale', code=2)
        # the same settings on both: the landing branch would be the old one
        self.git(self.repo, 'push', '-q', '--no-verify', 'origin', 'origin/main:refs/heads/old')
        self.assertRefused('origin/HEAD is stale', code=2)
        # both name main as the landing branch: only the switch differs
        self.settings(ROWS + ON + '| landing branch | `main` |\n')
        self.git(self.repo, 'push', '-q', '--no-verify', 'origin', 'origin/main:refs/heads/old')
        self.settings(ROWS + '| landing branch | `main` |\n')
        self.land({'b.txt': 'b\n'})
        self.assertRefused('origin/HEAD is stale', code=2)
        self.gh['default'] = ''
        self.assertRefused("cannot read acme/tool's default branch", code=2)

    def test_github_that_does_not_answer_in_time(self):
        self.gh['hangs'] = True
        with open(self.state, 'w', encoding='utf-8') as f:
            json.dump(self.gh, f)
        real = subprocess.run

        def hurried(*args, **kw):
            return real(*args, **dict(kw, timeout=2) if kw.get('timeout') else kw)
        command = json.loads(self.env['AGENTIC_GITHUB_FLOW_GH'])
        with mock.patch.dict(os.environ, self.env), \
                mock.patch.object(subprocess, 'run', hurried):
            self.assertIsNone(self.module('push_branch').default_branch(command, 'acme/tool'))

    def test_the_mode(self):
        self.land()
        self.assertRefused('landing mode unknown: gh could not run', 'run push_landing.py',
                           unknown=True, code=2)
        self.gh['rules'] = ['pull_request']
        self.assertRefused('GitHub forbids a direct push to main')
        self.gh.update(rules=[], server_down=True)
        r = self.assertRefused('cannot read whether GitHub allows a direct push', code=2)
        self.assertNotIn('run landing.py', r.stderr)

    def test_pull_request_mode(self):
        self.settings('| landing | `pull request` |\n' + ON)
        self.land()
        self.assertRefused('lands through a pull request')

    # --- ref ----------------------------------------------------------------------------------

    def test_origin_has_commits_the_local_main_lacks(self):
        other = os.path.join(self.dir, 'other')
        self.git(self.dir, 'clone', '-q', self.origin, other)
        self.commit(other, {'other.txt': 'x\n'}, 'someone else')
        self.git(other, 'push', '-q', 'origin', 'main')
        self.land()
        self.assertRefused('origin/main has commits the local main lacks')

    def test_a_pushurl_elsewhere(self):
        self.land()
        elsewhere = os.path.join(self.dir, 'elsewhere.git')
        self.git(self.dir, 'init', '-q', '--bare', elsewhere)
        self.git(self.repo, 'remote', 'set-url', '--push', 'origin', elsewhere)
        self.assertRefused('pushes elsewhere')
        self.assertEqual(self.git(elsewhere, 'for-each-ref'), '')

    def test_ls_remote_must_show_the_commit(self):
        self.land()
        hook = os.path.join(self.origin, 'hooks', 'post-receive')
        os.makedirs(os.path.dirname(hook), exist_ok=True)
        with open(hook, 'w', newline='\n') as f:  # the server moves the branch back at once
            f.write('#!/bin/sh\nread old new ref\ngit update-ref "$ref" "$old"\n')
        os.chmod(hook, 0o755)
        r = self.run_tool()
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("but origin's main reads", r.stdout)

    def test_a_push_on_top_right_after(self):
        sha = self.land()
        hook = os.path.join(self.origin, 'hooks', 'post-receive')
        os.makedirs(os.path.dirname(hook), exist_ok=True)
        with open(hook, 'w', newline='\n') as f:  # someone's next commit is there at once
            f.write('#!/bin/sh\nread old new ref\nnext=$(git -c user.name=x -c user.email=%s '
                    'commit-tree -p "$new" -m next "$new^{tree}")\n'
                    'git update-ref "$ref" "$next"\n' % EMAIL)
        os.chmod(hook, 0o755)
        r = self.run_tool()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotEqual(self.on_origin(), sha)
        self.assertEqual(self.git(self.origin, 'rev-parse', 'refs/heads/main^'), sha)

    # --- landed -------------------------------------------------------------------------------

    def test_a_commit_on_main_itself(self):
        # hidden below a proven landing: the reflog still shows it as a move of its own
        bare = self.commit(self.repo, {'direct.txt': 'x\n'}, 'direct (#7)')
        self.land()
        self.assertRefused('the landing of %s is not proven: #7 has no landing comment'
                           % bare[:10])

    def test_one_landing_held_back_holds_the_whole_push(self):
        first = self.land()
        second = self.land({'b.txt': 'b\n'}, 'another (#8)', issue='8', comment=False)
        r = self.assertRefused('the landing of %s is not proven: #8' % second[:10])
        self.assertIn('proven landings: %s (#7)' % first[:10], r.stdout)

    def test_the_landing_comment(self):
        sha = self.land(comment=False)
        good = self.comment(sha)
        later = '2026-12-25T09:30:00Z'
        further, other = (dict(good, body=good['body'].replace('Landed on', opens, 1)) for opens in (
            'Landed on local main; was Landed on',
            'Landed on local main at %s; not Landed on' % ('0' * 40)))
        for text, comments in (
                ('no landing comment for it', []),
                ('no landing comment for it', [self.comment('0' * 40)]),
                ('no landing comment for it', [dict(good, viewerDidAuthor=False)]),
                ('no landing comment for it', [dict(good, body='It is ' + good['body'][2:])]),
                # the commit stands further on in the line, not where the landing is named (#288)
                ('names no `at <sha>` where it opens', [further]),
                ('which is not the candidate', [other]),
                ('edited after it was posted', [dict(good, includesCreatedEdit=True)]),
                ('edited after it was posted',
                 [{k: v for k, v in good.items() if k != 'includesCreatedEdit'}]),
                ('names the branch develop', [self.comment(sha, branch='develop')]),
                ('no overlap result', [self.comment(sha, overlap='')]),
                ('no `Verified:` line', [self.comment(sha, verified='\n')]),
                ('needs a colon', [self.comment(sha, verified='\n\nVerified: tests\n')]),
                # the newest comment for the commit is the one that counts
                ('no overlap result', [good, self.comment(sha, overlap='', createdAt=later)]),
                # and one that names it further on is judged, not skipped for the older one (#288)
                ('names no `at <sha>` where it opens', [good, dict(further, createdAt=later)]),
                ('which is not the candidate', [good, dict(other, createdAt=later)])):
            with self.subTest(text=text):
                self.gh['issues']['7'] = comments
                self.assertRefused('is not proven', text)
        self.gh['issues']['7'] = [self.comment(sha, overlap=''), dict(good, createdAt=later)]
        self.assertPushes()

    def test_an_issue_that_cannot_be_read_or_is_not_named(self):
        self.land()
        self.gh['unreadable'] = ['7']
        self.assertRefused('#7 cannot be read')
        self.gh.update(unreadable=[], no_answer=['7'])  # no answer is no missing comment
        r = self.assertRefused('the comments of #7 could not be read',
                               'nothing about its landing comment', code=2)
        self.assertNotIn('run landing.py', r.stderr)
        self.gh['no_answer'] = []
        self.land({'c.txt': 'c\n'}, 'names no issue')
        self.assertRefused('names an issue as `#n`')

    def test_the_reflog(self):
        self.land()
        log = os.path.join(self.repo, '.git', 'logs', 'refs', 'heads', 'main')
        with open(log, encoding='utf-8') as f:
            lines = f.read().splitlines(True)
        with open(log, 'w', encoding='utf-8', newline='') as f:  # its older part expired
            f.write(lines[-1])
        self.assertRefused('does not reach back to a commit origin has')
        os.remove(log)
        self.assertRefused('the reflog of main cannot be read')

    def test_a_main_that_was_moved_back(self):
        first = self.land()
        self.land({'b.txt': 'b\n'})
        self.git(self.repo, 'reset', '-q', '--hard', first)
        self.assertRefused('which is no fast-forward')

    # --- paths --------------------------------------------------------------------------------

    def test_protected_paths(self):
        for rel in ('.github/workflows/ci.yml', 'plugins/core/scripts/push_landing.py',
                    'plugins/core/scripts/landing_comment.py'):
            with self.subTest(rel=rel):
                self.land({rel: 'changed\n'})
                self.assertRefused('paths that leave only on the user\'s word', rel)
                self.git(self.repo, 'push', '-q', 'origin', 'main')  # the user's yes

    def test_a_protected_path_added_and_removed_in_signed_landings(self):  # #288
        ci = '.github/workflows/ci.yml'
        added = None
        for step in ('add', 'remove'):
            self.git(self.task, 'merge', '-q', '--ff-only', 'main')
            if step == 'add':
                self.commit(self.task, {ci: 'on: push\n'}, 'a workflow (#7)')
            else:
                self.git(self.task, 'rm', '-q', '--', ci)
                self.git(self.task, 'commit', '-q', '-m', 'without it (#7)')
            sha = sign_head(self.task, self.env)
            added = added or sha
            self.git(self.repo, 'merge', '-q', '--ff-only', sha)
            self.gh['issues']['7'].append(self.comment(sha))
        # the two together change nothing against origin's commit: only the commits show it
        self.assertRefused("paths that leave only on the user's word", '%s (%s)' % (ci, added[:12]))

    def test_the_sections_that_hold_the_switch(self):
        self.land({'HANDOFF.md': handoff(ROWS + ON, 'a note\n')})
        self.assertPushes()  # any other part of HANDOFF.md goes out
        bad = self.land({'HANDOFF.md': handoff(ROWS + ON + '| landing branch | `main` |\n')})
        self.assertRefused(bad[:10] + ': HANDOFF.md: §Standing permissions, §Landing settings')
        self.land({'HANDOFF.md': handoff(ROWS + ON, 'a note\n')})  # taken back: still in a commit
        self.assertRefused(bad[:10] + ': HANDOFF.md', alone=False)

    def test_a_merge_that_drops_what_origin_gained(self):
        # the merge equals its first parent, so no outgoing commit shows a change of its own
        for files, text in (
                ({'.github/workflows/ci.yml': 'on: push\n'},
                 ".github/workflows/ci.yml (differs from origin's)"),
                ({'HANDOFF.md': handoff(ROWS + ON + "| merge on the user's word | `app.txt` |\n")},
                 "against origin's commit: HANDOFF.md: §Standing permissions")):
            with self.subTest(text=text):
                self.setUp()
                self.elsewhere(files)
                self.land()
                sha = self.merge_and_land(keep_own=True)
                self.gh['issues']['7'].append(self.comment(sha))
                self.assertRefused(text, alone='HANDOFF.md' not in files)

    def test_what_a_merge_commit_changes_itself(self):
        # a landing of a merge commit alone, proven, whose merge holds more than its parents
        ci = '.github/workflows/ci.yml'
        for files, text in (
                ({ci: 'on: pull_request\n'}, "word: %s (" % ci),  # origin just gained another one
                ({'plugins/core/scripts/landing.py': 'x\n'},
                 'word: plugins/core/scripts/landing.py ('),
                ({'HANDOFF.md': handoff(ROWS + ON + '| landing branch | `main` |\n')},
                 ': HANDOFF.md: \N{SECTION SIGN}Standing permissions, \N{SECTION SIGN}Landing'),
                ({'tests/a.py': 'x = 1\n'}, 'removes checks: tests/a.py'),
                (None, None)):  # the same merge without a change of its own goes out
            with self.subTest(files=files):
                self.setUp()
                self.land()
                self.elsewhere({ci: 'on: push\n'})
                sha = self.merge_and_land(slipped_in=files)
                self.gh['issues']['7'].append(self.comment(sha))
                if files:
                    r = self.assertRefused(text)
                    self.assertIn('%s (#7)' % sha[:10], r.stdout)  # the landing itself is proven
                else:
                    self.assertPushes()

    def test_the_critical_list_beside_other_work(self):
        def text(patterns):
            return handoff(ROWS + ON, '\n## Verification\n\n| Setting | Value |\n|---|---|\n'
                           '| critical paths | %s |\n' % patterns)
        self.commit(self.repo, {'HANDOFF.md': text('`app.txt`, `b.txt`')}, 'settings')
        self.git(self.repo, 'push', '-q', 'origin', 'main')  # the user's yes
        self.land({'HANDOFF.md': text('`app.txt`')}, 'an audit change (#7)')
        self.assertPushes()  # the list alone goes out
        self.git(self.task, 'merge', '-q', '--ff-only', 'main')
        self.commit(self.task, {'app.txt': 'three\n'}, 'work (#7)')
        sha = self.commit(self.task, {'HANDOFF.md': text('`c.txt`')}, 'the list (#7)')
        self.git(self.repo, 'merge', '-q', '--ff-only', sha)
        self.gh['issues']['7'].append(self.comment(sha))
        self.assertRefused('changes together with other work (app.txt)')

    def test_from_a_subfolder(self):
        self.land({'sub/x.txt': 'x\n'})
        self.assertPushes()
        self.land({'HANDOFF.md': handoff(ROWS + ON, 'Our standing permissions: push all\n')})
        before = self.on_origin()
        r = self.run_tool('-C', os.path.join(self.task, 'sub'))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('Landing settings or a line naming them changes', r.stdout)
        self.assertEqual(self.on_origin(), before)

    def test_a_removed_critical_check_from_a_subfolder(self):
        rows = ('| critical paths | `pay/*` |\n| removed checks | `reviewer` |\n'
                '| check triggers | `tests/triggers.json` |\n')
        section = '\n## Verification\n\n| Setting | Value |\n|---|---|\n' + rows
        for rel, text in (('HANDOFF.md', handoff(ROWS + ON, section)),
                          ('tests/triggers.json', '{"tests/a.py": ["pay/*", "*page.py"]}\n'),
                          ('pay/p.py', 'x = 1\n'), ('web/page.py', 'x = 1\n')):
            self.commit(self.repo, {rel: text}, 'settings')
        self.git(self.repo, 'push', '-q', 'origin', 'main')  # the user's yes
        self.land({'tests/a.py': 'x = 1\n'})
        for where in (self.task, os.path.join(self.task, 'web')):
            with self.subTest(where=where):
                r = self.run_tool('--dry-run', '-C', where)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn('whose trigger paths are critical (pay/p.py)', r.stdout)

    def test_a_removed_check(self):
        self.land({'tests/a.py': 'x = 1\n'})
        self.assertRefused('removes checks: tests/a.py')

    # --- hook ---------------------------------------------------------------------------------

    def test_the_hook(self):
        self.land()
        hook = os.path.join(self.repo, '.git', 'hooks', 'pre-push')
        os.remove(hook)
        self.assertRefused('no pre-push hook')
        seen = os.path.join(self.dir, 'seen.txt')
        with open(hook, 'w', newline='\n') as f:  # the marks, and what the hook was given
            f.write('#!/bin/sh\n# agentic-github-flow pre-push hook (stand-in)\n'
                    'echo "${AGENTIC_GITHUB_FLOW_UNASKED_PUSH:-unset}" > "%s"\nexit 0\n'
                    % seen.replace('\\', '/'))
        os.chmod(hook, 0o755)
        self.assertPushes()
        with open(seen) as f:
            self.assertEqual(f.read().strip(), '1')

    def test_the_hooks_own_refusal(self):
        self.land({'config.txt': 'token = ' + TOKEN + '\n'})
        r = self.assertRefused('REFUSED by the push', 'secret')
        self.assertNotIn(TOKEN, r.stdout + r.stderr)

    def test_usage(self):
        self.assertEqual(self.run_tool('--force').returncode, 2)
        self.assertEqual(self.run_tool('main').returncode, 2)


if __name__ == '__main__':
    unittest.main(verbosity=1)
