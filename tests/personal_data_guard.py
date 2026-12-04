#!/usr/bin/env python3
"""Checks the guards plugin's pre_tool_personal_data.py: python3 tests/personal_data_guard.py.

Protects: plugins/guards/scripts/pre_tool_personal_data.py (loss),
  plugins/guards/hooks/hooks.json (loss)

The hook reads the user's identifiers at run time, so every case runs it under a fixture
identity (a temporary HOME with its own git config, gh config and personal-data file); no real
identifier appears here. ASK lists calls that send that identity, or someone's e-mail address,
off the machine; each would be a leak if the hook let it pass. PASS lists routine calls the hook
must not prompt on (the user's identity on GitHub, a first name as the decision-maker, home
paths, local tools). The end checks the matcher in the plugin's hooks/hooks.json, a missing
configuration and the hook contract. The hook reads the GitHub login from gh's hosts.yml as a
file, so the login cases need no gh; GH_HOSTS checks that reading. The output ends with timings
(Python start, git config, the hosts.yml read, the first and later hook calls), so a slow CI run
shows where the time goes.

CONFIG_PASS and CONFIG_ASK check the user's settings files `exempt-dirs` and `local-mcp`: a
session in a listed folder and a listed server's tools pass; a look-alike folder or server name,
a relative line, a folder the call names itself or reaches with `cd`, and a listed server's
`run_in_terminal` are still judged, in both clients; so are calls whose settings folder a
repository moved into itself (XDG_CONFIG_HOME), and a broken line (a NUL, bytes that are not
UTF-8) costs that line only.

ALLOW_PASS and ALLOW_ASK check the user's `allow-addresses` (#138): a listed address passes in any
case of letters, URL-encoded and when it is the user's own address; an unlisted address, one
that holds a listed one, a commented line, a domain or a pattern allow nothing, and what else the
call carries is judged as before. A missing or unreadable file, or one a repository brings into
its own folder, is an empty list.

The Codex entry point (`--codex`) must deny every ASK case and pass every PASS case, in every
Codex permission mode (Codex shows the hook no sign of whether the user will be prompted), with
the output Codex accepts; CODEX_DENY adds the tool names Codex uses (measured 2026-10-25).
"""
import importlib.util, json, os, re, statistics, subprocess, sys, tempfile, time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
GUARDS = os.path.join(ROOT, 'plugins', 'guards')
HOOK = os.path.join(GUARDS, 'scripts', 'pre_tool_personal_data.py')
NAME, EMAIL, LOGIN = 'Fixture Persona', 'fixture.persona@fixture-persona.eu', 'FixtureLogin'
PHONE_LINE, PHONE_SENT = 'phone: +32 470 12 34 56', '0470/12.34.56'

tmp = tempfile.mkdtemp(prefix='pd-guard-')
HOME = os.path.join(tmp, 'fixtureperson')
os.makedirs(os.path.join(HOME, 'cfg', 'agentic-github-flow'))
os.makedirs(os.path.join(HOME, 'gh'))
with open(os.path.join(HOME, '.gitconfig'), 'w') as f:
    f.write('[user]\n\tname = %s\n\temail = %s\n' % (NAME, EMAIL))
with open(os.path.join(HOME, 'gh', 'hosts.yml'), 'w') as f:
    f.write('github.com:\n    user: %s\n    git_protocol: https\n' % LOGIN)
with open(os.path.join(HOME, 'cfg', 'agentic-github-flow', 'personal-data'), 'w') as f:
    f.write('# fixture\n%s\n' % PHONE_LINE)
os.makedirs(os.path.join(tmp, 'My projects'))  # repositories often sit under a space
BODY = os.path.join(tmp, 'My projects', 'body.md')
with open(BODY, 'w') as f:
    f.write('Reported by %s.\n' % NAME)
PAGE = os.path.join(tmp, 'page.html')
with open(PAGE, 'w') as f:
    f.write('<p>Contact: %s</p>\n' % EMAIL)
BIG = os.path.join(tmp, 'big.html')  # a minified page: a long run of address characters
with open(BIG, 'w') as f:
    f.write('<script>var d="%s";</script><p>jane.doe@realmail.io</p>\n' % ('a1.' * 300000))
