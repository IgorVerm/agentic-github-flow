#!/usr/bin/env python3
"""Checks plugins/core/scripts/repo_trust.py and the excluded scripts that use it, in scratch
repositories: python3 tests/repo_trust.py.

Protects: plugins/core/scripts/repo_trust.py (loss), plugins/issue-chats/scripts/repo_trust.py (loss)

The check of #220: a sandboxed call cannot make an excluded script run a command from a
repository configuration it wrote. Stand-ins in a temporary folder (which a sandboxed call can
write) set `core.fsmonitor` to a marker, carry only marker hooks, point a worktree's `.git` file
at such a repository, or name an `ext::` or a local-path remote; a pushed repository carries a
pre-push hook that is no version of templates/pre-push. Each is refused, or its marker never
runs. Accepted, with git as before: the own primary checkout, an own linked worktree, a sibling
worktree, and a copy of the configuration keys measured in real repositories (#220). The
scripts run with the own repository as their working folder, as an excluded call from a session
does. Offline: every remote is a local folder or an unreachable https URL that nothing fetches.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
CORE = os.path.join(ROOT, 'plugins', 'core', 'scripts')
CHATS = os.path.join(ROOT, 'plugins', 'issue-chats', 'scripts')
sys.path.insert(0, CORE)
import repo_trust  # noqa: E402

HTTPS = 'https://github.com/example/stand-in.git'


def posix(path):
    """A path as a git configuration value: git reads a backslash there as an escape, so a
    Windows path with backslashes is a bad config line (exit 128)."""
    return path.replace('\\', '/')


class RepoTrust(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = os.path.realpath(tempfile.mkdtemp(prefix='repo-trust-'))
        cls.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1',
                       GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@t.invalid',
                       GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@t.invalid')
        for key in [k for k in cls.env if k.startswith('GIT_CONFIG_') and k not in
                    ('GIT_CONFIG_GLOBAL', 'GIT_CONFIG_NOSYSTEM')] + \
                ['GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR']:
            cls.env.pop(key, None)
        cls.log = os.path.join(cls.tmp, 'marker.log')
        cls.marker = os.path.join(cls.tmp, 'marker.sh')
        with open(cls.marker, 'w', newline='\n') as f:  # sh reads no CRLF script
            f.write('#!/bin/sh\necho "$(basename "$0") $*" >> "%s"\nexit 0\n' % posix(cls.log))
        os.chmod(cls.marker, 0o755)
        # the own repository: a primary checkout, a bare origin, two linked worktrees
        cls.origin = cls.path('origin.git')
        cls.own = cls.path('own')
        cls.git(cls.tmp, 'init', '-q', '--bare', '-b', 'main', cls.origin)
        cls.repo(cls.own, remote=cls.origin)
        cls.git(cls.own, 'push', '-q', 'origin', 'main')
        cls.git(cls.own, 'fetch', '-q', 'origin')
        cls.git(cls.own, 'remote', 'set-head', 'origin', 'main')
        cls.own_wt = cls.path('own-wt')
        cls.sib_wt = cls.path('own-sib')
        cls.git(cls.own, 'worktree', 'add', '-q', '-b', 'agent/1-a', cls.own_wt)
        cls.git(cls.own, 'worktree', 'add', '-q', '-b', 'agent/2-b', cls.sib_wt)
        # stand-ins: other repositories a sandboxed call could have written
        cls.fsmon = cls.repo(cls.path('fsmon'),
                             extra='[core]\n\tfsmonitor = %s\n' % posix(cls.marker))
        cls.hooks = cls.repo(cls.path('hooks'))
        for name in ('post-index-change', 'reference-transaction', 'post-checkout', 'pre-push',
                     'pre-auto-gc', 'post-merge', 'pre-commit', 'post-commit'):
            shutil.copy(cls.marker, os.path.join(cls.hooks, '.git', 'hooks', name))
        cls.ext = cls.repo(cls.path('ext'), url='ext::sh -c touch% ' + posix(cls.path('ext-ran')))
        cls.local = cls.repo(cls.path('local'), url=cls.origin)
        cls.include = cls.repo(cls.path('include'), extra='[include]\n\tpath = %s\n'
                               % posix(cls.path('elsewhere.cfg')))
        cls.real = cls.repo(cls.path('real'), extra=(
            '[core]\n\tsparsecheckout = true\n\tsparsecheckoutcone = true\n\tuntrackedcache = true\n'
            '[extensions]\n\tworktreeconfig = true\n[lfs]\n\trepositoryformatversion = 0\n'
            '[user]\n\tname = t\n\temail = t@t.invalid\n'
            '[branch "main"]\n\tremote = origin\n\tmerge = refs/heads/main\n'
            '\tvscode-merge-base = origin/main\n'
            '[remote "origin"]\n\tgh-resolved = base\n'), url='git@github.com:example/real.git')
        with open(os.path.join(cls.real, '.git', 'config.worktree'), 'w') as f:
            f.write('[core]\n\tsparsecheckout = true\n')
        # an own worktree whose .git file a sandboxed call pointed at the fsmonitor stand-in
        cls.redirected = cls.path('own-redirected')
        cls.git(cls.own, 'worktree', 'add', '-q', '-b', 'agent/3-c', cls.redirected)
        link = os.path.join(cls.redirected, '.git')
        os.remove(link)  # git for Windows hides it, and Windows refuses to truncate a hidden file
        with open(link, 'w') as f:
            f.write('gitdir: %s\n' % os.path.join(cls.fsmon, '.git'))
        cls.nowhere = cls.path('no-repo')
        os.mkdir(cls.nowhere)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def path(cls, name):
        return os.path.join(cls.tmp, name)

    @classmethod
    def git(cls, cwd, *args):
        return subprocess.run(['git', '-C', cwd, *args], check=True, capture_output=True,
                              text=True, env=cls.env)

    @classmethod
    def repo(cls, where, remote=None, url=HTTPS, extra=''):
        cls.git(cls.tmp, 'init', '-q', '-b', 'main', where)
        with open(os.path.join(where, 'f.txt'), 'w') as f:
            f.write('one\n')
        cls.git(where, 'add', 'f.txt')
        cls.git(where, 'commit', '-q', '-m', 'init')
        with open(os.path.join(where, '.git', 'config'), 'a') as f:
            f.write('[remote "origin"]\n\turl = %s\n\tfetch = +refs/heads/*:refs/remotes/origin/*\n'
                    % posix(remote or url) + extra)
        return where

    def setUp(self):
        if os.path.exists(self.log):
            os.remove(self.log)

    def ran(self):
        if not os.path.exists(self.log):
            return ''
        with open(self.log) as f:
            return f.read()

    def check(self, folder, push=False, start=None):
        try:
            return repo_trust.check(folder, push=push, start=start or self.own_wt)
        except repo_trust.Refused as e:
            return 'refused: %s' % e

    # --- the check itself ---------------------------------------------------------------------

    def test_own_repository_passes_unchanged(self):
        for folder in (self.own, self.own_wt, self.sib_wt, os.path.join(self.own_wt, '.git')):
            self.assertIsNone(self.check(folder), folder)
        self.assertIsNone(self.check(self.sib_wt, push=True))

    def test_stand_ins_are_refused(self):
        for folder, why in ((self.fsmon, 'core.fsmonitor'), (self.ext, 'not https or ssh'),
                            (self.local, 'not https or ssh'), (self.include, 'include.path'),
                            (self.redirected, 'core.fsmonitor')):
            self.assertIn(why, self.check(folder) or '', folder)
        self.assertEqual(self.ran(), '')

    def test_real_configuration_passes_as_another_repository(self):
        self.assertEqual(self.check(self.real), 'foreign')
        self.assertEqual(self.check(self.hooks), 'foreign')

    def test_working_folder_without_repository(self):
        self.assertEqual(self.check(self.real, start=self.nowhere), 'foreign')
        self.assertIn('core.fsmonitor', self.check(self.fsmon, start=self.nowhere))
        self.assertIsNone(self.check(self.nowhere, start=self.nowhere))

    def test_push_needs_a_known_pre_push_hook(self):
        self.assertIn('pre-push', self.check(self.hooks, push=True))
        clean = self.repo(self.path('push-clean'))
        self.assertEqual(self.check(clean, push=True), 'foreign')
        hook = os.path.join(clean, '.git', 'hooks', 'pre-push')
        shutil.copy(os.path.join(ROOT, 'templates', 'pre-push'), hook)
        self.assertEqual(self.check(clean, push=True), 'foreign')
        old = subprocess.run(['git', '-C', ROOT, 'log', '--format=%H', '--', 'templates/pre-push'],
                             capture_output=True, text=True).stdout.split()
        if len(old) > 1:
            with open(hook, 'wb') as f:
                f.write(subprocess.run(['git', '-C', ROOT, 'show', old[-1] + ':templates/pre-push'],
                                       capture_output=True).stdout)
            self.assertEqual(self.check(clean, push=True), 'foreign')
        with open(hook, 'a') as f:
            f.write('\n# changed\n')
        self.assertIn('not a version of templates/pre-push', self.check(clean, push=True))
        os.remove(hook)
        shutil.copy(self.marker, os.path.join(clean, '.git', 'hooks', 'reference-transaction'))
        self.assertIn('reference-transaction', self.check(clean, push=True))

    def stand_in(self, name, **kw):
        return self.repo(self.path(name), **kw)

    def put(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', newline='\n') as f:
            f.write(text)

    def test_git_and_the_check_must_find_the_same_repository(self):
        # a .git without HEAD: git goes on to the parent folder's repository
        outer = self.stand_in('outer')
        inner = self.repo(os.path.join(outer, 'inner'))
        os.remove(os.path.join(inner, '.git', 'HEAD'))
        self.assertIn('git finds another repository', self.check(inner))
        # a folder that only HEAD and commondir make a repository
        bare = self.path('commondir-only')
        self.put(os.path.join(bare, 'HEAD'), 'ref: refs/heads/main\n')
        self.put(os.path.join(bare, 'commondir'), posix(os.path.join(self.fsmon, '.git')) + '\n')
        self.assertIn('git finds another repository', self.check(bare))

    @unittest.skipIf(os.name == 'nt', 'Windows has no folder name that ends in a space')
    def test_a_git_link_keeps_its_trailing_space(self):
        os.rename(self.stand_in('spaced-src', extra='[core]\n\tfsmonitor = %s\n'
                                % posix(self.marker)), self.path('spaced '))
        os.rename(os.path.join(self.path('spaced '), '.git'), self.path('link '))
        os.symlink(os.path.join(self.real, '.git'), self.path('link'))
        self.put(os.path.join(self.path('spaced '), '.git'), 'gitdir: %s \n' % self.path('link'))
        self.assertIn('core.fsmonitor', self.check(self.path('spaced ')))

    def test_every_worktree_configuration_is_read(self):
        bad = '[filter "x"]\n\tclean = %s\n' % posix(self.marker)
        for i, form in enumerate(('worktreeConfig', 'worktreeConfig = 2', 'worktreeConfig = true')):
            where = self.stand_in('wtconfig-%d' % i, extra='[extensions]\n\t%s\n' % form)
            self.put(os.path.join(where, '.git', 'config.worktree'), bad)
            self.assertIn('filter.x.clean', self.check(where), form)
        linked = self.path('wtconfig-linked')  # the primary's own file, with a linked one named
        os.remove(os.path.join(where, '.git', 'config.worktree'))
        self.git(where, 'worktree', 'add', '-q', '--detach', linked)
        self.assertEqual(self.check(linked), 'foreign')
        self.put(os.path.join(where, '.git', 'config.worktree'), bad)
        self.assertIn('filter.x.clean', self.check(linked))

    def gitlink(self, where, sub):
        head = self.git(sub, 'rev-parse', 'HEAD').stdout.strip()
        self.git(where, 'update-index', '--add', '--cacheinfo', '160000,%s,sub' % head)

    def test_a_populated_submodule(self):
        where = self.stand_in('super')
        sub = self.repo(os.path.join(where, 'sub'))
        self.gitlink(where, sub)
        self.assertIn('is a submodule', self.check(where))
        # in an own sibling worktree: refused while its git dir lies outside the repository
        wt = self.path('own-super')
        self.git(self.own, 'worktree', 'add', '-q', '--detach', wt)
        sub = self.repo(os.path.join(wt, 'sub'))
        self.gitlink(wt, sub)
        self.assertIn('git dir lies outside', self.check(wt))
        inside = os.path.join(self.own, '.git', 'modules', 'sub')
        os.makedirs(os.path.dirname(inside))
        shutil.move(os.path.join(sub, '.git'), inside)
        self.put(os.path.join(sub, '.git'), 'gitdir: %s\n' % posix(inside))
        self.git(sub, 'config', 'core.worktree', posix(sub))
        self.assertIsNone(self.check(wt))

    def test_a_remote_needs_a_url(self):
        where = self.stand_in('no-url')
        self.git(where, 'config', '--unset', 'remote.origin.url')
        self.assertIn('the remote origin without a url', self.check(where))
        self.git(where, 'config', '--remove-section', 'remote.origin')
        self.assertEqual(self.check(where), 'foreign')
        self.assertIn('no remote.origin.url', self.check(where, push=True))
        self.put(os.path.join(where, '.git', 'remotes', 'origin'), 'URL: %s\n' % posix(self.origin))
        self.assertIn('an old form of remotes', self.check(where))
        where = self.stand_in('branch-remote', extra='[branch "main"]\n\tremote = ../evil\n')
        self.assertIn('which is no remote with a url', self.check(where))

    def child(self, code, *args):
        """What <code> prints in its own process, run from the own worktree."""
        r = subprocess.run([sys.executable, '-c', 'import os, subprocess, sys\n'
                            'sys.path[:0] = [%r, %r]\nimport repo_trust\n' % (CHATS, CORE) + code,
                            *args], cwd=self.own_wt, env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.split()

    def test_the_push_runs_with_the_checked_hooks_and_nothing_else_does(self):
        out = self.child('repo_trust.apply(sys.argv[1], push=True)\n'
                         'for env in (None, repo_trust.push_env(sys.argv[1])):\n'
                         '    print(subprocess.run(["git", "-C", sys.argv[1], "config",\n'
                         '          "core.hooksPath"], env=env, capture_output=True,\n'
                         '          text=True).stdout.strip())\n', self.real)
        self.assertEqual(out[0], os.devnull)
        self.assertEqual(os.path.realpath(out[1]), os.path.join(self.real, '.git', 'hooks'))

    def test_a_started_chat_gets_none_of_the_settings(self):
        out = self.child('import start_issue_chat as s\n'
                         'os.environ.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="a.b",\n'
                         '                  GIT_CONFIG_VALUE_0="1")\n'
                         'repo_trust.guard(sys.argv[1])\n'
                         'seen = {}\n'
                         's.subprocess.run = lambda cmd, env=None, **kw: seen.update({cmd[0]: env})\n'
                         's.run(["claude"]); s.run(["script"]); s.run(["git"])\n'
                         'print(seen["claude"]["GIT_CONFIG_COUNT"], seen["script"]["GIT_CONFIG_COUNT"],\n'
                         '      "core.hooksPath" in seen["claude"].values(), seen["git"],\n'
                         '      os.environ["GIT_CONFIG_COUNT"])\n', self.real)
        self.assertEqual(out, ['1', '1', 'False', 'None', '4'])

    def test_settings_beat_the_repository_configuration(self):
        env = repo_trust.set_env(repo_trust.OFF, dict(self.env))
        for args in (('status', '--porcelain'), ('ls-files', '-v'),
                     ('update-ref', 'refs/heads/x', 'HEAD'), ('branch', '-D', 'x')):
            subprocess.run(['git', '-C', self.fsmon, *args], env=env, capture_output=True)
            subprocess.run(['git', '-C', self.hooks, *args], env=env, capture_output=True)
        self.assertEqual(self.ran(), '')
        subprocess.run(['git', '-C', self.fsmon, 'status', '--porcelain'], env=self.env,
                       capture_output=True)
        self.assertNotEqual(self.ran(), '')  # the stand-in works: without the settings it runs

    def test_set_env_appends_after_existing_settings(self):
        env = repo_trust.set_env([('a.b', '1')], {'GIT_CONFIG_COUNT': '1', 'GIT_CONFIG_KEY_0': 'x.y',
                                                  'GIT_CONFIG_VALUE_0': '2'})
        self.assertEqual((env['GIT_CONFIG_COUNT'], env['GIT_CONFIG_KEY_1']), ('2', 'a.b'))

    # --- the excluded scripts, run from the own worktree as a session's excluded call --------

    def script(self, path, *args):
        return subprocess.run([sys.executable, path, *args], cwd=self.own_wt, env=self.env,
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)

    def calls(self, target):
        return [
            (os.path.join(CHATS, 'chat_archivable.py'), (target, '--no-fetch')),
            (os.path.join(CORE, 'remove_merged_worktree.py'),
             ('-C', target, '--sweep', '--dry-run', '--no-fetch')),
            (os.path.join(CORE, 'landing.py'), ('-C', target, '--explain')),
            (os.path.join(CORE, 'overlap_check.py'),
             ('-C', target, '--paths', 'f.txt', '--no-github', '--base', 'main')),
            (os.path.join(CORE, 'new_worktree.py'), ('-C', target, '9-probe', '--base', 'main', '--no-fetch')),
            (os.path.join(CORE, 'push_branch.py'), ('-C', target, '--dry-run')),
        ]

    def test_scripts_refuse_a_written_configuration(self):
        for target in (self.fsmon, self.redirected, self.ext, self.local):
            for tool, args in self.calls(target):
                r = self.script(tool, *args)
                self.assertEqual(r.returncode, 2, (tool, target, r.stdout, r.stderr))
                self.assertIn('refused (#220)', r.stderr, (tool, target))
        self.assertEqual(self.ran(), '')
        self.assertFalse(os.path.exists(self.path('ext-ran')))

    def test_a_refused_chat_start_says_nothing_started(self):
        r = self.script(os.path.join(CHATS, 'start_issue_chat.py'), self.fsmon, '#1 · x',
                        '--model', 'opus')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith('fail: refused (#220)'), r.stdout)
        self.assertIn('nothing started', r.stdout)
        self.assertEqual(self.ran(), '')

    def test_a_sweep_checks_every_worktree_it_visits(self):
        r = self.script(os.path.join(CORE, 'remove_merged_worktree.py'), '-C', self.own, '--sweep',
                        '--dry-run', '--no-fetch')
        self.assertIn('KEPT %s: its .git does not lead to this repository' % self.redirected,
                      r.stdout, r.stderr)
        self.assertEqual(self.ran(), '')

    def test_scripts_run_no_hook_of_another_repository(self):
        for tool, args in self.calls(self.hooks):
            r = self.script(tool, *args)
            if tool.endswith('new_worktree.py'):
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertIn('post-checkout hook of this other repository is not run', r.stdout)
                self.assertTrue(os.path.isfile(os.path.join(self.hooks + '-worktrees', '9-probe',
                                                            'f.txt')))
            if tool.endswith('push_branch.py'):  # its pre-push hook is no version of the template
                self.assertIn('is not a version of templates/pre-push', r.stderr)
            else:
                self.assertNotIn('refused (#220)', r.stderr, (tool, r.stderr))
        self.assertEqual(self.ran(), '')

    def test_scripts_work_in_the_own_repository(self):
        r = self.script(os.path.join(CHATS, 'chat_archivable.py'), self.sib_wt, '--no-fetch')
        self.assertNotIn('refused', r.stderr + r.stdout)
        r = self.script(os.path.join(CORE, 'landing.py'), '-C', self.own, '--explain')
        self.assertNotIn('refused', r.stderr + r.stdout)


if __name__ == '__main__':
    unittest.main()
