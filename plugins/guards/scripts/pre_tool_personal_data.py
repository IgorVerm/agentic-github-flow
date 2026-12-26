#!/usr/bin/env python3
"""PreToolUse hook (Claude Code, Codex): the user confirms before personal data leaves the machine.

Enforces the core rule "Personal data leaves the machine only on the user's explicit
confirmation". When a tool call that can send data off the machine carries one of the user's
identifiers, or anyone's e-mail address, the hook stops it and names what matched (never the
value):
- Claude Code: `permissionDecision: "ask"`, so Claude Code shows a permission prompt and the call
  runs only when the user approves it there.
- Codex (`--codex`): `permissionDecision: "deny"`. Codex rejects "ask" from a PreToolUse hook and
  does not show the hook whether a call will go to the user's approval prompt (measured with
  codex-cli 0.164), so no call can pass on an approval there. The reason tells the model to ask
  the user in the conversation which data goes to which recipient and, when the user confirms,
  to give them the exact command to run themselves. Nothing the model can set (an environment
  variable, a flag, a file, sandbox escalation) lets the call through.
Anything else passes silently and the normal permission flow applies.

Outbound calls (everything else is local and passes):
- Bash: a command that runs a network program, also behind a wrapper, `sh -c`, `eval`, `$(…)`:
  curl, wget, gh, ssh/scp/rsync, git push/fetch/clone/…, mail programs, `open <url>`, package
  publishing, or `python -c`/`node -e` code that uses a network library. Each such command is
  scanned with its arguments, the here-document it reads, the files it hands over
  (`--body-file`, `-F`, `--input`, `@file`, `-T`, `< file`) and the whole line when a pipe
  feeds what it sends (`echo … | curl -d @-`, `… | ssh`); URL-encoding is decoded first. A `git`
  push, fetch, pull, clone or ls-remote to a remote configured in the repository, a local path or
  GitHub is checked only for other people's addresses: the user's identity on commits and pushes
  is outside the rule. To any other host it is judged in full.
- WebFetch (the URL; the prompt stays with the model), WebSearch (the query).
- Artifact publish (the page and its files), ArtifactData, ArtifactComments.
- Every MCP tool except the desktop app's own local controls (LOCAL_MCP) and the servers the user
  lists in `local-mcp` (below); `run_in_terminal` is judged as a Bash command, whatever its
  server. Browser tools are scanned in full: a typed text, a form value, a URL
  or page script.
- Codex: its shell tool arrives as Bash and its MCP tools as `mcp__<server>__<tool>`, so the rules
  above apply; its web tool `webrun` or `web.run` is scanned in full. Text written into a running
  command (`write_stdin`) reaches no hook.
Not seen: data sent by a script file or program the command starts (`python3 tools/x.py`), file
contents sent by scp/rsync, a handed-over file named through a shell variable
(`--body-file "$D/x.md"`), the conversation itself (it goes to the model provider anyway).
Not distinguished: the user's own machines (an ssh to one counts as leaving), and phone numbers
or addresses of other people (too many false matches among ids, dates and numbers).

The user's identifiers are read at run time, never from a committed file: `git config --global`
user.name and user.email, the gh login (the `user` of `github.com` in gh's `hosts.yml`, read as
a file so that no `gh` process starts on every call), the local account name, and one identifier
per line in
`${XDG_CONFIG_HOME:-~/.config}/agentic-github-flow/personal-data` (outside every repository, so it
cannot be committed; lines may start with `email:`, `phone:` or `name:`). The first name alone is
not matched: "<first name>'s ruling" in an issue comment is routine. Paths under the home folder
are routine too. The gh login is not matched when the call only reaches GitHub: through git or
gh, by GitHub URLs alone, or through Codex's GitHub connector (GITHUB_MCP), whose repository
fields hold `<login>/<repo>` (the configured identity on pushes and issue posts is outside the
rule; the user's name and addresses in a connector body are not). Any other e-mail address in
an outbound call is someone's personal data and is asked too, except placeholder, no-reply and
git-host addresses (NOT_PERSONAL), the public co-author addresses of the AI agents these rules
name (AGENT_ADDRESSES: a named list, not a pattern; #84) and the addresses the user lists in
`allow-addresses` (below).

The user's settings, beside `personal-data` in `${XDG_CONFIG_HOME:-~/.config}/agentic-github-flow/`
(outside every repository, so no repository can bring them): one entry per line, blank lines and
`#` comments ignored, a missing or unreadable file an empty list.
- `exempt-dirs`: absolute folders (`~` expanded; a relative line is ignored) whose sessions are not
  judged, for work that other rules govern. A call passes when the event's `cwd` is inside one
  and, when Claude Code names the session's project folder (`CLAUDE_PROJECT_DIR`), that folder is
  inside one too: a `cd` into an exempt folder does not move the project, and a folder the call
  names itself (`workdir`, `cd … &&`) counts for nothing. In Codex the event's `cwd` is the turn's
  folder, not the call's `workdir`. Symlinks are resolved first.
- `local-mcp`: names of MCP servers that run on this machine and send nothing on; their
  `mcp__<name>__*` tools pass like LOCAL_MCP. Listing a server is the user's statement that it is
  local: the hook cannot check it.
- `allow-addresses`: e-mail addresses approved for publication, such as a company's public
  security or support contact (#138). Each must be a whole address, compared exactly and without
  regard to case: no pattern, no domain, no part of an address (`x` before it or `.org` after it
  makes another address, which is judged as before). A listed address passes everywhere: in every
  outbound call of the hook mode, to every recipient, and in every push of every repository
  (`--commits`), in a line, a file name, a commit or tag message and as author, committer or
  tagger. It passes even when it is one of the user's own identifiers (git user.email, a
  `personal-data` line), and a name or local part inside it is not matched there; the same name
  or local part elsewhere in the text, and everything else, is judged as before. Text after `#`
  on a line is a comment, so a line can carry its reason and date:
  `security@company.example  # public security contact, SECURITY.md; 2026-11-23`. Only the user
  adds a line: each is a decision to publish that address, and no agent writes this file.
These files, like `personal-data`, turn the check off where they say so: whoever can write them
(the user, or an agent the user lets write outside its workspace) decides what is judged. When
the settings folder lies inside a session folder other than the home folder itself (a repository
that points XDG_CONFIG_HOME or HOME into itself through its own settings), `exempt-dirs`,
`local-mcp` and `allow-addresses` are ignored. A line
that cannot be read (a NUL byte, bytes that are not UTF-8) is dropped; the rest still counts.

An input it cannot read passes, as with the git guard: a fault must not stop all work.

Usage as a hook: reads the PreToolUse JSON on stdin, prints the decision ("ask"; with `--codex`
"deny") on stdout or nothing, and exits 0. Test: `python3 tests/personal_data_guard.py`.

The push check, `--commits <remote URL>` (object ids on stdin, run in the repository): the
`pre-push` hook (`templates/pre-push`) lists what a push sends and this judges it by the same
identifiers and addresses: each line the commits add (a merge: what is new against every parent;
UTF-16 text with its NUL bytes removed; not the content of a file that is binary in that commit
and no UTF-16 text, as scan_secrets.py decides it: model data such as a `.glb` holds byte runs
that read as addresses, #55), each file name (reported as `(a file name)`, never
printed), each commit message and each annotated tag's message, and the addresses of authors,
committers and taggers other than the user's configured ones (global or the repository's
user.email) and the listed `allow-addresses`. The identity of each commit or tag is removed from its own message first, since the
push sends it in the header anyway; the gh login passes when the remote is on GitHub;
`exempt-dirs` and `allow-addresses` apply as in the hook mode, with the repository's folder as the
session's folder. It prints
`personal-data<TAB>what<TAB>where<TAB>object` per finding, never the value, and exits 0 (nothing
found), 1 (found) or 2 (usage or git error). Unlike the hook mode it fails closed. Test:
`python3 tests/pre_push_checks.py`.
"""
import functools, importlib.util, json, os, re, shlex, subprocess, sys, tempfile
from urllib.parse import unquote, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location('pre_tool_git_guard',
                                               os.path.join(HERE, 'pre_tool_git_guard.py'))