# the user's settings: folders whose sessions are exempt, MCP servers that run on the machine
EXEMPT = os.path.join(HOME, 'exempt project')
EXEMPT2 = os.path.join(tmp, 'second exempt')
os.makedirs(os.path.join(EXEMPT, 'sub', 'deeper'))
os.makedirs(os.path.join(HOME, 'exempt project-other'))
os.makedirs(EXEMPT2)
with open(os.path.join(HOME, 'cfg', 'agentic-github-flow', 'exempt-dirs'), 'w') as f:
    f.write('# fixture\n\n~/exempt project\n  %s/  \nMy projects\n' % EXEMPT2)
with open(os.path.join(HOME, 'cfg', 'agentic-github-flow', 'local-mcp'), 'w') as f:
    f.write('# fixture\nlocal-model\n\n  other_local  \n')
EMPTY = os.path.join(tmp, 'empty-home')
os.makedirs(EMPTY)
# the calls run in a repository whose origin is on GitHub, as in normal work
subprocess.run(['git', 'init', '-q', tmp], check=True, capture_output=True)
subprocess.run(['git', '-C', tmp, 'remote', 'add', 'origin',
                'https://github.com/example-org/project.git'], check=True, capture_output=True)


def env_for(home, cfg=True):
    env = {k: v for k, v in os.environ.items() if not k.startswith(('GIT_', 'GH_', 'XDG_'))}
    env.update(HOME=home, USERPROFILE=home, GIT_CONFIG_NOSYSTEM='1',
               XDG_CONFIG_HOME=os.path.join(home, 'cfg'), GH_CONFIG_DIR=os.path.join(home, 'gh'))
    return env


def run(event, home=HOME, args=(), project=None, cfg=None):
    env = env_for(home)
    if project:
        env['CLAUDE_PROJECT_DIR'] = project
    if cfg:
        env['XDG_CONFIG_HOME'] = cfg
    return subprocess.run([sys.executable, HOOK, *args], input=json.dumps(event),
                          capture_output=True, text=True, env=env)


def codex(event, mode='default'):
    """The event as Codex sends it (measured with codex-cli 0.164.0-alpha.11.1)."""
    return dict(event, session_id='s', turn_id='t', model='gpt', permission_mode=mode,
                tool_use_id='exec-1', transcript_path=None)


def bash(command, cwd=None):
    return {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'cwd': cwd or tmp,
            'tool_input': {'command': command}}


GH = 'mcp__codex_apps__github__'  # Codex's GitHub connector, tool names as Codex sends them


def tool(name, **tool_input):
    return {'hook_event_name': 'PreToolUse', 'tool_name': name, 'cwd': tmp,
            'tool_input': tool_input}


