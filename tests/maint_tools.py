#!/usr/bin/env python3
"""Tests of the maintainers' tools (#125): python3 tests/maint_tools.py.

Protects: tools/sync_copies.py (silent)

- tools/sync_copies.py finds a copy that differs from its owner, writes it (a whole file, or a
  block of definitions with the text around it kept), and exits 0 with --check on this tree;
- a block file that is not UTF-8 is an error (exit 2), not a traceback;
- tools/bump_version.py refuses a numeric JSON version with its usual message, not a TypeError;
- the skill budget of tests/skills_format.py fails when a body or the descriptions grow, naming
  the skill and both numbers.
Each case works on a temporary copy of the repository's files.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
SYNC = os.path.join(ROOT, 'tools', 'sync_copies.py')
BUMP = os.path.join(ROOT, 'tools', 'bump_version.py')


def tracked():
    out = subprocess.run(['git', '-C', ROOT, 'ls-files', '-z', '--cached', '--others',
                          '--exclude-standard'], capture_output=True, text=True, check=True)
    return [p for p in out.stdout.split('\0') if p and os.path.isfile(os.path.join(ROOT, p))]


FILES = tracked()


class Tree(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='maint-tools-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        for rel in FILES:
            target = os.path.join(self.tmp, rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copy2(os.path.join(ROOT, rel), target)

    def path(self, rel):
        return os.path.join(self.tmp, *rel.split('/'))

    def read(self, rel):
        with open(self.path(rel), 'rb') as f:
            return f.read()

    def write(self, rel, data):
        with open(self.path(rel), 'wb') as f:
            f.write(data)

    def run_tool(self, script, *args):
        return subprocess.run([sys.executable, script, *args, '--root', self.tmp],
                              capture_output=True, text=True)


class SyncCopies(Tree):
    def test_this_tree_has_no_difference(self):
        r = subprocess.run([sys.executable, SYNC, '--check'], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_whole_file_copy_is_found_and_written(self):
        rel = 'plugins/issue-chats/scripts/landing.py'
        self.write(rel, self.read(rel) + b'# drift\n')
        r = self.run_tool(SYNC, '--check')
        self.assertEqual(r.returncode, 1)
        self.assertIn(rel + ' differs from plugins/core/scripts/landing.py', r.stdout)
        self.assertIn(b'# drift', self.read(rel))  # --check writes nothing
        r = self.run_tool(SYNC)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('wrote ' + rel, r.stdout)
        self.assertIn('bump_version.py issue-chats', r.stdout)
        self.assertEqual(self.read(rel), self.read('plugins/core/scripts/landing.py'))
        self.assertEqual(self.run_tool(SYNC, '--check').returncode, 0)

    def test_a_block_copy_keeps_the_text_around_it(self):
        owner = 'plugins/security/scripts/scan_secrets.py'
        copy = 'plugins/guards/scripts/pre_tool_personal_data.py'
        self.write(owner, self.read(owner).replace(b'FIRST_FEW_BYTES = 8000',
                                                   b'FIRST_FEW_BYTES = 9000'))
        around = self.read(copy).replace(b'PUSH_DIFF = [', b'PUSH_DIFF  = [')
        self.write(copy, around)
        r = self.run_tool(SYNC, '--check')
        self.assertEqual(r.returncode, 1)
        self.assertIn('(FIRST_FEW_BYTES through NEW_BLOB)', r.stdout)
        r = self.run_tool(SYNC)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.read(copy), around.replace(b'FIRST_FEW_BYTES = 8000',
                                                         b'FIRST_FEW_BYTES = 9000'))
        self.assertIn(b'PUSH_DIFF  = [', self.read(copy))  # outside the block: kept

    def test_a_non_utf8_block_file_is_an_error_not_a_crash(self):
        copy = 'plugins/guards/scripts/pre_tool_personal_data.py'
        data = self.read(copy).replace(b'FIRST_FEW_BYTES = 8000',
                                       b'FIRST_FEW_BYTES = 8000\xff')
        self.write(copy, data)
        r = self.run_tool(SYNC, '--check')
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn(copy + ' is not UTF-8', r.stdout)
        self.assertNotIn('Traceback', r.stderr)
        self.assertEqual(self.read(copy), data)

    def test_a_one_function_block(self):
        copy = 'plugins/guards/scripts/pre_tool_merge_guard.py'
        data = self.read(copy)
        self.write(copy, data.replace(b"path.startswith('.claude/')",
                                      b"path.startswith('.claude')"))
        r = self.run_tool(SYNC, '--check')
        self.assertEqual(r.returncode, 1)
        self.assertIn(copy + ' differs from plugins/core/scripts/work_proof.py (protected)', r.stdout)
        self.assertEqual(self.run_tool(SYNC).returncode, 0)
        self.assertEqual(self.read(copy), data)

    def test_a_missing_block_is_an_error_not_a_write(self):
        copy = 'plugins/guards/scripts/pre_tool_merge_guard.py'
        data = self.read(copy).replace(b'def protected(path):', b'def guarded(path):')
        self.write(copy, data)
        r = self.run_tool(SYNC)
        self.assertEqual(r.returncode, 2)
        self.assertIn('no single block from protected through protected', r.stdout)
        self.assertEqual(self.read(copy), data)

    def test_repo_checks_reads_the_same_list(self):
        rel = 'plugins/security/scripts/gitignore-secrets'
        self.write(rel, self.read(rel) + b'extra\n')
        r = subprocess.run([sys.executable, self.path('tests/repo_checks.py')],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn(rel + ' differs from templates/gitignore-secrets', r.stdout)


class BumpVersion(Tree):
    def test_a_numeric_version_is_refused_without_a_traceback(self):
        name = 'agentic-github-flow-core'
        files = ['plugins/core/.claude-plugin/plugin.json',
                 'plugins/core/.codex-plugin/plugin.json']
        for rel in files:
            data = json.loads(self.read(rel))
            data['version'] = 1
            self.write(rel, json.dumps(data).encode())
        market = '.claude-plugin/marketplace.json'
        entries = json.loads(self.read(market))
        next(e for e in entries['plugins'] if e.get('name') == name)['version'] = 1
        self.write(market, json.dumps(entries).encode())
        before = [self.read(rel) for rel in files + [market]]
        r = self.run_tool(BUMP, 'core')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('version 1 is not three numbers', r.stdout)
        self.assertNotIn('Traceback', r.stderr)
        self.assertEqual(before, [self.read(rel) for rel in files + [market]])


class SkillBudget(Tree):
    SKILL = 'plugins/core/skills/spec-first/SKILL.md'

    def check(self):
        return subprocess.run([sys.executable, self.path('tests/skills_format.py')],
                              capture_output=True, text=True)

    def test_the_tree_is_within_its_budget(self):
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_100_more_bytes_in_a_body_fail_with_the_name_and_both_numbers(self):
        data = self.read(self.SKILL)
        body = len(data) - data.index(b'\n---\n', 4) - len(b'\n---\n')
        self.write(self.SKILL, data + b'x' * 99 + b'\n')
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn('spec-first: SKILL.md body is %d bytes, over its budget of %d'
                      % (body + 100, body), r.stdout)

    def test_longer_descriptions_fail_with_both_numbers(self):
        data = self.read(self.SKILL)
        self.write(self.SKILL, data.replace(b'\ndescription: ', b'\ndescription: Longer now. ', 1))
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertRegex(r.stdout, r'descriptions of all skills are (\d+) bytes together, over '
                                   r'the budget of (\d+)')

    def test_a_new_skill_needs_a_row(self):
        folder = self.path('plugins/core/skills/new-skill')
        os.makedirs(folder)
        with open(os.path.join(folder, 'SKILL.md'), 'w', encoding='utf-8') as f:
            f.write('---\nname: new-skill\ndescription: A new skill that does one thing, used '
                    'when the test says so.\n---\n\nBody.\n')
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("no row in BODY_BUDGET (tests/skills_format.py); add 'new-skill': 7",
                      r.stdout)


if __name__ == '__main__':
    unittest.main(verbosity=1)
