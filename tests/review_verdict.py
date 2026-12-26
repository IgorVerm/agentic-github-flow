#!/usr/bin/env python3
"""Checks plugins/core/scripts/review_verdict.py: python3 tests/review_verdict.py.

Protects: plugins/core/scripts/review_verdict.py (gate),
  plugins/core/scripts/verified_line.py (gate),
  plugins/core/skills/ship-change/local-main.md (gate)

The script owns the review comment's format: it writes the approval or the findings, posts them
with `gh pr comment`, and parses a comment for merge_pr.py. A stand-in `gh`
(AGENTIC_GITHUB_FLOW_GH) answers `pr view` from a fixture and records `pr comment` with the body
it was given. The cases: the approval it writes parses back to the full SHA it names; findings
never parse as an approval; it refuses a short or foreign SHA, a head that moved, a closed pull
request, an agent name that would break the signature, empty or non-UTF-8 findings; and it
exits 3 when it posted but cannot vouch for the head afterwards. That merge_pr.py
accepts what it writes is checked in tests/merge_pr.py.

It also checks verified_line.py beside it, the owner of the landing's `Verified:` line (#155):
each kind parses, `;` joins kinds, and a missing line, a second line, an unknown kind, empty
evidence, `none` without a reason or beside another kind, and a standing check without the
defect it fails on or the test that fails are refused, with a message that names the colon
when a kind stands without one; `check --pr` reads the body through gh; the task-check URLs and
a reviewer's dispute are found; the landing comment local-main.md prescribes parses (#226).
And its `Check open:` line (#283): each open part is given with its issue and who can show it, a
line that is malformed or stands as a bullet, bold or indented is refused, a body without one
parses as before, and `check` refuses a body that closes an issue whose part is open.
Offline: no network, no real gh.
"""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SCRIPTS = os.path.join(ROOT, 'plugins', 'core', 'scripts')
TOOL = os.path.join(SCRIPTS, 'review_verdict.py')
sys.path.insert(0, SCRIPTS)  # for landing.py, which the script imports
_spec = importlib.util.spec_from_file_location('review_verdict_script', TOOL)
rv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rv)  # by path: this test file has the same name
LINE_TOOL = os.path.join(SCRIPTS, 'verified_line.py')
LOCAL_MAIN = os.path.join(ROOT, 'plugins', 'core', 'skills', 'ship-change', 'local-main.md')
_spec = importlib.util.spec_from_file_location('verified_line_script', LINE_TOOL)
vl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vl)

ROBOT = '\N{ROBOT FACE}'
HEAD = 'a1b2c3d4e5f60718293a4b5c6d7e8f9012345678'
OTHER = 'ffffffffffffffffffffffffffffffffffffffff'

STUB = r'''import json, os, sys
s = json.load(open(os.environ['STUB_GH']))
a = sys.argv[1:]
entry = list(a)
if a[:2] == ['pr', 'comment']:
    entry.append(sys.stdin.read())
s.setdefault('log', []).append(entry)
json.dump(s, open(os.environ['STUB_GH'], 'w'))
if a[:2] == ['pr', 'view']:
    views = s['views']
    print(json.dumps(views[min(s.get('n', 0), len(views) - 1)]))
    s['n'] = s.get('n', 0) + 1
    json.dump(s, open(os.environ['STUB_GH'], 'w'))
    sys.exit(0)
if a[:2] == ['pr', 'comment']:
    print('https://github.com/acme/tool/pull/7#issuecomment-1'); sys.exit(0)
sys.exit(3)
'''


