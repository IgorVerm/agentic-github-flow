#!/usr/bin/env python3
"""Checks the selection of `python3 tests/run_all.py --changed`: python3 tests/run_all_changed.py.

Protects: tests/run_all.py (gate), tests/check_triggers.json (gate)

- a documentation-only change runs only the entries that run on every change (`*`);
- a path no pattern knows, a change to run_all.py or to the trigger map, a missing map, or
  changed paths that cannot be read, run every test;
- a script change runs the tests that name it, plus the `*` entries; a test's own file runs it;
- patterns match as merge_pr.py reads them (case folded, `*` across `/`, a bare folder);
- the map itself: one entry per file of TESTS and nothing else, every pattern matching a file
  git lists (tracked, or untracked and not ignored, as a new file of the same change is), so no entry is "cannot tell" for merge_pr.py and no typo goes unseen;
- the command line: paths after the options, the VERIFY_CHANGED file, --dry-run.
"""
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import run_all  # noqa: E402

ALWAYS = ['skills_format.py', 'repo_checks.py']
TRIGGERS, _ = run_all.load_map()


def select(*paths):
    return run_all.select(run_all.TESTS, TRIGGERS, list(paths))


class Selection(unittest.TestCase):
    def test_documentation_only_runs_the_always_run_files(self):
        names, why = select('README.md', 'docs/guide.md', 'HANDOFF.md', 'DESIGN_DECISIONS.md',
                            'docs/proposals/verification-gate.md')
        self.assertIsNone(why)
        self.assertEqual(names, ALWAYS)

    def test_no_changed_path_runs_the_always_run_files(self):
        self.assertEqual(select(), (ALWAYS, None))

    def test_an_unknown_path_runs_everything(self):
        for path in ('newfolder/tool.py', '.github/workflows/ci.yml', 'plugins/core/new.txt',
                     'tools/fuzz_git_guard.py', '.gitattributes'):
            names, why = select('README.md', path)
            self.assertEqual(names, run_all.TESTS, path)
            self.assertIn(path, why)

    def test_the_selection_itself_runs_everything(self):
        for path in run_all.SELECTION:
            self.assertEqual(select(path)[0], run_all.TESTS, path)

    def test_no_map_runs_everything(self):
        self.assertEqual(run_all.select(run_all.TESTS, None, ['README.md'])[0], run_all.TESTS)

    def test_a_script_runs_the_tests_that_name_it(self):
        names, why = select('plugins/core/scripts/verify.py')
        self.assertIsNone(why)
        self.assertEqual(set(names), set(ALWAYS) | {
            'verify.py', 'verify_report.py', 'worktree_tools.py', 'pre_push_checks.py',
            'push_branch.py', 'push_landing.py', 'promote_main.py'})

    def test_a_shared_script_runs_every_test_that_imports_it(self):
        names, _ = select('plugins/core/scripts/landing.py')
        for name in ('landing.py', 'merge_pr.py', 'review_verdict.py', 'verify.py',
                     'new_worktree.py', 'promote_main.py'):
            self.assertIn(name, names)
        self.assertNotIn('codex_worker.py', names)

    def test_a_test_file_runs_itself(self):
        names, why = select('tests/merge_pr.py')
        self.assertIsNone(why)
        self.assertEqual(names, ALWAYS + ['merge_pr.py'])

    def test_a_file_of_tests_without_an_entry_runs_on_every_change(self):
        names, _ = run_all.select(['a.py', 'b.py'], {'tests/a.py': ['x/*']}, ['x/y'])
        self.assertEqual(names, ['a.py', 'b.py'])
        names, _ = run_all.select(['a.py', 'b.py'], {'tests/a.py': ['x/*'], 'tests/b.py': ['z']},
                                  ['x/y'])
        self.assertEqual(names, ['a.py'])


class Matching(unittest.TestCase):
    def test_patterns(self):
        self.assertTrue(run_all.matches('plugins/core/skills/verify/SKILL.md',
                                        ['plugins/*/skills/*']))
        self.assertTrue(run_all.matches('docs/a/b.md', ['docs']))
        self.assertTrue(run_all.matches('docs/a/b.md', ['docs/']))
        self.assertTrue(run_all.matches('Readme.MD', ['README.md']))
        self.assertFalse(run_all.matches('docsx/a.md', ['docs']))
        self.assertFalse(run_all.matches('README.md.bak', ['README.md']))


class TheMap(unittest.TestCase):
    def test_one_entry_per_test(self):
        self.assertIsNotNone(TRIGGERS)
        self.assertEqual(sorted(TRIGGERS), sorted('tests/' + n for n in run_all.TESTS))

    def test_always_run_entries(self):
        self.assertEqual(sorted(k for k, v in TRIGGERS.items() if run_all.EVERY in v),
                         sorted('tests/' + n for n in ALWAYS))

    def test_every_pattern_matches_a_tracked_file(self):
        listed = subprocess.run(['git', '-C', ROOT, 'ls-files', '-z', '--cached', '--others',
                                 '--exclude-standard'], capture_output=True, text=True)
        self.assertEqual(listed.returncode, 0, listed.stderr)
        files = [f for f in listed.stdout.split('\0') if f]
        for key, patterns in TRIGGERS.items():
            self.assertIn(key, files)
            for pattern in patterns:
                self.assertTrue(any(run_all.matches(f, [pattern]) for f in files),
                                '%s: %s matches no file' % (key, pattern))


class CommandLine(unittest.TestCase):
    def run_all(self, *args, changed=None):
        env = dict(os.environ)
        env.pop('VERIFY_CHANGED', None)
        if changed is not None:
            fd, listing = tempfile.mkstemp(suffix='.txt')
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                f.write(''.join(p + '\n' for p in changed))
            env['VERIFY_CHANGED'] = listing
            self.addCleanup(os.unlink, listing)
        return subprocess.run([sys.executable, os.path.join(HERE, 'run_all.py'), *args],
                              capture_output=True, text=True, env=env)

    def test_paths_named(self):
        r = self.run_all('--changed', '--dry-run', 'README.md', './docs/guide.md')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('changed: 2 path(s); running 2 of %d: %s' % (
            len(run_all.TESTS), ', '.join(ALWAYS)), r.stdout)

    def test_the_verify_changed_file(self):
        r = self.run_all('--changed', '--dry-run', changed=['tools/new_tool.py'])
        self.assertIn('running %d of %d (tools/new_tool.py triggers no check by name)' % (
            len(run_all.TESTS), len(run_all.TESTS)), r.stdout)
        r = self.run_all('--changed', '--dry-run', changed=[])
        self.assertIn('changed: 0 path(s); running 2 of', r.stdout)

    def test_an_unreadable_listing_runs_everything(self):
        env = dict(os.environ, VERIFY_CHANGED=os.path.join(ROOT, 'no', 'such', 'file'))
        r = subprocess.run([sys.executable, os.path.join(HERE, 'run_all.py'), '--changed',
                            '--dry-run'], capture_output=True, text=True, env=env)
        self.assertIn('changed: unknown; running %d of %d (VERIFY_CHANGED cannot be read' % (
            len(run_all.TESTS), len(run_all.TESTS)), r.stdout)


if __name__ == '__main__':
    unittest.main()