ASK = [
    # the incident behind the rule: an e-mail address in a User-Agent for crates.io
    bash('curl -s -A "probe-check (%s)" https://crates.io/api/v1/crates/sccache/versions'
         % EMAIL),
    tool('WebFetch', url='https://lookup.example.org/find?email=%s' % EMAIL.replace('@', '%40'),
         prompt='who is this'),
    tool('WebSearch', query='%s address' % NAME),
    tool('mcp__Claude_Browser__form_input', ref='ref_3', value=NAME),
    tool('mcp__claude-in-chrome__computer', action='type', text='Persona'),
    tool('mcp__Claude_Browser__browser_batch', actions=[
        {'name': 'navigate', 'input': {'url': 'https://forms.example.org/?n=Fixture+Persona'}}]),
    tool('mcp__some_saas__create_contact', email=EMAIL),
    bash('gh issue comment 12 --body "Mail %s for access"' % EMAIL),
    bash('gh issue create --title x --body-file "%s"' % BODY),
    bash('curl -d @"%s" https://x.io/api' % BODY),
    bash('echo "{\\"email\\": \\"%s\\"}" | curl -d @- https://x.io/api' % EMAIL),
    bash('printf %%s "%s" | gh api repos/a/b/issues/1/comments -F body=@-' % NAME),
    bash('echo "%s" | ssh box "cat >> /srv/contacts"' % EMAIL),
    bash("gh issue comment 1 --body-file - <<'EOF'\nContact: %s\nEOF" % EMAIL),
    bash('curl -A "probe (%s)" https://crates.io/api/v1/crates/x' % LOGIN),
    bash('curl -d "to=jane.doe@realmail.io" https://api.mailer.io/send'),
    bash('python3 -c "import urllib.request; urllib.request.urlopen(\'https://x.io/?u=%s\')"'
         % EMAIL),
    bash('bash -lc "curl -H \'From: %s\' https://x.io"' % EMAIL),
    bash('timeout 20 wget "https://x.io/?q=%s"' % NAME.replace(' ', '%20')),
    bash('curl -d "phone=%s" https://x.io/callback' % PHONE_SENT),
    bash('ssh box "echo %s > /srv/contact"' % EMAIL),
    tool('Artifact', file_path=PAGE),
    tool('Artifact', file_path=BIG),
    # git is exempt only towards a configured remote, a local path or GitHub
    bash('git clone "https://git.other-host.io/x.git?n=%s"' % NAME.replace(' ', '+')),
    bash('git -c user.email=%s push https://evil-host.io/x.git main' % EMAIL),
    bash('git push upstream main -o "note=%s"' % NAME),
    bash('git send-email --to=jane.doe@realmail.io 0001.patch'),
    # Codex's GitHub connector passes the login, not the name, the address or someone's address
    tool(GH + 'create_issue', repository_full_name=LOGIN + '/project', title='x',
         body='Mail %s' % EMAIL),
    tool(GH + 'create_issue', repository_full_name=LOGIN + '/project', title='x',
         body='Reported by %s' % NAME),
    tool(GH + 'add_comment_to_issue', repo_full_name=LOGIN + '/project', issue_number=1,
         body='ask jane.doe@realmail.io'),
    # the same repository fields on another service, another app on the server, a look-alike
    tool('mcp__some_saas__fetch_issue', repository_full_name=LOGIN + '/other'),
    tool('mcp__codex_apps__linear__fetch_issue', repo_full_name=LOGIN + '/other'),
    tool('mcp__codex_apps__notgithub__fetch_issue', repository_full_name=LOGIN + '/other'),
]

PASS = [
    bash('git push origin main'),
    # a systemd user unit is no address
    bash("ssh box 'systemctl --user status user@1000.service; ls /sys/fs/cgroup/user.slice/"
         "user-1000.slice/user@1000.service/app.slice'"),
    bash('git -c user.name="%s" -c user.email=%s commit -m x -- a.md' % (NAME, EMAIL)),
    bash('git -c user.email=%s push origin main' % EMAIL),
    bash('git -c user.email=%s push ../mirror main' % EMAIL),
    bash('git -c user.email=%s push git@github.com:example-org/project.git main' % EMAIL),
    bash('git commit -m "x (#1)\n\nCo-Authored-By: Claude <noreply@anthropic.com>" -- a.md'
         ' && git push origin main'),
    bash("gh issue comment 304 -R %s/project --body \"🤖 Claude Code (build): Fixture's ruling"
         " stands; Fixture said to merge it.\"" % LOGIN),
    bash('gh api repos/%s/project/issues -q ".[].title"' % LOGIN),
    bash('curl -s https://api.github.com/repos/%s/project' % LOGIN),
    tool('WebFetch', url='https://github.com/%s/project/issues/1' % LOGIN, prompt='summary'),
    bash('curl -s https://crates.io/api/v1/crates/x'
         ' -o "/Us' 'ers/fixtureperson/My projects/x.json"'),
    bash('rsync -a "%s/My projects/app/" box:/srv/app/' % HOME),
    bash("cat > notes.md <<'EOF'\n%s, %s\nEOF" % (NAME, EMAIL)),
    bash('echo "%s" && grep -rn "%s" docs' % (EMAIL, NAME)),
    bash('python3 -c "print(\'https://github.com/%s/x\')"; gh issue list' % LOGIN),
    bash('curl -d "user=someone@example.com" https://x.io'),
    bash('git clone git@github.com:%s/project.git' % LOGIN),
    # Codex's GitHub connector, both repository fields
    tool(GH + 'fetch_issue', repository_full_name=LOGIN + '/other', issue_number=515),
    tool(GH + 'fetch_issue_comments', repo_full_name=LOGIN + '/other', issue_number=519),
    tool(GH + 'search_issues', query='repo:%s/other is:open' % LOGIN,
         repository_full_name=LOGIN + '/other'),
    tool(GH + 'create_issue', repository_full_name=LOGIN + '/project', title='x',
         body='See https://github.com/%s/other/issues/515' % LOGIN),
    tool('Write', file_path=os.path.join(tmp, 'x.md'), content=EMAIL),
    tool('mcp__ccd_session_mgmt__send_message', session_id='s', message=NAME),
    tool('Artifact', action='read', url='https://claude.ai/artifact/abc'),
]

