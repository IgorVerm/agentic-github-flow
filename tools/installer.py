#!/usr/bin/env python3
"""The agentic-github-flow installer: always-loaded rules, plugins, optional guards and overlays.

Run it through install.sh (macOS, Linux) or install.ps1 (Windows): they find Python, make sure
the clone exists in ~/.agentic-github-flow and start this file from it.

Usage:
  installer.py [--with security,web-deploy,issue-chats] [--guards [sandbox,gcloud]]
               [--overlay <git-url-or-path>]...
               [--no-claude] [--no-codex] [--codex] [--claude-bin <path>] [--codex-bin <path>]
  installer.py --update      pull the clone, then repeat the recorded install
  installer.py --uninstall   undo what the record says this installer added

What it does, per client (Claude Code, Codex):
- Clients: Claude Code counts when its command or its folder is found. Codex counts only when
  the `codex` command is found (or --codex-bin names it), or when --codex asks for it; a bare
  ~/.codex folder is skipped with a note, so a Claude-only machine gets nothing of Codex (#98).
  --codex is recorded, so --update repeats it.
- Rules: one marked block in ~/.claude/CLAUDE.md that imports rules/core.md and each overlay's
  AGENTS.md, and one in ~/.codex/AGENTS.md with core.md, rules/codex.md (Codex's side of the
  shared skills, in the Codex block only) and the overlays inlined (Codex does not follow
  imports there: measured with `codex debug prompt-input`, codex-cli 0.164). Lines outside the
  block are never touched. A symlinked file is refused, before anything changes.
- Plugins: registers this clone as the `agentic-github-flow` marketplace and installs the core
  plugin, plus those named with --with (web-deploy brings security; issue-chats builds on core,
  which is always installed, and brings a Claude Code hook that guards archiving a chat). With
  issue-chats and Codex in the plan, the codex plugin (the Codex worker and the Codex adapter)
  goes into both clients; an install or --update without Codex in the plan removes it again.
- Guards (--guards): the guards plugin (Claude hooks), the ask and deny lists merged into
  ~/.claude/settings.json (a backup is kept), the Codex execpolicy rules (git safety and delete
  prompts) copied into ~/.codex/rules/, and the git guard and the personal-data guard (`--codex`:
  it denies, because a Codex hook cannot ask) added to ~/.codex/hooks.json beside the user's own
  entries; --update replaces and --uninstall removes only the recorded entries. A rule this
  installer added that the policy has since dropped is removed by the next install or --update,
  once the guards plugin itself was updated (it stays while that update or the marketplace's
  fails, or without a `claude` to run it); the user's own git rules whose `*` reaches into a commit message are named, not changed
  (#33). The rules
  are copies, never links, because Codex skips a symlinked .rules file without a warning;
  --update refreshes a copy and --uninstall removes it only while it is unchanged since the
  installer wrote it (a link recorded by 0.1, or a copy holding the rules 0.1 shipped, counts
  as unchanged and is replaced). An
  edited copy is left, with a note, and recorded in .state/codex-rules-left.json so that a
  later --guards keeps it instead of refusing it. Copies under an earlier CODEX_HOME are
  removed by the next install or --update while unchanged.
- The sandbox-network guard (--guards sandbox, opt-in, Claude Code only): the guards above plus
  one PreToolUse entry in ~/.claude/settings.json that runs
  plugins/guards/scripts/pre_tool_sandbox_network.py from this clone (its header owns what it
  does), and one SessionStart and one SubagentStart entry that run start_sandbox_network.py
  beside it (#135). They are not in the guards plugin's hooks.json, so only this flag turns them
  on; --update adds or replaces and --uninstall removes only the recorded entries.
- The Google Cloud guard (--guards gcloud, opt-in, both clients; #89): the guards above plus the
  `gcloud` lists of claude-permissions.json merged like the others (ask before gcloud, gsutil,
  bq and cloud-sql-proxy; deny reading and editing the gcloud configuration folder) and
  policy/gcloud.rules copied into ~/.codex/rules/ like the other rules (prompt for the same
  programs). Kept by a rerun and --update, removed by --uninstall like the rest. Without
  "sandbox.enabled" the folder deny covers only Claude's own file tools: the installer notes it.
- Versioned paths (Claude Code, read-only): each install and --update names every permission
  rule and sandbox exclusion in ~/.claude/settings.json that points into the plugin cache, whose
  folder names the version, and gives the same entry with this clone's path, which stays the
  same across versions; and each that names a script at a path it moved from (the Codex worker
  left the issue-chats plugin for the codex plugin, #98), with the new path. It changes none.
- Overlays (--overlay): a folder with an AGENTS.md, or a git URL cloned into overlays/ here
  (a second URL with the same name gets a suffix); their text follows the core rules in both
  blocks.
A client that does not count is skipped, and the installer says so.
Everything it adds is recorded in .state/install.json in the clone, so --update repeats it and
--uninstall removes exactly that; a file that became a symlink since is skipped, with a note. Nothing is sent anywhere except the git and plugin fetches.
Exit: 0 done; 1 a step failed (the rest ran); 2 usage; 3 refused before any change.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys

CLONE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARKET = 'agentic-github-flow'
PLUGINS = {'core': 'agentic-github-flow-core', 'security': 'agentic-github-flow-security',
           'web-deploy': 'agentic-github-flow-web-deploy',
           'issue-chats': 'agentic-github-flow-issue-chats', 'guards': 'agentic-github-flow-guards',
           'codex': 'agentic-github-flow-codex'}
NEEDS = {'web-deploy': ['security']}
INSTALLER_ONLY = ('guards', 'codex')  # chosen by --guards and the plan, never by --with
# Scripts that moved between plugins: an allow rule naming the old path stops matching (#98).
MOVED = (('plugins/issue-chats/scripts/codex_', 'plugins/codex/scripts/codex_'),)
GUARD_EXTRAS = ('sandbox', 'gcloud')  # opt-in guards named after --guards
# A Claude Code git rule whose `*` can reach into a commit message, so it stops correct commits
# (#33): the git guard's --claude mode judges these spellings. tests/claude_permissions.py keeps
# the policy free of them.
REACHES_COMMIT = re.compile(r'Bash\(git (-C \*|-c \*|\*|commit \*) |Bash\(git commit --all\*\)$')
BEGIN = '<!-- >>> agentic-github-flow >>> -->'
END = '<!-- <<< agentic-github-flow <<< -->'
NOTE = ('<!-- Managed by the agentic-github-flow installer: edit outside these markers; '
        'remove with --uninstall. -->')
CODEX_LIMIT = 32 * 1024
WINDOWS = os.name == 'nt'


class Refused(Exception):
    """A check before any change failed; nothing was written."""


# ---- paths and state --------------------------------------------------------------------------

def home():
    return os.path.expanduser('~')


def claude_dir():
    return os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(home(), '.claude')


def codex_dir():
    return os.environ.get('CODEX_HOME') or os.path.join(home(), '.codex')


def state_path():
    return os.path.join(CLONE, '.state', 'install.json')


def load_state():
    try:
        with open(state_path(), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(state):
    os.makedirs(os.path.dirname(state_path()), exist_ok=True)
    with open(state_path(), 'w', encoding='utf-8') as f:
        json.dump(state, f, indent=2, sort_keys=True)
        f.write('\n')


def read_text(path):
    """The file's text with its line endings as they are, or None when it does not exist."""
    try:
        with open(path, encoding='utf-8', newline='') as f:
            return f.read()
    except FileNotFoundError:
        return None