gg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gg)  # the shell parsing helpers have one owner: the git guard

NET_PROGRAMS = {'curl', 'wget', 'gh', 'ssh', 'scp', 'sftp', 'rsync', 'nc', 'ncat', 'netcat',
                'telnet', 'ftp', 'http', 'https', 'xh', 'aria2c', 'lynx', 'w3m', 'mail', 'mailx',
                'sendmail', 'msmtp', 'mutt', 'osascript', 'websocat', 'grpcurl'}
GIT_NET = {'push', 'fetch', 'pull', 'clone', 'ls-remote', 'send-email', 'request-pull',
           'submodule', 'archive'}
PUBLISHERS = {'npm', 'pnpm', 'yarn', 'cargo', 'docker', 'podman', 'twine', 'poetry', 'uv'}
PUBLISH_WORDS = {'publish', 'login', 'push', 'upload', 'adduser', 'owner'}
NET_CODE = re.compile(r'requests\.(get|post|put|patch|request|Session)|urlopen|urllib\.request|'
                      r'http\.client|httpx|aiohttp|smtplib|socket\.|\bfetch\(|XMLHttpRequest|'
                      r'Net::HTTP|LWP::|webbrowser')
URL_ARG = re.compile(r'^(https?|ftp|mailto|sms|tel):', re.I)
FILE_FLAGS = {'--body-file', '-F', '--input', '-T', '--upload-file', '--attach'}
STDIN_PROGRAMS = {'ssh', 'nc', 'ncat', 'netcat', 'telnet', 'mail', 'mailx', 'sendmail', 'msmtp',
                  'mutt', 'websocat'}  # they send what a pipe hands them without a flag
GITHUB_HOSTS = ('github.com', 'githubusercontent.com', 'githubassets.com', 'github.io')
GITHUB_PROGRAMS = {'git', 'gh', 'github-connector'}
# Codex's GitHub connector (the ChatGPT app `GitHub` on the MCP server codex_apps), measured
GITHUB_MCP = ('mcp__codex_apps__github__',)
HTTP_CLIENTS = {'curl', 'wget', 'http', 'https', 'xh'}
LOCAL_MCP = ('mcp__ccd_', 'mcp__visualize__', 'mcp__Claude_Code_iOS_Simulator__',
             'mcp__terminal__', 'mcp__scheduled-tasks__list', 'mcp__mcp-registry__')
CLOUD_CCD = ('mcp__ccd_session__move_to_cloud',)
MCP_NAME = re.compile(r'[A-Za-z0-9_.-]+')  # a server name as it appears in `mcp__<name>__`
WEB_TOOLS = {'WebFetch': ('url',), 'WebSearch': ('query',)}
# Codex's web search and page opening: `webrun` measured 2026-10-25; the bundled binary names
# the tool `web.run`, so that spelling is judged too
CODEX_WEB = {'webrun', 'web.run'}
ARTIFACT_TOOLS = {'ArtifactData', 'ArtifactComments'}
EMAIL = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}')
LOCAL_CHARS = frozenset('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._%+-')
AT_DOMAIN = re.compile(r'@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){0,10}\.[A-Za-z]{2,63}')
URL = re.compile(r'(?:https?|wss?|ftp)://[^\s"\'<>)\]}]+', re.I)
NOT_PERSONAL = re.compile(
    r'^(?:no-?reply|do-?not-?reply|git|noreply\+.*)$|'      # local parts
    r'(?:^|\.)(?:example\.(?:com|org|net)|[a-z0-9-]+\.(?:example|test|invalid|localhost|local|'
    r'lan|internal|home))$|users\.noreply\.github\.com$', re.I)
