#!/usr/bin/env python3
"""Checks merge_landing.py (#50, frozen .claude) in throwaway repositories:
python3 tests/merge_landing.py.

Protects: plugins/core/scripts/merge_landing.py (loss),
  plugins/core/scripts/remove_merged_worktree.py (loss),
  plugins/issue-chats/scripts/chat_archivable.py (loss)

A bare repository stands in for GitHub. The task worktree's .claude/ is made read-only (mode
555 directories, 444 files) to stand in for the Claude Code sandbox, which keeps a session from
writing its own working directory's .claude/: a plain `git merge` of a main that changed
.claude/ then fails as it does in the sandbox. On Windows, or as root, a mode cannot protect a
folder: there the cases run unprotected, which the tool treats the same, and only the baseline
failure is skipped. Then remove_merged_worktree.py and chat_archivable.py must accept the frozen
worktree once its work is merged, and keep it when a frozen file changed. Offline.
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
TOOL = os.path.join(ROOT, 'plugins', 'core', 'scripts', 'merge_landing.py')
REMOVE = os.path.join(ROOT, 'plugins', 'core', 'scripts', 'remove_merged_worktree.py')
ARCHIVABLE = os.path.join(ROOT, 'plugins', 'issue-chats', 'scripts', 'chat_archivable.py')
CAN_PROTECT = os.name != 'nt' and os.geteuid() != 0
sys.path.insert(0, os.path.join(ROOT, 'plugins', 'core', 'scripts'))
import work_proof  # noqa: E402


class FrozenMerge(unittest.TestCase):
    def setUp(self):
        self.dir = os.path.realpath(tempfile.mkdtemp(prefix='merge-landing-'))
        config = os.path.join(self.dir, 'gitconfig')
        with open(config, 'w') as f:
            f.write('[advice]\n\tdetachedHead = false\n')
        self.env = dict(os.environ, GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=config,
                        GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@example.invalid',
                        GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@example.invalid',
                        AGENTIC_GITHUB_FLOW_GH=json.dumps([sys.executable, '-c',
                                                           'print("[]")']))
        self.origin = os.path.join(self.dir, 'origin.git')
        self.repo = os.path.join(self.dir, 'repo')
        self.wt = os.path.join(self.dir, 'repo-worktrees', 'task')
        self.git(self.dir, 'init', '-q', '--bare', '-b', 'main', self.origin)
        self.git(self.dir, 'clone', '-q', self.origin, self.repo)
        for rel, text in (('README.md', 'start\n'), ('.claude/settings.json', 's1\n'),
                          ('.claude/old.md', 'old\n'), ('.claude/agents/a.md', 'agent\n'),
                          ('.claude/.gitignore', 'settings.local.json\n'), ('.mcp.json', '{}\n')):
            self.write(self.repo, rel, text)
        self.commit(self.repo, 'start', 'README.md', '.claude', '.mcp.json')
        self.git(self.repo, 'push', '-q', 'origin', 'main')
        self.git(self.repo, 'remote', 'set-head', 'origin', 'main')
        self.git(self.repo, 'worktree', 'add', '-q', '-b', 'agent/task', self.wt, 'origin/main')
        self.write(self.wt, 'task.txt', 'task\n')
        self.commit(self.wt, 'task', 'task.txt')
        self.write(self.wt, '.claude/settings.local.json', 'local\n')  # ignored, never tracked
        self.protected = False

    def tearDown(self):
        self.protect(False)
        shutil.rmtree(self.dir, ignore_errors=True)

    # helpers
    def git(self, cwd, *args, check=True):
        r = subprocess.run(['git', *args], cwd=cwd, env=self.env, capture_output=True, text=True)
        if check and r.returncode:
            raise AssertionError('git %s: %s' % (' '.join(args), r.stderr))
        return r

    def write(self, folder, rel, text):
        path = os.path.join(folder, *rel.split('/'))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', newline='') as f:
            f.write(text)

    def read(self, rel):
        with open(os.path.join(self.wt, *rel.split('/')), newline='') as f:
            return f.read()

    def commit(self, cwd, message, *paths):
        self.git(cwd, 'add', '--', *paths)
        self.git(cwd, 'commit', '-q', '-m', message)

    def land_on_main(self, message, writes=(), deletes=()):
        """A commit on origin's main made from the primary checkout, as another chat's merge."""
        for rel, text in writes:
            self.write(self.repo, rel, text)
        if deletes:
            self.git(self.repo, 'rm', '-q', '--', *deletes)
        self.commit(self.repo, message, *[rel for rel, _ in writes] or ['README.md'])
        self.git(self.repo, 'push', '-q', 'origin', 'main')
        self.git(self.wt, 'fetch', '-q', 'origin')

    def protect(self, on=True):
        """Stand in for the sandbox: the task worktree's .claude/ becomes read-only."""
        if on and not CAN_PROTECT:
            return
        for folder, _, files in os.walk(os.path.join(self.wt, '.claude')):
            for name in files:
                os.chmod(os.path.join(folder, name), 0o444 if on else 0o644)
            os.chmod(folder, 0o555 if on else 0o755)
        self.protected = on

    def tool(self, *args):
        r = subprocess.run([sys.executable, TOOL, '-C', self.wt, *args], env=self.env,
                           capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def claude_files(self):
        found = {}
        for folder, _, files in os.walk(os.path.join(self.wt, '.claude')):
            for name in files:
                full = os.path.join(folder, name)
                with open(full, 'rb') as f:
                    found[os.path.relpath(full, self.wt).replace(os.sep, '/')] = f.read()
        return found

    def head(self, ref='HEAD'):
        return self.git(self.wt, 'rev-parse', ref).stdout.strip()

    def merge_tree(self):
        return self.git(self.wt, 'merge-tree', '--write-tree', 'HEAD', 'origin/main'
                        ).stdout.split()[0]

    def main_changes_claude(self):
        self.land_on_main('main changes .claude',
                          writes=[('README.md', 'main\n'), ('.claude/settings.json', 's2\n'),
                                  ('.claude/skills/x/SKILL.md', 'skill\n')],
                          deletes=['.claude/old.md'])

    # cases
    @unittest.skipUnless(CAN_PROTECT, 'a file mode cannot protect a folder here')
    def test_baseline_a_plain_merge_fails_on_a_protected_claude(self):
        self.main_changes_claude()
        before = self.head()
        self.protect()
        r = self.git(self.wt, 'merge', '--no-edit', 'origin/main', check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('.claude', r.stderr)
        self.assertEqual(self.head(), before)

    def test_a_merge_without_claude_changes_is_a_plain_merge(self):
        self.land_on_main('readme only', writes=[('README.md', 'main\n')])
        self.protect()
        expected = self.merge_tree()
        code, out = self.tool('origin/main')
        self.assertEqual(code, 0, out)
        self.assertNotIn('frozen', out)
        self.assertEqual(self.head('HEAD^{tree}'), expected)
        self.assertEqual(len(self.git(self.wt, 'rev-list', '--parents', '-1', 'HEAD'
                                      ).stdout.split()), 3)
        self.assertFalse(os.path.exists(os.path.join(
            self.git(self.wt, 'rev-parse', '--absolute-git-dir').stdout.strip(),
            'agentic-github-flow-frozen.json')))
        code, out = self.tool('origin/main')
        self.assertEqual(code, 0, out)
        self.assertIn('nothing to merge', out)

    def test_the_frozen_merge_commits_the_merge_and_leaves_claude_alone(self):
        self.main_changes_claude()
        self.protect()
        before = self.claude_files()
        expected = self.merge_tree()
        code, out = self.tool('origin/main')
        self.assertEqual(code, 0, out)
        self.assertIn('frozen', out)
        self.assertEqual(self.head('HEAD^{tree}'), expected)
        self.assertEqual(len(self.git(self.wt, 'rev-list', '--parents', '-1', 'HEAD'
                                      ).stdout.split()), 3)
        self.assertEqual(self.read('README.md'), 'main\n')
        after = self.claude_files()
        if self.protected:  # the deleted file stays on disk, untracked
            self.assertEqual(after, before)
            self.assertEqual(self.git(self.wt, 'status', '--porcelain').stdout,
                             '?? .claude/old.md\n')
        else:  # unprotected, git deletes what main deleted, and writes nothing else
            del before['.claude/old.md']
            self.assertEqual(after, before)
            self.assertEqual(self.git(self.wt, 'status', '--porcelain').stdout, '')
        self.assertEqual(self.read('.claude/settings.local.json'), 'local\n')
        self.assertEqual(self.git(self.wt, 'show', 'HEAD:.claude/settings.json').stdout, 's2\n')
        flags = self.git(self.wt, 'ls-files', '-v', '--', '.claude').stdout.splitlines()
        self.assertIn('S .claude/settings.json', flags)
        self.assertIn('S .claude/skills/x/SKILL.md', flags)
        self.assertIn('H .claude/agents/a.md', flags)
        # a follow-up commit, and later merges: one of other files, one of a frozen path again
        self.write(self.wt, 'more.txt', 'more\n')
        self.commit(self.wt, 'follow-up', 'more.txt')
        self.land_on_main('readme again', writes=[('README.md', 'again\n')])
        code, out = self.tool('origin/main')
        self.assertEqual(code, 0, out)
        self.land_on_main('settings again', writes=[('.claude/settings.json', 's3\n'),
                                                    ('.mcp.json', '{"x": 1}\n')])
        expected = self.merge_tree()
        code, out = self.tool('origin/main')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.head('HEAD^{tree}'), expected)
        self.assertEqual(self.read('.claude/settings.json'), 's1\n')
        self.assertEqual(self.read('.mcp.json'), '{}\n')
        self.assertEqual(self.read('README.md'), 'again\n')

    def test_a_conflict_in_claude_is_refused_and_changes_nothing(self):
        self.land_on_main('main settings', writes=[('.claude/settings.json', 'main\n')])
        self.write(self.wt, '.claude/settings.json', 'task\n')
        self.commit(self.wt, 'task settings', '.claude/settings.json')
        self.protect()
        before, flags = self.head(), self.git(self.wt, 'ls-files', '-v').stdout
        code, out = self.tool('origin/main')
        self.assertEqual(code, 1, out)
        self.assertIn('ship-change skill says in step 2', out)
        self.assertEqual(self.head(), before)
        self.assertEqual(self.git(self.wt, 'ls-files', '-v').stdout, flags)
        self.assertEqual(self.git(self.wt, 'status', '--porcelain').stdout, '')

    def test_a_changed_claude_file_on_disk_is_refused(self):
        self.main_changes_claude()
        self.write(self.wt, '.claude/settings.json', 'edited\n')
        before = self.head()
        code, out = self.tool('origin/main')
        self.assertEqual(code, 1, out)
        self.assertIn('.claude/settings.json differs from HEAD', out)
        self.assertEqual(self.head(), before)
        self.assertNotIn('S ', self.git(self.wt, 'ls-files', '-v').stdout)

    def test_the_primary_checkout_is_refused(self):
        other = os.path.join(self.dir, 'other')
        self.git(self.dir, 'clone', '-q', self.origin, other)
        self.main_changes_claude()
        self.git(other, 'fetch', '-q', 'origin')
        self.write(other, 'own.txt', 'own\n')
        self.commit(other, 'own', 'own.txt')
        r = subprocess.run([sys.executable, TOOL, '-C', other, 'origin/main'], env=self.env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('primary checkout', r.stderr)

    def test_the_frozen_worktree_is_archivable_and_removable_once_merged(self):
        self.main_changes_claude()
        self.protect()
        code, out = self.tool('origin/main')
        self.assertEqual(code, 0, out)
        self.git(self.wt, 'push', '-q', 'origin', 'agent/task')
        r = subprocess.run([sys.executable, ARCHIVABLE, self.wt], env=self.env, cwd=self.repo,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith('ok'), r.stdout)
        # the sandbox ends with the chat; the cleanup runs from another session. An ignored
        # file keeps a worktree unless proven regenerable, frozen or not: not this test's case
        self.protect(False)
        os.remove(os.path.join(self.wt, '.claude', 'settings.local.json'))
        self.git(self.repo, 'merge', '-q', '--no-ff', '-m', 'merge task', 'origin/agent/task')
        self.git(self.repo, 'push', '-q', 'origin', 'main')
        self.write(self.wt, '.claude/settings.json', 'changed after the freeze\n')
        r = subprocess.run([sys.executable, REMOVE, self.wt], cwd=self.repo, env=self.env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('settings.json (hidden by skip-worktree)', r.stdout)
        r = subprocess.run([sys.executable, ARCHIVABLE, self.wt], env=self.env, cwd=self.repo,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.write(self.wt, '.claude/settings.json', 's1\n')
        if CAN_PROTECT:
            self.assertTrue(os.path.isfile(os.path.join(self.wt, '.claude', 'old.md')))
        r = subprocess.run([sys.executable, REMOVE, self.wt], cwd=self.repo, env=self.env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('frozen: by merge_landing.py', r.stdout)
        self.assertFalse(os.path.exists(self.wt))

    def test_a_mark_that_hides_local_changes_is_refused(self):
        # review of #54, finding 1: a skip-worktree or assume-unchanged entry the tool did not
        # set hides local changes from git status; the frozen merge must not run over it
        for rel, mark in (('.claude/settings.json', '--skip-worktree'),
                          ('README.md', '--skip-worktree'), ('README.md', '--assume-unchanged')):
            with self.subTest(rel=rel, mark=mark):
                self.setUp()
                self.main_changes_claude()
                self.git(self.wt, 'update-index', mark, '--', rel)
                self.write(self.wt, rel, 'local change\n')
                before, flags = self.head(), self.git(self.wt, 'ls-files', '-v').stdout
                code, out = self.tool('origin/main')
                self.assertEqual(code, 1, out)
                self.assertIn(rel + ' is marked', out)
                self.assertEqual(self.head(), before)
                self.assertEqual(self.git(self.wt, 'ls-files', '-v').stdout, flags)
                self.assertEqual(self.read(rel), 'local change\n')
                self.tearDown()
        self.setUp()

    def test_a_conflict_outside_claude_can_be_aborted_through_the_tool(self):
        # review of #54, finding 2: a plain `git merge --abort` fails on the frozen paths
        self.main_changes_claude()
        self.write(self.wt, 'README.md', 'task\n')
        self.commit(self.wt, 'task readme', 'README.md')
        self.protect()
        before, files = self.head(), self.claude_files()
        code, out = self.tool('origin/main')
        self.assertEqual(code, 1, out)
        self.assertIn('--abort', out)
        self.assertTrue(os.path.exists(os.path.join(
            self.git(self.wt, 'rev-parse', '--absolute-git-dir').stdout.strip(), 'MERGE_HEAD')))
        code, out = self.tool('--abort')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.head(), before)
        self.assertEqual(self.read('README.md'), 'task\n')
        self.assertEqual(self.claude_files(), files)
        code, out = self.tool('--abort')
        self.assertEqual(code, 1, out)
        self.assertIn('no merge in progress', out)

    def test_abort_after_an_earlier_freeze_keeps_the_worktree_usable(self):
        # second review of #54: on a writable disk the stopped merge deletes a file an earlier
        # merge froze; --abort writes HEAD's version back and the manifest must follow it
        self.land_on_main('main settings', writes=[('.claude/settings.json', 's2\n')])
        self.assertEqual(self.tool('origin/main')[0], 0)  # disk keeps s1, HEAD has s2
        self.write(self.wt, 'README.md', 'task\n')
        self.commit(self.wt, 'task readme', 'README.md')
        self.land_on_main('main deletes settings', writes=[('README.md', 'main\n')],
                          deletes=['.claude/settings.json'])
        code, out = self.tool('origin/main')
        self.assertEqual(code, 1, out)
        self.assertIsNone(work_proof.disk_state(self.wt, '.claude/settings.json'))
        code, out = self.tool('--abort')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read('.claude/settings.json'), 's2\n')
        self.assertEqual(work_proof.frozen_unexplained(self.wt, ['.claude/settings.json']), [])
        code, out = self.tool('origin/main')  # the same merge again: a conflict, not a refusal
        self.assertEqual(code, 1, out)
        self.assertNotIn('refused', out)

    def test_a_claude_conflict_resolved_in_another_worktree_comes_in_as_a_fast_forward(self):
        # review of #54, finding 3: the route ship-change step 2 gives for a .claude conflict
        self.land_on_main('main settings', writes=[('.claude/settings.json', 'main\n'),
                                                   ('README.md', 'main\n')])
        self.write(self.wt, '.claude/settings.json', 'task\n')
        self.commit(self.wt, 'task settings', '.claude/settings.json')
        self.protect()
        self.assertEqual(self.tool('origin/main')[0], 1)
        other = os.path.join(self.dir, 'repo-worktrees', 'task-integrate')
        self.git(self.repo, 'worktree', 'add', '-q', '-b', 'integrate/task', other, 'agent/task')
        self.assertNotEqual(self.git(other, 'merge', 'origin/main', check=False).returncode, 0)
        self.write(other, '.claude/settings.json', 'both\n')
        self.git(other, 'add', '--', '.claude/settings.json')
        self.git(other, 'commit', '-q', '--no-edit')
        code, out = self.tool('integrate/task')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.head(), self.head('integrate/task'))
        self.assertEqual(self.git(self.wt, 'show', 'HEAD:.claude/settings.json').stdout, 'both\n')
        self.assertEqual(self.read('.claude/settings.json'), 'task\n')
        self.assertEqual(self.read('README.md'), 'main\n')

    def test_an_untracked_file_that_is_not_frozen_still_keeps_the_worktree(self):
        self.main_changes_claude()
        self.protect()
        self.assertEqual(self.tool('origin/main')[0], 0)
        self.protect(False)
        self.write(self.wt, '.claude/notes.md', 'mine\n')
        self.git(self.wt, 'push', '-q', 'origin', 'agent/task')
        r = subprocess.run([sys.executable, ARCHIVABLE, self.wt], env=self.env, cwd=self.repo,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('.claude/notes.md', r.stdout)

    # #108: the leftovers of a bare `git merge` that died in the sandbox
    def main_adds_files(self, claude):
        writes = [('docs/new.md', 'new\n'), ('tools/run.sh', '#!/bin/sh\n')]
        if claude:
            writes.append(('.claude/settings.json', 's2\n'))
        self.land_on_main('main adds files', writes=writes)
        if os.name != 'nt':
            os.chmod(os.path.join(self.repo, 'tools', 'run.sh'), 0o755)
            self.git(self.repo, 'update-index', '--chmod=+x', 'tools/run.sh')
            self.git(self.repo, 'commit', '-q', '-m', 'executable')
            self.git(self.repo, 'push', '-q', 'origin', 'main')
            self.git(self.wt, 'fetch', '-q', 'origin')

    def leave(self, *pairs):
        for rel, text in pairs:
            self.write(self.wt, rel, text)

    def test_identical_leftovers_are_taken_in_on_both_paths(self):
        for claude in (False, True):
            with self.subTest(frozen=claude):
                if claude:
                    self.tearDown()
                    self.setUp()
                self.main_adds_files(claude)
                self.leave(('docs/new.md', 'new\n'), ('tools/run.sh', '#!/bin/sh\n'))
                self.assertNotEqual(self.git(self.wt, 'merge', '--no-edit', 'origin/main',
                                             check=False).returncode, 0)  # git refuses them
                self.protect()
                expected = self.merge_tree()
                code, out = self.tool('origin/main')
                self.assertEqual(code, 0, out)
                self.assertEqual(self.head('HEAD^{tree}'), expected)
                self.assertEqual(self.git(self.wt, 'status', '--porcelain',
                                          '--untracked-files=all').stdout, '')
                self.assertEqual(self.read('docs/new.md'), 'new\n')
                self.protect(False)

    def test_a_leftover_that_differs_is_refused_and_kept(self):
        for claude in (False, True):
            with self.subTest(frozen=claude):
                if claude:
                    self.tearDown()
                    self.setUp()
                self.main_adds_files(claude)
                self.leave(('docs/new.md', 'MINE\n'), ('tools/run.sh', '#!/bin/sh\n'))
                before = self.head()
                self.protect()
                code, out = self.tool('origin/main')
                self.assertEqual(code, 1, out)
                self.assertIn('docs/new.md', out)
                self.assertNotIn('tools/run.sh', out)
                self.assertEqual(self.head(), before)
                self.assertEqual(self.read('docs/new.md'), 'MINE\n')
                self.assertEqual(self.read('tools/run.sh'), '#!/bin/sh\n')
                self.assertFalse(os.path.exists(work_proof.git_path(
                    self.wt, work_proof.FROZEN_MANIFEST)))
                self.protect(False)

    def test_a_file_where_the_merge_needs_a_folder_is_refused(self):
        self.main_adds_files(False)
        self.leave(('docs', 'a file\n'))
        code, out = self.tool('origin/main')
        self.assertEqual(code, 1, out)
        self.assertIn('docs', out)
        with open(os.path.join(self.wt, 'docs')) as f:
            self.assertEqual(f.read(), 'a file\n')

    def test_a_tracked_folder_that_main_turns_into_a_file_merges(self):
        self.write(self.repo, 'a/x.md', 'x\n')
        self.commit(self.repo, 'folder a', 'a')
        self.git(self.repo, 'push', '-q', 'origin', 'main')
        self.git(self.wt, 'fetch', '-q', 'origin')
        self.assertEqual(self.tool('origin/main')[0], 0)
        self.git(self.repo, 'rm', '-q', '-r', '--', 'a')
        self.write(self.repo, 'a', 'now a file\n')
        self.commit(self.repo, 'a becomes a file', 'a')
        self.git(self.repo, 'push', '-q', 'origin', 'main')
        self.git(self.wt, 'fetch', '-q', 'origin')
        expected = self.merge_tree()
        code, out = self.tool('origin/main')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.head('HEAD^{tree}'), expected)
        self.assertEqual(self.read('a'), 'now a file\n')

    def test_a_rename_that_only_changes_case_merges(self):
        probe = os.path.join(self.wt, 'README.md'.lower().upper())
        if not os.path.exists(probe):
            self.skipTest('this file system tells names apart by case')
        self.write(self.repo, 'docs/Foo.md', 'foo\n')
        self.commit(self.repo, 'Foo', 'docs')
        self.git(self.repo, 'push', '-q', 'origin', 'main')
        self.git(self.wt, 'fetch', '-q', 'origin')
        self.assertEqual(self.tool('origin/main')[0], 0)
        self.git(self.repo, 'mv', 'docs/Foo.md', 'docs/foo.md')
        self.write(self.repo, 'docs/foo.md', 'foo, changed\n')
        self.commit(self.repo, 'rename by case', 'docs')
        self.git(self.repo, 'push', '-q', 'origin', 'main')
        self.git(self.wt, 'fetch', '-q', 'origin')
        expected = self.merge_tree()
        code, out = self.tool('origin/main')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.head('HEAD^{tree}'), expected)
        self.assertEqual(self.read('docs/foo.md'), 'foo, changed\n')

    def test_an_identical_leftover_in_claude_is_frozen_not_refused(self):
        self.land_on_main('main adds an agent', writes=[('.claude/agents/new.md', 'new\n')])
        self.write(self.wt, '.claude/agents/new.md', 'new\n')
        self.protect()
        expected = self.merge_tree()
        code, out = self.tool('origin/main')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.head('HEAD^{tree}'), expected)
        self.assertEqual(self.git(self.wt, 'status', '--porcelain', '--untracked-files=all'
                                  ).stdout, '')
        self.protect(False)
        self.write(self.wt, '.claude/agents/other.md', 'mine\n')
        self.land_on_main('main adds another', writes=[('.claude/agents/other.md', 'main\n')])
        code, out = self.tool('origin/main')
        self.assertEqual(code, 1, out)
        self.assertIn('.claude/agents/other.md', out)
        self.assertEqual(self.read('.claude/agents/other.md'), 'mine\n')

    def test_an_ignored_file_in_the_way_is_left_to_git(self):
        self.write(self.wt, '.gitignore', 'build.log\n')
        self.commit(self.wt, 'ignore', '.gitignore')
        self.write(self.wt, 'build.log', 'local\n')
        self.write(self.repo, 'build.log', 'tracked\n')
        self.git(self.repo, 'add', '-f', '--', 'build.log')
        self.git(self.repo, 'commit', '-q', '-m', 'track build.log')
        self.git(self.repo, 'push', '-q', 'origin', 'main')
        self.git(self.wt, 'fetch', '-q', 'origin')
        code, out = self.tool('origin/main')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read('build.log'), 'tracked\n')

    def test_leftovers_come_back_when_the_merge_fails_before_it_begins(self):
        self.main_adds_files(False)
        self.land_on_main('readme', writes=[('README.md', 'main\n')])
        self.leave(('docs/new.md', 'new\n'), ('README.md', 'main\n'))  # untracked and ` M`
        expected = self.merge_tree()
        # a held index lock makes the merge fail before it begins
        lock = work_proof.git_path(self.wt, 'index.lock')
        open(lock, 'w').close()
        try:
            code, out = self.tool('origin/main')
        finally:
            os.remove(lock)
        self.assertEqual(code, 1, out)
        self.assertEqual(self.read('docs/new.md'), 'new\n')
        self.assertEqual(self.read('README.md'), 'main\n')
        code, out = self.tool('origin/main')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.head('HEAD^{tree}'), expected)
        self.assertEqual(self.git(self.wt, 'status', '--porcelain', '--untracked-files=all'
                                  ).stdout, '')

    # #108, second review: a bare merge that was a fast-forward and died leaves tracked files
    # already rewritten to the ref's version (` M`) or deleted (` D`), not only untracked ones
    def fresh_task(self):
        """A task worktree at origin/main with no commits of its own: merging main is a
        fast-forward."""
        self.write(self.repo, 'gone.md', 'gone\n')
        self.commit(self.repo, 'gone.md', 'gone.md')
        self.git(self.repo, 'push', '-q', 'origin', 'main')
        self.wt = os.path.join(self.dir, 'repo-worktrees', 'fresh')
        self.git(self.repo, 'worktree', 'add', '-q', '-b', 'agent/fresh', self.wt, 'origin/main')

    @unittest.skipUnless(CAN_PROTECT, 'a file mode cannot protect a folder here')
    def test_a_dead_fast_forward_is_taken_in_on_the_frozen_path(self):
        self.fresh_task()
        # a changed and a new file in an existing .claude/ folder: a deletion or a new folder
        # there stops git before it updates anything (measured, git 2.54), leaving no ` M`
        self.land_on_main('main changes .claude and more',
                          writes=[('README.md', 'main\n'), ('.claude/settings.json', 's2\n'),
                                  ('.claude/agents/new.md', 'new\n'),
                                  ('docs/new.md', 'new\n')],
                          deletes=['gone.md'])
        self.protect()
        bare = self.git(self.wt, 'merge', '--no-edit', 'origin/main', check=False)
        self.assertNotEqual(bare.returncode, 0, bare.stdout)
        status = self.git(self.wt, 'status', '--porcelain', '--untracked-files=all').stdout
        self.assertIn(' M README.md', status)  # the fixture reproduces the dead fast-forward
        self.assertIn('?? docs/new.md', status)
        before = self.claude_files()
        expected = self.merge_tree()
        code, out = self.tool('origin/main')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.head(), self.head('origin/main'))
        self.assertEqual(self.head('HEAD^{tree}'), expected)
        self.assertEqual(self.git(self.wt, 'status', '--porcelain', '--untracked-files=all'
                                  ).stdout, '')
        self.assertEqual(self.read('README.md'), 'main\n')
        self.assertFalse(os.path.lexists(os.path.join(self.wt, 'gone.md')))
        self.assertEqual(self.claude_files(), before)

    def file_becomes_folder(self, claude):
        """A task with no commits of its own; main turns the file `a` into the folder `a/b/x`."""
        self.write(self.repo, 'a', 'file a\n')
        self.commit(self.repo, 'file a', 'a')
        self.git(self.repo, 'push', '-q', 'origin', 'main')
        self.fresh_task()
        self.git(self.repo, 'rm', '-q', '--', 'a')
        writes = [('a/b/x', 'x\n'), ('README.md', 'main\n')]
        if claude:
            writes.append(('.claude/settings.json', 's2\n'))
        self.land_on_main('a becomes a folder', writes=writes)

    @unittest.skipUnless(CAN_PROTECT, 'a file mode cannot protect a folder here')
    def test_a_dead_fast_forward_that_turns_a_file_into_a_folder_is_taken_in(self):
        self.file_becomes_folder(True)
        self.protect()
        self.assertNotEqual(self.git(self.wt, 'merge', '--no-edit', 'origin/main',
                                     check=False).returncode, 0)
        status = self.git(self.wt, 'status', '--porcelain', '--untracked-files=all').stdout
        self.assertIn(' D a', status)  # the fixture reproduces it: `a` is a folder now
        self.assertIn('?? a/b/x', status)
        code, out = self.tool('origin/main')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.head(), self.head('origin/main'))
        self.assertEqual(self.git(self.wt, 'status', '--porcelain', '--untracked-files=all'
                                  ).stdout, '')
        self.assertEqual(self.read('a/b/x'), 'x\n')

    def test_a_folder_of_leftovers_comes_back_when_the_merge_fails_before_it_begins(self):
        self.file_becomes_folder(False)
        os.remove(os.path.join(self.wt, 'a'))
        self.leave(('a/b/x', 'x\n'), ('README.md', 'main\n'))
        lock = work_proof.git_path(self.wt, 'index.lock')
        open(lock, 'w').close()
        try:
            code, out = self.tool('origin/main')
        finally:
            os.remove(lock)
        self.assertEqual(code, 1, out)
        self.assertEqual(self.read('a/b/x'), 'x\n')
        self.assertEqual(self.read('README.md'), 'main\n')
        code, out = self.tool('origin/main')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.head(), self.head('origin/main'))
        self.assertEqual(self.git(self.wt, 'status', '--porcelain', '--untracked-files=all'
                                  ).stdout, '')

    def test_a_folder_that_holds_a_file_of_ones_own_is_refused(self):
        self.file_becomes_folder(False)
        os.remove(os.path.join(self.wt, 'a'))
        self.leave(('a/b/x', 'x\n'), ('a/mine.txt', 'mine\n'))
        before = self.head()
        code, out = self.tool('origin/main')
        self.assertEqual(code, 1, out)
        self.assertIn(': a;', out)
        self.assertEqual(self.head(), before)
        self.assertEqual(self.read('a/mine.txt'), 'mine\n')
        self.assertEqual(self.read('a/b/x'), 'x\n')

    def test_a_submodule_whose_checkout_lags_is_left_to_git(self):
        """A merge never moves a submodule's checkout, so after one that moved its pointer the
        checkout lags HEAD (` M lib`); the next merge that moves it again goes through, as a
        plain `git merge` does (fifth review of #109)."""
        lib = os.path.join(self.dir, 'lib')
        self.git(self.dir, 'init', '-q', '-b', 'main', lib)
        commits = []
        for n in (1, 2, 3):
            self.write(lib, 'v.txt', '%d\n' % n)
            self.commit(lib, 'c%d' % n, 'v.txt')
            commits.append(self.git(lib, 'rev-parse', 'HEAD').stdout.strip())
        allow = ('-c', 'protocol.file.allow=always')
        self.git(self.repo, *allow, 'submodule', 'add', '-q', lib, 'lib')
        self.git(os.path.join(self.repo, 'lib'), 'checkout', '-q', commits[1])
        self.commit(self.repo, 'lib at c2', '.gitmodules', 'lib')
        self.git(self.repo, 'push', '-q', 'origin', 'main')
        self.fresh_task()
        self.git(self.wt, *allow, 'submodule', 'update', '-q', '--init')
        self.git(os.path.join(self.wt, 'lib'), 'checkout', '-q', commits[0])
        self.assertIn(' M lib', self.git(self.wt, 'status', '--porcelain').stdout)
        self.git(os.path.join(self.repo, 'lib'), 'checkout', '-q', commits[2])
        self.commit(self.repo, 'lib at c3', 'lib')
        self.git(self.repo, 'push', '-q', 'origin', 'main')
        self.git(self.wt, 'fetch', '-q', 'origin')
        code, out = self.tool('origin/main')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.head(), self.head('origin/main'))

    def test_tracked_leftovers_equal_to_the_merge_are_taken_in_on_the_plain_path(self):
        self.fresh_task()
        self.land_on_main('main changes files', writes=[('README.md', 'main\n'),
                                                        ('docs/new.md', 'new\n')],
                          deletes=['gone.md'])
        # what a fast-forward that died leaves: rewritten, deleted and new files
        self.leave(('README.md', 'main\n'), ('docs/new.md', 'new\n'))
        os.remove(os.path.join(self.wt, 'gone.md'))
        self.assertNotEqual(self.git(self.wt, 'merge', '--no-edit', 'origin/main',
                                     check=False).returncode, 0)  # git refuses them
        code, out = self.tool('origin/main')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.head(), self.head('origin/main'))
        self.assertEqual(self.git(self.wt, 'status', '--porcelain', '--untracked-files=all'
                                  ).stdout, '')

    def test_a_tracked_change_that_differs_from_the_merge_is_refused(self):
        for claude in (False, True):
            with self.subTest(frozen=claude):
                if claude:
                    self.tearDown()
                    self.setUp()
                self.fresh_task()
                if claude:
                    self.main_changes_claude()
                self.land_on_main('main changes files', writes=[('README.md', 'main\n'),
                                                                ('docs/new.md', 'new\n')])
                self.leave(('README.md', 'MINE\n'), ('docs/new.md', 'new\n'))
                before = self.head()
                self.protect()
                code, out = self.tool('origin/main')
                self.assertEqual(code, 1, out)
                self.assertIn('README.md', out)
                self.assertNotIn('docs/new.md', out)
                self.assertEqual(self.head(), before)
                self.assertEqual(self.read('README.md'), 'MINE\n')
                self.assertEqual(self.read('docs/new.md'), 'new\n')
                self.assertFalse(os.path.exists(work_proof.git_path(
                    self.wt, work_proof.FROZEN_MANIFEST)))
                self.protect(False)
                # a staged change that differs is refused too
                self.git(self.wt, 'add', '--', 'README.md')
                self.assertEqual(self.tool('origin/main')[0], 1)
                self.assertEqual(self.read('README.md'), 'MINE\n')
                # one staged as the merge's version is git's to take
                self.write(self.wt, 'README.md', 'main\n')
                self.git(self.wt, 'add', '--', 'README.md')
                code, out = self.tool('origin/main')
                self.assertEqual(code, 0, out)
                self.assertEqual(self.head(), self.head('origin/main'))

if __name__ == '__main__':
    unittest.main()
