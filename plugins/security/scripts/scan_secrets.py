#!/usr/bin/env python3
"""Find committed, staged or historical secrets in a repository without printing them.

Usage: python3 scan_secrets.py <repo> [--history] [--staged] [--exclude <glob>]... [--fingerprints]
       python3 scan_secrets.py <repo> --commits <file|-> [--exclude <glob>]... [--fingerprints]

Private repositories on GitHub's free plan have no secret scanning or push protection (GitHub
docs, read 2026-10-25), and a public repository's protection only starts at the push, so this
script is the local control that the `review-security` and `check-web-deploy` skills run. It
reports the pattern that matched, the file, the line and (in history) the commit; it never prints
the matched value, so its output can go on an issue. A hit means: stop, tell the user the file
and the commit, and have the secret revoked before anything else.

What it scans:
- the working tree: files git tracks plus untracked files git does not ignore (`git ls-files`);
  outside a git repository every file under <repo> except build and dependency folders.
  Ignored files such as `.env` are left alone: they are where real secrets are meant to live;
- `--staged`: the lines a commit would add (`git diff --cached`), for a pre-commit hook;
- `--history`: every line ever added on any branch (`git log -p --all`, merges against their
  first parent), where a removed secret still lives until it is revoked. Diffs are read as text
  whatever `.gitattributes` says, so `* -diff` or a textconv driver hides nothing;
- `--commits <file|->`: what a push sends, for the `pre-push` hook (`templates/pre-push`), which
  lists the outgoing commits and annotated tags, one object id per line: the lines each commit
  adds (a merge: only what is new against every parent; a rename as a new file, so a rename to
  `.env` is seen), the file names, the commit messages and the tag messages. A file that is
  binary in a commit (a NUL byte in its first 8000 bytes, as git decides it from the content,
  whatever `.gitattributes` says) and is not UTF-16 text has its content skipped in that commit:
  model data such as a `.glb` matches token patterns by chance (#55). Its name is still judged,
  and so is the same file in a commit where it is text. The working tree is
  not read then, nor its allow file (below). Anything that is not a commit or a tag is an error, so nothing goes out unread.
  A file name holding a token is reported as `(a file name)`, never printed.

What it looks for:
- token formats of common services: Supabase secret keys (`sb_secret_`) and JWTs whose role
  is `service_role` (a JWT with role `anon` is the public key and is skipped), Stripe, Resend,
  OpenAI, Anthropic, GitHub, GitLab, npm, Hugging Face, SendGrid, Google, AWS and Slack tokens,
  private-key blocks, and a password in a database or queue URL (local development defaults
  such as `postgres:postgres@localhost` are skipped, and so are URLs whose every host is
  reserved: `example.com`, `example.net` and `example.org` with their subdomains, the reserved
  `.example`, `.test`, `.invalid` and `.localhost` names, and mDNS `.local`);
- an assignment of a variable named like a secret (ending in KEY, SECRET, TOKEN, PASSWORD,
  PASSWD or CREDENTIALS) to a literal value that is not a placeholder. Names with a public
  prefix (`NEXT_PUBLIC_`, `VITE_`, `PUBLIC_`) are left to the token patterns above;
- a tracked or added file whose name is in the secrets block of `gitignore-secrets` beside this
  script (a copy of the repository's `templates/gitignore-secrets`, the one owner of those
  names, kept identical by its tests), such as `.env`, `*.pem` or `service-account*.json`.

Reviewed false positives (#180): a file `.secret-scan-allow` at <repo>'s root lists findings
that are known not to be secrets, one per line: `<key> <rule> <path>  # <reason>` (two spaces
before the `#`, so a path may hold ` #`). The key is the SHA-256 of the rule, the path and the
line's text without its outer white space, so the value itself is never written down, and a
change to the line (a real secret put in its place) is a new finding. An entry allows a finding only when its key, its rule and its path all match, so the
columns a reviewer reads cannot name another file than the key does. Only findings in a file's
lines can be allowed; a file name, a commit message, a tag message and a line in a file whose
name holds a token cannot. The summary counts what the file allowed. `--fingerprints` prints
each finding that can be allowed in the file's own form, with `<reason>` left for the user to
write: copy only what was reviewed.
Where the file is read: the working tree's for the tree, `--staged` and `--history`, where a
line without a reason, one not of this form, or a file that is not UTF-8 text is a usage error
(exit 2). With `--commits`, only what goes out: the file as each outgoing commit's tree holds it
(every entry of any of them counts; one of them that is not of this form allows nothing), never
the working tree's, so an entry that is not committed allows nothing in a push. An entry in an
outgoing tree was either on the remote already or added by an outgoing commit, and the file
leaves and merges only on the user's word (`merge_pr.py`'s EXCLUDED, which `push_paths.py`
checks on the route that pushes without asking), so that route cannot carry a new exception.

Exit 0 when nothing was found, 1 on any finding, 2 on a usage or git error. Reading is local;
nothing leaves the machine. Patterns are a known list, not entropy: a secret of a format not
listed here is not seen, which is why reviews still read the diff.
"""
from __future__ import annotations