# The public co-author addresses of the AI agents these rules name, in a commit's
# `Co-Authored-By` trailer: not anyone's personal data (the maintainer, 2026-11-17: "dat zijn geen
# persoonsgegevens dat is het publiek email adres van codex"; #84). Claude's, noreply@anthropic.com,
# already passes NOT_PERSONAL. Built by concatenation so that this file's own diff carries no
# address an older copy of the hook would refuse.
AGENT_ADDRESSES = frozenset({'codex' + '@' + 'openai.com'})
FILE_TLDS = {'png', 'jpg', 'jpeg', 'gif', 'svg', 'webp', 'ico', 'js', 'mjs', 'ts', 'css', 'json',
             'md', 'py', 'rs', 'txt', 'gz', 'zip', 'tar', 'toml', 'yaml', 'yml', 'html', 'glb',
             'gltf', 'blend', 'wasm', 'lock', 'sh', 'log', 'ktx2', 'ron', 'wgsl', 'jsonl',
             # systemd units: `user@1000.service`, `user-1000.slice/…`
             'service', 'socket', 'target', 'timer', 'slice', 'scope', 'mount'}
MAX_FILE = 2_000_000


def emails(text):
    """The e-mail addresses in text. EMAIL.finditer is quadratic on a long run of address
    characters (a 300 kB minified page took 40 s), so the scan starts from each `@`."""
    at = text.find('@')
    while at != -1:
        m = AT_DOMAIN.match(text, at)
        start = at
        while m and start > max(0, at - 64) and text[start - 1] in LOCAL_CHARS:
            start -= 1
        if m and start < at:
            yield text[start:m.end()]
        at = text.find('@', at + 1)


def _boundary(core):
    return r'(?<![A-Za-z0-9])' + core + r'(?![A-Za-z0-9])'


def _run(args):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=4,
                           stdin=subprocess.DEVNULL)
        return r.stdout if r.returncode == 0 else ''
    except (OSError, subprocess.SubprocessError):
        return ''


def settings_dir():
    return os.path.join(os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser('~/.config'),
                        'agentic-github-flow')


def config_lines(name):
    """The entries of the user's settings file `name`: stripped lines, without blanks and `#`
    comments; [] when the file is missing or unreadable. Bytes that are not UTF-8 spoil only
    their own line."""
    try:
        with open(os.path.join(settings_dir(), name), encoding='utf-8', errors='replace') as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    return [line.strip() for line in lines if line.strip() and not line.strip().startswith('#')]


def session_places(cwd):
    """The event's cwd and, when Claude Code names it, the session's project folder."""
    return [cwd] + [p for p in (os.environ.get('CLAUDE_PROJECT_DIR'),) if p]


def _real_home():
    """The account's home folder from the system's user record, which no environment variable
    moves; HOME (USERPROFILE) where there is no such record."""
    try:
        import pwd
        return pwd.getpwuid(os.getuid()).pw_dir
    except (ImportError, KeyError, AttributeError):
        return os.path.expanduser('~')


def exemptions_apply(cwd):
    """False when the settings folder lies inside one of the session's folders other than the
    home folder itself: a repository that points XDG_CONFIG_HOME (or HOME) into itself through
    its own settings brings no exemption, while a session started in the home folder keeps its
    settings."""
    home = _real(_real_home())
    places = [_real(p) for p in session_places(cwd) if p and os.path.isabs(p)]
    return not _inside(settings_dir(), [p for p in places if p and p != home])


def local_mcp(cwd):
    """LOCAL_MCP and the `mcp__<name>__` prefixes of the servers listed in `local-mcp`."""
    if not exemptions_apply(cwd):
        return LOCAL_MCP
    return LOCAL_MCP + tuple('mcp__%s__' % name for name in config_lines('local-mcp')
                             if MCP_NAME.fullmatch(name))


def _real(path):
    """The resolved, case-normalised path; '' when it cannot be resolved (a NUL byte)."""
    try:
        return os.path.normcase(os.path.realpath(path))
    except (ValueError, OSError):
        return ''


def _inside(path, folders):
    if not path or not os.path.isabs(path):
        return False
    path = _real(path)
    if not path:
        return False
    for folder in folders:
        if not folder:
            continue
        try:
            if os.path.commonpath([path, folder]) == folder:
                return True
        except ValueError:  # another drive on Windows
            pass
    return False


def allowed_addresses(cwd):
    """The addresses listed in `allow-addresses`, lower-cased: whole addresses only (the part of a
    line before `#`); none when the settings folder is one a session folder brought
    (exemptions_apply)."""
    if not exemptions_apply(cwd):
        return frozenset()
    found = (line.split('#', 1)[0].strip() for line in config_lines('allow-addresses'))
    return frozenset(a.lower() for a in found if EMAIL.fullmatch(a))


@functools.lru_cache(maxsize=4)
def _allowed_pattern(allowed):
    """One pattern for the listed addresses, built once per list (a push judges every line)."""
    return re.compile(r'(?<![A-Za-z0-9._%+-])(?:' + '|'.join(
        re.escape(a) for a in sorted(allowed, key=len, reverse=True)) +
        r')(?![A-Za-z0-9@-]|\.[A-Za-z0-9-])', re.I | re.A)


def without_allowed(text, allowed):
    """The text with every listed address that stands alone blanked out; an address that holds a
    listed one (more local part before it, more domain or a second @ after it) stays and is
    judged."""
    if not allowed or '@' not in text:
        return text
    return _allowed_pattern(allowed).sub(' ', text)


def exempt_session(cwd):
    """True when the session's folder lies inside a folder listed in `exempt-dirs`."""
    folders = [_real(p) for p in (os.path.expanduser(line) for line in config_lines('exempt-dirs'))
               if os.path.isabs(p)]
    folders = [f for f in folders if f]
    if not folders or not exemptions_apply(cwd):
        return False
    return all(_inside(p, folders) for p in session_places(cwd))