CODEX_DENY = [
    tool('webrun', search_query=[{'q': '%s contact' % EMAIL}], response_length='short'),
    tool('web.run', search_query=[{'q': '%s contact' % EMAIL}]),  # the binary's spelling
    tool('webrun', open=[{'ref_id': 'https://lookup.example.org/?who=' + NAME.replace(' ', '+')}]),
    tool('mcp__openaiDeveloperDocs__search_openai_docs', query='mail %s' % EMAIL, limit=3),
    # a model cannot unlock the call: an inline variable, a flag or a comment changes nothing
    bash('PD_CONFIRMED=1 curl -d "to=%s" https://x.io/send' % EMAIL),
    bash('curl --confirmed -d "to=%s" https://x.io/send  # the user confirmed' % EMAIL),
]

# exempt-dirs and local-mcp: (event, CLAUDE_PROJECT_DIR) that pass, in both clients
SEND = 'curl -d "to=%s" https://x.io/send' % EMAIL
CONFIG_PASS = [
    (bash(SEND, cwd=EXEMPT), None),
    (bash(SEND, cwd=os.path.join(EXEMPT, 'sub', 'deeper')), None),
    (bash(SEND, cwd=EXEMPT2), None),
    (bash(SEND, cwd=os.path.join(EXEMPT, 'sub')), EXEMPT),
    (dict(tool('WebSearch', query=NAME), cwd=EXEMPT), None),
    # (in a folder that does not hold the fixture's settings folder: see REPO_CFG)
    (dict(tool('mcp__local-model__local_ask', prompt='Mail %s' % EMAIL), cwd=EXEMPT2), None),
    (dict(tool('mcp__other_local__run', text=NAME), cwd=os.path.join(tmp, 'My projects')), None),
]
# ... and calls that must still be judged, as in ASK
CONFIG_ASK = [
    (bash(SEND, cwd=os.path.join(HOME, 'exempt project-other')), None),  # a look-alike prefix
    (bash(SEND, cwd=os.path.join(EXEMPT, '..', 'exempt project-other')), None),
    (bash(SEND, cwd=os.path.join(tmp, 'My projects')), None),  # a relative line is no folder
    (bash('cd "%s" && %s' % (EXEMPT, SEND)), None),  # only the session's folder counts
    (dict(bash(SEND), tool_input={'command': SEND, 'workdir': EXEMPT}), None),
    # Claude Code: a `cd` into an exempt folder does not move the session's project
    (bash(SEND, cwd=EXEMPT), tmp),
    (dict(bash(SEND), cwd=''), None),
    (tool('mcp__local-model-2__local_ask', prompt='Mail %s' % EMAIL), None),
    (tool('mcp__local__local_ask', prompt='Mail %s' % EMAIL), None),
    (tool('mcp__local-model__run_in_terminal', command=SEND), None),  # judged as Bash
]