import base64
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
IGNORE_TEMPLATE = os.path.join(HERE, 'gitignore-secrets')

TOKEN_PATTERNS = [
    ('supabase-secret-key', re.compile(r'\bsb_secret_[A-Za-z0-9_-]{20,}')),
    ('anthropic-api-key', re.compile(r'\bsk-ant-[A-Za-z0-9_-]{20,}')),
    ('openai-api-key', re.compile(r'\bsk-(?:proj|svcacct|admin)-[A-Za-z0-9_-]{20,}|'
                                  r'\bsk-[A-Za-z0-9]{20}T3BlbkFJ[A-Za-z0-9]{20}')),
    ('stripe-live-secret', re.compile(r'\b[sr]k_live_[0-9A-Za-z]{20,}')),
    ('stripe-test-secret', re.compile(r'\b[sr]k_test_[0-9A-Za-z]{20,}')),
    ('stripe-webhook-secret', re.compile(r'\bwhsec_[0-9A-Za-z]{20,}')),
    ('resend-api-key', re.compile(r'\bre_[A-Za-z0-9]{6,}_[A-Za-z0-9]{16,}')),
    ('github-token', re.compile(r'\bgh[pousr]_[A-Za-z0-9]{36,}|\bgithub_pat_[A-Za-z0-9_]{22,}')),
    ('google-api-key', re.compile(r'\bAIza[0-9A-Za-z_-]{35}')),
    ('google-oauth-client-secret', re.compile(r'\bGOCSPX-[A-Za-z0-9_-]{20,}')),
    ('aws-access-key-id', re.compile(r'\b(?:AKIA|ASIA|ABIA|ACCA)[A-Z0-9]{16}\b')),
    ('slack-token', re.compile(r'\bxox[baprs]-[0-9A-Za-z-]{10,}')),
    ('private-key-block', re.compile(r'-----BEGIN (?:[A-Z]+ )?PRIVATE KEY(?: BLOCK)?-----')),
    ('gitlab-token', re.compile(r'\bglpat-[A-Za-z0-9_-]{20,}')),
    ('npm-token', re.compile(r'\bnpm_[A-Za-z0-9]{36}\b')),
    ('huggingface-token', re.compile(r'\bhf_[A-Za-z0-9]{30,}')),
    ('sendgrid-api-key', re.compile(r'\bSG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}')),
]
# a password inside a connection URL; local development defaults are not secrets
DB_URL = re.compile(r'\b(?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|redis|rediss|amqps?)'
                    r'://([^\s:/@]+):([^\s@/]+)@([^\s/:?]+)')
LOCAL_HOSTS = {'localhost', '127.0.0.1', '0.0.0.0', 'db', 'postgres', 'mysql', 'redis', 'host',
               'database'}
# names that can never be a public server: RFC 2606's documentation domains with every subdomain
# (db.example.com), its reserved top-level names and RFC 6761's .localhost; .local (mDNS, a LAN
# machine) was skipped before #172 and still is
RESERVED_DOMAINS = ('example.com', 'example.net', 'example.org')
RESERVED_TLDS = ('.example', '.test', '.invalid', '.localhost', '.local')
HOST_NAME = re.compile(r'[A-Za-z0-9.-]+')


def reserved_host(name):
    """True for one host name in a reserved documentation or local name space, never for a
    lookalike such as example.com.evil.io or notexample.com."""
    h = name.lower().rstrip('.')
    return h.endswith(RESERVED_TLDS) or any(h == d or h.endswith('.' + d) for d in RESERVED_DOMAINS)