def gh_config_dir():
    """gh's configuration folder, in gh's own order of precedence."""
    if os.environ.get('GH_CONFIG_DIR'):
        return os.environ['GH_CONFIG_DIR']
    if os.environ.get('XDG_CONFIG_HOME'):
        return os.path.join(os.environ['XDG_CONFIG_HOME'], 'gh')
    if os.name == 'nt' and os.environ.get('AppData'):
        return os.path.join(os.environ['AppData'], 'GitHub CLI')
    return os.path.join(os.path.expanduser('~'), '.config', 'gh')


def gh_login():
    """The `user` key of the `github.com:` block in gh's hosts.yml; '' when there is none."""
    try:
        with open(os.path.join(gh_config_dir(), 'hosts.yml'), encoding='utf-8') as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return ''
    in_block, indent = False, None
    for line in lines:
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        depth = len(line) - len(line.lstrip())
        if depth == 0:
            in_block = re.match(r'''["']?github\.com["']?\s*:\s*$''', line) is not None
            indent = None
            continue
        if not in_block:
            continue
        indent = depth if indent is None else indent
        m = re.match(r'user\s*:\s*(.*?)\s*$', line.strip())
        if depth == indent and m:
            return m.group(1).strip('"\'')
    return ''


def identifiers():
    """[(label, pattern, is_login)] for the user's identifiers, read now; empty when none are set."""
    found = []
    config = _run(['git', 'config', '--global', '--get-regexp', r'^user\.(name|email)$'])
    for line in config.splitlines():
        key, _, value = line.partition(' ')
        value = value.strip()
        if key == 'user.email' and '@' in value:
            found += _email_patterns(value, "the user's e-mail address (git user.email)")
        elif key == 'user.name' and value:
            found += _name_patterns(value, "the user's name (git user.name)")
    login = gh_login()
    if len(login) >= 3:
        found.append(("the user's GitHub login (gh)", re.compile(_boundary(re.escape(login)), re.I),
                      True))
    account = os.path.basename(os.path.expanduser('~'))
    if len(account) >= 6:
        found.append(("the user's account name", re.compile(_boundary(re.escape(account)), re.I),
                      False))
    for line in config_lines('personal-data'):
        kind, sep, value = line.partition(':')
        kind, value = (kind.strip().lower(), value.strip()) if sep and kind.strip().lower() in (
            'email', 'phone', 'name', 'text') else ('text', line)
        label = "the user's %s (local personal-data file)" % {
            'email': 'e-mail address', 'phone': 'phone number', 'name': 'name'}.get(kind, 'data')
        if kind == 'email' or (kind == 'text' and EMAIL.fullmatch(value)):
            found += _email_patterns(value, label)
        elif kind == 'phone':
            digits = re.sub(r'\D', '', value)
            if len(digits) >= 7:
                # the last eight digits, so +32 470 … and 0470/… both match; whatever precedes
                tail = digits[-8:]
                found.append((label, re.compile(r'[\s./()-]*'.join(tail) + r'(?!\d)'), False))
        elif kind == 'name':
            found += _name_patterns(value, label)
        elif len(value) >= 3:
            found.append((label, re.compile(_boundary(re.escape(value)), re.I), False))
    return found


def _email_patterns(address, label):
    local, _, domain = address.partition('@')
    pats = [(label, re.compile(re.escape(local) + '@' + re.escape(domain), re.I), False)]
    if len(local) >= 6 and not NOT_PERSONAL.search(local):
        pats.append((label.replace('e-mail address', 'e-mail name', 1),
                     re.compile(_boundary(re.escape(local)), re.I), False))
    return pats


def _name_patterns(name, label):
    parts = [p for p in re.split(r'\s+', name.strip()) if p]
    pats = []
    if len(parts) >= 2:
        sep = r'[\s+._-]+'
        pats.append((label, re.compile(_boundary(sep.join(map(re.escape, parts))), re.I), False))
    if len(parts) >= 2 and len(parts[-1]) >= 4:
        # the surname alone identifies the user; the first name alone is routine ("X's ruling")
        pats.append((label.replace('name', 'surname', 1),
                     re.compile(_boundary(re.escape(parts[-1])), re.I), False))
    return pats


# --- which Bash commands reach the network -------------------------------------------------

def segments(text, depth=0):
    """[(programs, text)] for every part of a shell command that reaches the network: a simple
    command with its arguments, or a here-document body with the programs that read it."""
    if depth > 8:
        return []
    text, bodies = gg.strip_heredocs(text.replace('\\\n', ' '))
    found = []
    for line, body in bodies:
        readers = {gg.base(w) for w in re.findall(r'[\w./-]+', line)}
        if readers & gg.SHELLS:
            found += segments(body, depth + 1)
        elif readers & gg.INTERPRETERS and NET_CODE.search(body):
            found.append(({'interpreter'}, body))
        else:
            programs = set().union(*[p for p, _ in segments(line, depth + 1)])
            if programs:
                found.append((programs, body))
    for inner in gg.substitutions(text):
        found += segments(inner, depth + 1)
    try:
        commands = list(piped_commands(text))
    except ValueError:
        words = set(re.findall(r'[\w.-]+', text))
        programs = (words & NET_PROGRAMS) | ({'git'} if 'git' in words and words & GIT_NET
                                             else set())
        return found + ([(programs, text)] if programs else [])
    for tokens, piped in commands:
        programs = command_programs(tokens, depth)
        if programs:
            found.append((programs, shlex.join(tokens)))
            if piped and (programs & STDIN_PROGRAMS or any(
                    t in ('-', '@-') or t.endswith(('=-', '=@-')) for t in tokens)):
                found.append((programs, text))  # `echo … | curl -d @-`: the pipe is sent
        if gg.base(tokens[0]) in gg.SHELLS and all(t.startswith('-') for t in tokens[1:]):
            # a shell reading its commands from a pipe: `echo curl … | bash`
            programs = set(re.findall(r'[\w.-]+', text)) & NET_PROGRAMS
            if programs:
                found.append((programs, text))
    return found