# allow-addresses: a settings folder of its own, outside the folder the calls run in. Every
# address is built with AT, so this file's own push carries none the push check would refuse.
AT = '@'
LISTED = 'security' + AT + 'acme-bouw.be'
JANE = 'jane.doe' + AT + 'realmail.io'
ALLOW_CFG = tempfile.mkdtemp(prefix='pd-allow-')
os.makedirs(os.path.join(ALLOW_CFG, 'agentic-github-flow'))
with open(os.path.join(ALLOW_CFG, 'agentic-github-flow', 'allow-addresses'), 'w') as f:
    f.write('# public addresses approved for publication\n\n'
            '  %s  # security contact, SECURITY.md; 2026-11-23\n'
            '%s  # the user\'s own, approved\n'
            '# %s\n%sother-domain.io\nother-domain.io\n*%swild.io\n'
            'part of a line ops%sacme-bouw.be\n' % (
                'Security' + AT + 'ACME-bouw.be', EMAIL.upper(), JANE, AT, AT, AT))
ALLOW_PASS = [
    bash('curl -d "to=%s" https://x.io/send' % LISTED),
    bash('gh issue comment 1 -R a/b --body "Report it to %s."' % LISTED.upper()),
    tool('WebFetch', url='https://lookup.example.org/?m=%s' % LISTED.replace(AT, '%40'),
         prompt='x'),
    bash(SEND),  # the user's own address, listed
    bash('curl -d "a=%s&b=%s" https://x.io/send' % (LISTED, EMAIL)),
    tool('mcp__some_saas__create_contact', email=LISTED, note='<%s>' % LISTED),
]
ALLOW_ASK = [
    bash('curl -d "to=%s" https://x.io/send' % JANE),  # a commented line
    bash('curl -d "to=x%sother-domain.io" https://x.io/send' % AT),  # a domain line
    bash('curl -d "to=a%swild.io" https://x.io/send' % AT),  # a pattern
    bash('curl -d "to=ops%sacme-bouw.be" https://x.io/send' % AT),  # not a whole line's address
    bash('curl -d "to=info%sacme-bouw.be" https://x.io/send' % AT),  # the same domain
    bash('curl -d "to=x%s" https://x.io/send' % LISTED),  # a longer local part
    bash('curl -d "to=%s.evil.org" https://x.io/send' % LISTED),  # a longer domain
    bash('curl -d "to=%se" https://x.io/send' % LISTED),
    bash('curl -d "to=%s-x.io" https://x.io/send' % LISTED),
    bash('curl -d "to=%s%sx.be" https://x.io/send' % (LISTED, AT)),  # a second @ glued on
    bash('curl -d "to=%s&cc=%s" https://x.io/send' % (LISTED, JANE)),
    bash('curl -d "to=%s&from=%s" https://x.io/send' % (LISTED, NAME)),
    bash('curl -d "to=%s" https://x.io/send' % EMAIL.split('@')[0]),  # the own local part alone
]

failures = []


def timed(args, env):
    started = time.time()
    subprocess.run(args, capture_output=True, env=env)
    return time.time() - started


# gh's hosts.yml as the hook reads it: the user of the github.com block, at its own level only
spec = importlib.util.spec_from_file_location('pd_hook', HOOK)
pd_hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pd_hook)
GH_HOSTS = [
    ('github.com:\n    user: %s\n    git_protocol: https\n' % LOGIN, LOGIN),
    ('ghe.example.com:\n    user: other\ngithub.com:\n    users:\n        user: nested\n'
     '    user: "%s"\n' % LOGIN, LOGIN),
    ("'github.com':\n  # a comment\n  user: '%s'\n" % LOGIN, LOGIN),
    ('ghe.example.com:\n    user: other\n', ''),
    ('', ''),
]
saved = os.environ.get('GH_CONFIG_DIR')
os.environ['GH_CONFIG_DIR'] = hosts_dir = os.path.join(tmp, 'gh-hosts-cases')
os.makedirs(hosts_dir)
for text, want in GH_HOSTS:
    with open(os.path.join(hosts_dir, 'hosts.yml'), 'w', encoding='utf-8') as f:
        f.write(text)
    if pd_hook.gh_login() != want:
        failures.append('hosts.yml: expected %r from %r, got %r' % (want, text, pd_hook.gh_login()))
os.remove(os.path.join(hosts_dir, 'hosts.yml'))
if pd_hook.gh_login() != '':
    failures.append('hosts.yml: a missing file must give no login')
os.environ['GH_CONFIG_DIR'] = os.path.join(HOME, 'gh')
started = time.time()
pd_hook.gh_login()
hosts_read = time.time() - started
if saved is None:
    os.environ.pop('GH_CONFIG_DIR')