def harmless_hosts(captured):
    """True when every host name in the captured host part is local or reserved. The capture may
    hold several hosts (`a.io,b.example.com`), a fragment or a closing quote; a single real host
    among them keeps the finding."""
    names = HOST_NAME.findall(captured)
    return bool(names) and all(n.lower() in LOCAL_HOSTS or reserved_host(n) for n in names)


DEFAULT_PASSWORDS = {'postgres', 'password', 'pass', 'secret', 'root', 'example', 'test',
                     'admin', 'mysql', 'redis', 'guest'}
JWT = re.compile(r'\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}')
ASSIGNMENT = re.compile(
    r'(?<![A-Za-z0-9_])(?:export\s+)?([A-Z][A-Z0-9_]*(?:KEY|SECRET|TOKEN|PASSWORD|PASSWD|CREDENTIALS))'
    r'\s*[=:]\s*["\']?([^\s"\'#,;]{12,})')
PUBLIC_PREFIXES = ('NEXT_PUBLIC_', 'VITE_', 'PUBLIC_', 'REACT_APP_', 'NUXT_PUBLIC_', 'EXPO_PUBLIC_')
PLACEHOLDER_WORDS = ('example', 'changeme', 'change-me', 'change_me', 'placeholder', 'your-',
                     'your_', 'yourkey', 'xxx', 'todo', 'dummy', 'sample', 'redacted', 'replace',
                     'insert', 'fill-in', 'fill_in', '<', '>', '${', '$(', '%(', '{{', '...', '…')
REFERENCE_VALUES = ('process.env', 'os.environ', 'os.getenv', 'env(', 'secrets.', 'vault:', 'op://',
                    'import.meta.env', 'getenv(', 'env[', 'env.', 'config.', 'settings.')
SKIP_DIRS = {'.git', 'node_modules', '.venv', 'venv', '__pycache__', 'target', 'dist', 'build',
             '.next', '.turbo', '.cache', 'vendor', '.godot', 'DerivedData'}
MAX_BYTES = 2 * 1024 * 1024
ALLOW_FILE = '.secret-scan-allow'
ALLOW_ENTRY = re.compile(r'([0-9a-f]{64}) (\S+) (\S.*?)  +# *(\S.*)')  # two spaces before #
ALLOW = set()     # (key, rule, path) of the entries in force: main, or scan_commits
ALLOWED = set()   # the findings they allowed
KEYS = {}         # finding -> its (key, rule, path), for --fingerprints


def allow_key(rule, path, text):
    """The key of a finding in a file's line: no value, and a new key when the line changes."""
    return hashlib.sha256('\n'.join((rule, path, text.strip())).encode('utf-8', 'replace')).hexdigest()


def parse_allow(text, strict=True):
    """The (key, rule, path) entries of an allow file's text. strict: RuntimeError for a line
    not of the form; otherwise such a line allows nothing."""
    entries = set()
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        m = ALLOW_ENTRY.fullmatch(line)
        if m:
            entries.add(m.group(1, 2, 3))
        elif strict:
            raise RuntimeError('%s:%d is not `<key> <rule> <path>  # <reason>`' % (ALLOW_FILE, n))
    return entries


def load_allow(repo):
    """The entries of the working tree's <repo>/.secret-scan-allow; RuntimeError for a file that
    cannot be read or is not UTF-8 text, and for an entry not of the form."""
    path = os.path.join(repo, ALLOW_FILE)
    if not os.path.lexists(path):
        return set()
    try:
        with open(path, 'rb') as f:
            data = f.read()
    except OSError as exc:
        raise RuntimeError('cannot read %s: %s' % (ALLOW_FILE, exc.strerror or exc))
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        raise RuntimeError('%s is not UTF-8 text' % ALLOW_FILE)
    return parse_allow(text)


def commits_allow(repo, commits):
    """The entries of .secret-scan-allow as the trees of `commits` hold it, all of them together;
    an entry not of the form allows nothing. One git call for all commits, one per distinct file."""
    found = git_input(repo, ''.join('%s:%s\n' % (c, ALLOW_FILE) for c in commits), 'cat-file',
                      '--batch-check=%(objectname) %(objecttype)').splitlines()
    entries = set()
    for blob in sorted({line.split()[0] for line in found if line.endswith(' blob')}):
        entries |= parse_allow(git_input(repo, '', 'cat-file', 'blob', blob), strict=False)
    return entries