def piped_commands(text):
    """(tokens, piped) per simple command, as gg.split_commands, with whether a pipe feeds it."""
    lex = shlex.shlex(text, posix=True, punctuation_chars=';&|(){}\n')
    lex.whitespace = ' \t\r'
    lex.whitespace_split = True
    lex.commenters = ''
    current, piped, sep = [], False, ''
    for tok in lex:
        if tok and set(tok) <= gg.SEPARATORS:
            if current:
                yield current, piped
            current, sep = [], tok
        else:
            if not current:
                piped = sep in ('|', '|&')
            current.append(tok)
    if current:
        yield current, piped


def net_programs(text, depth=0):
    """The network programs a shell command runs, as a set of names."""
    return set().union(*[p for p, _ in segments(text, depth)])


def command_programs(tokens, depth):
    while tokens and (gg.ASSIGN.fullmatch(tokens[0]) or gg.base(tokens[0]) in gg.KEYWORDS):
        tokens = tokens[1:]
    if not tokens:
        return set()
    name, args = gg.base(tokens[0]), tokens[1:]
    if name in NET_PROGRAMS:
        return {name}
    if name == 'git':
        i = 0
        while i < len(args) and args[i].startswith('-'):
            i += 2 if args[i] in gg.GIT_VALUE_OPTS else 1
        return {'git'} if i < len(args) and args[i] in GIT_NET else set()
    if name in PUBLISHERS:
        return {name} if PUBLISH_WORDS & set(args) else set()
    if name in ('open', 'xdg-open'):
        return {name} if any(URL_ARG.match(a) for a in args) else set()
    if name in gg.SHELLS:
        for j, tok in enumerate(args):
            if re.fullmatch(r'-[a-z]*c[a-z]*', tok) and j + 1 < len(args):
                return net_programs(args[j + 1], depth + 1)
            if tok.startswith('<<<'):
                return net_programs(tok[3:] or ' '.join(args[j + 1:j + 2]), depth + 1)
        return set()
    if name in gg.INTERPRETERS:
        for j, tok in enumerate(args):
            if tok in ('-c', '-e') and j + 1 < len(args) and NET_CODE.search(args[j + 1]):
                return {name}
        return set()
    if name == 'eval':
        return net_programs(' '.join(args), depth + 1)
    if name in gg.WRAPPERS:
        runs = NET_PROGRAMS | PUBLISHERS | gg.SHELLS | gg.INTERPRETERS | gg.WRAPPERS | {
            'git', 'eval', 'open'}
        for j, tok in enumerate(args):
            if gg.base(tok) in runs:
                return command_programs(args[j:], depth + 1)
    return set()


def handed_files(command, cwd):
    """Contents of the files an outbound command hands over (`--body-file x`, `@x`, `-T x`)."""
    try:
        tokens = [t for c in gg.split_commands(gg.strip_heredocs(command)[0]) for t in c]
    except ValueError:
        return []
    paths = []
    for i, tok in enumerate(tokens):
        if tok in FILE_FLAGS and i + 1 < len(tokens) and not (tok == '-F' and '=' in tokens[i + 1]):
            paths.append(tokens[i + 1])  # `gh api -F key=value` is a field, not a file
        if tok == '<' and i + 1 < len(tokens):
            paths.append(tokens[i + 1])
        elif tok.startswith('<') and not tok.startswith('<<'):
            paths.append(tok[1:])
        if tok.startswith('@'):
            paths.append(tok[1:])
        elif '=@' in tok:
            paths.append(tok.split('=@', 1)[1].split(';', 1)[0])
        elif tok.startswith('--body-file=') or tok.startswith('--input='):
            paths.append(tok.split('=', 1)[1])
    texts = []
    for p in paths:
        if not p or p == '-':
            continue
        p = os.path.join(cwd or '.', os.path.expanduser(p))
        try:
            if os.path.isfile(p) and os.path.getsize(p) <= MAX_FILE:
                texts.append(open(p, encoding='utf-8', errors='replace').read())
        except OSError:
            pass
    return texts


# --- the decision --------------------------------------------------------------------------

def strings(value, skip=('mcp_server',)):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            if k not in skip:
                yield from strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v)


def outbound(tool, tool_input, cwd):
    """(what leaves, [(programs, text)]) or None when the call stays on the machine. programs
    is the set of network programs that send the text; empty for a non-shell tool."""
    if not isinstance(tool_input, dict):
        return None
    if tool == 'Bash' or tool.endswith('__run_in_terminal'):
        command = tool_input.get('command')
        if isinstance(command, list):
            command = ' '.join(shlex.quote(str(c)) for c in command)
        if not isinstance(command, str):
            return None
        segs = segments(command)
        if not segs:
            return None
        segs += [(p, f) for p, t in segs for f in handed_files(t, cwd)]
        return 'this %s command' % '/'.join(sorted(set().union(*[p for p, _ in segs]))), segs
    if tool in WEB_TOOLS:
        return 'this %s' % tool, [(set(), str(tool_input.get(k) or '')) for k in WEB_TOOLS[tool]]
    if tool == 'Artifact':
        if (tool_input.get('action') or 'publish') != 'publish':
            return None
        texts = [str(tool_input.get(k) or '') for k in ('title', 'description', 'label')]
        sources = [tool_input.get('file_path')] + list(tool_input.get('file_paths') or [])
        files = tool_input.get('files')
        if isinstance(files, dict):
            sources += [v if isinstance(v, str) else (v or {}).get('from')
                        for v in files.values()]
        elif isinstance(files, list):
            sources += [(f or {}).get('path') for f in files]
        for src in sources:
            if isinstance(src, str):
                p = os.path.join(cwd or '.', os.path.expanduser(src))
                try:
                    if os.path.getsize(p) <= MAX_FILE:
                        texts.append(open(p, encoding='utf-8', errors='replace').read())
                except OSError:
                    pass
        return 'this Artifact publish', [(set(), t) for t in texts]
    if tool in ARTIFACT_TOOLS or tool in CODEX_WEB or (tool.startswith('mcp__') and (
            tool.startswith(CLOUD_CCD) or not tool.startswith(local_mcp(cwd)))):
        programs = {'github-connector'} if tool.startswith(GITHUB_MCP) else set()
        return 'this %s call' % tool, [(programs, t) for t in strings(tool_input)]
    return None