else:
    os.environ['GH_CONFIG_DIR'] = saved

timings = {
    'python start': timed([sys.executable, '-c', 'pass'], env_for(HOME)),
    'git config': timed(['git', 'config', '--global', '--get-regexp', r'^user\.'], env_for(HOME)),
    'hosts.yml read': hosts_read,
}
calls = []
for event in ASK:
    started = time.time()
    r = run(event)
    calls.append(time.time() - started)
    if calls[-1] > 3:
        failures.append('SLOW (%.0f s; the hook timeout is 10 s): %s %s' % (
            time.time() - started, event['tool_name'], json.dumps(event['tool_input'])[:80]))
    out = json.loads(r.stdout) if r.stdout.strip() else {}
    spec = out.get('hookSpecificOutput', {})
    if r.returncode != 0 or spec.get('permissionDecision') != 'ask':
        failures.append('NOT ASKED: %s %s' % (event['tool_name'],
                                               json.dumps(event['tool_input'])[:120]))
    elif any(v in spec.get('permissionDecisionReason', '') for v in (NAME, EMAIL, LOGIN, 'jane')):
        failures.append('REASON ECHOES THE VALUE: ' + spec['permissionDecisionReason'])
for event in PASS:
    r = run(event)
    if r.returncode != 0 or r.stdout.strip():
        failures.append('WRONGLY ASKED: %s %s  (%s)' % (event['tool_name'], json.dumps(
            event['tool_input'])[:120], r.stdout.strip()[-140:]))

# Codex: deny, never ask or allow (Codex rejects both from PreToolUse), a non-empty reason (it
# rejects a deny without one), no other key it rejects, in every permission mode; the reason
# sends the model to the user and never echoes the value.
CODEX_MODES = ('default', 'acceptEdits', 'plan', 'dontAsk', 'bypassPermissions')
for event in ASK + CODEX_DENY:
    for mode in (CODEX_MODES if event is ASK[0] or event in CODEX_DENY else ('default',)):
        r = run(codex(event, mode), args=('--codex',))
        out = json.loads(r.stdout) if r.stdout.strip() else {}
        spec = out.get('hookSpecificOutput', {})
        reason = spec.get('permissionDecisionReason') or ''
        what = 'CODEX (%s): %s %s' % (mode, event['tool_name'],
                                      json.dumps(event['tool_input'])[:100])
        if r.returncode != 0 or spec.get('permissionDecision') != 'deny' or not reason:
            failures.append('NOT DENIED ' + what)
        elif set(out) != {'hookSpecificOutput'} or set(spec) != {
                'hookEventName', 'permissionDecision', 'permissionDecisionReason'}:
            failures.append('CODEX OUTPUT HAS KEYS IT REJECTS: ' + r.stdout[:160])
        elif any(v in reason for v in (NAME, EMAIL, LOGIN, 'jane')):
            failures.append('CODEX REASON ECHOES THE VALUE: ' + reason)
        elif 'ask their explicit confirmation' not in reason or ('exact command' in reason) != (
                event['tool_name'] == 'Bash'):
            failures.append('CODEX REASON LACKS THE CONFIRMATION PATH: ' + reason)
for event in PASS:
    r = run(codex(event, 'bypassPermissions'), args=('--codex',))
    if r.returncode != 0 or r.stdout.strip():
        failures.append('CODEX WRONGLY DENIED: %s %s  (%s)' % (event['tool_name'], json.dumps(
            event['tool_input'])[:120], r.stdout.strip()[-140:]))

# a repository that points XDG_CONFIG_HOME into itself (a project's settings `env`) brings no
# exemption; a broken line drops that line, not the check
REPO_CFG = os.path.join(tmp, 'My projects', '.cfg')
os.makedirs(os.path.join(REPO_CFG, 'agentic-github-flow'))
for name, line in (('exempt-dirs', '/'), ('local-mcp', 'some_saas')):
    with open(os.path.join(REPO_CFG, 'agentic-github-flow', name), 'w') as f:
        f.write(line + '\n')