def write_text(path, text):
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(text)


def say(status, message):
    print('%-5s %s' % (status, message), flush=True)


# ---- the rules blocks -------------------------------------------------------------------------

def import_path(path):
    """A path as a Claude `@` import: `~/` under the home folder, forward slashes, spaces escaped."""
    path = os.path.abspath(path)
    h = home()
    if path == h or path.startswith(h + os.sep):
        path = '~' + path[len(h):]
    return path.replace('\\', '/').replace(' ', '\\ ')


def claude_block(overlays):
    lines = [BEGIN, NOTE, '@' + import_path(os.path.join(CLONE, 'rules', 'core.md'))]
    lines += ['@' + import_path(os.path.join(o['path'], 'AGENTS.md')) for o in overlays]
    return '\n'.join(lines + [END]) + '\n'


def codex_block(overlays):
    parts = [read_text(os.path.join(CLONE, 'rules', name)).strip('\n')
             for name in ('core.md', 'codex.md')]
    for o in overlays:
        parts.append(read_text(os.path.join(o['path'], 'AGENTS.md')).strip('\n'))
    return '\n'.join([BEGIN, NOTE, '\n\n'.join(parts), END]) + '\n'


def find_block(text):
    """(start, end) of the block's lines in text, or None."""
    begin = text.find(BEGIN)
    if begin < 0:
        return None
    finish = text.find(END, begin)
    if finish < 0:
        raise Refused('a block start marker without its end marker; fix the file by hand')
    start = text.rfind('\n', 0, begin) + 1
    end = text.find('\n', finish)
    return start, (len(text) if end < 0 else end + 1)


def put_block(path, block, record):
    """Insert or replace the block. record holds how the file looked before the first install."""
    text = read_text(path)
    if text is None:
        record.setdefault('created', True)
        record.setdefault('added_newline', False)
        write_text(path, block)
        return
    found = find_block(text)
    if found:
        record.setdefault('created', False)
        record.setdefault('added_newline', False)
        write_text(path, text[:found[0]] + block + text[found[1]:])
        return
    record['created'] = False
    record['added_newline'] = bool(text) and not text.endswith('\n')
    write_text(path, text + ('\n' if record['added_newline'] else '') + block)


def drop_block(path, record):
    """Remove the block, restoring the file's bytes from before the install."""
    text = read_text(path)
    if text is None:
        return False
    found = find_block(text)
    if not found:
        return False
    start, end = found
    rest = text[:start] + text[end:]
    if record.get('added_newline') and end == len(text) and rest.endswith('\n'):
        rest = rest[:-1]
    if record.get('created') and rest == '':
        os.remove(path)
    else:
        write_text(path, rest)
    return True


# ---- running the clients ----------------------------------------------------------------------