class Format(unittest.TestCase):
    def test_approval_parses_back_to_its_sha(self):
        for note in ('', 'No findings. Efficient design: checked, O(changed files).'):
            body = rv.approval('Claude Code', HEAD, note)
            self.assertTrue(body.startswith(ROBOT + ' Claude Code (review): Approved ' + HEAD))
            self.assertEqual(rv.verdict(body), (HEAD, body[len(ROBOT + ' Claude Code (review): '):].strip()))
            self.assertEqual(rv.approved_sha(body), HEAD)

    def test_a_signature_with_the_model_parses(self):
        # #95: signatures name the model (rules/core.md): `🤖 Claude Opus 5.5 (review):`.
        for agent in ('Claude Opus 5.5', 'Claude Fable 5.2'):
            body = rv.approval(agent, HEAD, 'checked')
            self.assertTrue(body.startswith(ROBOT + ' ' + agent + ' (review): Approved ' + HEAD))
            self.assertEqual(rv.approved_sha(body), HEAD)

    def test_findings_never_approve(self):
        for text in ('1. The loop rescans every row.', 'Approved ' + HEAD,
                     ROBOT + ' Codex (review): Approved ' + HEAD):
            body = rv.findings('Codex', HEAD, text)
            self.assertIsNone(rv.approved_sha(body), body)
            self.assertIsNotNone(rv.verdict(body))

    def test_the_writer_refuses_what_would_not_parse(self):
        for agent in ('', '  ', 'Claude (Opus)', 'Claude\nCode', 'A)'):
            with self.subTest(agent=agent), self.assertRaises(ValueError):
                rv.approval(agent, HEAD)
        for sha in (HEAD[:10], HEAD[:39], HEAD + '0', HEAD.upper().replace('A', 'G'), ''):
            with self.subTest(sha=sha), self.assertRaises(ValueError):
                rv.approval('Codex', sha)
        with self.assertRaises(ValueError):
            rv.findings('Codex', HEAD, '   ')

    def test_only_the_signed_review_role_counts(self):
        self.assertIsNone(rv.verdict('Approved ' + HEAD))
        self.assertIsNone(rv.verdict(ROBOT + ' Claude Code (author): Approved ' + HEAD))
        self.assertEqual(rv.approved_sha(ROBOT + ' Codex (reviewer): Approved ' + HEAD), HEAD)


class Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.stub = os.path.join(self.tmp.name, 'gh_stub.py')
        self.state = os.path.join(self.tmp.name, 'state.json')
        with open(self.stub, 'w') as f:
            f.write(STUB)

    def view(self, **over):
        return dict({'number': 7, 'state': 'OPEN', 'headRefOid': HEAD}, **over)

    def run_tool(self, *args, views=None, stdin=None):
        with open(self.state, 'w') as f:
            json.dump({'views': views or [self.view()]}, f)
        env = dict(os.environ, STUB_GH=self.state,
                   AGENTIC_GITHUB_FLOW_GH=json.dumps([sys.executable, self.stub]))
        r = subprocess.run([sys.executable, TOOL, *args, '-C', self.tmp.name, '-R', 'acme/tool'],
                           capture_output=True,
                           text=True, env=env, input=stdin, encoding='utf-8')
        with open(self.state) as f:
            self.log = json.load(f).get('log', [])
        return r

    def posted(self):
        return [a for a in self.log if a[:2] == ['pr', 'comment']]

    def test_head_prints_the_head(self):
        r = self.run_tool('head', '7')
        self.assertEqual((r.returncode, r.stdout.strip()), (0, HEAD), r.stderr)

    def test_approve_posts_the_template(self):
        r = self.run_tool('approve', '7', '--sha', HEAD, '--agent', 'Claude Code',
                          '--note', 'No findings.')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        [call] = self.posted()
        self.assertEqual(call[:6], ['pr', 'comment', '7', '-R', 'acme/tool', '--body-file'])
        self.assertEqual(call[6], '-')
        self.assertEqual(call[7], rv.approval('Claude Code', HEAD, 'No findings.'))

    def test_dry_run_prints_the_body_only(self):
        r = self.run_tool('approve', '7', '--sha', HEAD, '--agent', 'Codex', '--dry-run')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, rv.approval('Codex', HEAD))
        self.assertEqual(self.posted(), [])

    def test_refuses_a_sha_other_than_the_head(self):
        for sha in (OTHER, HEAD[:12]):
            with self.subTest(sha=sha):
                r = self.run_tool('approve', '7', '--sha', sha, '--agent', 'Codex')
                self.assertEqual(r.returncode, 1 if sha == OTHER else 2, r.stdout + r.stderr)
                self.assertEqual(self.posted(), [])

    def test_refuses_a_closed_pull_request(self):
        r = self.run_tool('approve', '7', '--sha', HEAD, '--agent', 'Codex',
                          views=[self.view(state='MERGED')])
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('MERGED', r.stderr)
        self.assertEqual(self.posted(), [])

    def test_head_moving_while_posting_is_reported(self):
        r = self.run_tool('approve', '7', '--sha', HEAD, '--agent', 'Codex',
                          views=[self.view(), self.view(headRefOid=OTHER)])
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn('moved', r.stderr)
        [call] = self.posted()
        self.assertIn('Approved ' + HEAD, call[-1])

    def test_findings_from_a_file_or_stdin(self):
        path = os.path.join(self.tmp.name, 'findings.md')
        with open(path, 'w', encoding='utf-8') as f:
            f.write('1. merge_pr.py:42 reads every comment twice.\n')
        r = self.run_tool('findings', '7', '--sha', HEAD, '--agent', 'Codex', '--body-file', path)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        [call] = self.posted()
        self.assertEqual(call[-1], rv.findings('Codex', HEAD,
                                              '1. merge_pr.py:42 reads every comment twice.'))
        self.assertIsNone(rv.approved_sha(call[-1]))
        r = self.run_tool('findings', '7', '--sha', HEAD, '--agent', 'Codex', '--body-file', '-',
                          stdin='2. a finding\n')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.posted()[0][-1], rv.findings('Codex', HEAD, '2. a finding'))
        r = self.run_tool('findings', '7', '--sha', HEAD, '--agent', 'Codex', '--body-file', '-',
                          stdin='\ufeff3. caf\u00e9 \u2192 na\u00efve\n')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(self.posted()[0][-1].endswith('3. caf\u00e9 \u2192 na\u00efve\n'))
        empty = self.run_tool('findings', '7', '--sha', HEAD, '--agent', 'Codex',
                              '--body-file', '-', stdin='\n')
        self.assertEqual(empty.returncode, 2)
        self.assertEqual(self.posted(), [])
        with open(path, 'wb') as f:
            f.write('1. a finding'.encode('utf-16'))  # PowerShell 5.1's `>`
        r = self.run_tool('findings', '7', '--sha', HEAD, '--agent', 'Codex', '--body-file', path)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn('UTF-8', r.stderr)
        self.assertEqual(self.posted(), [])

    def test_check_reads_a_comment(self):
        path = os.path.join(self.tmp.name, 'c.md')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(rv.approval('Codex', HEAD))
        r = self.run_tool('check', '--body-file', path)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'approves ' + HEAD))
        with open(path, 'w', encoding='utf-8') as f:
            f.write(ROBOT + ' Codex (review): LGTM, approved ' + HEAD)
        self.assertEqual(self.run_tool('check', '--body-file', path).returncode, 1)

    def test_usage(self):
        for args in ([], ['approve', '7', '--agent', 'Codex'], ['approve', '7', '--sha', HEAD],
                     ['approve', 'x', '--sha', HEAD, '--agent', 'Codex'], ['findings', '7',
                     '--sha', HEAD, '--agent', 'Codex'], ['nonsense']):
            with self.subTest(args=args):
                self.assertEqual(self.run_tool(*args).returncode, 2)
        self.assertEqual(self.posted(), [])
        self.assertEqual(self.run_tool('--help').returncode, 0)
        r = self.run_tool('approve', '7', '--sha', HEAD, '--agent', 'Codex', '--note', '-h',
                          '--dry-run')  # a value is never the help flag
        self.assertEqual((r.returncode, r.stdout), (0, rv.approval('Codex', HEAD, '-h')))

    def test_a_gh_that_hangs_or_fails_after_posting(self):
        r = self.run_tool('approve', '7', '--sha', HEAD, '--agent', 'Codex',
                          views=[self.view(), {'state': 'OPEN'}])
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn('posted, but the head could not be read', r.stderr)