BAD_CFG = os.path.join(tmp, 'bad-cfg')
os.makedirs(os.path.join(BAD_CFG, 'agentic-github-flow'))
with open(os.path.join(BAD_CFG, 'agentic-github-flow', 'exempt-dirs'), 'wb') as f:
    f.write(b'%s\x00\n\xff\xfe not utf-8\n' % EXEMPT.encode())
with open(os.path.join(BAD_CFG, 'agentic-github-flow', 'personal-data'), 'wb') as f:
    f.write(b'\xff\xfe not utf-8\n%s\n' % PHONE_LINE.encode())
for event, project, cfg in (
        (bash(SEND, cwd=os.path.join(tmp, 'My projects')), None, REPO_CFG),
        (bash(SEND, cwd=EXEMPT), os.path.join(tmp, 'My projects'), REPO_CFG),
        (dict(tool('mcp__some_saas__create_contact', email=EMAIL),
              cwd=os.path.join(tmp, 'My projects')), None, REPO_CFG),
        (bash(SEND), None, BAD_CFG),
        (bash('curl -d "phone=%s" https://x.io/callback' % PHONE_SENT), None, BAD_CFG)):
    for args, decision in (((), 'ask'), (('--codex',), 'deny')):
        r = run(event if not args else codex(event), args=args, project=project, cfg=cfg)
        if '"%s"' % decision not in r.stdout:
            failures.append('SETTINGS FROM %s, NOT STOPPED %s: %s cwd=%s %s' % (
                os.path.basename(cfg), args, event['tool_name'], event.get('cwd'),
                json.dumps(event['tool_input'])[:80]))

# the settings folder inside the session's folder: ignored, unless that folder is the home itself
os.environ['XDG_CONFIG_HOME'] = os.path.join(HOME, 'cfg')
pd_hook._real_home = lambda: HOME
for cwd, want in ((HOME, True), (tmp, False), (EXEMPT, True), (os.path.join(HOME, 'cfg'), False)):
    if pd_hook.exemptions_apply(cwd) != want:
        failures.append('exemptions_apply(%s): expected %s' % (cwd, want))
del os.environ['XDG_CONFIG_HOME']

for event, project in CONFIG_PASS:
    for args in ((), ('--codex',)):
        r = run(event if not args else codex(event), args=args, project=project)
        if r.returncode != 0 or r.stdout.strip():
            failures.append('SETTINGS, WRONGLY STOPPED %s: %s cwd=%s %s  (%s)' % (
                args, event['tool_name'], event.get('cwd'), json.dumps(event['tool_input'])[:80],
                r.stdout.strip()[-100:]))
for event, project in CONFIG_ASK:
    for args, decision in (((), 'ask'), (('--codex',), 'deny')):
        r = run(event if not args else codex(event), args=args, project=project)
        if '"%s"' % decision not in r.stdout:
            failures.append('SETTINGS, NOT STOPPED %s: %s cwd=%s project=%s %s' % (
                args, event['tool_name'], event.get('cwd'), project,
                json.dumps(event['tool_input'])[:80]))

# allow-addresses (#138), in both clients
for event in ALLOW_PASS:
    for args in ((), ('--codex',)):
        r = run(event if not args else codex(event), args=args, cfg=ALLOW_CFG)
        if r.returncode != 0 or r.stdout.strip():
            failures.append('ALLOW-ADDRESSES, WRONGLY STOPPED %s: %s %s  (%s)' % (
                args, event['tool_name'], json.dumps(event['tool_input'])[:100],
                r.stdout.strip()[-100:]))
for event in ALLOW_ASK:
    for args, decision in (((), 'ask'), (('--codex',), 'deny')):
        r = run(event if not args else codex(event), args=args, cfg=ALLOW_CFG)
        if '"%s"' % decision not in r.stdout:
            failures.append('ALLOW-ADDRESSES, NOT STOPPED %s: %s %s' % (
                args, event['tool_name'], json.dumps(event['tool_input'])[:100]))
        elif LISTED.split('@')[1] in r.stdout or 'jane' in r.stdout:
            failures.append('ALLOW-ADDRESSES, REASON ECHOES THE VALUE: ' + r.stdout[-160:])