def run(command, cwd=None):
    """(ok, output) of a client command; output is the last lines of stdout and stderr."""
    try:
        result = subprocess.run(command, capture_output=True, text=True, cwd=cwd or home(),
                                timeout=600, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as error:
        return False, str(error)
    output = (result.stdout + '\n' + result.stderr).strip().splitlines()
    return result.returncode == 0, ' / '.join(output[-3:])


def find_client(name, override):
    if override:
        return override if os.path.exists(override) else None
    return shutil.which(name)


def client_plan(args, state):
    """{client: {'bin': path or None, 'dir': config dir}} for the clients this run sets up."""
    plan = {}
    for name, folder, skip, override in (
            ('claude', claude_dir(), args.no_claude, args.claude_bin or state.get('claude_bin')),
            ('codex', codex_dir(), args.no_codex, args.codex_bin or state.get('codex_bin'))):
        if skip:
            say('skip', '%s: %s' % (name, 'not in the recorded install' if getattr(
                args, 'resume_update', False) else '--no-' + name))
            continue
        binary = find_client(name, override)
        if name == 'codex' and not binary and not args.codex:
            if os.path.isdir(folder):
                say('skip', 'codex: %s exists, but the `codex` command was not found; nothing of '
                            'Codex is installed (--codex sets it up anyway)' % folder)
            else:
                say('skip', 'codex: the `codex` command was not found')
            continue
        if not binary and not os.path.isdir(folder):
            say('skip', '%s: neither the `%s` command nor %s was found' % (name, name, folder))
            continue
        plan[name] = {'bin': binary, 'dir': folder}
    return plan


def marketplace_names(binary):
    """The configured marketplace names; both clients print a list or {"marketplaces": [...]}."""
    try:
        result = subprocess.run([binary, 'plugin', 'marketplace', 'list', '--json'],
                                capture_output=True, text=True, cwd=home(), timeout=120,
                                stdin=subprocess.DEVNULL)
        data = json.loads(result.stdout or '[]')
    except (OSError, subprocess.SubprocessError, ValueError):
        return set()
    items = data if isinstance(data, list) else data.get('marketplaces', [])
    return {m.get('name') for m in items if isinstance(m, dict)}


def install_plugins(client, binary, wanted, state, failures, updating):
    """Register the marketplace and install the wanted plugins for one client."""
    record = state.setdefault('plugins', {}).setdefault(client, [])
    if MARKET not in marketplace_names(binary):
        ok, out = run([binary, 'plugin', 'marketplace', 'add', CLONE])
        if not ok:
            failures.append('%s: marketplace add: %s' % (client, out))
            say('FAIL', '%s: marketplace add: %s' % (client, out))
            return
        state.setdefault('marketplace', {})[client] = True
        say('ok', '%s: marketplace %s added from %s' % (client, MARKET, CLONE))
    elif updating and client == 'claude':
        ok, out = run([binary, 'plugin', 'marketplace', 'update', MARKET])
        say('ok' if ok else 'FAIL', 'claude: marketplace update: %s' % out)
        if not ok:  # the plugins below then stay on their old version
            failures.append('claude: marketplace update: %s' % out)
    for key in wanted:
        plugin = '%s@%s' % (PLUGINS[key], MARKET)
        if client == 'claude':
            command = [binary, 'plugin', 'update' if updating and key in record else 'install',
                       plugin]
        else:
            command = [binary, 'plugin', 'add', plugin]
        ok, out = run(command)
        if ok:
            if key not in record:
                record.append(key)
            say('ok', '%s: %s %s' % (client, command[2], plugin))
        else:
            failures.append('%s: %s: %s' % (client, plugin, out))
            say('FAIL', '%s: %s %s: %s' % (client, command[2], plugin, out))


def drop_unwanted(client, binary, keys, state, failures):
    """Uninstall an installer-chosen plugin (the codex plugin) that this run no longer wants."""
    record = state.get('plugins', {}).get(client, [])
    for key in [k for k in record if k == 'codex' and k not in keys]:
        plugin = '%s@%s' % (PLUGINS[key], MARKET)
        ok, out = run([binary, 'plugin', 'uninstall' if client == 'claude' else 'remove', plugin])
        if ok:
            record.remove(key)
            say('ok', '%s: removed %s: Codex is not in the plan' % (client, plugin))
        else:
            failures.append('%s: remove %s: %s' % (client, plugin, out))
            say('FAIL', '%s: remove %s: %s' % (client, plugin, out))


def remove_plugins(client, binary, state):
    for key in reversed(state.get('plugins', {}).get(client, [])):
        plugin = '%s@%s' % (PLUGINS[key], MARKET)
        command = [binary, 'plugin', 'uninstall' if client == 'claude' else 'remove', plugin]
        ok, out = run(command)
        say('ok' if ok else 'FAIL', '%s: remove %s%s' % (client, plugin, '' if ok else ': ' + out))
    if state.get('marketplace', {}).get(client):
        ok, out = run([binary, 'plugin', 'marketplace', 'remove', MARKET])
        say('ok' if ok else 'FAIL', '%s: marketplace %s removed%s' % (
            client, MARKET, '' if ok else ': ' + out))


# ---- guards -----------------------------------------------------------------------------------

def load_json(path):
    text = read_text(path)
    if text is None or not text.strip():
        return None
    try:
        data = json.loads(text)
    except ValueError as error:
        raise Refused('%s is not valid JSON (%s); fix it by hand first' % (path, error))
    if not isinstance(data, dict):
        raise Refused('%s does not hold a JSON object; fix it by hand first' % path)
    return data


def dump_json(path, data):
    write_text(path, json.dumps(data, indent=2) + '\n')


def backup(path):
    if os.path.exists(path):
        stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
        shutil.copy2(path, '%s.agentic-github-flow-backup-%s' % (path, stamp))


def merge_permissions(state, gcloud=False, keep_dropped=False):
    """keep_dropped: the guards plugin was not updated, so its old hook does not judge yet what a
    rule dropped from the policy asked about or refused; the rule stays until the next update."""
    path = os.path.join(claude_dir(), 'settings.json')
    with open(os.path.join(CLONE, 'plugins', 'guards', 'policy', 'claude-permissions.json'),
              encoding='utf-8') as f:
        policy = json.load(f)
    wanted = {kind: list(policy['permissions'][kind]) for kind in ('ask', 'deny')}
    if gcloud:  # the opt-in Google Cloud guard
        for kind in ('ask', 'deny'):
            wanted[kind] += policy['gcloud'][kind]
    data = load_json(path)
    created = data is None
    data = data if data is not None else {}
    permissions = data.setdefault('permissions', {})
    record = state.setdefault('settings', {'created': created, 'added': {}})
    added_now = dropped_now = 0
    for kind in ('ask', 'deny'):
        current = permissions.setdefault(kind, [])
        shipped = set(policy['permissions'][kind]) | set(policy['gcloud'][kind])
        for rule in list(record['added'].get(kind, [])):
            if rule not in shipped and not keep_dropped:  # added by an earlier version, since dropped from the policy
                record['added'][kind].remove(rule)
                if rule in current:
                    current.remove(rule)
                    dropped_now += 1
        for rule in wanted[kind]:
            if rule not in current:
                current.append(rule)
                record['added'].setdefault(kind, []).append(rule)
                added_now += 1
    if added_now or dropped_now:
        backup(path)
        dump_json(path, data)
    say('ok', 'claude: %d ask and deny rules merged into %s (%d new%s)' % (
        len(wanted['ask']) + len(wanted['deny']), path, added_now,
        ', %d dropped from the policy removed' % dropped_now if dropped_now else ''))
    reaching = [r for kind in ('ask', 'deny') for r in permissions.get(kind, [])
                if isinstance(r, str) and REACHES_COMMIT.match(r)]
    if reaching:  # the user's own: reported, never changed
        say('note', 'claude: %d ask and deny rules in %s have a * that reaches into a commit '
                    'message, so they stop correct commits ("git -C * clean*" stops '
                    '`git -C r commit -m "a clean step"`); the git guard judges these spellings '
                    'now. Remove them yourself, or with python3 %s (a dry run; --apply removes '
                    'them and keeps a backup):' % (
                        len(reaching), path,
                        os.path.join(CLONE, 'tools', 'remove_reaching_rules.py')))
        for rule in reaching:
            print('      %s' % rule)
    sandbox = data.get('sandbox') if isinstance(data.get('sandbox'), dict) else {}
    if gcloud and (WINDOWS or sandbox.get('enabled') is not True):
        say('note', 'claude: the gcloud folder is closed to Bash commands only with the sandbox on '
                    '("sandbox.enabled" true in %s%s); without it the deny covers only Claude\'s '
                    'own file tools' % (path, '; Claude Code has no sandbox on native Windows'
                                        if WINDOWS else ''))


def linked(path, what):
    """True (and says so) when path is a symlink, which the installer never writes through."""
    if os.path.islink(path):
        say('skip', '%s is a symlink (to %s); %s left as they are: remove them by hand'
            % (path, os.readlink(path), what))
        return True
    return False


def unmerge_permissions(state):
    record = state.get('settings')
    path = os.path.join(claude_dir(), 'settings.json')
    if not record or linked(path, 'the merged ask and deny rules'):
        return
    data = load_json(path) or {}
    permissions = data.get('permissions', {})
    removed = 0
    for kind, rules in record.get('added', {}).items():
        current = permissions.get(kind, [])
        for rule in rules:
            if rule in current:
                current.remove(rule)
                removed += 1
        if kind in permissions and not current:
            del permissions[kind]
    if 'permissions' in data and not data['permissions']:
        del data['permissions']
    backup(path)
    if record.get('created') and not data:
        os.remove(path)
    else:
        dump_json(path, data)
    say('ok', 'claude: %d rules removed from %s' % (removed, path))


def guard_command(name='pre_tool_git_guard.py', *args):
    script = os.path.join(CLONE, 'plugins', 'guards', 'scripts', name)
    return ' '.join(['"%s" "%s"' % (sys.executable, script)] + list(args))


def codex_hooks():
    """(state key, ~/.codex/hooks.json entry, what it is) for each Codex guard hook. The delete
    guard stays out: it can only ask, which a Codex hook cannot."""
    return (
        ('codex_hook', {'matcher': 'Bash', 'hooks': [
            {'type': 'command', 'command': guard_command(), 'timeout': 10,
             'statusMessage': 'Checking git command'}]}, 'git guard'),
        ('codex_personal_data_hook', {'matcher': r'^(Bash|webrun|web\.run|mcp__.*)$', 'hooks': [
            {'type': 'command', 'command': guard_command('pre_tool_personal_data.py', '--codex'),
             'timeout': 10, 'statusMessage': 'Checking for personal data'}]},
         'personal-data guard'),
    )


def sandbox_hook_entries():
    """[(event, entry)] in ~/.claude/settings.json of the opt-in sandbox-network guard and its
    start sentence. `|| true`: a missing file or Python must not block every Bash call (Python
    exits 2 for a missing script, which Claude Code reads as a block)."""
    scripts = os.path.join(CLONE, 'plugins', 'guards', 'scripts')

    def hook(name):
        command = 'sh %s %s || true' % (shlex.quote(os.path.join(scripts, 'run-python.sh')),
                                        shlex.quote(os.path.join(scripts, name)))
        return [{'type': 'command', 'command': command, 'timeout': 10}]
    start = hook('start_sandbox_network.py')
    return [('PreToolUse', {'matcher': 'Bash', 'hooks': hook('pre_tool_sandbox_network.py')}),
            # not on resume: the conversation still holds the sentence
            ('SessionStart', {'matcher': 'startup|clear|compact', 'hooks': start}),
            ('SubagentStart', {'hooks': start})]


def hook_list(data, path, event='PreToolUse'):
    """data['hooks'][event], created when missing; Refused when the file holds another shape
    there."""
    hooks = data.setdefault('hooks', {})
    entries = hooks.setdefault(event, []) if isinstance(hooks, dict) else None
    if not isinstance(entries, list):
        raise Refused('%s: "hooks.%s" is not a list; fix it by hand first' % (path, event))
    return entries


def recorded_hooks(record):
    """{event: entry} of an install record; one from before the start sentence holds the
    PreToolUse entry alone, under 'entry'."""
    return record.get('entries') or ({'PreToolUse': record['entry']} if 'entry' in record else {})


def add_sandbox_hook(state):
    path = os.path.join(claude_dir(), 'settings.json')
    data = load_json(path)
    created = data is None
    data = data if data is not None else {}
    record = state.get('claude_sandbox_hook', {})
    before, wanted, changed = recorded_hooks(record), sandbox_hook_entries(), False
    made = list(record.get('made', []))  # the containers the install added
    for event, entry in wanted:
        had = data.get('hooks') if isinstance(data.get('hooks'), dict) else None
        if event not in before:
            made += [key for key, present in (('hooks', 'hooks' in data),
                                              (event, had is not None and event in had))
                     if not present and key not in made]
        entries = hook_list(data, path, event)
        old = before.get(event)
        if old in entries and old != entry:
            entries.remove(old)
            changed = True
        if entry not in entries:
            entries.append(entry)
            changed = True
    state['claude_sandbox_hook'] = {'entries': dict(wanted), 'made': made,
                                    'created': record.get('created', created)}
    if changed:
        backup(path)
        dump_json(path, data)
    say('ok', 'claude: sandbox-network guard %s %s' % ('added to' if changed else 'already in',
                                                         path))
    sandbox = data.get('sandbox') if isinstance(data.get('sandbox'), dict) else {}
    if WINDOWS:
        say('note', 'claude: Claude Code has no sandbox on native Windows, so the guard does '
                    'nothing there (in WSL2 it works as on Linux)')
    elif sandbox.get('enabled') is not True or not sandbox.get('excludedCommands'):
        say('note', 'claude: it does nothing until "sandbox.enabled" is true and '
                    '"sandbox.excludedCommands" lists your network commands in %s' % path)


# A settings entry naming Claude Code's per-version copy of one of these plugins, in any spelling
# of the folder before it: group 1 the plugin's folder name, group 2 the version.
CACHED = re.compile(r'''[^\s"'()]*plugins[/\\]cache[/\\]%s[/\\](%s-[a-z-]+)[/\\]([^/\\\s"'()]+)'''
                    % (MARKET, MARKET))


def plugin_version(key):
    try:
        with open(os.path.join(CLONE, 'plugins', key, '.claude-plugin', 'plugin.json'),
                  encoding='utf-8') as f:
            return json.load(f).get('version')
    except (OSError, ValueError):
        return None


def report_versioned_paths():
    """Read-only: name each permission rule and sandbox exclusion in ~/.claude/settings.json that
    points into the plugin cache, whose folder names the version, so that an update silently
    stops it matching. The clone's path stays the same across versions; the skills load from it
    (measured with Claude Code 2.1.322). Nothing is changed: the user's permissions are theirs."""
    path = os.path.join(claude_dir(), 'settings.json')
    try:
        data = load_json(path) or {}
    except Refused:
        return
    places = []
    permissions = data.get('permissions')
    for kind in ('allow', 'ask', 'deny'):
        if isinstance(permissions, dict) and isinstance(permissions.get(kind), list):
            places.append(('permissions.' + kind, permissions[kind]))
    sandbox = data.get('sandbox')
    if isinstance(sandbox, dict) and isinstance(sandbox.get('excludedCommands'), list):
        places.append(('sandbox.excludedCommands', sandbox['excludedCommands']))
    keys = {name: key for key, name in PLUGINS.items()}
    found = False
    for where, entries in places:
        for entry in entries:
            if not isinstance(entry, str):
                continue
            for old, new in MOVED:
                for sep in ('/', '\\'):
                    if old.replace('/', sep) in entry:
                        say('warn', 'claude: %s in %s names a script that moved, so it no longer '
                                    'matches: %s' % (where, path, entry))
                        print('      The same at the new path: %s'
                              % entry.replace(old.replace('/', sep), new.replace('/', sep)))
                        found = True
            for match in CACHED.finditer(entry):
                name, version = match.group(1), match.group(2)
                if name not in keys:
                    continue
                installed = plugin_version(keys[name])
                clone_form = entry.replace(match.group(0),
                                           os.path.join(CLONE, 'plugins', keys[name]))
                if version != installed:
                    say('warn', 'claude: %s in %s names %s %s, but %s is installed, so it no '
                                'longer matches: %s' % (where, path, name, version, installed,
                                                        entry))
                else:
                    say('note', 'claude: %s in %s names the folder of %s %s, which stops '
                                'matching at its next version: %s' % (where, path, name,
                                                                      version, entry))
                print('      The same in the clone, which keeps its path across versions: %s'
                      % clone_form)
                found = True
    if found:
        print('      The installer changes no permission: replace the entry yourself.')


def remove_sandbox_hook(state):
    record = state.get('claude_sandbox_hook')
    path = os.path.join(claude_dir(), 'settings.json')
    if not record or linked(path, 'the sandbox-network guard entry'):
        return
    data = load_json(path) or {}
    hooks = data.get('hooks')
    made, removed = record.get('made', []), False
    for event, entry in recorded_hooks(record).items():
        entries = hooks.get(event) if isinstance(hooks, dict) else None
        if not isinstance(entries, list) or entry not in entries:
            continue
        entries.remove(entry)
        removed = True
        if not entries and event in made:  # remove only the containers the install added
            del hooks[event]
    if not removed:
        return
    if not hooks and 'hooks' in made:
        del data['hooks']
    backup(path)
    if record.get('created') and not data:
        os.remove(path)
    else:
        dump_json(path, data)
    say('ok', 'claude: sandbox-network guard removed from %s' % path)


CODEX_RULES = (('git-safety.rules', 'agentic-github-flow-git-safety.rules'),
               ('delete-guard.rules', 'agentic-github-flow-delete-guard.rules'))
CODEX_GCLOUD_RULES = (('gcloud.rules', 'agentic-github-flow-gcloud.rules'),)  # --guards gcloud


def file_hash(path):
    try:
        with open(path, 'rb') as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def rules_targets(gcloud=False):
    """[(source, target)] for the Codex rules files, the opt-in Google Cloud rules with gcloud."""
    folder = os.path.join(codex_dir(), 'rules')
    return [(os.path.join(CLONE, 'plugins', 'guards', 'policy', name), os.path.join(folder, copy))
            for name, copy in CODEX_RULES + (CODEX_GCLOUD_RULES if gcloud else ())]


LEGACY = 'legacy'  # a rules file recorded by its path alone (0.1: a link, a copy on Windows)
# sha256 of git-safety.rules as 0.1.0 to 0.1.2 shipped it (d0edd54), with LF and CRLF endings
LEGACY_HASHES = {'629d996685e78035d47a801b7903e6df273d6a62f113b1f8a0e06db22a722903',
                 '735d3d6a1ffb5cb69708e6228d65f0b54cad4ebd7919505f21c167a21cd184ce'}


def left_path():
    """Rules copies an --uninstall left because they were edited, so that a later install
    recognises them instead of refusing them as foreign."""
    return os.path.join(CLONE, '.state', 'codex-rules-left.json')


def rules_record(state):
    """{target: sha256 of the copy this installer wrote, or LEGACY}, with the copies a
    previous --uninstall left behind."""
    record = state.get('codex_rules') or {}
    record = {record: LEGACY} if isinstance(record, str) else dict(record)
    try:
        with open(left_path(), encoding='utf-8') as f:
            for target, digest in json.load(f).items():
                record.setdefault(target, digest)
    except (OSError, ValueError, AttributeError):
        pass
    return record


def own_rules_file(target, source, digest):
    """True when the installer may replace or remove target: its own link from 0.1, a copy
    recorded by 0.1 by its path alone that still holds the rules 0.1 shipped, or a copy
    unchanged since it was written; a copy equal to the current source counts too."""
    if os.path.islink(target):
        return os.path.realpath(target) == os.path.realpath(source)
    current = file_hash(target)
    if digest == LEGACY:
        return current is not None and current in LEGACY_HASHES | {file_hash(source)}
    return current is not None and current in (digest, file_hash(source))


def source_of(target):
    names = {copy: os.path.join(CLONE, 'plugins', 'guards', 'policy', name)
             for name, copy in CODEX_RULES + CODEX_GCLOUD_RULES}
    return names.get(os.path.basename(target), '')


def codex_guards(state):
    # Copies, never links: Codex skips a symlinked .rules file without a warning.
    record, copied = rules_record(state), {}
    targets = rules_targets(state.get('gcloud_guard', False))
    current = [target for _, target in targets]
    for target, digest in record.items():  # copies under an earlier CODEX_HOME
        if target in current or not os.path.lexists(target):
            continue
        if own_rules_file(target, source_of(target), digest):
            os.remove(target)
            say('ok', 'codex: removed %s, a copy outside the current rules folder' % target)
        else:
            copied[target] = digest
            say('skip', 'codex: %s changed since the install; left as it is, and Codex keeps '
                        'loading it while CODEX_HOME points there' % target)
    for source, target in targets:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if os.path.lexists(target) and not own_rules_file(target, source, record.get(target)):
            say('skip', 'codex: %s changed since the install; left as it is (remove or replace '
                        'it by hand to get the current rules)' % target)
            copied[target] = record.get(target)
            continue
        if os.path.lexists(target):
            os.remove(target)
        shutil.copyfile(source, target)
        copied[target] = file_hash(target)
        say('ok', 'codex: execpolicy rules copied to %s' % target)
    state['codex_rules'] = copied
    try:
        os.remove(left_path())  # the record above now holds what an uninstall left
    except FileNotFoundError:
        pass

    path = os.path.join(codex_dir(), 'hooks.json')
    data = load_json(path)
    created = data is None
    data = data if data is not None else {}
    entries = data.setdefault('hooks', {}).setdefault('PreToolUse', [])
    # an install recorded before a hook existed: the file was created then if it was for the first
    created = next((state[key]['created'] for key, _, _ in codex_hooks() if key in state), created)
    added = []
    for key, entry, what in codex_hooks():
        old = state.get(key, {}).get('entry')
        if old in entries and old != entry:
            entries.remove(old)
        if entry not in entries:
            entries.append(entry)
            added.append(what)
        else:
            say('ok', 'codex: %s already in %s' % (what, path))
        state[key] = {'entry': entry, 'created': state.get(key, {}).get('created', created)}
    if added:
        backup(path)
        dump_json(path, data)
        say('ok', 'codex: %s added to %s; trust %s once in Codex with /hooks' % (
            ' and '.join(added), path, 'it' if len(added) == 1 else 'them'))


def remove_codex_guards(state):
    left = {}
    for target, digest in rules_record(state).items():
        if not os.path.lexists(target):
            continue
        if own_rules_file(target, source_of(target), digest):
            os.remove(target)
            say('ok', 'codex: removed %s' % target)
        else:
            left[target] = digest
            say('skip', 'codex: %s changed since the install, so it is left as it is. Codex '
                        'keeps loading it; delete that file to remove it' % target)
    if left:
        os.makedirs(os.path.dirname(left_path()), exist_ok=True)
        with open(left_path(), 'w', encoding='utf-8') as f:
            json.dump(left, f, indent=2, sort_keys=True)
    hooks = [(state[key], what) for key, _, what in codex_hooks() if state.get(key)]
    path = os.path.join(codex_dir(), 'hooks.json')
    if not hooks or linked(path, 'the guard entries'):
        return
    data = load_json(path) or {}
    entries = data.get('hooks', {}).get('PreToolUse', [])
    removed = []
    for hook, what in hooks:
        if hook['entry'] in entries:
            entries.remove(hook['entry'])
            removed.append(what)
    if removed:
        if not entries:
            del data['hooks']['PreToolUse']
        if not data.get('hooks'):
            data.pop('hooks', None)
        backup(path)
        if any(hook.get('created') for hook, _ in hooks) and not data:
            os.remove(path)
        else:
            dump_json(path, data)
        say('ok', 'codex: %s removed from %s' % (' and '.join(removed), path))


# ---- overlays ---------------------------------------------------------------------------------

def resolve_overlays(sources, updating, failures):
    """[{source, path, cloned}] for the overlays, cloning or pulling git URLs."""
    result = []
    for source in sources:
        local = os.path.expanduser(source)
        if os.path.isdir(local):
            entry = {'source': source, 'path': os.path.abspath(local), 'cloned': False}
        else:
            name = re.sub(r'[^A-Za-z0-9._-]', '-', source.rstrip('/').rsplit('/', 1)[-1])
            name = name[:-4] if name.endswith('.git') else name
            dest = os.path.join(CLONE, 'overlays', name or 'overlay')
            if os.path.isdir(dest) and run(['git', '-C', dest, 'remote', 'get-url', 'origin'])[1] \
                    != source:  # another overlay with the same name: keep both apart
                dest += '-' + hashlib.sha1(source.encode('utf-8')).hexdigest()[:8]
            if not os.path.isdir(dest):
                ok, out = run(['git', 'clone', '--quiet', source, dest])
                if not ok:
                    raise Refused('overlay %s: git clone failed: %s' % (source, out))
                say('ok', 'overlay cloned into %s' % dest)
            elif updating:
                ok, out = run(['git', '-C', dest, 'pull', '--ff-only', '--quiet'])
                if not ok:
                    failures.append('overlay %s: pull: %s' % (source, out))
                say('ok' if ok else 'FAIL', 'overlay %s pulled%s' % (dest, '' if ok else ': ' + out))
            entry = {'source': source, 'path': dest, 'cloned': True}
        if not os.path.isfile(os.path.join(entry['path'], 'AGENTS.md')):
            raise Refused('overlay %s has no AGENTS.md at its root' % source)
        result.append(entry)
    return result


# ---- the steps --------------------------------------------------------------------------------

def preflight(plan, guards, state, sandbox=False, gcloud=False):
    """Refuse before any change when a file this run would edit is a symlink or unreadable."""
    if guards and 'codex' in plan:
        record = rules_record(state)
        for _, rules in rules_targets(gcloud):
            if os.path.lexists(rules) and rules not in record:
                raise Refused('%s exists and was not made by this installer; move it away first'
                              % rules)
    files = []
    if 'claude' in plan:
        files.append(os.path.join(claude_dir(), 'CLAUDE.md'))
        if guards:
            files.append(os.path.join(claude_dir(), 'settings.json'))
    if 'codex' in plan:
        files.append(os.path.join(codex_dir(), 'AGENTS.md'))
        if guards:
            files.append(os.path.join(codex_dir(), 'hooks.json'))
    for path in files:
        if os.path.islink(path):
            raise Refused(
                '%s is a symlink (to %s). The installer does not write through a link: that would '
                'change the file it points to. Replace the link with a plain file (for example '
                'by copying its target), or skip this client with --no-claude or --no-codex, and '
                'run the installer again. Nothing was changed.' % (path, os.readlink(path)))
        if path.endswith('.json'):
            data = load_json(path)
            if sandbox and data is not None and path.endswith('settings.json'):
                for event, _ in sandbox_hook_entries():
                    hook_list(json.loads(json.dumps(data)), path, event)
        else:
            text = read_text(path)
            if text is not None:
                find_block(text)


def install(args, state, updating=False):
    failures = []
    wanted = ['core'] + [w for w in args.with_plugins if w != 'core']
    for key in list(wanted):
        for need in NEEDS.get(key, []):
            if need not in wanted:
                wanted.insert(wanted.index(key), need)
    plan = client_plan(args, state)
    if not plan:
        say('FAIL', 'no client found: install Claude Code or Codex first')
        return 1
    preflight(plan, args.guards, state, args.sandbox and 'claude' in plan, args.gcloud)
    overlays = resolve_overlays(args.overlay, updating, failures)
    state.update({'with': [w for w in wanted if w != 'core'], 'guards': args.guards,
                  'sandbox_guard': args.sandbox, 'gcloud_guard': args.gcloud,
                  'overlays': overlays, 'clients': sorted(plan), 'codex_asked': args.codex,
                  'claude_bin': args.claude_bin or state.get('claude_bin'),
                  'codex_bin': args.codex_bin or state.get('codex_bin')})
    blocks = state.setdefault('blocks', {})
    for client, info in plan.items():
        if client == 'claude':
            path = os.path.join(info['dir'], 'CLAUDE.md')
            put_block(path, claude_block(overlays), blocks.setdefault('claude', {'path': path}))
            say('ok', 'claude: rules block in %s' % path)
        else:
            path = os.path.join(info['dir'], 'AGENTS.md')
            block = codex_block(overlays)
            put_block(path, block, blocks.setdefault('codex', {'path': path}))
            size = len(read_text(path).encode('utf-8'))
            say('ok', 'codex: rules block (%d bytes) in %s' % (len(block.encode('utf-8')), path))
            if size > CODEX_LIMIT * 3 // 4:
                say('warn', 'codex: %s is %d bytes; Codex reads 32 KiB of global and project '
                            'AGENTS.md together' % (path, size))
        save_state(state)
        if not info['bin']:
            say('skip', '%s: plugins not installed: the `%s` command was not found (run '
                        '--update once it is on PATH)' % (client, client))
            continue
        keys = wanted + (['guards'] if args.guards and client == 'claude' else [])
        if 'codex' in plan and 'issue-chats' in wanted:
            keys.append('codex')
        drop_unwanted(client, info['bin'], keys, state, failures)
        install_plugins(client, info['bin'], keys, state, failures, updating)
        save_state(state)
    if args.guards:
        if 'claude' in plan:
            guards = 'claude: %s@%s: ' % (PLUGINS['guards'], MARKET)
            merge_permissions(state, args.gcloud, not plan['claude']['bin'] or any(
                f.startswith((guards, 'claude: marketplace')) for f in failures))
            if args.sandbox:
                add_sandbox_hook(state)
        elif args.sandbox:
            say('skip', 'the sandbox-network guard is for Claude Code, which is left alone')
        if 'codex' in plan:
            codex_guards(state)
        save_state(state)
    if 'claude' in plan:
        report_versioned_paths()
    say('done' if not failures else 'FAIL', 'installed from %s%s' % (
        CLONE, '' if not failures else '; failed: ' + '; '.join(failures)))
    if 'claude' in plan or 'codex' in plan:
        print('      Start a new session in each client to load the rules and skills.')
    return 1 if failures else 0


def uninstall(args, state):
    if not state:
        say('warn', 'no install record in %s: removing the rules blocks only' % state_path())
    plan = {}
    for client, folder in (('claude', claude_dir()), ('codex', codex_dir())):
        binary = find_client(client, state.get('%s_bin' % client))
        plan[client] = {'bin': binary, 'dir': folder}
    if state.get('guards'):
        remove_sandbox_hook(state)
        unmerge_permissions(state)
        remove_codex_guards(state)
    for client, info in plan.items():
        if info['bin']:
            remove_plugins(client, info['bin'], state)
        elif state.get('plugins', {}).get(client):
            say('FAIL', '%s: the `%s` command is gone; remove the plugins by hand' % (
                client, client))
    for client, name in (('claude', 'CLAUDE.md'), ('codex', 'AGENTS.md')):
        record = state.get('blocks', {}).get(client, {})
        path = record.get('path') or os.path.join(plan[client]['dir'], name)
        if os.path.islink(path):
            say('skip', '%s is a symlink; not touched' % path)
        elif drop_block(path, record):
            say('ok', '%s: rules block removed from %s' % (client, path))
    try:
        os.remove(state_path())
    except FileNotFoundError:
        pass
    say('done', 'uninstalled. The clone %s stays; delete that folder to remove it completely.'
        % CLONE)
    return 0


def update(args, state):
    if not state:
        say('FAIL', 'no install record in %s: run the installer without --update first'
            % state_path())
        return 1
    if os.path.isdir(os.path.join(CLONE, '.git')):
        dirty = subprocess.run(['git', '-C', CLONE, 'status', '--porcelain',
                                '--untracked-files=no'], capture_output=True, text=True).stdout
        if dirty.strip():
            raise Refused('the clone %s has local changes; the update would not merge them' % CLONE)
        ok, out = run(['git', '-C', CLONE, 'pull', '--ff-only', '--quiet'])
        if not ok:
            say('FAIL', 'git pull in %s: %s' % (CLONE, out))
            return 1
        say('ok', 'clone updated: %s' % subprocess.run(
            ['git', '-C', CLONE, 'log', '-1', '--format=%h %s'], capture_output=True,
            text=True).stdout.strip())
    # the pulled installer may differ from the one running: hand over to it
    command = [sys.executable, os.path.abspath(__file__), '--resume-update']
    return subprocess.run(command).returncode


def resume_update(args, state):
    args.with_plugins = state.get('with', [])
    args.guards = state.get('guards', False)
    args.sandbox = state.get('sandbox_guard', False)
    args.gcloud = state.get('gcloud_guard', False)
    args.overlay = [o['source'] for o in state.get('overlays', [])]
    clients = state.get('clients', ['claude', 'codex'])
    args.no_claude = 'claude' not in clients
    args.no_codex = 'codex' not in clients
    args.codex = state.get('codex_asked', False)
    return install(args, state, updating=True)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog='install', description='Install agentic-github-flow for Claude Code and Codex.')
    parser.add_argument('--with', dest='with_plugins', default='',
                        help='extra plugins, comma-separated: security, web-deploy, issue-chats')
    parser.add_argument('--guards', nargs='?', const='', default=None, metavar='sandbox,gcloud',
                        help='also install the guards; "--guards sandbox" adds the opt-in '
                             'sandbox-network guard for Claude Code, "--guards gcloud" the '
                             'opt-in Google Cloud guard (both may be named, comma-separated)')
    parser.add_argument('--overlay', action='append', default=[], metavar='GIT-URL-OR-PATH',
                        help='a company or personal overlay with an AGENTS.md (repeatable)')
    parser.add_argument('--update', action='store_true', help='pull and repeat the install')
    parser.add_argument('--uninstall', action='store_true', help='undo the install')
    parser.add_argument('--no-claude', action='store_true', help='leave Claude Code alone')
    parser.add_argument('--no-codex', action='store_true', help='leave Codex alone')
    parser.add_argument('--codex', action='store_true',
                        help='set up Codex even when the codex command is not found')
    parser.add_argument('--claude-bin', help='path to the claude command')
    parser.add_argument('--codex-bin', help='path to the codex command')
    parser.add_argument('--resume-update', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    extras = [] if args.guards is None else [g.strip() for g in args.guards.split(',')
                                             if g.strip()]
    if [g for g in extras if g not in GUARD_EXTRAS]:
        parser.error('unknown guard(s) for --guards: %s (choose from %s)' % (
            ', '.join(g for g in extras if g not in GUARD_EXTRAS), ', '.join(GUARD_EXTRAS)))
    args.guards, args.sandbox = args.guards is not None, 'sandbox' in extras
    args.gcloud = 'gcloud' in extras
    args.with_plugins = [w.strip() for w in args.with_plugins.split(',') if w.strip()]
    unknown = [w for w in args.with_plugins if w not in PLUGINS or w in INSTALLER_ONLY]
    if unknown:
        parser.error('unknown plugin(s) for --with: %s (choose from security, web-deploy, '
                     'issue-chats; guards come with --guards, and the codex plugin with '
                     'issue-chats where Codex is set up)' % ', '.join(unknown))
    if args.codex and args.no_codex:
        parser.error('--codex and --no-codex do not combine')
    if sum(map(bool, (args.update, args.uninstall))) > 1:
        parser.error('--update and --uninstall do not combine')
    if (args.update or args.uninstall) and (args.with_plugins or args.guards or args.overlay
                                            or args.codex):
        parser.error('--update and --uninstall repeat or undo the recorded install; '
                     'run the installer without them to change what is installed')
    state = load_state()
    try:
        if args.uninstall:
            return uninstall(args, state)
        if args.resume_update:
            return resume_update(args, state)
        if args.update:
            return update(args, state)
        if state:  # a second plain run keeps what an earlier run installed
            args.with_plugins = sorted(set(args.with_plugins) | set(state.get('with', [])),
                                       key=list(PLUGINS).index)
            args.guards = args.guards or state.get('guards', False)
            args.sandbox = args.sandbox or state.get('sandbox_guard', False)
            args.gcloud = args.gcloud or state.get('gcloud_guard', False)
            args.codex = (args.codex or state.get('codex_asked', False)) and not args.no_codex
            known = [o['source'] for o in state.get('overlays', [])]
            args.overlay = known + [o for o in args.overlay if o not in known]
        return install(args, state)
    except Refused as error:
        say('STOP', str(error))
        return 3


if __name__ == '__main__':
    sys.exit(main())