TASK_URL = 'https://github.com/acme/tool/issues/212#issuecomment-123456'


class VerifiedLine(unittest.TestCase):
    def body(self, line):
        return ROBOT + ' Claude Opus 5.5 (implementer):\n\nWhat changed.\n\n' + line + \
            '\nOverlap check: none.\n'

    def test_each_kind_parses(self):
        for kind, evidence in (
                ('goal', 'the check of #212 (' + TASK_URL + '): passes; failed before the fix'),
                ('tests', 'verify.py fast, 71 s'),
                ('standing-check', 'save_roundtrip fails when the version field is dropped'),
                ('run', 'headless run, 600 frames, seed 7, no panic'),
                ('seen', 'screenshot of the settings page at 375 px'),
                ('none', 'documentation only')):
            with self.subTest(kind=kind):
                self.assertEqual(vl.parse(self.body(f'Verified: {kind}: {evidence}')),
                                 [(kind, evidence)])

    def test_semicolons_join_kinds(self):
        items = vl.parse(self.body('Verified: goal: the check of #212 (' + TASK_URL + ') passes; '
                                   'tests: python3 tests/run_all.py, 58 passed;run: the installer '
                                   'in a temporary home'))
        self.assertEqual([k for k, _ in items], ['goal', 'tests', 'run'])
        self.assertEqual(items[2][1], 'the installer in a temporary home')
        self.assertEqual(vl.task_checks(items), [TASK_URL])
        # a `;` not followed by a kind stays in the evidence
        self.assertEqual(vl.parse(self.body('Verified: tests: fmt; clippy; cargo test, green')),
                         [('tests', 'fmt; clippy; cargo test, green')])

    def test_refused(self):
        for body, reason in (
                ('No line here.\nverified: tests: lower case prefix\n', 'no `Verified:` line'),
                (' Verified: tests: indented\n', 'no `Verified:` line'),
                ('```\nVerified: tests: inside a fence\n```\n', 'no `Verified:` line'),
                (self.body('Verified: tests: a') + 'Verified: tests: b\n', '2 `Verified:` lines'),
                (self.body('Verified: none'), '`none` needs a colon after it, then a reason'),
                (self.body('Verified: none docs only'), 'needs a colon after it, then a reason'),
                (self.body('Verified: tests ran'), '`tests` needs a colon after it, then evidence'),
                (self.body('Verified: nonesuch: x'), 'not a kind'),
                (self.body('Verified: none:'), 'needs a reason'),
                (self.body('Verified: none:   '), 'needs a reason'),
                (self.body('Verified:'), 'empty'),
                (self.body('Verified: tests:'), 'needs evidence'),
                (self.body('Verified: tests: ok; goal:'), 'needs evidence'),
                (self.body('Verified: checked: it works'), 'not a kind'),
                (self.body('Verified: Tests: ran'), 'not a kind'),
                (self.body('Verified: none: docs only; tests: ran'), 'stands alone'),
                (self.body('Verified: standing-check: save_roundtrip added'), 'fails when'),
                (self.body('Verified: standing-check: x fails when'), 'both named'),
                (self.body('Verified: standing-check: x fails when   '), 'both named'),
                (self.body('Verified: standing-check: fails when the field is dropped'),
                 'both named')):
            with self.subTest(body=body):
                with self.assertRaises(ValueError) as e:
                    vl.parse(body)
                self.assertIn(reason, str(e.exception))

    def test_a_fenced_example_does_not_count(self):
        example = '~~~\nVerified: none: an example\n```\nVerified: none: still inside\n~~~\n'
        self.assertEqual(vl.parse(example + self.body('Verified: tests: ran')), [('tests', 'ran')])
        # an info string opens a fence but never closes one
        nested = '```\n```python\nVerified: none: still inside\n```\n'
        self.assertEqual(vl.parse(nested + self.body('Verified: tests: ran')), [('tests', 'ran')])

    def test_the_documented_landing_comment_parses(self):
        # local-main.md prescribes the landing comment that promote_main.py's gate reads (#226):
        # filled in, it must parse, or every local-main landing is written in a form the gate
        # and the report cannot read.
        with open(LOCAL_MAIN, encoding='utf-8') as f:
            doc = f.read()
        blocks = [b for b in re.findall(r'^```text\n(.*?)^```', doc, re.M | re.S)
                  if 'Landed on local' in b.split('\n', 1)[0]]
        self.assertEqual(len(blocks), 1, 'one landing comment block in local-main.md')
        body = blocks[0].replace('<kind>: <evidence>', 'tests: python3 tests/run_all.py, passed')
        body = re.sub(r'<[^>]+>', 'x', body)
        self.assertEqual(vl.parse(body), [('tests', 'python3 tests/run_all.py, passed')])

    def test_open_parts_are_given_per_issue(self):
        body = self.body('Verified: goal: the export of #12 opens; tests: fast passed\n'
                         'Check open: #12: the page at 375 px; can show it: the maintainer, on a '
                         'phone\n'
                         'Check open: #14: the nightly run; twice; can show it: the next night')
        self.assertEqual(vl.open_parts(body), [
            ('12', 'the page at 375 px', 'the maintainer, on a phone'),
            ('14', 'the nightly run; twice', 'the next night')])
        self.assertEqual([k for k, _ in vl.parse(body)], ['goal', 'tests'])
        # a body from before the form, a hand-over's proposal, a fenced example and prose
        for old in (self.body('Verified: tests: ran'), '', None,
                    'Proposed Check open: #12: the page; can show it: a phone\n',
                    '```\nCheck open: #12: x\n```\n', '`Check open:` is the new line.\n',
                    'What is not covered: a check open: to all.\n',
                    '`Check open:` lines are read by one script, see #12.\n',
                    '- `Check open` is the prefix (#12).\n',
                    'Check open pull requests such as #12 first.\n', 'Check #12: open.\n'):
            with self.subTest(old=old):
                self.assertEqual(vl.open_parts(old), [])

    def test_an_open_part_that_cannot_be_read_is_refused(self):
        for line in ('Check open:', 'Check open: none', 'Check open: the page at 375 px',
                     'Check open: #12', 'Check open: #12: the page at 375 px',
                     'Check open: #12: the page; can show it:', 'Check open: #12: ; can show it: x',
                     '- Check open: #12: the page; can show it: a phone',
                     '**Check open:** #12: the page; can show it: a phone',
                     '- **Check open**: #12: the page; can show it: a phone',
                     '  Check open: #12: the page; can show it: a phone',
                     '- [ ] Check open: #12: the page; can show it: a phone',
                     '> Check open: #12: the page; can show it: a phone',
                     '*Check open:* #12: the page; can show it: a phone',
                     '### Check open: #12: the page; can show it: a phone',
                     '2. __Check open__: #12: the page; can show it: a phone',
                     '`Check open: #12: the page; can show it: a phone`',
                     'check open: #12: the page; can show it: a phone',
                     '`Check open:` #12: the page; can show it: a phone',
                     '- `Check open:` #12: the page; can show it: a phone',
                     '**`Check open:`** #12: the page; can show it: a phone',
                     '`Check open`: #12: the page; can show it: a phone',
                     'Check open #12: the page; can show it: a phone',
                     '__Check open__ #12: the page; can show it: a phone',
                     'Check open (#12): the page; can show it: a phone',
                     'Check  open: #12: the page; can show it: a phone',
                     '\u2022 Check open: #12: the page; can show it: a phone',
                     '| Check open: #12: the page; can show it: a phone |'):
            body = self.body('Verified: tests: ran\n' + line)
            for read in (vl.open_parts, vl.parse):
                with self.subTest(line=line, read=read.__name__):
                    with self.assertRaises(ValueError) as e:
                        read(body)
                    self.assertIn('`Check open: #<n>: <part>; can show it: <who or what>`',
                                  str(e.exception))

    def test_a_code_block_hides_no_open_part(self):
        line = 'Check open: #12: the page; can show it: a phone\n'
        given = [('12', 'the page', 'a phone')]
        for before in ('- ```\n  a log\n  ```\n',              # opened on a bullet's own line
                       '10. ~~~\n    a log\n    ~~~\n',
                       '- ```\n  a log\nNo longer in the list.\n',  # ended by the list item's end
                       '```a``` in a line of prose\n',
                       '```\n    ```\n```\n'):                 # too deep to close it
            with self.subTest(before=before):
                self.assertEqual(vl.open_parts(before + line), given)
        # on GitHub this is code to the end of the body: said, not passed over
        with self.assertRaises(ValueError) as e:
            vl.open_parts('```\na log\n' + line)
        self.assertIn('a code block that is never closed', str(e.exception))
        self.assertEqual(vl.open_parts('- ```\n  ' + line + '  ```\n'), [])  # an example in a list

    def test_closing_keywords(self):
        for text, issues in (
                ('Closes #12', {'12'}), ('fixes: #12 and RESOLVED acme/tool#13', {'12', '13'}),
                ('close https://github.com/acme/tool/issues/12.', {'12'}), ('Fix GH-12', {'12'}),
                ('Closes #12, #13', {'12'}), ('this does not close #12', {'12'}),
                ('Refs #12', set()), ('a fix (#12)', set()), ('unresolved #12', set()),
                ('closes the gap of #12', set()), ('', set()), (None, set())):
            with self.subTest(text=text):
                self.assertEqual(vl.closes(text), issues)

    def test_check_refuses_a_body_that_closes_an_open_part(self):
        def run(last):
            body = self.body('Verified: tests: ran\nCheck open: #12: the page; can show it: a phone'
                             '\n\n' + last)
            return subprocess.run([sys.executable, LINE_TOOL, 'check', '--body-file', '-'],
                                  capture_output=True, text=True, input=body, encoding='utf-8')
        for last in ('Refs #12', 'Closes #13', '`Closes #12` waits for the phone.',
                     '```\nCloses #12\n```'):
            with self.subTest(last=last):
                r = run(last)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(r.stdout.splitlines(),
                                 ['tests: ran', 'open: #12: the page (can show it: a phone)'])
        r = run('Closes #12')
        self.assertEqual(r.returncode, 1)
        self.assertIn('would close #12, whose Check has an open part', r.stderr)
        self.assertIn('`Refs #12` in the body', r.stderr)

    def test_a_task_check_lives_on_the_issue(self):
        pull = 'https://github.com/acme/tool/pull/7#issuecomment-99'
        items = vl.parse(self.body('Verified: goal: ' + pull + ' and ' + TASK_URL))
        self.assertEqual(vl.task_checks(items), [TASK_URL])

    def test_a_dispute_is_found_in_a_findings_comment(self):
        text = '1. merge_pr.py:42 rescans.\n2. Verified line disputed: the goal names #211.'
        self.assertTrue(vl.disputed(rv.findings('Claude Opus 5.5', HEAD, text)))
        self.assertFalse(vl.disputed(rv.findings('Claude Opus 5.5', HEAD, '1. a finding')))
        self.assertFalse(vl.disputed(rv.approval('Claude Opus 5.5', HEAD, 'Verified: line ok')))

    def test_check_command(self):
        def run(*args, stdin=None):
            return subprocess.run([sys.executable, LINE_TOOL, *args], capture_output=True,
                                  text=True, input=stdin, encoding='utf-8')
        r = run('check', '--body-file', '-', stdin=self.body('Verified: goal: ' + TASK_URL))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), ['goal: ' + TASK_URL, 'task check: ' + TASK_URL])
        r = run('check', '--body-file', '-', stdin='no line\n')
        self.assertEqual(r.returncode, 1)
        self.assertIn('no `Verified:` line', r.stderr)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'body.md')
            with open(path, 'wb') as f:
                f.write('Verified: tests: ran'.encode('utf-16'))
            self.assertEqual(run('check', '--body-file', path).returncode, 2)
        for args in ([], ['check'], ['check', '--body-file'], ['lint', '--body-file', '-']):
            with self.subTest(args=args):
                self.assertEqual(run(*args).returncode, 2)
        self.assertEqual(run('--help').returncode, 0)

    def test_check_reads_a_pull_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, 'state.json')
            stub = os.path.join(tmp, 'gh_stub.py')
            with open(stub, 'w') as f:
                f.write(STUB)

            def run(*args, views):
                with open(state, 'w') as f:
                    json.dump({'views': views}, f)
                env = dict(os.environ, STUB_GH=state,
                           AGENTIC_GITHUB_FLOW_GH=json.dumps([sys.executable, stub]))
                r = subprocess.run([sys.executable, LINE_TOOL, 'check', *args],
                                   capture_output=True, text=True, env=env, encoding='utf-8')
                with open(state) as f:
                    return r, json.load(f).get('log', [])
            r, log = run('--pr', '7', '-C', tmp, '-R', 'acme/tool',
                         views=[{'body': self.body('Verified: tests: ran')}])
            self.assertEqual((r.returncode, r.stdout), (0, 'tests: ran\n'), r.stderr)
            self.assertEqual(log, [['pr', 'view', '7', '-R', 'acme/tool', '--json', 'body']])
            r, _ = run('--pr', '7', '-C', tmp, '-R', 'acme/tool', views=[{'body': 'no line'}])
            self.assertEqual(r.returncode, 1)
            self.assertIn('no `Verified:` line', r.stderr)
            r, _ = run('--pr', '7', '-C', tmp, '-R', 'acme/tool', views=[{'number': 7}])
            self.assertEqual(r.returncode, 2)
            self.assertIn('cannot read pull request 7', r.stderr)
            # with an open part it asks what else would close the issue than the body
            body = self.body('Verified: tests: ran\nCheck open: #12: the page; can show it: a '
                             'phone\n\nRefs #12')
            rest = {'body': body, 'title': 'The page (#12)', 'closingIssuesReferences': [],
                    'commits': [{'oid': HEAD, 'messageHeadline': 'the page (#12)',
                                 'messageBody': ''}]}
            args = ('--pr', '7', '-C', tmp, '-R', 'acme/tool')
            r, log = run(*args, views=[{'body': body}, rest])
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(log[1][-1], 'body,title,closingIssuesReferences,commits')
            closing = [dict(rest['commits'][0], messageBody='Closes #12')]
            # GitHub cuts a subject over 72 characters, in the middle of a word too
            cut = [dict(rest['commits'][0], messageHeadline='The page at 375 px, clo\u2026',
                        messageBody='\u2026ses #12\n\nMore.')]
            for over, said in (({'title': 'Fixes #12'}, 'the title'),
                               ({'commits': closing}, 'commit a1b2c3d4e5'),
                               ({'commits': cut}, 'commit a1b2c3d4e5'),
                               ({'closingIssuesReferences': [{'number': 12}]}, 'Development')):
                with self.subTest(said=said):
                    r, _ = run(*args, views=[{'body': body}, dict(rest, **over)])
                    self.assertEqual(r.returncode, 1, r.stdout)
                    self.assertIn('would close #12, whose Check has an open part', r.stderr)
                    self.assertIn(said, r.stderr)
            r, _ = run(*args, views=[{'body': body}, {'body': body}])
            self.assertEqual(r.returncode, 2)
            # no origin on github.com and no -R; a usage error never asks gh
            self.assertEqual(run('--pr', '7', '-C', tmp, views=[{}])[0].returncode, 2)
            for args in (['--pr', 'x'], ['--pr', '7', '--body-file', '-'],
                         ['--body-file', '-', '-R', 'acme/tool'], ['--pr']):
                with self.subTest(args=args):
                    r, log = run(*args, views=[{}])
                    self.assertEqual((r.returncode, log), (2, []))


if __name__ == '__main__':
    unittest.main(verbosity=1)
