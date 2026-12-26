#!/usr/bin/env python3
"""Checks plugins/core/scripts/repo_trust.py and the excluded scripts that use it, in scratch
repositories: python3 tests/repo_trust.py.

Protects: plugins/core/scripts/repo_trust.py (loss), plugins/issue-chats/scripts/repo_trust.py (loss)

The check of #220: a sandboxed call cannot make an excluded script run a command from a
repository configuration it wrote. Stand-ins in a temporary folder (which a sandboxed call can
write) set `core.fsmonitor` to a marker, carry only marker hooks, point a worktree's `.git` file
at such a repository, or name an `ext::` or a local-path remote; a pushed repository carries a
pre-push hook that is no version of templates/pre-push. Each is refused, or its marker never
runs. So is a submodule, checked out or not, also in the own repository and in the primary
checkout a script goes on to from a linked worktree; a path that the scripts would strip; and a
written repository in a subfolder of the session's folder that became the working folder.
Accepted, with git as before: the own primary checkout, an own linked worktree, a sibling
worktree, and a copy of the configuration keys measured in real repositories (#220). The
scripts run with the own repository as their working folder, as an excluded call from a session
does. Offline: every remote is a local folder or an unreachable https URL that nothing fetches.
"""
import json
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
                       GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@t.invalid',
                       AGENTIC_GITHUB_FLOW_GH=json.dumps(  # no test asks GitHub
                           [sys.executable, '-c', 'raise SystemExit(1)']))
        for key in [k for k in cls.env if k.startswith('GIT_CONFIG_') and k not in
                    ('GIT_CONFIG_GLOBAL', 'GIT_CONFIG_NOSYSTEM')] + \
                ['GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR',
                 'GIT_SSH', 'GIT_SSH_COMMAND']:  # these two beat a written core.sshCommand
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
        self.assertIsNone(self.check(os.path.join(self.own, '.git')))  # a git dir: no checkout
        self.assertEqual(self.check(self.origin), 'foreign')  # a bare repository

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

    def test_a_push_goes_to_one_place(self):
        where = self.repo(self.path('two-places'))
        self.git(where, 'config', 'remote.origin.pushurl', HTTPS)
        self.assertEqual(self.check(where, push=True), 'foreign')
        self.git(where, 'config', 'remote.origin.pushurl', 'https://elsewhere.invalid/x.git')
        self.assertEqual(self.check(where), 'foreign')
        self.assertIn('more than one place', self.check(where, push=True))

    def test_which_urls_are_safe(self):
        for url in (HTTPS, 'ssh://git@h/x', 'git@github.com:a/b.git', 'work:a/b.git'):
            self.assertTrue(repo_trust.safe_url(url), url)
        for url in ('/x/y', '../y', 'C:/x', 'C:\\x', 'file:///x', 'http://h/x', 'git://h/x',
                    'ext::sh -c x', './a:b', '-oX=y:z', 'origin'):
            self.assertFalse(repo_trust.safe_url(url), url)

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
        # git reads `link `, a written git dir; stripped, it would be `link`, a harmless one
        where = self.stand_in('spaced')
        os.rename(os.path.join(where, '.git'), self.path('link '))
        os.symlink(os.path.join(self.real, '.git'), self.path('link'))
        self.put(os.path.join(where, '.git'), 'gitdir: %s \n' % self.path('link'))
        self.assertIn('ends in white space', self.check(where))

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
        self.assertIn('has the submodule', self.check(where))
        # in the own repository too, wherever its git dir lies, in the caller's own worktree
        # (start=wt) as in a sibling, also when it is not checked out
        wt = self.path('own-super')
        self.git(self.own, 'worktree', 'add', '-q', '--detach', wt)
        sub = self.repo(os.path.join(wt, 'sub'))
        self.gitlink(wt, sub)
        link = os.path.join(sub, '.git')
        mine = self.git(wt, 'rev-parse', '--absolute-git-dir').stdout.strip()

        def refused():
            for start in (wt, self.own_wt):
                self.assertIn('has the submodule', self.check(wt, start=start) or '', start)
        refused()
        shutil.move(link, self.path('sub-git'))
        refused()
        for gitdir in (self.path('sub-git'), os.path.join(self.fsmon, '.git'), mine):
            self.put(link, 'gitdir: %s\n' % posix(gitdir))
            refused()
        # at a path too long for the system, which git reaches from the top of the checkout
        self.git(wt, 'update-index', '--force-remove', 'sub')
        self.assertIsNone(self.check(wt, start=wt))
        deep = '/'.join(['d' * 200] * 25) + '/sub'
        self.git(wt, 'update-index', '--add', '--cacheinfo', '160000,%s,%s' % ('1' * 40, deep))
        refused()
        self.git(wt, 'update-index', '--force-remove', deep)
        self.gitlink(wt, self.real)
        # a folder elsewhere that names the own git dir, with a written submodule in it
        away = self.path('away')
        self.put(os.path.join(away, '.git'), 'gitdir: %s\n' % mine)
        self.put(os.path.join(away, 'sub', '.git'),
                 'gitdir: %s\n' % posix(os.path.join(self.fsmon, '.git')))
        r = self.script(os.path.join(CHATS, 'chat_archivable.py'), away, '--no-fetch', cwd=wt)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn('has the submodule', r.stderr)
        self.assertEqual(self.ran(), '')

    @unittest.skipIf(os.name == 'nt', 'Windows calls a path that is too long absent')
    def test_a_file_the_system_cannot_look_at_is_not_absent(self):
        self.assertFalse(repo_trust.exists(self.path('nothing')))
        self.assertTrue(repo_trust.exists(self.marker))
        with self.assertRaises(repo_trust.Refused):
            repo_trust.exists(self.path('/'.join(['d' * 200] * 25)))

    def test_core_worktree_is_refused(self):
        where = self.stand_in('elsewhere')
        self.git(where, 'config', 'core.worktree', posix(where))
        self.assertIn('sets core.worktree', self.check(where))
        self.assertIn('sets core.worktree', self.check(where, start=where))  # the own repository
        linked = self.path('elsewhere-linked')
        self.git(where, 'config', '--unset', 'core.worktree')
        self.git(where, 'worktree', 'add', '-q', '--detach', linked)
        self.git(where, 'config', 'extensions.worktreeConfig', 'true')
        self.git(linked, 'config', '--worktree', 'core.worktree', posix(self.real))
        self.assertIn('sets core.worktree', self.check(linked))
        self.assertIn('sets core.worktree', self.check(linked, start=where))

    @unittest.skipIf(os.name == 'nt', 'Windows has no folder name that ends in a space or a line end')
    def test_a_path_that_a_script_would_strip(self):
        for n, tail in enumerate((' ', '\n', '\t', '\u2028x')):
            where = self.stand_in('odd-%d%s' % (n, tail))
            for start in (None, where):  # another repository, and the own one
                self.assertIn('ends in white space', self.check(where, start=start), repr(tail))
            link = self.path('odd-link-%d' % n)  # a git dir with such a name
            self.put(os.path.join(link, '.git'), 'gitdir: %s\n' % self.path('odd-git-%d ' % n))
            shutil.copytree(os.path.join(self.real, '.git'), self.path('odd-git-%d ' % n))
            self.assertIn('ends in white space', self.check(link))
        # the folder beside it, without the space, holds the written configuration
        beside = self.stand_in('beside', url='ssh://h.invalid/x',
                               extra='[core]\n\tsshCommand = %s\n' % posix(self.marker))
        os.rename(os.path.join(self.stand_in('beside-src'), '.git'), os.path.join(beside, '.git '))
        self.put(os.path.join(beside + ' ', '.git'), 'gitdir: %s\n' % os.path.join(beside, '.git '))
        for tool, args in self.calls(beside + ' '):
            r = self.script(tool, *args)
            self.assertEqual(r.returncode, 2, (tool, r.stdout, r.stderr))
            self.assertIn('ends in white space', r.stderr, tool)
        self.assertEqual(self.ran(), '')

    def test_the_primary_checkout_is_checked_too(self):
        # both scripts are given a linked worktree and go on to the primary checkout
        where = self.stand_in('primary')
        linked = self.path('primary-linked')
        self.git(where, 'worktree', 'add', '-q', '-b', 'agent/4-d', linked)
        sub = self.repo(os.path.join(where, 'sub'),
                        extra='[core]\n\tfsmonitor = %s\n' % posix(self.marker))
        self.gitlink(where, sub)
        for cwd in (self.own_wt, linked):
            for tool, args in ((os.path.join(CORE, 'promote_main.py'),
                                ('-C', linked, 'HEAD', '--dry-run')),
                               (os.path.join(CORE, 'remove_merged_worktree.py'),
                                (linked, '--dry-run', '--no-fetch'))):
                if os.path.exists(self.log):
                    os.remove(self.log)  # building the fixture ran it
                r = self.script(tool, *args, cwd=cwd)
                self.assertNotEqual(r.returncode, 0, r.stdout)
                self.assertIn('refused (#220)', r.stderr + r.stdout, (tool, cwd))
                self.assertIn('has the submodule', r.stderr + r.stdout, (tool, cwd))
                self.assertEqual(self.ran(), '', (tool, cwd))

    def test_a_primary_checkout_that_holds_another_repository(self):
        # a common dir not called .git: git lists it as the primary checkout, and git -C there
        # finds the .git inside it first
        where, linked = self.stand_in('odd-base'), self.path('odd-linked')
        self.git(where, 'update-ref', 'refs/remotes/origin/main', 'main')
        self.git(where, 'worktree', 'add', '-q', '-b', 'agent/5-e', linked)
        common = self.path('odd-common')
        shutil.move(os.path.join(where, '.git'), common)
        link = os.path.join(linked, '.git')
        os.remove(link)
        self.put(link, 'gitdir: %s\n' % posix(os.path.join(common, 'worktrees', 'odd-linked')))
        tool = os.path.join(CHATS, 'chat_archivable.py')
        r = self.script(tool, linked, '--no-fetch')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)  # without the inner one: ok
        inner = self.repo(self.path('odd-inner'), url='ssh://h.invalid/x', extra=(
            '\tpromisor = true\n[core]\n\trepositoryformatversion = 1\n\tsshCommand = %s\n'
            '[extensions]\n\tpartialClone = origin\n' % posix(self.marker)))
        shutil.move(os.path.join(inner, '.git'), os.path.join(common, '.git'))
        r = self.script(tool, linked, '--no-fetch')
        self.assertEqual(self.ran(), '')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('does not lead to this repository', r.stdout)

    def test_a_repository_in_a_subfolder_is_not_the_own_one(self):
        # a cd into a subfolder of the session's folder stays for the next call
        wt = self.path('own-outer')
        self.git(self.own, 'worktree', 'add', '-q', '--detach', wt)
        nested = os.path.join(wt, 'nested')
        self.put(os.path.join(nested, '.git'),
                 'gitdir: %s\n' % posix(os.path.join(self.fsmon, '.git')))
        for target in ('.', self.fsmon):
            for tool, args in self.calls(target):
                r = self.script(tool, *args, cwd=nested)
                self.assertEqual(r.returncode, 2, (tool, target, r.stdout, r.stderr))
                self.assertIn('core.fsmonitor', r.stderr, (tool, target))
        self.assertEqual(self.ran(), '')
        # an ordinary clone there still works, as another repository
        clone = self.repo(os.path.join(wt, 'clone'))
        self.assertEqual(self.check(clone, start=clone), 'foreign')
        # a folder above whose .git cannot be read makes it no own repository, and no refusal
        self.put(os.path.join(self.path('broken'), '.git'), 'nonsense\n')
        below = self.repo(os.path.join(self.path('broken'), 'below'))
        self.assertEqual(self.check(below, start=below), 'foreign')
        # an own worktree inside the own primary checkout is the own repository
        inside = os.path.join(self.own, 'trees', 'x')
        self.git(self.own, 'worktree', 'add', '-q', '--detach', inside)
        self.assertIsNone(self.check(inside, start=inside))
        self.assertIsNone(self.check(self.own, start=inside))

    def test_a_refusal_leaves_the_repository_to_the_user(self):
        def said(folder, push=False, start=None):
            with self.assertRaises(repo_trust.Refused) as caught:
                repo_trust.guard(folder, push=push, start=start or self.own_wt)
            self.assertIn('show this to the user and change nothing there', str(caught.exception))
            return str(caught.exception)
        before = dict(os.environ)
        try:  # no reason sends the reader to a session elsewhere: it may be refused there too
            where = self.stand_in('said')
            self.gitlink(where, self.real)
            for folder, push in ((self.fsmon, False), (self.hooks, True), (where, False)):
                self.assertNotIn('session', said(folder, push=push))
        finally:
            os.environ.clear()
            os.environ.update(before)

    def test_a_deleted_working_folder(self):
        gone = self.path('gone')
        os.mkdir(gone)
        code = ('import os, sys\nsys.path.insert(0, %r)\nimport repo_trust\nos.rmdir(%r)\n'
                'print(repo_trust.check(%r))\n' % (CORE, gone, self.real))
        r = subprocess.run([sys.executable, '-c', code], cwd=gone, env=self.env,
                           capture_output=True, text=True)
        if os.path.isdir(gone):
            self.skipTest('this system keeps a folder that is in use')
        self.assertEqual(r.stdout.strip(), 'foreign', r.stderr)
        os.mkdir(gone)
        r = subprocess.run([sys.executable, '-c', 'import os, runpy, sys\nos.rmdir(%r)\n'
                            'sys.argv = sys.argv[1:]\nrunpy.run_path(sys.argv[0], run_name="__main__")'
                            % gone, os.path.join(CORE, 'promote_main.py'), '-C', self.real, 'HEAD',
                            '--dry-run'], cwd=gone, env=self.env, capture_output=True, text=True)
        self.assertNotIn('Traceback', r.stderr)
        self.assertIn('promote:', r.stdout + r.stderr)

    def test_a_fetch_does_not_go_on_into_submodules(self):
        # .git/modules/<name> of a submodule that is not checked out: no check reads it
        bare, where = self.path('fetch.git'), self.path('fetch')
        self.git(self.tmp, 'init', '-q', '--bare', '-b', 'main', bare)
        self.repo(where, remote=bare)
        head = self.git(where, 'rev-parse', 'HEAD').stdout.strip()
        self.put(os.path.join(where, '.gitmodules'), '[submodule "sub"]\n\tpath = sub\n'
                 '\turl = ssh://h.invalid/x\n\tfetchRecurseSubmodules = true\n')
        self.git(where, 'add', '.gitmodules')
        for n, sha in enumerate((head, head[::-1], head[1:] + head[:1])):
            self.git(where, 'update-index', '--add', '--cacheinfo', '160000,%s,sub' % sha)
            self.git(where, 'commit', '-q', '-m', 'sub %d' % n)
        module = self.repo(self.path('fetch-module'), url='ssh://h.invalid/x',
                           extra='[core]\n\tsshCommand = %s\n' % posix(self.marker))
        os.makedirs(os.path.join(where, '.git', 'modules'))
        shutil.move(os.path.join(module, '.git'), os.path.join(where, '.git', 'modules', 'sub'))
        self.git(where, 'push', '-q', 'origin', 'main')
        self.git(where, 'reset', '-q', '--soft', 'HEAD~2')

        def fetch(env):
            self.git(where, 'update-ref', '-d', 'refs/remotes/origin/main')
            subprocess.run(['git', '-C', where, 'fetch', '-q', 'origin'], env=env,
                           capture_output=True, stdin=subprocess.DEVNULL)
            return self.ran()
        self.assertEqual(fetch(repo_trust.set_env(repo_trust.ALWAYS, dict(self.env))), '')
        self.assertNotEqual(fetch(self.env), '')  # the stand-in works: without the setting it runs
        out = self.child('repo_trust.apply(os.getcwd())\nprint(subprocess.run(["git", "config",\n'
                         '      "fetch.recurseSubmodules"], capture_output=True, text=True).stdout)')
        self.assertEqual(out, ['false'])

    @unittest.skipIf(os.name == 'nt', 'the stand-in for an old git is a shell script')
    def test_a_git_that_ignores_the_settings_is_refused(self):
        shim = self.path('old-git')
        self.put(os.path.join(shim, 'git'), '#!/bin/sh\nunset GIT_CONFIG_COUNT\nexec "%s" "$@"\n'
                 % shutil.which('git'))
        os.chmod(os.path.join(shim, 'git'), 0o755)
        env = dict(self.env, PATH=shim + os.pathsep + self.env['PATH'])
        tool = os.path.join(CORE, 'landing.py')
        r = self.script(tool, '-C', self.real, '--explain', env=env)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn('takes no settings from the environment', r.stderr)
        r = self.script(tool, '-C', self.own, '--explain', env=env)  # the own one is not refused
        self.assertNotIn('refused', r.stdout + r.stderr)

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

    def test_the_push_runs_the_installed_hook_and_nothing_else_runs_one(self):
        out = self.child('repo_trust.apply(sys.argv[1], push=True)\n'
                         'for env in (None, repo_trust.push_env()):\n'
                         '    print(subprocess.run(["git", "-C", sys.argv[1], "config",\n'
                         '          "core.hooksPath"], env=env, capture_output=True,\n'
                         '          text=True).stdout.strip())\n', self.real)
        self.assertEqual(out[0], os.devnull)
        self.assertEqual(os.path.realpath(' '.join(out[1:])), os.path.join(ROOT, 'templates'))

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
        self.assertEqual(out, ['1', '1', 'False', 'None', '6'])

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

    def script(self, path, *args, cwd=None, env=None):
        return subprocess.run([sys.executable, path, *args], cwd=cwd or self.own_wt,
                              env=env or self.env, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)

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
            (os.path.join(CORE, 'push_landing.py'), ('-C', target, '--dry-run')),
            (os.path.join(CORE, 'promote_main.py'), ('-C', target, 'HEAD', '--dry-run')),
            (os.path.join(CORE, 'merge_pr.py'), ('1', '-C', target, '--dry-run')),
            (os.path.join(CORE, 'review_verdict.py'), ('head', '1', '-C', target)),
            (os.path.join(CORE, 'verified_line.py'), ('check', '--pr', '1', '-C', target)),
            (os.path.join(CHATS, 'next_issue.py'), ('-C', target)),
            (os.path.join(CHATS, 'overview_state.py'), ('-C', target)),
        ]  # start_issue_chat.py answers in a form of its own: its test is below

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
            if tool.endswith(('push_branch.py', 'push_landing.py')):  # its pre-push hook is no version of the template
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