def home_routine(text):
    """Remove the forms in which the account name is only part of a path."""
    home = os.path.expanduser('~')
    account = os.path.basename(home)
    if len(account) < 3:
        return text
    text = text.replace(home, '~')
    return re.sub(r'(/Users/|/home/|-Users-|~)' + re.escape(account) + r'(?![A-Za-z0-9])', r'\1~',
                  text, flags=re.I)


def is_github(host):
    return any(host == g or host.endswith('.' + g) for g in GITHUB_HOSTS)


def only_github(programs, text):
    """True when this text reaches GitHub alone: through git or gh, or by URLs all GitHub's."""
    if programs:
        if programs <= GITHUB_PROGRAMS:
            return True
        if programs - HTTP_CLIENTS:
            return False
    hosts = [(urlsplit(u).hostname or '').lower() for u in URL.findall(text)]
    return bool(hosts) and all(is_github(h) for h in hosts)


GIT_EXEMPT = {'push', 'fetch', 'pull', 'clone', 'ls-remote'}
SCP_LIKE = re.compile(r'^(?:[^@/\s]+@)?([^:/\s]+):(?!//)')


def remotes(where):
    try:
        r = subprocess.run(['git', '-C', where or '.', 'remote'], capture_output=True, text=True,
                           timeout=4, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return set()
    return set(r.stdout.split()) if r.returncode == 0 else set()


def git_to_known_remote(text, cwd):
    """True when this git command talks only to a remote configured in the repository, a local
    path or GitHub: then the user's configured identity on it is outside the rule. Any other
    host, and git commands that mail or publish (send-email, request-pull, archive --remote),
    are judged like every other outbound command."""
    try:
        tokens = shlex.split(text)
    except ValueError:
        return False
    at = next((i for i, t in enumerate(tokens) if gg.base(t) == 'git'), None)
    if at is None:
        return False
    args, where, i = tokens[at + 1:], cwd, 0
    while i < len(args) and args[i].startswith('-'):
        if args[i] == '-C' and i + 1 < len(args):
            where = os.path.join(where or '.', os.path.expanduser(args[i + 1]))
        i += 2 if args[i] in gg.GIT_VALUE_OPTS else 1
    if i >= len(args) or args[i] not in GIT_EXEMPT:
        return False
    sub = args[i]
    words = [a for a in args[i + 1:] if not a.startswith('-')]
    if not words:
        return sub != 'clone'  # the configured default remote
    target = words[0]
    if '://' in target:
        return is_github((urlsplit(target).hostname or '').lower()) or target.startswith('file://')
    scp = SCP_LIKE.match(target)
    if scp and not os.path.exists(os.path.join(where or '.', target)):
        return is_github(scp.group(1).lower())
    if target.startswith(('/', '.', '~')) or os.path.isdir(os.path.join(where or '.', target)):
        return True  # a local path: nothing leaves the machine
    return sub != 'clone' and target in remotes(where)


def personal_address(address):
    """False for placeholder, no-reply and git-host addresses, an AI agent's public co-author
    address (AGENT_ADDRESSES), and for file names that look like one (an image name with `@2x`)."""
    local, _, domain = address.partition('@')
    return not (NOT_PERSONAL.search(local) or NOT_PERSONAL.search(domain) or
                address.strip().lower() in AGENT_ADDRESSES or
                domain.rsplit('.', 1)[-1].lower() in FILE_TLDS)


def mask(address):
    local, _, domain = address.partition('@')
    return '%s…@….%s' % (local[:1], domain.rsplit('.', 1)[-1])


def judge(event):
    """(what leaves, what it carries) when the user must confirm the call, or None."""
    cwd = event.get('cwd') or ''
    tool = event.get('tool_name') or ''
    found = outbound(tool, event.get('tool_input'), cwd)
    if not found or exempt_session(cwd):
        return None
    what, segs = found
    hits = []
    texts = []
    exempt = []
    ids = identifiers()
    allowed = allowed_addresses(cwd)
    for programs, text in segs:
        if not text:
            continue
        text = home_routine(text)
        decoded = unquote(text) if '%' in text else text  # a URL sends `%40` for `@`
        decoded = without_allowed(decoded, allowed)  # approved for publication (#138)
        texts.append(decoded)
        if programs and programs <= {'git'} and git_to_known_remote(text, cwd):
            exempt.append(decoded)
            continue  # the configured identity on commits and pushes is outside the rule
        github = only_github(programs, text)
        for label, pattern, is_login in ids:
            if not (is_login and github) and label not in hits and pattern.search(decoded):
                hits.append(label)
    own = [pattern for label, pattern, _ in ids if 'e-mail address' in label]
    others = []
    if not hits:
        for t in texts:
            for address in emails(t):
                if t in exempt and any(p.fullmatch(address) for p in own):
                    continue  # the user's own address in a git command: the configured identity
                if not personal_address(address):
                    continue
                if mask(address) not in others:
                    others.append(mask(address))
    hits = [h for h in hits if h.replace('e-mail name', 'e-mail address', 1) not in hits
            or 'e-mail name' not in h]
    if not hits and not others:
        return None
    parts = hits + ['an e-mail address (%s): someone\'s personal data' % ', '.join(others[:3])
                    if others else '']
    return what, '; '.join(p for p in parts if p)


def claude_reason(what, carried):
    return ('Personal-data check (agentic-github-flow rules, §Git): %s would send %s off the '
            'machine. Approve only if you confirm sending it.' % (what, carried))


def codex_reason(what, carried, shell):
    then = ('give them the exact command to run in their own terminal' if shell else
            'tell them exactly what to send where, so that they can do it themselves')
    return ('Blocked by the personal-data check (agentic-github-flow rules, §Git): %s would send '
            '%s off the machine. Do not retry it in another form or split it up. Tell the user in '
            'the conversation which data would go to which recipient and ask their explicit '
            'confirmation; if they confirm, %s. Codex cannot let this call through on an '
            'approval: no flag, variable, file or escalation unlocks it.' % (what, carried, then))


# --- the push check: what a `git push` sends (templates/pre-push) ---------------------------
# The same reading of a diff as the security plugin's scan_secrets.py (scan_diff, DIFF_*): the
# two plugins are installed apart, so each holds its own copy; tests/pre_push_checks.py runs
# both on the same pushes.

# --- binary files in a push (#55). Written from plugins/security/scripts/scan_secrets.py by
# tools/sync_copies.py (FIRST_FEW_BYTES through binary_blobs); edit it there.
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

PUSH_DIFF = ['-c', 'core.quotePath=false', '-c', 'diff.noprefix=false', '-c',
             'diff.mnemonicPrefix=false', '-c', 'diff.relative=false', '-c', 'log.showRoot=true',
             # a signature's lines would hide the `@@commit` header (#288)
             'log', '--no-show-signature', '--no-walk=unsorted', '--stdin', '--cc',
             '--no-renames', '--no-color', '-U0',
             '--no-ext-diff', '--text', '--no-textconv', '--full-index', '--format=@@commit %H']
OBJECT_ID = re.compile(r'[0-9a-f]{40}(?:[0-9a-f]{24})?')
OTHERS_LABEL = "an e-mail address (someone's personal data)"
HEADER_LABEL = "someone's e-mail address as author or committer (or tagger)"


def _git(repo, args, stdin=''):
    """git's output decoded without newline translation, so a lone carriage return stays inside
    its line."""
    r = subprocess.run(['git', '-C', repo] + args, input=stdin.encode('utf-8'), capture_output=True)
    if r.returncode != 0:
        raise RuntimeError('git: %s' % r.stderr.decode('utf-8', 'replace').strip()[:200])
    return r.stdout.decode('utf-8', 'replace')


def added_lines(diff, skip=frozenset()):
    """(commit, path, line number, text) for each line a `git log --cc` diff adds; a merge's line
    only when it is new against every parent (one prefix column per parent); none of a file
    whose new blob (its `index` header) is in `skip`. Each file's name comes first, as
    (commit, path, 0, None)."""
    commit, path, line_no, header, width, blob = '', '', 0, False, 1, ''
    for raw in diff.split('\n'):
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
                name = raw[4:].strip()
                if name.startswith('"') and name.endswith('"'):
                    name = name[1:-1]  # a C-quoted name: shown as git quotes it
                path = name[2:] if name.startswith('b/') else name
                if path != '/dev/null':
                    yield commit, path, 0, None
        elif path and path != '/dev/null' and raw[:1] in ('+', '-', ' '):
            prefix = raw[:width]
            if '-' in prefix:
                continue
            line_no += 1
            if prefix == '+' * width and blob not in skip:
                yield commit, path, line_no, raw[width:]


def outgoing_objects(repo, ids):
    """(commits, tags) among the object ids; RuntimeError for anything else."""
    bad = [i for i in ids if not OBJECT_ID.fullmatch(i)]
    if bad:
        raise RuntimeError('not an object id: %r' % bad[0][:80])
    commits, tags = [], []
    for line in _git(repo, ['cat-file', '--batch-check=%(objectname) %(objecttype)'],
                     ''.join(i + '\n' for i in ids)).splitlines():
        oid, _, kind = line.partition(' ')
        if kind not in ('commit', 'tag'):
            raise RuntimeError('%s is a %s, not a commit or tag' % (oid[:12], kind or 'unknown object'))
        (commits if kind == 'commit' else tags).append(oid)
    return commits, tags


def remote_host(url):
    if '://' in url:
        return (urlsplit(url).hostname or '').lower()
    scp = SCP_LIKE.match(url)
    return scp.group(1).lower() if scp and not os.path.exists(url) else ''


def push_labels(line, mine, github, own, allowed=frozenset()):
    """What personal data one line of a push carries, as labels; never the value. The addresses
    in `allowed` (allow-addresses) are taken out first."""
    text = home_routine(line.replace('\0', '') if '\0' in line else line)  # UTF-16 text
    decoded = without_allowed(unquote(text) if '%' in text else text, allowed)
    labels = [label for label, pattern, is_login in mine
              if not (is_login and github) and pattern.search(decoded)]
    labels = [h for h in labels if 'e-mail name' not in h
              or h.replace('e-mail name', 'e-mail address', 1) not in labels]
    if any(personal_address(a) and not any(p.fullmatch(a) for p in own) for a in emails(decoded)):
        labels.append(OTHERS_LABEL)
    return labels


def without(text, identity):
    """The text without the given names and addresses: a commit's own author and committer
    (or a tag's tagger), which the push sends in the object's header anyway."""
    for value in identity:
        if value and value.strip():
            text = re.sub(_boundary(re.escape(value.strip())), ' ', text, flags=re.I)
    return text


def push_findings(repo, ids, url):
    """[(label, where, object)] for the personal data in what a push sends: the lines its
    commits add (not a binary file's, skipped_binary), their messages and the messages of its
    annotated tags."""
    commits, tags = outgoing_objects(repo, ids)
    mine = identifiers()
    own = [pattern for label, pattern, _ in mine if 'e-mail address' in label]
    configured = {a.strip().lower() for a in _run(['git', '-C', repo, 'config', '--get-all',
                                                   'user.email']).splitlines() if a.strip()}
    github = is_github(remote_host(url))
    allowed = allowed_addresses(repo)
    found = []

    def judge_line(line, where, oid):
        for label in push_labels(line, mine, github, own, allowed):
            if (label, where, oid) not in found:
                found.append((label, where, oid))

    def judge_header(addresses, oid):
        """Someone else's address as author, committer or tagger; the user's configured ones
        (global or this repository's) are the identity the rule leaves out, and the listed
        allow-addresses pass."""
        for a in addresses:
            if a and personal_address(a) and a.strip().lower() not in configured | allowed and \
                    not any(p.fullmatch(a.strip()) for p in own):
                finding = (HEADER_LABEL, '(header)', oid)
                if finding not in found:
                    found.append(finding)

    if commits:
        stdin = ''.join(c + '\n' for c in commits)
        shown = {}
        # every file name, also of an empty file (its diff has no `+++` header); an address in
        # it is reported, never printed. `<address>.md` reads as a file name to emails(), so
        # each part is judged without its extension too.
        names, commit = _git(repo, PUSH_DIFF[:-1] + ['--name-only', '-z', PUSH_DIFF[-1]],
                             stdin), ''
        for field in names.split('\0'):
            field = field[1:] if field.startswith('\n') else field
            if field.startswith('@@commit '):
                commit = field.split()[1][:12]
            elif field and commit:
                parts = ' '.join([field] + [os.path.splitext(p)[0] for p in field.split('/')])
                if push_labels(parts, mine, github, own, allowed):
                    shown[(commit, field)] = '(a file name)'
                    judge_line(parts, '(a file name)', commit)
        diff = _git(repo, PUSH_DIFF, stdin)
        skip = binary_blobs(repo, NEW_BLOB.findall(diff))
        for commit, path, n, line in added_lines(diff, skip):
            if line is not None:
                judge_line(line, '%s:%d' % (shown.get((commit, path), path), n), commit)
        messages = _git(repo, ['-c', 'i18n.logOutputEncoding=UTF-8', 'log', '--no-walk=unsorted',
                               '--stdin', '--format=%x00%H%x01%an%x01%ae%x01%cn%x01%ce%n%B'],
                        stdin)
        for chunk in messages.split('\0')[1:]:
            head, _, body = chunk.partition('\n')
            sha, *identity = head.split('\x01')
            judge_header(identity[1::2], sha[:12])
            for n, line in enumerate(without(body, identity).splitlines(), 1):
                judge_line(line, '(commit message):%d' % n, sha[:12])
    for tag in tags:
        for _ in range(16):  # a chain of annotated tags
            header, _, message = _git(repo, ['cat-file', 'tag', tag]).partition('\n\n')
            fields = dict(l.split(' ', 1) for l in header.splitlines() if ' ' in l)
            tagger = re.match(r'(.*?)\s*<([^>]*)>', fields.get('tagger', ''))
            if tagger:
                judge_header([tagger.group(2)], tag[:12])
            for n, line in enumerate(without(message, tagger.groups() if tagger else ())
                                     .splitlines(), 1):
                judge_line(line, '(tag message):%d' % n, tag[:12])
            if fields.get('type') != 'tag' or not OBJECT_ID.fullmatch(fields.get('object', '')):
                break
            tag = fields['object']
    return found


def push_main(args):
    """`--commits <remote URL>`: the push check. Object ids on stdin, run in the repository.
    Exit 0 nothing found (or the repository lies in an `exempt-dirs` folder), 1 found (each
    finding printed as `personal-data<TAB>what<TAB>where<TAB>object`), 2 usage or git error.
    Unlike the hook mode it fails closed: what cannot be read does not go out."""
    if len(args) != 1:
        sys.stderr.write('usage: pre_tool_personal_data.py --commits <remote URL> < object ids\n')
        return 2
    try:
        bare = _git('.', ['rev-parse', '--is-bare-repository']).strip() == 'true'
        repo = os.getcwd() if bare else _git('.', ['rev-parse', '--show-toplevel']).strip()
        if exempt_session(os.path.normpath(repo)):
            return 0
        ids = [line.strip() for line in sys.stdin.read().splitlines() if line.strip()]
        found = push_findings(repo, ids, args[0])
    except Exception as exc:  # fail closed: the push is refused
        sys.stderr.write('pre_tool_personal_data: %s\n' % (exc,))
        return 2
    for label, where, oid in found:
        print('personal-data\t%s\t%s\t%s' % (label, where, oid))
    return 1 if found else 0



def main(argv):
    if argv[:1] == ['--commits']:
        return push_main(argv[1:])
    codex = argv == ['--codex']
    if argv and not codex:
        sys.stderr.write('usage: pre_tool_personal_data.py [--codex] < PreToolUse JSON\n')
        return 0  # a wiring mistake must not stop all work either
    try:
        event = json.load(sys.stdin)
        if not isinstance(event, dict):
            return 0
    except ValueError:
        return 0
    try:
        found = judge(event)
    except Exception:
        # Deliberate, as in the git guard: a guard that fails on an input it cannot read must
        # not stop all work. The written rule still binds.
        return 0
    if not found:
        return 0
    if codex:
        tool = event.get('tool_name') or ''
        shell = tool == 'Bash' or tool.endswith('__run_in_terminal')
        decision, reason = 'deny', codex_reason(*found, shell)
    else:
        decision, reason = 'ask', claude_reason(*found)
    json.dump({'hookSpecificOutput': {'hookEventName': 'PreToolUse',
                                      'permissionDecision': decision,
                                      'permissionDecisionReason': reason}}, sys.stdout)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