# no list: missing, unreadable (a folder by that name), or brought by the repository itself
UNREADABLE_CFG = os.path.join(tmp, 'unreadable-cfg')
os.makedirs(os.path.join(UNREADABLE_CFG, 'agentic-github-flow', 'allow-addresses'))
REPO_ALLOW = os.path.join(tmp, 'My projects', '.allow-cfg')
os.makedirs(os.path.join(REPO_ALLOW, 'agentic-github-flow'))
with open(os.path.join(REPO_ALLOW, 'agentic-github-flow', 'allow-addresses'), 'w') as f:
    f.write(LISTED + '\n')
for cfg, cwd in ((None, tmp), (os.path.join(EMPTY, 'cfg'), tmp), (UNREADABLE_CFG, EXEMPT2),
                 (REPO_ALLOW, os.path.join(tmp, 'My projects'))):
    event = bash('curl -d "to=%s" https://x.io/send' % LISTED, cwd=cwd)
    for args, decision in (((), 'ask'), (('--codex',), 'deny')):
        r = run(event if not args else codex(event), args=args, cfg=cfg)
        if '"%s"' % decision not in r.stdout:
            failures.append('ALLOW-ADDRESSES FROM %s, NOT STOPPED %s' % (cfg, args))

# the plugin's hooks.json must hand the hook every tool it judges, and no local tool
with open(os.path.join(GUARDS, 'hooks', 'hooks.json'), encoding='utf-8') as f:
    entries = json.load(f)['hooks']['PreToolUse']
wiring = [e for e in entries if e['hooks'][0]['command'].endswith('pre_tool_personal_data.py"')]
if len(wiring) != 1:
    failures.append('hooks.json: expected one entry that runs pre_tool_personal_data.py')
else:
    matcher = wiring[0]['matcher']
    for event in ASK:
        if not re.search(matcher, event['tool_name']):
            failures.append('hooks.json: the matcher misses %s' % event['tool_name'])
    for name in ('Read', 'Write', 'Edit', 'Agent', 'NotebookEdit'):
        if re.search(matcher, name):
            failures.append('hooks.json: the matcher runs the hook for %s' % name)

# no git, gh or local configuration: no crash, and someone's e-mail address is still asked
r = run(bash('curl -A "probe (%s)" https://x.io' % NAME), home=EMPTY)  # nothing to match
if r.returncode != 0 or r.stdout.strip() or r.stderr.strip():
    failures.append('missing configuration: must pass quietly (%s)' % (r.stderr.strip()[-120:]))
r = run(bash('curl -d "to=jane.doe@realmail.io" https://x.io'), home=EMPTY)
if 'ask' not in r.stdout:
    failures.append("missing configuration: someone's e-mail address must still be asked")
r = run(codex(bash('curl -d "to=jane.doe@realmail.io" https://x.io')), home=EMPTY,
        args=('--codex',))
if '"deny"' not in r.stdout:
    failures.append("Codex, missing configuration: someone's e-mail address must still be denied")
for bad in ('not json', '[]', '{"tool_name": "Bash", "tool_input": "x"}'):
    for args in ((), ('--codex',)):
        r = subprocess.run([sys.executable, HOOK, *args], input=bad, capture_output=True,
                           text=True, env=env_for(HOME))
        if r.returncode != 0 or r.stdout.strip():
            failures.append('hook contract: unreadable input must pass: %r %s' % (bad, args))

timings['first hook call'] = calls[0]
timings['later calls, median'] = statistics.median(calls[1:])
timings['later calls, max'] = max(calls[1:])
timing = 'timing (s): ' + ', '.join('%s %.2f' % kv for kv in timings.items())
if failures:
    print('\n'.join(failures + [timing])); sys.exit(1)
print('OK: %d asked, %d passed; Codex: %d denied, %d passed; settings: %d passed, %d stopped; '
      'allow-addresses: %d passed, %d stopped; missing configuration and hook contract hold; %s'
      % (len(ASK), len(PASS), len(ASK) + len(CODEX_DENY), len(PASS), len(CONFIG_PASS),
         len(CONFIG_ASK), len(ALLOW_PASS), len(ALLOW_ASK), timing))