def line_finding(kind, name, path, line_no, commit, text, allowable=True):
    """A finding in a file's line, or None when an entry in force lists it. Not allowable: a line
    in a file whose name holds a token (its path is never printed nor keyed)."""
    finding = (kind, name, path, line_no, commit)
    if not allowable:
        return finding
    entry = (allow_key(name, path, text), name, path)
    if entry in ALLOW:
        ALLOWED.add(finding)
        return None
    KEYS[finding] = entry
    return finding


def file_name_patterns():
    """The secret file names of gitignore-secrets, up to its OS/agent-state section."""
    patterns, dirs, keep = [], [], []
    try:
        with open(IGNORE_TEMPLATE, encoding='utf-8') as f:
            lines = f.read().splitlines()
    except OSError:
        return patterns, dirs, keep
    for line in lines:
        line = line.strip()
        if line.startswith('# --- OS'):
            break
        if not line or line.startswith('#'):
            continue
        if line.startswith('!'):
            keep.append(line[1:])
        elif line.endswith('/'):
            dirs.append(line[:-1])  # a directory pattern matches any folder on the path
        else:
            patterns.append(line)
    return patterns, dirs, keep


FILE_PATTERNS, DIR_PATTERNS, FILE_EXCEPTIONS = file_name_patterns()


def secret_file_name(path):
    parts = path.replace(os.sep, '/').split('/')
    base = parts[-1]
    if any(fnmatch.fnmatch(base, pat) for pat in FILE_EXCEPTIONS):
        return None
    for pat in FILE_PATTERNS:
        if fnmatch.fnmatch(base, pat):
            return pat
    for pat in DIR_PATTERNS:
        if any(fnmatch.fnmatch(part, pat) for part in parts[:-1]):
            return pat + '/'
    return None


REGEX_CHARS = set('^$[](){}|*?\\')


def is_placeholder(value):
    low = value.lower()
    if any(w in low for w in PLACEHOLDER_WORDS) or any(r in low for r in REFERENCE_VALUES):
        return True
    if REGEX_CHARS & set(value):  # a regular expression or code, not a token (measured)
        return True
    if len(set(low.strip('"\''))) <= 2:
        return True
    if re.fullmatch(r'[x*.#_\-0]+', low):
        return True
    return False


def jwt_role(token):
    """The `role` claim of a JWT payload, or None when it cannot be decoded."""
    try:
        payload = token.split('.')[1]
        payload += '=' * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload))
        return claims.get('role')
    except (ValueError, IndexError, TypeError):
        return None


def findings_in_line(line):
    """The pattern names that match one line of text; values stay inside this function."""
    found = []
    for name, rx in TOKEN_PATTERNS:
        if any(not is_placeholder(m.group(0)) for m in rx.finditer(line)):
            found.append(name)
    for m in DB_URL.finditer(line):
        user, password, host = m.groups()
        if not (is_placeholder(password) or password.lower() in DEFAULT_PASSWORDS or
                password == user or harmless_hosts(host)):
            found.append('connection-url-password')
    for m in JWT.finditer(line):
        role = jwt_role(m.group(0))
        if role == 'service_role':
            found.append('supabase-service-role-jwt')
        elif role not in ('anon', 'authenticated'):
            found.append('jwt')
    for m in ASSIGNMENT.finditer(line):
        name, value = m.group(1), m.group(2)
        if name.startswith(PUBLIC_PREFIXES) or is_placeholder(value):
            continue
        if (name == 'GPG_KEY' or name.endswith('_FINGERPRINT')) and re.fullmatch(r'[0-9A-Fa-f]{40}', value):
            continue  # a public key fingerprint, as in the official Python Docker image
        if JWT.fullmatch(value) and jwt_role(value) in ('anon', 'authenticated'):
            continue
        if not (re.search(r'[A-Za-z]', value) and re.search(r'[0-9]', value)) and '-----' not in value:
            continue
        found.append('secret-named-assignment:' + name)
    return found


