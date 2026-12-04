#!/usr/bin/env python3
"""Checks the security plugin's scan_secrets.py in throwaway repositories: python3 tests/scan_secrets.py.

Protects: plugins/security/scripts/scan_secrets.py (loss)

Every planted token is built by concatenation, so this file holds nothing token-shaped and the
scanner's own run over this repository stays clean. Offline; no network, no real keys.
"""
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
SCRIPTS = os.path.join(ROOT, 'plugins', 'security', 'scripts')
TOOL = os.path.join(SCRIPTS, 'scan_secrets.py')
sys.path.insert(0, SCRIPTS)
import scan_secrets  # noqa: E402

XDG = tempfile.mkdtemp(prefix='scan-secrets-xdg-')  # no global ignore file: *.pem must be addable
EMPTY_CONFIG = os.path.join(XDG, 'gitconfig')
open(EMPTY_CONFIG, 'w').close()
GIT_ENV = dict(os.environ, GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=EMPTY_CONFIG, XDG_CONFIG_HOME=XDG,
               GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@localhost',
               GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@localhost')


def jwt(role):
    def b64(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip('=')
    return '.'.join([b64({'alg': 'HS256', 'typ': 'JWT'}),
                     b64({'iss': 'supabase', 'ref': 'abcdefghij', 'role': role, 'iat': 1}),
                     'c' * 43])


A = 'A' * 24
PLANTED = {  # pattern name -> a line that must match it
    'supabase-secret-key': 'const k = "' + 'sb_' + 'secret_' + 'a1b2c3d4e5f6g7h8i9j0k1l2m3" ',
    'supabase-service-role-jwt': 'SUPABASE_SERVICE_ROLE_KEY=' + jwt('service_role'),
    'anthropic-api-key': 'key = "' + 'sk-' + 'ant-' + 'api03-' + A + '"',
    'openai-api-key': 'OPENAI="' + 'sk-' + 'proj-' + A + 'bb"',
    'stripe-live-secret': 'stripe = "' + 'sk_' + 'live_' + '51H' + A + '"',
    'stripe-test-secret': 'stripe = "' + 'sk_' + 'test_' + '51H' + A + '"',
    'stripe-webhook-secret': 'hook: ' + 'whsec_' + '1234567890abcdefghijklmn',
    'resend-api-key': 'RESEND=' + 're_' + 'AbCdEf12' + '_' + 'GhIjKlMnOpQrStUvWxYz1234',
    'github-token': 'token: ' + 'ghp_' + 'a' * 36,
    'google-api-key': 'maps = "' + 'AIza' + 'Sy' + 'B' * 33 + '"',
    'google-oauth-client-secret': 'client_secret = "' + 'GOCSPX-' + 'abcdefghij1234567890' + '"',
    'aws-access-key-id': 'aws_access_key_id = ' + 'AKIA' + 'Q3M7ZP2RT8KX4VW9',
    'slack-token': 'slack = "' + 'xoxb-' + '1234567890-abcdefghij' + '"',
    'private-key-block': '-----BEGIN ' + 'RSA PRIVATE KEY-----',
    'jwt': 'bearer ' + jwt('authenticated_user'),
    'secret-named-assignment:DATABASE_PASSWORD': 'DATABASE_PASSWORD=' + 'p4ssw0rd' + 'Z9' + 'q7m2x1',
    'secret-named-assignment:STRIPE_SECRET_KEY': 'STRIPE_SECRET_KEY: "' + 'live9' + 'K2m8Q4z7W1x3' + '"',
    'secret-named-assignment:CLOUDFLARE_API_TOKEN': 'export CLOUDFLARE_API_TOKEN=' + 'cf' + 'T0k3n' + 'Qw9Er8Ty7Ui6Op5As4Df3Gh2Jk1Lz0Vc',
    'gitlab-token': 'token = "' + 'glpat-' + 'Ab3dEf6hIj9kLm2nOp5q' + '"',
    'npm-token': '//registry.npmjs.org/:_authToken=' + 'npm_' + 'a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8',
    'huggingface-token': 'HF = "' + 'hf_' + 'aBcDeFgHiJkLmNoPqRsTuVwXyZ012345' + '"',
    'sendgrid-api-key': 'key: ' + 'SG.' + 'a' * 22 + '.' + 'b' * 43,
    'connection-url-password': 'url = "' + 'postgres' + '://app_user:' + 'Xk9' + 'pQ2mW7zR4' + '@' + 'db.prod.io:5432/app"',
}
CLEAN = [  # lines that must not match anything
    'NEXT_PUBLIC_SUPABASE_ANON_KEY=' + jwt('anon'),
    'SUPABASE_SERVICE_ROLE_KEY=your-service-role-key-here',
    'OPENAI_API_KEY=${OPENAI_API_KEY}',
    'const key = process.env.RESEND_API_KEY',
    'API_TOKEN = os.environ["API_TOKEN"]',
    'DATABASE_PASSWORD=changeme',
    'SESSION_SECRET=<generate one with openssl rand -hex 32>',
    'NEXT_PUBLIC_SITE_URL=https://example.test',
    'AWS_SECRET_ACCESS_KEY=EXAMPLEKEY' + 'wJalrXUtnFEMI',
    'sha512-' + 'Q' * 86 + '==',
    'JWT_SECRET=' + 'a' * 40,
    "SUPABASE_URL = 'https://abcdefghij.supabase.co'",
    'The sk_live_ prefix marks a live key (documentation).',
    'const SAFE_TOKEN = /^[A-Za-z0-9_-]{1,127}$/',
    'GPG_KEY=A035C8C19219BA821ECEA86B64E628F8D684696D',
    'DATABASE_URL=postgres://postgres:postgres@localhost:5432/app',
    'DATABASE_URL=postgresql://app:${DB_PASSWORD}' + '@' + 'db.prod.io/app',
    'REDIS_URL=redis://default:changeme' + '@' + 'cache.prod.io:6379',
    'see https://user@example.com/path for the docs',
]


def run(*args):
    r = subprocess.run([sys.executable, TOOL, *args], capture_output=True, text=True,
                       encoding='utf-8', env=dict(GIT_ENV, PYTHONIOENCODING='utf-8'))
    return r.returncode, r.stdout, r.stderr


def git(repo, *args):
    subprocess.run(['git', '-C', repo, *args], check=True, capture_output=True, env=GIT_ENV)


def write(repo, rel, text):
    path = os.path.join(repo, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


class LineTests(unittest.TestCase):
    def test_every_planted_pattern_is_found_by_name(self):
        for name, line in PLANTED.items():
            with self.subTest(name=name):
                self.assertIn(name, scan_secrets.findings_in_line(line))

    def test_clean_lines_match_nothing(self):
        for line in CLEAN:
            with self.subTest(line=line[:40]):
                self.assertEqual(scan_secrets.findings_in_line(line), [])

    def test_reserved_documentation_hosts_are_not_servers(self):  # #172
        pw = 'Xk9' + 'pQ2mW7zR4'
        for host in ('db.example.com', 'example.com', 'x.example.org', 'a.b.example.net',
                     'DB.Example.COM', 'db.example.com.', 'app.localhost', 'cache.test'):
            line = 'postgresql' + '://app_user:' + pw + '@' + host + ':5432/app'
            with self.subTest(host=host):
                self.assertEqual(scan_secrets.findings_in_line(line), [])
        for host in ('example.com.evil.io', 'notexample.com', 'example.co', 'db.prod.io',
                     'example.com-db.io', 'prod-db.io,standby.example.com', 'prod.io#x.example.com',
                     'localhost,prod.io', 'db.example.com;prod.io'):
            line = 'mysql' + '://app_user:' + pw + '@' + host + '/app'
            with self.subTest(host=host):
                self.assertEqual(scan_secrets.findings_in_line(line), ['connection-url-password'])
        for line in ('url = "postgresql' + '://u:' + pw + '@db.example.com"',
                     'postgresql' + '://u:' + pw + '@a.example.com,b.example.org/db'):
            with self.subTest(line=line[-24:]):
                self.assertEqual(scan_secrets.findings_in_line(line), [])

    def test_file_names_come_from_the_ignore_template(self):
        self.assertTrue(scan_secrets.FILE_PATTERNS)
        for name in ('.env', '.env.production', 'id_rsa', 'server.pem', 'service-account-x.json',
                     'credentials.json', 'prod.tfvars', 'client_secret_123.apps.googleusercontent.com.json'):
            self.assertIsNotNone(scan_secrets.secret_file_name('a/b/' + name), name)
        self.assertEqual(scan_secrets.secret_file_name('ops/.secrets/token.txt'), '.secrets/')
        self.assertIsNone(scan_secrets.secret_file_name('ops/secrets/README.md'))
        for name in ('.env.example', 'README.md', 'package-lock.json', '.DS_Store',
                     'settings.local.json'):
            self.assertIsNone(scan_secrets.secret_file_name('a/' + name), name)


class RepoTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='scan-secrets-')
        self.repo = os.path.join(self.dir, 'repo')
        os.makedirs(self.repo)
        git(self.repo, 'init', '-q', '-b', 'main')
        write(self.repo, '.gitignore', '.env\n.env.*\n!.env.example\n')
        write(self.repo, 'README.md', 'clean\n')
        write(self.repo, '.env.example', '\n'.join(CLEAN) + '\n')
        git(self.repo, 'add', '--', '.gitignore', 'README.md', '.env.example')
        git(self.repo, 'commit', '-q', '-m', 'clean')

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_clean_repo_exits_zero(self):
        code, out, err = run(self.repo, '--history', '--staged')
        self.assertEqual(code, 0, out + err)
        self.assertIn('0 finding(s)', out)

    def test_ignored_env_file_is_not_scanned(self):
        write(self.repo, '.env', PLANTED['stripe-live-secret'] + '\n')
        code, out, _ = run(self.repo)
        self.assertEqual(code, 0, out)

    def test_tree_findings_name_pattern_file_and_line_but_never_the_value(self):
        write(self.repo, 'src/config.ts', 'line one\n' + PLANTED['stripe-live-secret'] + '\n')
        write(self.repo, 'keys/service-account-prod.json', '{}\n')
        code, out, _ = run(self.repo)
        self.assertEqual(code, 1)
        self.assertIn('tree\tstripe-live-secret\tsrc/config.ts:2', out)
        self.assertIn('tree\tsecret-file-name:service-account*.json\tkeys/service-account-prod.json', out)
        self.assertNotIn('51H' + A, out)

    def test_staged_lines_are_seen(self):
        write(self.repo, 'worker/.env.worker', 'x\n')
        write(self.repo, 'lib/admin.ts', PLANTED['supabase-service-role-jwt'] + '\n')
        git(self.repo, 'add', '--', 'lib/admin.ts')
        code, out, _ = run(self.repo, '--staged', '--exclude', 'worker/*')
        self.assertEqual(code, 1)
        self.assertIn('staged\tsupabase-service-role-jwt\tlib/admin.ts:1', out)
        self.assertNotIn(jwt('service_role'), out)

    def test_history_finds_a_secret_removed_later_with_its_commit(self):
        write(self.repo, 'deploy.sh', '#!/bin/sh\n' + PLANTED['github-token'] + '\n')
        git(self.repo, 'add', '--', 'deploy.sh')
        git(self.repo, 'commit', '-q', '-m', 'leak')
        sha = subprocess.run(['git', '-C', self.repo, 'rev-parse', '--short=12', 'HEAD'],
                             capture_output=True, text=True, env=GIT_ENV).stdout.strip()
        write(self.repo, 'deploy.sh', '#!/bin/sh\necho fixed\n')
        git(self.repo, 'commit', '-q', '-m', 'remove', '--', 'deploy.sh')
        code, out, _ = run(self.repo)
        self.assertEqual(code, 0, out)
        code, out, _ = run(self.repo, '--history')
        self.assertEqual(code, 1)
        self.assertIn('history\tgithub-token\tdeploy.sh:2\t' + sha, out)
        self.assertNotIn('ghp_' + 'a' * 36, out)

    def test_history_sees_a_secret_file_added_on_another_branch(self):
        git(self.repo, 'checkout', '-q', '-b', 'feature')
        write(self.repo, 'certs/server.pem', PLANTED['private-key-block'] + '\n')
        git(self.repo, 'add', '--', 'certs/server.pem')
        git(self.repo, 'commit', '-q', '-m', 'cert')
        git(self.repo, 'checkout', '-q', 'main')
        code, out, _ = run(self.repo, '--history')
        self.assertEqual(code, 1)
        self.assertIn('history\tsecret-file-name:*.pem\tcerts/server.pem', out)
        self.assertIn('history\tprivate-key-block\tcerts/server.pem:1', out)

    def test_added_line_starting_with_plus_plus_is_content_not_a_header(self):
        write(self.repo, 'notes.md', '++ not a header\n' + PLANTED['slack-token'] + '\n')
        git(self.repo, 'add', '--', 'notes.md')
        code, out, _ = run(self.repo, '--staged')
        self.assertEqual(code, 1)
        self.assertIn('staged\tslack-token\tnotes.md:2', out)

    def test_history_sees_through_gitattributes_merges_and_non_ascii_paths(self):
        # `* -diff` makes git print "Binary files differ" unless the scan asks for text
        write(self.repo, '.gitattributes', '* -diff\n')
        write(self.repo, 'deploy.sh', PLANTED['github-token'] + '\n')
        write(self.repo, 'certs/cl\u00e9.pem', 'x\n')
        git(self.repo, 'add', '--', '.gitattributes', 'deploy.sh', 'certs/cl\u00e9.pem')
        git(self.repo, 'commit', '-q', '-m', 'hidden')
        git(self.repo, 'rm', '-q', '--', 'deploy.sh', 'certs/cl\u00e9.pem', '.gitattributes')
        git(self.repo, 'commit', '-q', '-m', 'removed')
        # a secret written while resolving a merge conflict lives only in the merge commit
        write(self.repo, 'conf.txt', 'base\n')
        git(self.repo, 'add', '--', 'conf.txt')
        git(self.repo, 'commit', '-q', '-m', 'base')
        git(self.repo, 'checkout', '-q', '-b', 'side')
        write(self.repo, 'conf.txt', 'side\n')
        git(self.repo, 'commit', '-q', '-am', 'side')
        git(self.repo, 'checkout', '-q', 'main')
        write(self.repo, 'conf.txt', 'main\n')
        git(self.repo, 'commit', '-q', '-am', 'main')
        subprocess.run(['git', '-C', self.repo, 'merge', '-q', 'side'], capture_output=True,
                       env=GIT_ENV)
        write(self.repo, 'conf.txt', PLANTED['stripe-live-secret'] + '\n')
        git(self.repo, 'add', '--', 'conf.txt')
        git(self.repo, 'commit', '-q', '--no-edit')
        write(self.repo, 'conf.txt', 'clean\n')
        git(self.repo, 'commit', '-q', '-am', 'clean')
        code, out, _ = run(self.repo, '--history')
        self.assertEqual(code, 1, out)
        self.assertIn('history\tgithub-token\tdeploy.sh:1', out)
        self.assertIn('history\tsecret-file-name:*.pem\tcerts/cl\u00e9.pem', out)
        self.assertIn('history\tstripe-live-secret\tconf.txt:1', out)

    def test_binary_and_large_files_are_skipped(self):
        with open(os.path.join(self.repo, 'blob.bin'), 'wb') as f:
            f.write(b'\0' + PLANTED['slack-token'].encode())
        write(self.repo, 'big.txt', 'x' * (scan_secrets.MAX_BYTES + 1) + PLANTED['slack-token'])
        code, out, _ = run(self.repo)
        self.assertEqual(code, 0, out)

    def test_plain_folder_without_git(self):
        plain = os.path.join(self.dir, 'plain')
        write(plain, 'node_modules/x/index.js', PLANTED['aws-access-key-id'] + '\n')
        write(plain, 'app/settings.py', PLANTED['secret-named-assignment:DATABASE_PASSWORD'] + '\n')
        code, out, _ = run(plain)
        self.assertEqual(code, 1)
        self.assertIn('secret-named-assignment:DATABASE_PASSWORD\tapp/settings.py:1', out)
        self.assertNotIn('node_modules', out)
        code, _, err = run(plain, '--history')
        self.assertEqual(code, 2)
        self.assertIn('not a git repository', err)

    def test_the_allow_file_accepts_a_reviewed_line_and_only_that_line(self):  # #180
        value = hashlib.sha256(b'a fake public key').hexdigest()  # shaped like a real key
        line = 'CERT_' + 'KEY = "' + value + '"'
        write(self.repo, 'tests/pins.py', 'x = 1\n' + line + '\n')
        code, out, _ = run(self.repo, '--fingerprints')
        self.assertEqual(code, 1, out)
        self.assertNotIn(value, out)
        entry = [l for l in out.splitlines() if l.endswith('  # <reason>')]
        self.assertEqual(len(entry), 1, out)
        key, rule, path = entry[0].split('  #')[0].split(' ', 2)
        self.assertRegex(key, '^[0-9a-f]{64}$')
        self.assertEqual((rule, path), ('secret-named-assignment:CERT_' + 'KEY', 'tests/pins.py'))
        allow = entry[0].replace('<reason>', 'the SHA-256 of a fake certificate public key')
        write(self.repo, '.secret-scan-allow', '# reviewed\n' + allow + '\n')
        code, out, _ = run(self.repo)
        self.assertEqual(code, 0, out)
        self.assertIn('0 finding(s); 1 allowed by .secret-scan-allow', out)
        # the same line elsewhere, or the line changed, is a finding again
        write(self.repo, 'src/pins.py', line + '\n')
        code, out, _ = run(self.repo)
        self.assertEqual(code, 1)
        self.assertIn('tree\tsecret-named-assignment:CERT_' + 'KEY\tsrc/pins.py:1', out)
        os.remove(os.path.join(self.repo, 'src', 'pins.py'))
        write(self.repo, 'tests/pins.py', 'x = 1\n' + line.replace(value, value[::-1]) + '\n')
        code, out, _ = run(self.repo)
        self.assertEqual(code, 1)
        self.assertIn('tests/pins.py:2', out)
        # the rule and path columns must match the key: an entry naming another file allows nothing
        key = entry[0].split(' ', 1)[0]
        write(self.repo, '.secret-scan-allow', allow.replace('tests/pins.py', 'docs/other.py') + '\n')
        code, out, _ = run(self.repo)
        self.assertEqual(code, 1, out)
        write(self.repo, '.secret-scan-allow', key + ' secret-named-assignment:OTHER_' + 'KEY '
              'tests/pins.py  # a wrong rule\n')
        code, out, _ = run(self.repo)
        self.assertEqual(code, 1, out)
        write(self.repo, '.secret-scan-allow', '# reviewed\n' + allow + '\n')

        # what a push sends: the allow file counts only as the outgoing commits' trees hold it
        def commit(*paths):
            git(self.repo, 'add', '--', *paths)
            git(self.repo, 'commit', '-q', '-m', 'c')
            return subprocess.run(['git', '-C', self.repo, 'rev-parse', 'HEAD'], capture_output=True,
                                  text=True, env=GIT_ENV).stdout.strip()

        def push(*commits):
            write(self.dir, 'ids', ''.join(c + '\n' for c in commits))
            return run(self.repo, '--commits', os.path.join(self.dir, 'ids'))

        write(self.repo, 'tests/pins.py', 'x = 1\n' + line + '\n')
        pins = commit('tests/pins.py')
        code, out, _ = push(pins)  # the entry is in the working tree only: not what goes out
        self.assertEqual(code, 1, out)
        self.assertIn('commit\tsecret-named-assignment:CERT_' + 'KEY\ttests/pins.py:2', out)
        allowed = commit('.secret-scan-allow')
        os.remove(os.path.join(self.repo, '.secret-scan-allow'))  # nor does the working tree count
        code, out, _ = push(pins, allowed)  # the entry goes out with the push
        self.assertEqual(code, 0, out)
        self.assertIn('1 allowed by .secret-scan-allow', out)
        self.assertEqual(push(pins)[0], 1)  # a commit that does not go out lends it no entry
        # a later commit's malformed file allows nothing, and the push still reads the others
        write(self.repo, '.secret-scan-allow', 'not an entry\n')
        broken = commit('.secret-scan-allow')
        self.assertEqual(push(pins, broken)[0], 1)
        self.assertEqual(push(pins, allowed, broken)[0], 0)

    def fingerprint(self, *args):
        """The allow entries --fingerprints prints, with a reason filled in."""
        out = run(self.repo, '--fingerprints', *args)[1]
        return [l.replace('<reason>', 'reviewed') for l in out.splitlines()
                if l.endswith('  # <reason>')]

    def test_a_line_keys_alike_in_the_tree_and_in_a_push(self):  # #180 review
        value = hashlib.sha256(b'another fake public key').hexdigest()
        # a form feed splits a line for str.splitlines, not for git
        write(self.repo, 'pins.py', 'x = 1 \x0c CERT_' + 'KEY = "' + value + '"\r\n')
        entries = self.fingerprint()
        self.assertEqual(len(entries), 1, entries)
        self.assertIn(' pins.py  # ', entries[0])
        write(self.repo, '.secret-scan-allow', entries[0] + '\n')
        git(self.repo, 'add', '--', 'pins.py', '.secret-scan-allow')
        git(self.repo, 'commit', '-q', '-m', 'pins')
        head = subprocess.run(['git', '-C', self.repo, 'rev-parse', 'HEAD'], capture_output=True,
                              text=True, env=GIT_ENV).stdout.strip()
        write(self.dir, 'ids', head + '\n')
        code, out, _ = run(self.repo, '--commits', os.path.join(self.dir, 'ids'))
        self.assertEqual(code, 0, out)
        self.assertEqual(run(self.repo)[0], 0)

    def test_a_line_in_a_file_named_with_a_token_cannot_be_allowed(self):  # #180 review
        token = 'ghp_' + 'a' * 36
        value = hashlib.sha256(b'a third fake public key').hexdigest()
        rel = 'd/' + token + '.py'
        write(self.repo, rel, 'CERT_' + 'KEY = "' + value + '"\n')
        code, out, _ = run(self.repo, '--fingerprints')
        self.assertEqual(code, 1, out)
        self.assertEqual(self.fingerprint(), [])  # no entry that would write the token down
        # an entry written by hand allows nothing either, in the tree or in a push
        entry = '%s secret-named-assignment:CERT_%s %s  # by hand\n' % (
            scan_secrets.allow_key('secret-named-assignment:CERT_' + 'KEY', rel,
                                   'CERT_' + 'KEY = "' + value + '"'), 'KEY', rel)
        write(self.repo, '.secret-scan-allow', entry)
        self.assertNotIn('allowed by', run(self.repo)[1])
        git(self.repo, 'add', '--', rel, '.secret-scan-allow')
        git(self.repo, 'commit', '-q', '-m', 'named')
        head = subprocess.run(['git', '-C', self.repo, 'rev-parse', 'HEAD'], capture_output=True,
                              text=True, env=GIT_ENV).stdout.strip()
        write(self.dir, 'ids', head + '\n')
        code, out, _ = run(self.repo, '--commits', os.path.join(self.dir, 'ids'))
        self.assertEqual(code, 1, out)
        self.assertNotIn('allowed by', out)

    def test_staged_reads_the_working_trees_allow_file(self):  # #180 review
        value = hashlib.sha256(b'a fourth fake public key').hexdigest()
        write(self.repo, 'pins.py', 'CERT_' + 'KEY = "' + value + '"\n')
        git(self.repo, 'add', '--', 'pins.py')
        code, out, _ = run(self.repo, '--staged')
        self.assertEqual(code, 1, out)
        self.assertIn('staged\tsecret-named-assignment:CERT_' + 'KEY\tpins.py:1', out)
        write(self.repo, '.secret-scan-allow', '\n'.join(self.fingerprint('--staged')) + '\n')
        code, out, _ = run(self.repo, '--staged')
        self.assertEqual(code, 0, out)

    def test_an_unreadable_allow_file_is_a_usage_error(self):  # #180
        with open(os.path.join(self.repo, '.secret-scan-allow'), 'wb') as f:
            f.write(b'\xff\xfe not UTF-8\n')
        code, _, err = run(self.repo)
        self.assertEqual(code, 2)
        self.assertIn('not UTF-8', err)

    def test_an_allow_entry_needs_its_reason(self):  # #180
        for text in ('f' * 64 + ' secret-named-assignment:X_KEY a.py\n',
                     'f' * 64 + ' secret-named-assignment:X_KEY a.py  #\n',
                     'not-a-key secret-named-assignment:X_KEY a.py  # why\n',
                     'f' * 64 + ' secret-named-assignment:X_KEY a.py # one space\n'):
            write(self.repo, '.secret-scan-allow', text)
            code, _, err = run(self.repo)
            with self.subTest(text=text[64:]):
                self.assertEqual(code, 2)
                self.assertIn('.secret-scan-allow:1', err)

    def test_the_allow_file_leaves_only_on_the_users_word(self):  # #180
        sys.path.insert(0, os.path.join(ROOT, 'plugins', 'core', 'scripts'))
        import merge_pr
        self.assertTrue(merge_pr.excluded('.secret-scan-allow', []))
        self.assertTrue(merge_pr.excluded('sub/project/.secret-scan-allow', []))

    def test_usage_errors(self):
        self.assertEqual(run()[0], 2)
        self.assertEqual(run(os.path.join(self.dir, 'missing'))[0], 2)
        self.assertEqual(run(self.repo, '--bogus')[0], 2)


class SelfScanTest(unittest.TestCase):
    def test_this_repository_is_clean(self):
        code, out, err = run(ROOT)
        self.assertEqual(code, 0, out + err)


if __name__ == '__main__':
    unittest.main()