def git(repo, *args, check=True):
    r = subprocess.run(['git', '-C', repo, *args], capture_output=True, text=True,
                       encoding='utf-8', errors='replace')
    if check and r.returncode != 0:
        raise RuntimeError('git %s: %s' % (' '.join(a for a in args if not a.startswith('-'))[:40],
                                           r.stderr.strip()))
    return r.stdout


def diff_path(header):
    """The path of a `+++ b/<path>` header; git still C-quotes names with tabs or quotes."""
    if header.startswith('"') and header.endswith('"'):
        try:
            header = header[1:-1].encode('latin-1', 'backslashreplace').decode('unicode_escape') \
                .encode('latin-1').decode('utf-8', 'replace')
        except (UnicodeError, ValueError):
            header = header[1:-1]
    return header[2:] if header.startswith('b/') else header


def is_git_repo(repo):
    r = subprocess.run(['git', '-C', repo, 'rev-parse', '--is-inside-work-tree'],
                       capture_output=True, text=True)
    return r.returncode == 0 and r.stdout.strip() == 'true'


def tree_files(repo):
    if is_git_repo(repo):
        out = git(repo, 'ls-files', '-z', '--cached', '--others', '--exclude-standard')
        return [p for p in out.split('\0') if p]
    files = []
    for root, dirs, names in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for n in names:
            files.append(os.path.relpath(os.path.join(root, n), repo).replace(os.sep, '/'))
    return sorted(files)


def excluded(path, excludes):
    return any(fnmatch.fnmatch(path, g) or fnmatch.fnmatch(os.path.basename(path), g) for g in excludes)


def scan_tree(repo, excludes):
    results = []
    for rel in tree_files(repo):
        if excluded(rel, excludes):
            continue
        pat = secret_file_name(rel)
        if pat:
            results.append(('tree', 'secret-file-name:' + pat, rel, 0, ''))
        full = os.path.join(repo, rel)
        try:
            if os.path.islink(full) or not os.path.isfile(full) or os.path.getsize(full) > MAX_BYTES:
                continue
            with open(full, 'rb') as f:
                head = f.read(8192)
                if b'\0' in head:
                    continue
                data = head + f.read()
        except OSError:
            continue
        allowable = not findings_in_line(rel)  # a token in the name: never keyed nor printed
        # lines end at \n alone, as in a diff, so a line keys alike here and in a push
        for i, line in enumerate(data.decode('utf-8', errors='replace').split('\n'), 1):
            line = line[:-1] if line.endswith('\r') else line
            for name in findings_in_line(line):
                finding = line_finding('tree', name, rel, i, '', line, allowable)
                if finding:
                    results.append(finding)
    return results


def scan_diff(text, kind, excludes, skip=frozenset()):
    """Findings in the added lines of a diff; `@@commit` lines mark the commit. A file whose new
    blob (its `index` header, with --full-index) is in `skip` has its lines left out. A merge's
    combined diff (`--cc`: one prefix column per parent) counts a line as added only when it is
    new against every parent, so what a merge brings from an already pushed parent is not
    judged again, while a conflict resolution or a file only the merge adds is. Headers are told
    from content by position: they run from a `diff ` line to the first `@@` hunk header."""
    results, commit, path, shown, line_no, header, width = [], '', '', '', 0, False, 1
    blob = ''
    for raw in text.split('\n'):
        if raw.startswith('@@commit '):
            commit, header, path = raw[len('@@commit '):].strip()[:12], False, ''
        elif raw.startswith('diff '):
            header, path, blob = True, '', ''
        elif raw.startswith('@@'):
            header = False
            width = max(1, len(raw) - len(raw.lstrip('@')) - 1)
            m = re.search(r' \+(\d+)', raw)
            line_no = int(m.group(1)) - 1 if m else 0
        elif header:
            new_blob = NEW_BLOB.match(raw)
            if new_blob:
                blob = new_blob.group(1)
            if raw.startswith('+++ '):
                path = shown = diff_path(raw[4:].strip())
                if path != '/dev/null' and not excluded(path, excludes):
                    in_name = findings_in_line(path)
                    if in_name:  # a token in the file name: never printed
                        shown = '(a file name)'
                        results += [(kind, name, shown, 0, commit) for name in in_name]
                    pat = secret_file_name(path)
                    if pat:
                        results.append((kind, 'secret-file-name:' + pat, shown, 0, commit))
        elif path and raw[:1] in ('+', '-', ' '):
            prefix = raw[:width]
            if '-' in prefix:
                continue  # a removed line: not in the result
            line_no += 1
            if prefix != '+' * width or path == '/dev/null' or blob in skip or \
                    excluded(path, excludes):
                continue
            for name in findings_in_text(raw[width:]):
                finding = line_finding(kind, name, shown, line_no, commit, raw[width:],
                                       allowable=shown == path)
                if finding:
                    results.append(finding)
    return results


def findings_in_text(line):
    """findings_in_line, also with NUL bytes removed: UTF-16 text (what Windows PowerShell 5.1
    writes with `>`) shows a NUL between its characters in a diff read as text."""
    found = findings_in_line(line)
    if '\0' in line:
        found += [n for n in findings_in_line(line.replace('\0', '')) if n not in found]
    return found


# --- binary files in a push (#55). The owner: tools/sync_copies.py writes FIRST_FEW_BYTES through
# binary_blobs into the push check of plugins/guards/scripts/pre_tool_personal_data.py (the two
# plugins are installed apart).
FIRST_FEW_BYTES = 8000  # git calls a file binary when these hold a NUL byte (xdiff-interface.c)
TEXT_BYTES = frozenset(range(32, 127)) | {9, 10, 13}


def utf16_text(head):
    """UTF-16 text (what Windows PowerShell 5.1 writes with `>`): a byte-order mark, or a NUL in
    every other byte with mostly ASCII text in the bytes between."""
    if head[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return True
    pairs = len(head) // 2
    for nul, char in ((1, 0), (0, 1)):  # little-endian, big-endian
        nuls = head[nul::2][:pairs].count(0)
        chars = sum(1 for b in head[char::2][:pairs] if b in TEXT_BYTES)
        if pairs and nuls >= 0.9 * pairs and chars >= 0.7 * pairs:
            return True
    return False


def skipped_binary(head):
    """Whether a push check skips a file's content: git calls it binary and it is no UTF-16
    text. `head` is (at least) the file's first 8000 bytes."""
    head = head[:FIRST_FEW_BYTES]
    return b'\0' in head and not utf16_text(head)


def binary_blobs(repo, oids):
    """The blobs among `oids` whose content is skipped (skipped_binary). An object git does not
    have (a submodule's commit) is none. Only the first bytes of each stay in memory."""
    oids = sorted(set(o for o in oids if o.strip('0')))
    found = set()
    if not oids:
        return found
    with tempfile.TemporaryFile() as ids:
        ids.write(''.join(o + '\n' for o in oids).encode('ascii'))
        ids.seek(0)
        proc = subprocess.Popen(['git', '-C', repo, 'cat-file', '--batch'], stdin=ids,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for _ in oids:
                header = proc.stdout.readline().decode('ascii', 'replace').split()
                if len(header) == 2 and header[1] == 'missing':
                    continue
                if len(header) != 3 or not header[2].isdigit():
                    raise RuntimeError('git cat-file: unexpected output %r' % ' '.join(header)[:80])
                size = int(header[2])
                head = proc.stdout.read(min(size, FIRST_FEW_BYTES))
                left = size - len(head) + 1  # the rest and the newline after it
                while left > 0:
                    chunk = proc.stdout.read(min(left, 1 << 20))
                    if not chunk:
                        raise RuntimeError('git cat-file: output ends early')
                    left -= len(chunk)
                if header[1] == 'blob' and skipped_binary(head):
                    found.add(header[0])
        finally:
            proc.stdout.close()
            err = proc.stderr.read().decode('utf-8', 'replace').strip()
            proc.stderr.close()
            proc.wait()
    if proc.returncode != 0:
        raise RuntimeError('git cat-file: %s' % err[:200])
    return found


NEW_BLOB = re.compile(r'^index [0-9a-f,]+\.\.([0-9a-f]+)', re.M)


# Every diff as text, whatever .gitattributes says (`* -diff` would hide a file's lines, a
# textconv driver would show a converted text), merges against their first parent (so a secret
# added while resolving a conflict is seen), and paths unquoted (so `clé.pem` matches). The
# settings keep the user's configuration from changing what git prints: a path relative to the
# current folder or without its `b/` prefix, a root commit without its diff.
DIFF_OPTIONS = ['--no-color', '-U0', '--no-ext-diff', '--text', '--no-textconv']
DIFF_CONFIG = ['-c', 'core.quotePath=false', '-c', 'diff.noprefix=false', '-c',
               'diff.mnemonicPrefix=false', '-c', 'diff.relative=false', '-c', 'log.showRoot=true',
               '-c', 'log.showSignature=false']  # its lines would hide the `@@commit` header (#288)
OBJECT_ID = re.compile(r'[0-9a-f]{40}(?:[0-9a-f]{24})?')


def scan_staged(repo, excludes):
    return scan_diff(git(repo, *DIFF_CONFIG, 'diff', '--cached', *DIFF_OPTIONS), 'staged', excludes)


def scan_history(repo, excludes):
    text = git(repo, *DIFF_CONFIG, 'log', '--all', '-p', *DIFF_OPTIONS,
               '--diff-merges=first-parent', '--format=@@commit %H')
    return scan_diff(text, 'history', excludes)


def git_input(repo, text, *args):
    """git's output decoded without newline translation: a lone carriage return stays inside its
    line (text mode would start a new line there, without the diff's `+`)."""
    r = subprocess.run(['git', '-C', repo, *args], input=text.encode('utf-8'),
                       capture_output=True)
    if r.returncode != 0:
        raise RuntimeError('git: %s' % r.stderr.decode('utf-8', 'replace').strip()[:200])
    return r.stdout.decode('utf-8', 'replace')


def outgoing(repo, ids):
    """(commits, tags) among the object ids; RuntimeError for anything else (a push of a blob or
    a tree, an id git does not know), so that nothing passes unread."""
    if any(not OBJECT_ID.fullmatch(i) for i in ids):
        raise RuntimeError('not an object id: %r' % next(i for i in ids if not OBJECT_ID.fullmatch(i))[:80])
    commits, tags = [], []
    out = git_input(repo, ''.join(i + '\n' for i in ids), 'cat-file',
                    '--batch-check=%(objectname) %(objecttype)').splitlines()
    for line in out:
        oid, _, kind = line.partition(' ')
        if kind == 'commit':
            commits.append(oid)
        elif kind == 'tag':
            tags.append(oid)
        else:
            raise RuntimeError('%s is a %s, not a commit or tag' % (oid[:12], kind or 'unknown object'))
    return commits, tags


def tag_messages(repo, tag):
    """[(tag id, its header, its message)] along a chain of annotated tags."""
    found = []
    for _ in range(16):
        header, _, message = git_input(repo, '', 'cat-file', 'tag', tag).partition('\n\n')
        found.append((tag, header, message))
        fields = dict(line.split(' ', 1) for line in header.splitlines() if ' ' in line)
        if fields.get('type') != 'tag' or not OBJECT_ID.fullmatch(fields.get('object', '')):
            break
        tag = fields['object']
    return found


def scan_commits(repo, ids, excludes):
    """Findings in what a push sends (templates/pre-push lists the objects): the lines each
    commit adds (a merge: what is new against every parent; a binary file's not, skipped_binary),
    each commit message and each annotated tag's message. The working tree is not read: it is
    not what goes out; the allow file is read from the outgoing commits' trees (commits_allow)."""
    commits, tags = outgoing(repo, ids)
    results = []
    ALLOW.clear()
    if commits:
        ALLOW.update(commits_allow(repo, commits))
        stdin = ''.join(c + '\n' for c in commits)
        diff = git_input(repo, stdin, *DIFF_CONFIG, 'log', '--no-walk=unsorted', '--stdin',
                         '--cc', '--no-renames', *DIFF_OPTIONS, '--full-index',
                         '--format=@@commit %H')
        skip = binary_blobs(repo, NEW_BLOB.findall(diff))
        results += scan_diff(diff, 'commit', excludes, skip)
        # every file name, also of an empty file, whose diff has no `+++` header
        names = git_input(repo, stdin, *DIFF_CONFIG, 'log', '--no-walk=unsorted', '--stdin',
                          '--cc', '--name-only', '--no-renames', '-z', '--format=@@commit %H')
        commit = ''
        for field in names.split('\0'):
            field = field[1:] if field.startswith('\n') else field
            if field.startswith('@@commit '):
                commit = field.split()[1][:12]
            elif field and commit and not excluded(field, excludes):
                in_name = findings_in_line(field)
                shown = '(a file name)' if in_name else field
                results += [('commit', name, shown, 0, commit) for name in in_name]
                pat = secret_file_name(field)
                if pat:
                    results.append(('commit', 'secret-file-name:' + pat, shown, 0, commit))
        messages = git_input(repo, stdin, '-c', 'i18n.logOutputEncoding=UTF-8', 'log',
                             '--no-walk=unsorted', '--stdin', '--format=%x00%H%n%B')
        for chunk in messages.split('\0')[1:]:
            sha, _, body = chunk.partition('\n')
            for n, line in enumerate(body.splitlines(), 1):
                results += [('commit', name, '(commit message)', n, sha[:12])
                            for name in findings_in_text(line)]
    for tag in tags:
        for sha, _, message in tag_messages(repo, tag):
            for n, line in enumerate(message.splitlines(), 1):
                results += [('commit', name, '(tag message)', n, sha[:12])
                            for name in findings_in_text(line)]
    return results


def read_ids(source):
    try:
        if source == '-':
            text = sys.stdin.read()
        else:
            with open(source, encoding='utf-8') as f:
                text = f.read()
    except OSError as exc:
        raise RuntimeError('cannot read %s: %s' % (source, exc.strerror))
    return [line.strip() for line in text.splitlines() if line.strip()]


def main(argv):
    repo, history, staged, commits, excludes = None, False, False, None, []
    fingerprints = False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == '--history':
            history = True
        elif a == '--staged':
            staged = True
        elif a == '--fingerprints':
            fingerprints = True
        elif a in ('--exclude', '--commits'):
            if i + 1 >= len(argv):
                print(__doc__, file=sys.stderr); return 2
            if a == '--commits':
                commits = argv[i + 1]
            else:
                excludes.append(argv[i + 1])
            i += 1
        elif a in ('-h', '--help'):
            print(__doc__); return 0
        elif a.startswith('-') or repo is not None:
            print(__doc__, file=sys.stderr); return 2
        else:
            repo = a
        i += 1
    if repo is None or not os.path.isdir(repo):
        print(__doc__, file=sys.stderr); return 2
    repo = os.path.abspath(repo)
    if commits is not None and (staged or history):
        print('scan_secrets: --commits scans what a push sends; it takes no --staged or --history',
              file=sys.stderr)
        return 2
    try:
        ALLOW.clear()
        ALLOWED.clear()
        KEYS.clear()
        if commits is None:
            ALLOW.update(load_allow(repo))
        if commits is not None:
            if subprocess.run(['git', '-C', repo, 'rev-parse', '--git-dir'],
                              capture_output=True).returncode != 0:  # a bare repository will do
                print('scan_secrets: %s is not a git repository; --commits needs one' % repo,
                      file=sys.stderr)
                return 2
            results = scan_commits(repo, read_ids(commits), excludes)
        else:
            results = scan_tree(repo, excludes)
        if staged or history:
            if not is_git_repo(repo):
                print('scan_secrets: %s is not a git repository; --staged/--history need one' % repo,
                      file=sys.stderr)
                return 2
            if staged:
                results += scan_staged(repo, excludes)
            if history:
                results += scan_history(repo, excludes)
    except RuntimeError as exc:
        print('scan_secrets: %s' % exc, file=sys.stderr)
        return 2
    seen = set()
    for kind, name, path, line, commit in results:
        key = (kind, name, path, line, commit)
        if key in seen:
            continue
        seen.add(key)
        where = path if not line else '%s:%d' % (path, line)
        print('%s\t%s\t%s%s' % (kind, name, where, ('\t' + commit) if commit else ''))
        if fingerprints and key in KEYS:
            print('%s %s %s  # <reason>' % KEYS[key])
    counts = {}
    for kind, *_ in seen:
        counts[kind] = counts.get(kind, 0) + 1
    scope = ['commits'] if commits is not None else \
        ['tree'] + (['staged'] if staged else []) + (['history'] if history else [])
    allowed = len(ALLOWED)
    print('scan_secrets: %s; %d finding(s)%s%s' % (
        ', '.join(scope), len(seen),
        '' if not seen else ' (' + ', '.join('%s %d' % kv for kv in sorted(counts.items())) + ')',
        '' if not allowed else '; %d allowed by %s' % (allowed, ALLOW_FILE)))
    return 1 if seen else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
