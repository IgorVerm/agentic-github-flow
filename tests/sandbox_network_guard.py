#!/usr/bin/env python3
"""Checks the guards plugin's pre_tool_sandbox_network.py: python3 tests/sandbox_network_guard.py.

Protects: plugins/guards/scripts/pre_tool_sandbox_network.py (loss)

The guard refuses a Bash call only when it can name a lone call that does the same and matches
an `excludedCommands` entry configured now, with the sandbox enabled. Everything here runs in a
scratch folder whose path holds a space: a Claude settings folder (CLAUDE_CONFIG_DIR) per
configuration, the guard's own settings folder (XDG_CONFIG_HOME) and scratch repositories with
GitHub remotes. No command is run; the guard only reads the command and the repositories' config.

BLOCK pairs a command with a line its refusal must contain: calls that escape the sandbox today
(they stay inside, fail, and are retried outside) and must be turned away with the form that
runs excluded. PASS lists calls it must leave alone: no faithful lone call exists, the call
needs no network, or it is already in its excluded form. KEPT (#135) lists calls refused because a
network command in them fails inside the sandbox, and passed when they ask to leave it; FLAG the
calls that ask to leave it. Every refusal is held to its size and to naming the sandbox, not a
key, as the cause. The end checks the start sentence (start_sandbox_network.py), the cwd of the session
itself, a sandbox that is off or has no entries, and the hook contract (JSON on stdin, "deny" or
nothing on stdout, exit 0, never "allow" or "ask", never a block on a fault).
"""
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.join(HERE, '..', 'plugins', 'guards', 'scripts', 'pre_tool_sandbox_network.py')
START = os.path.join(os.path.dirname(HOOK), 'start_sandbox_network.py')
HOOKS_JSON = os.path.join(HERE, '..', 'plugins', 'guards', 'hooks', 'hooks.json')
TEMPLATE_PRE_PUSH = os.path.join(HERE, '..', 'templates', 'pre-push')

CORE = ['gh *', 'ssh *', 'scp *', 'git fetch *', 'git pull *', 'git push *', 'git ls-remote *',
        'rsync *']


def main():
    tmp = os.path.realpath(tempfile.mkdtemp(prefix='sandbox-network-guard-'))
    if os.name == 'nt':  # no sandbox on native Windows: the guard must pass everything there
        try:
            return windows(tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    try:
        return run_all(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def windows(tmp):
    with open(os.path.join(tmp, 'settings.json'), 'w') as handle:
        json.dump({'sandbox': {'enabled': True, 'excludedCommands': CORE}}, handle)
    repo = os.path.join(tmp, 'repo')
    make_repo(repo, [('origin', 'git@github.com:example-org/demo.git')])
    env = dict(os.environ, CLAUDE_CONFIG_DIR=tmp)
    failures = []
    for command in ('cd "%s" && gh pr list' % repo, 'cd "%s" && ssh -i k box uptime' % repo,
                    'bash "%s/../x.sh"' % repo):
        payload = json.dumps({'tool_name': 'Bash', 'cwd': tmp,
                              'tool_input': {'command': command}})
        r = subprocess.run([sys.executable, HOOK], input=payload, capture_output=True,
                           text=True, env=env)
        if r.returncode or r.stdout.strip():
            failures.append('refused on Windows: %r: %r' % (command, r.stdout))
    for line in failures:
        print('FAIL', line)
    print('sandbox_network_guard: %d/3 ok (native Windows: the guard passes every call)'
          % (3 - len(failures)))
    return 1 if failures else 0


def git(*args):
    subprocess.run(['git', *args], check=True, capture_output=True)


def make_repo(path, remotes, branch='agent/x'):
    os.makedirs(path)
    git('init', '-q', '-b', branch, path)
    for name, url in remotes:
        git('-C', path, 'remote', 'add', name, url)


def git_worktrees(tmp, run, claude, failures):
    """`git -C <dir> push|fetch|pull|ls-remote` and its `--git-dir`/`cd` spellings: refused with
    the lone call where that does the same from the session's worktree, passed otherwise."""
    base = os.path.join(tmp, 'wt space')
    main_co = os.path.join(base, 'main')
    make_repo(main_co, [('origin', 'git@github.com:example-org/demo.git')], branch='main')
    git('-C', main_co, '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-q',
        '--allow-empty', '-m', 'start')
    wt_a, wt_b, wt_c = (os.path.join(base, n) for n in ('wt-a', 'wt-b', 'wt-c'))
    for path, branch in ((wt_a, 'agent/a'), (wt_b, 'agent/b'), (wt_c, 'agent/c')):
        git('-C', main_co, 'worktree', 'add', '-q', '-b', branch, path)
    os.makedirs(os.path.join(wt_a, 'sub'))
    with open(os.path.join(wt_c, '.gitmodules'), 'w') as handle:  # submodules: not the same
        handle.write('[submodule "x"]\n\tpath = x\n\turl = ../x\n')
    other = os.path.join(base, 'other')
    make_repo(other, [('origin', 'git@github.com:example-org/demo.git')], branch='main')
    cfg = os.path.join(base, 'cfg')  # per-worktree configuration switched on
    make_repo(cfg, [('origin', 'git@github.com:example-org/demo.git')], branch='main')
    git('-C', cfg, '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-q',
        '--allow-empty', '-m', 'start')
    cfg_y, cfg_z = os.path.join(base, 'cfg-y'), os.path.join(base, 'cfg-z')
    git('-C', cfg, 'worktree', 'add', '-q', '-b', 'agent/y', cfg_y)
    git('-C', cfg, 'worktree', 'add', '-q', '-b', 'agent/z', cfg_z)
    git('-C', cfg, 'config', 'extensions.worktreeConfig', 'true')
    git('-C', cfg_y, 'config', '--worktree', 'core.sparseCheckout', 'false')  # as merge_landing
    git('-C', cfg_z, 'config', '--worktree', 'remote.origin.url', 'git@github.com:a/fork.git')
    gitdir_b = os.path.join(main_co, '.git', 'worktrees', 'wt-b')
    # review of #140: a remote whose URL is a relative path names another repository from
    # another folder (finding 3); `..` after a symlink in -C leaves for where the link points,
    # since git changes folder physically (finding 4)
    git('-C', main_co, 'remote', 'add', 'near', '../../remote.git')
    git('-C', main_co, 'remote', 'add', 'pushnear', 'git@github.com:example-org/demo.git')
    git('-C', main_co, 'config', 'remote.pushnear.pushurl', '../remote.git')
    os.symlink(other, os.path.join(wt_a, 'link'))
    a, b = '"%s"' % wt_a, '"%s"' % wt_b
    block = [
        ('git -C %s push origin main' % b, '    git push origin main\n'),
        ('git -C %s push -u origin agent/b' % b, '    git push -u origin agent/b\n'),
        ('git -C %s push origin agent/b:agent/b' % b, '    git push origin agent/b:agent/b\n'),
        ('git -C %s push origin --delete agent/old' % b,
         '    git push origin --delete agent/old\n'),
        ('git -C %s push --tags origin' % b, '    git push --tags origin\n'),
        ('git -C %s fetch origin' % b, '    git fetch origin\n'),
        ('git -C %s fetch --prune origin main' % b, '    git fetch --prune origin main\n'),
        ('git -C %s fetch --all' % b, '    git fetch --all\n'),
        ('git -C %s ls-remote origin' % b, '    git ls-remote origin\n'),
        ('git -C "%s" fetch origin' % main_co, '    git fetch origin\n'),
        ('git --git-dir="%s/.git" push origin agent/b' % main_co,
         '    git push origin agent/b\n'),
        ('git --git-dir "%s" fetch origin' % gitdir_b, '    git fetch origin\n'),
        ('cd %s && git push origin agent/b' % b, '    git push origin agent/b\n'),
        ('git -C %s push origin main 2>&1 | tail -3' % b, '    git push origin main\n'),
        ('git -C %s fetch origin && git -C %s log -1' % (b, b), '    git fetch origin\n'),
        # the session's own worktree: everything git does there is the same as a lone call
        ('git -C %s push' % a, '    git push\n'),
        ('git -C %s pull --ff-only' % a, '    git pull --ff-only\n'),
        ('git -C "%s/sub" push origin agent/a' % wt_a, '    git push origin agent/a\n'),
        ('git -C "%s/sub" push' % wt_a, '    git push\n'),
    ]
    passing = [
        # what is pushed or fetched depends on the other worktree's HEAD or upstream
        'git -C %s push' % b, 'git -C %s push origin' % b, 'git -C %s push origin HEAD' % b,
        'git -C %s push origin HEAD:main' % b, 'git -C %s push origin @:main' % b,
        'git -C %s push --follow-tags origin' % b, 'git -C %s fetch' % b,
        'git -C %s ls-remote' % b, 'git -C %s fetch --set-upstream origin main' % b,
        # pull changes the other worktree's files; a local branch as a fetch target
        'git -C %s pull origin main' % b, 'git -C %s fetch origin main:main' % b,
        'git --work-tree=%s --git-dir="%s" pull' % (b, gitdir_b),
        # FETCH_HEAD is each worktree's own
        'git -C %s fetch origin && git -C %s merge FETCH_HEAD' % (b, b),
        # options git reads in the folder, or that this guard does not know
        'git -c core.sshCommand=x -C %s push origin main' % b,
        'git -C %s -c push.default=current push origin main' % b,
        'git --no-pager -C %s push origin main' % b,
        'git -C %s push --receive-pack=x origin main' % b,
        'git -C %s push --frobnicate origin main' % b,
        # a path relative to the other folder
        'git -C %s push ../other main' % b, 'git -C "%s/sub" push ../x main' % wt_a,
        # another repository, submodules, a computed or missing folder
        'git -C "%s" push origin main' % other, 'git -C "%s" push origin agent/c' % wt_c,
        'git -C "$W" push origin main', 'git -C "%s/missing" push origin main' % base,
        # a remote URL or push URL relative to the folder (review of #140, finding 3)
        'git -C %s push near agent/b' % b, 'git -C %s push pushnear agent/b' % b,
        'git -C "%s/sub" push near agent/a' % wt_a, 'git -C %s ls-remote near' % b,
        # `..` after a symlink: git follows the link (finding 4)
        'git -C "%s/link/.." pull' % wt_a, 'git -C "%s/link/.." push origin main' % wt_a,
        'git -C "%s" -C link/.. pull' % wt_a,
        # `~` after `=` stays literal in the shell: the call as written fails
        'git --git-dir=~/x fetch origin',
    ]
    for command, expected in block:
        result = run(['--check', command, '--cwd', wt_a], claude)
        if result.returncode != 2 or expected not in result.stdout:
            failures.append('worktree BLOCK %r: rc %d, wanted %r in:\n%s%s' % (
                command, result.returncode, expected, result.stdout, result.stderr))
    for command in passing:
        result = run(['--check', command, '--cwd', wt_a], claude)
        if result.returncode != 0:
            failures.append('worktree PASS %r: rc %d:\n%s%s' % (
                command, result.returncode, result.stdout, result.stderr))
    # per-worktree configuration: a sparse-checkout key changes nothing for the network, a
    # remote of its own does
    result = run(['--check', 'git -C "%s" push origin agent/y' % cfg_y, '--cwd', cfg], claude)
    if result.returncode != 2 or '    git push origin agent/y\n' not in result.stdout:
        failures.append('sparse per-worktree key, not refused: %s' % result.stdout)
    result = run(['--check', 'git -C "%s" push origin agent/z' % cfg_z, '--cwd', cfg], claude)
    if result.returncode != 0:
        failures.append('own remote in config.worktree, refused: %s' % result.stdout)
    # configuration included per branch can give each worktree its own remote (review of #140)
    inc, inc_w = os.path.join(base, 'inc'), os.path.join(base, 'inc-w')
    make_repo(inc, [('origin', 'git@github.com:example-org/demo.git')], branch='main')
    git('-C', inc, '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-q',
        '--allow-empty', '-m', 'start')
    git('-C', inc, 'worktree', 'add', '-q', '-b', 'agent/w', inc_w)
    git('-C', inc, 'config', 'includeIf.onbranch:agent/w.path', 'fork.inc')
    result = run(['--check', 'git -C "%s" push origin agent/w' % inc_w, '--cwd', inc], claude)
    if result.returncode != 0:
        failures.append('includeIf onbranch, refused: %s' % result.stdout)
    return len(block) + len(passing) + 3 + hooks(base, run, claude, failures)


def hooks(base, run, claude, failures):
    """A push from another worktree runs its hooks in the session's worktree (review of #140,
    finding 2; the maintainer chose (b)): refused only under no hook, or the agentic-github-flow pre-push
    hook as some version of templates/pre-push wrote it, with both worktrees equally exempt from
    its personal-data check."""
    hk, hk_a, hk_b = (os.path.join(base, n) for n in ('hk', 'hk-a', 'hk-b'))
    make_repo(hk, [('origin', 'git@github.com:example-org/demo.git')], branch='main')
    git('-C', hk, '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-q',
        '--allow-empty', '-m', 'start')
    for path, branch in ((hk_a, 'agent/a'), (hk_b, 'agent/b')):
        git('-C', hk, 'worktree', 'add', '-q', '-b', branch, path)
    hook_dir = os.path.join(hk, '.git', 'hooks')
    with open(TEMPLATE_PRE_PUSH, 'rb') as handle:
        template = handle.read()

    def install(name, data):
        for old in ('pre-push', 'reference-transaction'):
            if os.path.exists(os.path.join(hook_dir, old)):
                os.remove(os.path.join(hook_dir, old))
        if name:
            with open(os.path.join(hook_dir, name), 'wb') as handle:
                handle.write(data)

    def settings(name, folders):
        folder = os.path.join(base, name)
        os.makedirs(os.path.join(folder, 'agentic-github-flow'))
        with open(os.path.join(folder, 'agentic-github-flow', 'exempt-dirs'), 'w') as handle:
            handle.write(''.join(f + '\n' for f in folders))
        return folder

    only_b, both = settings('xdg-only-b', [hk_b]), settings('xdg-both', [hk_a, hk_b])
    only_a = settings('xdg-only-a', [hk_a])
    push = 'git -C "%s" push origin agent/b' % hk_b
    # the session's own worktree through --git-dir from another folder: git runs the hooks
    # there (second review of #140, finding 2)
    out = os.path.join(base, 'hk-out')
    os.makedirs(out)
    own = 'git -C "%s" --git-dir="%s" push origin agent/a' % (
        out, os.path.join(hk, '.git', 'worktrees', 'hk-a'))
    out_sub = os.path.join(base, 'hk-out-sub')
    os.makedirs(out_sub)
    with open(os.path.join(out_sub, '.gitmodules'), 'w') as handle:
        handle.write('[submodule "x"]\n\tpath = x\n\turl = ../x\n')
    own_sub = 'git -C "%s" --git-dir="%s" fetch origin' % (
        out_sub, os.path.join(hk, '.git', 'worktrees', 'hk-a'))
    cases = [  # (hook, its content, XDG_CONFIG_HOME or None, command, refused[, project])
        (None, b'', None, push, True),
        ('pre-push', template, None, push, True),
        ('pre-push', template, both, push, True),
        ('pre-push', template, only_b, push, False),     # the lone call would skip the check
        ('pre-push', template + b'test -e BROKEN && exit 1\n', None, push, False),
        ('pre-push', b'#!/bin/sh\ntest -e BROKEN && exit 1\nexit 0\n', None, push, False),
        ('pre-push', template, None, 'git -C "%s" fetch origin' % hk_b, True),
        ('reference-transaction', b'#!/bin/sh\nexit 0\n', None,
         'git -C "%s" fetch origin' % hk_b, False),
        ('pre-push', template, None, 'git --work-tree="%s" push origin agent/a' % hk_b, False),
        (None, b'', None, own, True),
        ('pre-push', template, None, own, True),
        ('pre-push', template, only_a, own, False),      # the hook in hk-out is not exempt
        ('pre-push', b'#!/bin/sh\nexit 0\n', None, own, False),
        # alike only with CLAUDE_PROJECT_DIR, which the push from Bash lacks (finding 3)
        ('pre-push', template, only_a, push, False, hk),
        ('pre-push', template, only_a, push, False),
        ('pre-push', template, both, push, True, hk_a),
        # git reads .gitmodules in the folder it runs in (third review of #140)
        (None, b'', None, own_sub, False),
    ]
    for name, data, xdg, command, refused, *project in cases:
        install(name, data)
        result = run(['--check', command, '--cwd', hk_a], claude,
                     **({'xdg': xdg} if xdg else {}),
                     extra={'CLAUDE_PROJECT_DIR': project[0]} if project else None)
        if result.returncode != (2 if refused else 0):
            failures.append('hook %s (%s), %s: rc %d:\n%s%s' % (
                name, xdg and os.path.basename(xdg), command, result.returncode, result.stdout,
                result.stderr))
    install(None, b'')
    return len(cases)


def run_all(tmp):
    root = os.path.join(tmp, 'with space')
    proj = os.path.join(root, 'proj')            # a project with remote-run scripts
    proj_wt = os.path.join(root, 'proj-worktrees', 'task')
    lab = os.path.join(root, 'lab')
    scripts = ['bash "%s/proj*/tools/remote/%s.sh"*' % (root, s) for s in ('wait', 'status', 'run')]
    scripts.append('bash "%s/bin/remote-ssh"*' % lab)
    tool = os.path.join(tmp, 'plainroot', 'tool')  # a script path without a space
    scripts += ['bash "%s/remote-x.sh"*' % tool, 'bash %s/other.sh *' % tool]

    def settings(name, entries, enabled=True):
        folder = os.path.join(tmp, name)
        os.makedirs(folder)
        sandbox = {'excludedCommands': entries}
        if enabled is not None:
            sandbox['enabled'] = enabled
        with open(os.path.join(folder, 'settings.json'), 'w') as handle:
            json.dump({'sandbox': sandbox}, handle)
        return folder

    full = settings('claude-full', CORE + scripts)
    core = settings('claude-core', CORE)
    off = settings('claude-off', CORE + scripts, enabled=False)
    unset = settings('claude-unset', CORE + scripts, enabled=None)
    empty = os.path.join(tmp, 'claude-none')
    os.makedirs(empty)
    xdg = os.path.join(tmp, 'xdg')
    os.makedirs(os.path.join(xdg, 'agentic-github-flow'))
    with open(os.path.join(xdg, 'agentic-github-flow', 'sandbox-scripts'), 'w') as handle:
        handle.write('# scripts that find their own folder\n%s/proj*/tools/remote/*.sh\n'
                     'relative/ignored.sh\n' % root)
    no_xdg = os.path.join(tmp, 'xdg-none')

    repo = os.path.join(root, 'repo')
    make_repo(repo, [('origin', 'git@github.com:example-org/demo.git')])
    other_repo = os.path.join(root, 'other')
    make_repo(other_repo, [('origin', 'https://github.com/example-org/other.git')])
    fork = os.path.join(root, 'fork')
    make_repo(fork, [('origin', 'git@github.com:someone/demo.git'),
                     ('upstream', 'git@github.com:example-org/demo.git')])
    resolved = os.path.join(root, 'resolved')
    make_repo(resolved, [('origin', 'git@github.com:someone/demo.git'),
                         ('upstream', 'git@github.com:example-org/demo.git')])
    git('-C', resolved, 'config', 'remote.upstream.gh-resolved', 'base')
    enterprise = os.path.join(root, 'enterprise')
    make_repo(enterprise, [('origin', 'git@github.example.com:team/app.git')])
    tracking = os.path.join(root, 'tracking')
    make_repo(tracking, [('origin', 'git@github.com:example-org/demo.git')])
    git('-C', tracking, 'config', 'branch.agent/x.merge', 'refs/heads/feature-y')
    plain = os.path.join(root, 'plain')
    elsewhere = os.path.join(root, 'elsewhere')
    for folder in (plain, elsewhere, os.path.join(proj, 'tools', 'remote'), proj_wt,
                   os.path.join(lab, 'bin'), os.path.join(root, 'other-x', 'x'), tool,
                   os.path.join(proj, 'data')):
        os.makedirs(folder, exist_ok=True)
    os.symlink(os.path.join(root, 'other-x', 'x'), os.path.join(root, 'link'))
    with open(os.path.join(proj_wt, 'input.txt'), 'w') as handle:
        handle.write('x\n')
    home = os.path.expanduser('~')
    for name, line in (('status.sh', '#!/bin/bash'), ('run.sh', '#!/usr/bin/env python3')):
        with open(os.path.join(proj, 'tools', 'remote', name), 'w') as handle:
            handle.write(line + '\necho\n')

    q = '"%s"' % repo
    D = '"%s' % repo  # the start of a quoted absolute path into the scratch repository
    O = 'example-org/demo'

    block = [
        # gh: -R right after the subcommand, the branch where a read-only pr selector is optional
        ("cd %s && gh issue view 29 --json body --jq '.body' | head -300" % q,
         "gh issue view -R %s 29 --json body --jq '.body'" % O),
        ('cd %s && gh pr create --title "a b" --body-file b.md' % q,
         'gh pr create -R %s --head agent/x --title "a b" --body-file %s/b.md"' % (O, D)),
        ('cd %s && gh pr view 5 --repo example-org/other' % q,
         '    gh pr view 5 --repo example-org/other\n'),
        ('cd %s && gh issue list -Rexample-org/x' % q, '    gh issue list -Rexample-org/x\n'),
        ('cd %s && gh pr checks' % q, 'gh pr checks agent/x -R %s' % O),
        ('cd %s && gh pr view --json title' % q, 'gh pr view agent/x -R %s --json title' % O),
        ('cd %s && gh pr diff' % q, 'gh pr diff agent/x -R %s' % O),
        ('cd %s && gh pr merge 7 --squash' % q, 'gh pr merge -R %s 7 --squash' % O),
        ('cd %s && gh issue list -- --foo' % q, 'gh issue list -R %s -- --foo' % O),
        ("cd %s && gh api repos/{owner}/{repo}/pulls --jq '.[].number'" % q,
         "gh api repos/%s/pulls --jq '.[].number'" % O),
        ('cd %s && gh api "repos/{owner}/{repo}/issues/$N" --jq .title' % q,
         'gh api "repos/%s/issues/$N" --jq .title' % O),
        ('cd %s && gh pr view --comments 5' % q, 'gh pr view -R %s --comments 5' % O),
        ('cd %s && gh issue create --title "-Rough draft" --body x' % q,
         'gh issue create -R %s --title "-Rough draft" --body x' % O),
        ('cd %s && gh release create v1 dist/a.zip' % q,
         'gh release create -R %s v1 %s/dist/a.zip"' % (O, D)),
        ('cd %s && gh release create v1 --title Rel1 -n x --target main dist/a.zip' % q,
         'gh release create -R %s v1 --title Rel1 -n x --target main %s/dist/a.zip"' % (O, D)),
        ('cd %s && gh secret set FOO -f vars.env' % q,
         'gh secret set -R %s FOO -f %s/vars.env"' % (O, D)),
        ('cd %s && gh repo view --json name' % q, 'gh repo view %s --json name' % O),
        ('cd %s && gh repo archive --yes' % q, 'gh repo archive %s --yes' % O),
        ('cd %s && gh auth status' % q, '    gh auth status\n'),
        ('cd %s && f=/tmp/body.md && gh issue comment 5 --body-file "$f"' % q,
         'gh issue comment -R %s 5 --body-file /tmp/body.md' % O),
        ('cd %s && gh pr create --title t --body "$(cat <<\'EOF\'\nit\'s `x`\nEOF\n)" --base main'
         % q, 'gh pr create -R %s --head agent/x --title t --body-file "<file>" --base main' % O),
        ('cd %s && gh issue comment 5 --body "$(cat <<\'EOF\'\nhi\nEOF\n)" --edit-last | tail -3'
         % q, 'gh issue comment -R %s 5 --body-file "<file>" --edit-last\n' % O),
        ('cd %s && gh issue comment 5 --body "$(cat notes/b.md)"' % q,
         'gh issue comment -R %s 5 --body-file %s/notes/b.md"' % (O, D)),
        ('cd %s && gh run download 7 -D out' % q, 'gh run download -R %s 7 -D %s/out"' % (O, D)),
        ('cd %s && gh release upload v1 dist/app.zip' % q,
         'gh release upload -R %s v1 %s/dist/app.zip"' % (O, D)),
        ('cd %s && gh issue list && gh pr list -L 5' % q, 'gh pr list -R %s -L 5' % O),
        ('cd %s && ./build.sh $(nproc) && gh pr list' % q, '    gh pr list -R %s\n' % O),
        # gh's own choice among several remotes: the one marked gh-resolved
        ('cd "%s" && gh issue list' % resolved, 'gh issue list -R %s' % O),
        # a second cd later in the call moves the folder (Fable audit finding 1)
        ('cd %s && gh issue view 5 && cd "%s" && gh pr list' % (q, other_repo),
         'gh pr list -R example-org/other'),
        ('cd %s && gh issue view 5 && cd ../other && gh pr list' % q,
         'gh issue view -R %s 5' % O),
        ('cd %s && gh issue view 5 && cd ../other && gh pr list' % q,
         'gh pr list -R example-org/other'),
        ('true && cd %s && gh issue view 5 | cat' % q, 'gh issue view -R %s 5\n' % O),
        ('cd %s && gh pr create -R %s --title t --body b | cat' % (q, O),
         '    gh pr create --head agent/x -R %s --title t --body b\n' % O),  # (5)
        # an uncertain cd takes nothing from what precedes it, a `{ }` group nothing at all
        ('cd %s && gh issue view 5 && cd ../other; git status' % q, 'gh issue view -R %s 5\n' % O),
        ('cd %s && { echo a; echo b; } > b.md && gh issue comment 5 --body-file b.md' % q,
         'gh issue comment -R %s 5 --body-file' % O),
        ('cd "%s" && true && cd %s; cd %s; gh issue view 5' % (plain, q, q),
         'gh issue view -R %s 5\n' % O),
        ('cd %s && echo "$(echo "a # b")" && gh pr list' % q, '    gh pr list -R %s\n' % O),
        ('cd %s && gh pr new --title t --body b' % q, 'gh pr new -R %s --head agent/x --title' % O),
        # naming a branch does not switch it (third review of #270)
        ('cd %s && git branch --show-current && gh pr view' % q, 'gh pr view agent/x -R %s\n' % O),
        ('cd %s && git commit -m "new branch, no checkout" && gh pr create --title t --body b' % q,
         'gh pr create -R %s --head agent/x --title t --body b\n' % O),
        # git network next to another network command: gh's lone form, the other counted
        ('cd %s && gh pr list && git push origin agent/x' % q,
         '    gh pr list -R %s\n    (and 1 more, with no form that leaves the sandbox)\n' % O),
        # ssh, scp, rsync: local paths absolute
        ("cd %s && ssh -o ConnectTimeout=5 box 'ls ~' | head" % q,
         "    ssh -o ConnectTimeout=5 box 'ls ~'\n"),
        ('cd %s && ssh -F cfg/ssh -i k box uptime' % q,
         'ssh -F %s/cfg/ssh" -i %s/k" box uptime' % (D, D)),
        ('cd %s && ssh -E ssh.log box uptime' % q, 'ssh -E %s/ssh.log" box uptime' % D),
        ('cd %s && ssh -o IdentityFile=/keys/k box uptime' % q,
         '    ssh -o IdentityFile=/keys/k box uptime\n'),
        ('cd %s && scp -P 22 -i k.pem out/a.txt host:/tmp/' % q,
         'scp -P 22 -i %s/k.pem" %s/out/a.txt" host:/tmp/' % (D, D)),
        ('cd %s && rsync -a -e "ssh -p 22" ./dir/ host:x/' % q,
         'rsync -a -e "ssh -p 22" %s/dir/" host:x/' % D),
        ('cd %s && rsync -a --exclude target --exclude-from=ex.txt --link-dest ../prev d/ host:x/'
         % q, 'rsync -a --exclude target "--exclude-from=%s/ex.txt" --link-dest ../prev %s/d/" '
              'host:x/' % (repo, D)),
        # cd spellings
        ('cd %s && gh issue view 3' % repo.replace(' ', '\\ '), 'gh issue view -R %s 3' % O),
        ("cd '%s' ; gh issue view 3" % repo, 'gh issue view -R %s 3' % O),
        ('cd "%s" && cd repo && gh issue view 3' % root, 'gh issue view -R %s 3' % O),
        ('cd "%s" && cd ../plain && ssh box uptime' % plain, '    ssh box uptime\n'),
        # scripts with an excluded `bash "<path>"` entry, listed in sandbox-scripts: after a cd
        ('cd "%s" && tools/remote/status.sh lane2 2>&1 | head -12' % proj_wt,
         'bash "%s/tools/remote/status.sh" lane2' % proj_wt),
        ('cd "%s"; git status --short | head -3; tools/remote/wait.sh lane2 HEAD' % proj_wt,
         'bash "%s/tools/remote/wait.sh" lane2 HEAD' % proj_wt),
        ('cd "%s" && bash tools/remote/wait.sh lane1 g2' % proj,
         'bash "%s/tools/remote/wait.sh" lane1 g2' % proj),
        # ... and without a cd, in another form than the entry's
        ('"%s/tools/remote/wait.sh" lane1 g3' % proj_wt,
         'bash "%s/tools/remote/wait.sh" lane1 g3' % proj_wt),
        ('%s/tools/remote/wait.sh lane1' % proj_wt.replace(' ', '\\ '),
         'bash "%s/tools/remote/wait.sh" lane1' % proj_wt),
        ("bash '%s/tools/remote/wait.sh' lane1" % proj_wt,
         'bash "%s/tools/remote/wait.sh" lane1' % proj_wt),
        ('bash "%s/tools/remote/status.sh" lane1 | tail -5' % proj,
         'bash "%s/tools/remote/status.sh" lane1' % proj),
        ('echo go; bash "%s/tools/remote/wait.sh" lane1' % proj_wt,
         'bash "%s/tools/remote/wait.sh" lane1' % proj_wt),
        ('"%s/bin/remote-ssh" uptime' % lab, 'bash "%s/bin/remote-ssh" uptime' % lab),
        # loose matches of an entry with a middle `*`: these run outside the sandbox today
        ('bash "%s/proj-worktrees/../x/tools/remote/run.sh" lane1' % root,
         'matches an excluded command only loosely'),
        ('bash "%s/proj/evil.sh" "/tools/remote/wait.sh"' % root,
         'matches an excluded command only loosely'),
        # a `*` spanning a substitution (review of #20)
        ('bash "%s/proj$(id)/tools/remote/run.sh" x' % root, 'only loosely'),
        ('bash "%s/proj`id`/tools/remote/run.sh" x' % root, 'only loosely'),
        ('bash "%s/proj${X:-}/tools/remote/run.sh" x' % root, 'only loosely'),
        # a script at a path without a space, entries written quoted or plain
        ('%s/remote-x.sh a' % tool, 'bash "%s/remote-x.sh" a' % tool),
        ('"%s/other.sh" b' % tool, '    bash %s/other.sh b\n' % tool),
        # paths the shell expands the same from any folder, or variables with a literal value
        ('cd %s && scp ~/notes.txt host:/tmp/' % q, '    scp ~/notes.txt host:/tmp/\n'),
        ('cd %s && gh issue comment 5 --body "$(cat ~/body.md)"' % q,
         '--body-file %s/body.md' % home),
        ('f=~/b.md && cd %s && gh issue comment 5 --body-file "$f"' % q,
         '--body-file %s/b.md' % home),
        ('cd %s && gh workflow run ci.yml -F config=@inputs.json' % q,
         '"config=@%s/inputs.json"' % repo),
        ('cd %s && gh api repos/{owner}/{repo}/issues -F body=@-' % q, '-F body=@-\n'),
        ('cd %s && gh pr merge 5 --squash' % q, 'gh pr merge -R %s 5 --squash' % O),
        ('cd %s && gh issue comment 5 -F "$HOME/b.md"' % q,
         'gh issue comment -R %s 5 -F "$HOME/b.md"' % O),
        # a backtick in a gh body or title keeps the call inside, even in single quotes (#208,
        # measured on Claude Code 2.1.322): the body goes through --body-file, without a cd too
        ("gh issue comment 5 --body 'a `x` b'",
         '    gh issue comment 5 --body-file "<file>"\n'),
        ("gh issue comment 5 --body 'a `x` b'", 'a backtick, even in single quotes'),
        ('gh pr review 5 -b "see \\`x\\`" --approve',
         '    gh pr review 5 --body-file "<file>" --approve\n'),
        ("gh issue create --title t --body='a `x`' -l bug",
         '    gh issue create --title t --body-file "<file>" -l bug\n'),
        ("gh pr merge 5 --squash -b'a `x`'", '    gh pr merge 5 --squash --body-file "<file>"\n'),
        # a title, which has no file option, becomes a placeholder the agent fills in itself
        # without backticks (the maintainer's choice (b) after review round 7)
        ("gh pr create --head agent/x --title 'Fix `x` now' --body-file b.md",
         "    gh pr create --head agent/x --title '<title>' --body-file b.md\n"),
        ("gh issue edit 5 -t 'a `b`' --body '`c`'",
         '    gh issue edit 5 -t \'<title>\' --body-file "<file>"\n'),
        ("gh issue edit 5 -t 'a `b`'",
         "title in `'<title>'`, without backticks"),
        ("cd %s && gh issue comment 5 --body 'a `x`'" % q,
         '    gh issue comment -R %s 5 --body-file "<file>"\n' % O),
        ("cd %s && gh pr list && gh issue comment 5 --body 'a `x`' --jq '`'" % q,
         '    gh pr list -R %s\n' % O),  # the form that runs outside comes first
        # ... and in a gh part the body rewrite did not touch (review of #227)
        ("gh issue comment 5 --body 'a `x`' && gh pr view 5 --jq '`'",
         '    (and 1 more, with no form that leaves the sandbox)\n'),
        ("gh issue create -e --body 'a `x`'", '    gh issue create -e --body-file "<file>"\n'),
        # a short switch of the subcommand (gh 2.101.0 --help) that takes a value elsewhere
        ('gh pr review 5 -r -b "needs \\`x\\`"', '    gh pr review 5 -r --body-file "<file>"\n'),
        ("gh pr review 5 -a -b 'see `x`'", '    gh pr review 5 -a --body-file "<file>"\n'),
        ("gh pr merge 5 -s -b 'see `x`'", '    gh pr merge 5 -s --body-file "<file>"\n'),
        ("gh issue comment 5 -w -b 'see `x`'", '    gh issue comment 5 -w --body-file "<file>"\n'),
        ("gh pr merge 5 -m -b 'see `x`'", '    gh pr merge 5 -m --body-file "<file>"\n'),
        ("gh release create v1 -p -t 'a `b`'", "    gh release create v1 -p -t '<title>'\n"),
        # grouped short flags (pflag): switches, then `-b`/`-t` with its value apart or attached
        ("gh pr review 5 -rb 'see `x`'", '    gh pr review 5 -r --body-file "<file>"\n'),
        ("gh release create v1 -pt 'a `b`'", "    gh release create v1 -p -t '<title>'\n"),
        ("gh pr review 5 -rb'see `x`'", '    gh pr review 5 -r --body-file "<file>"\n'),
        ("gh pr merge 5 -dsb='see `x`'", '    gh pr merge 5 -ds --body-file "<file>"\n'),
        ("gh pr comment 5 -wb 'see `x`'", '    gh pr comment 5 -w --body-file "<file>"\n'),
        # every title spelling of review rounds 3 to 7 is refused without naming the title: one
        # rewritten here could expand otherwise, so the agent writes it itself
        (r'gh pr create --head agent/x --title "Fix \`x\` now" --body-file b.md',
         "    gh pr create --head agent/x --title '<title>' --body-file b.md\n"),
        (r'gh issue edit 5 -t "cost \$5 \`x\`"', "    gh issue edit 5 -t '<title>'\n"),
        (r'gh issue edit 5 --title="Fix \`x\`"', "    gh issue edit 5 --title '<title>'\n"),
        (r'gh issue edit 5 -t "Release $VERSION: fix \`x\`"', "    gh issue edit 5 -t '<title>'\n"),
        (r'gh release create v1 -pt"a \`b\` $c"', "    gh release create v1 -p -t '<title>'\n"),
        (r'gh issue edit 5 "--title=Fix \`x\` now"', "    gh issue edit 5 --title '<title>'\n"),
        (r'gh release create v1 "-pta \`b\`"', "    gh release create v1 -p -t '<title>'\n"),
        (r'gh issue edit 5 -t \` -l bug', "    gh issue edit 5 -t '<title>' -l bug\n"),
        (r'gh issue edit 5 "-t\`" -l bug', "    gh issue edit 5 -t '<title>' -l bug\n"),
        (r'gh issue edit 5 -t "\`$\`HOME"', "    gh issue edit 5 -t '<title>'\n"),
        (r'gh issue edit 5 -t "price $\`5\`"', "    gh issue edit 5 -t '<title>'\n"),
        (r"gh issue edit 5 -t $\`'a'", "    gh issue edit 5 -t '<title>'\n"),
        (r'gh issue edit 5 -t~\`x\`', "    gh issue edit 5 -t '<title>'\n"),
        (r'gh issue edit 5 -t f\`*', "    gh issue edit 5 -t '<title>'\n"),
        (r'gh issue edit 5 -t \`x\`${VERSION%.*} -l bug',
         "    gh issue edit 5 -t '<title>' -l bug\n"),
        (r'gh issue edit 5 -t {1.\`.3} -l bug', "    gh issue edit 5 -t '<title>' -l bug\n"),
        (r'gh issue edit 5 --title=\`#208\` -l bug',
         "    gh issue edit 5 --title '<title>' -l bug\n"),
        ('gh issue edit 5 --title "Fix `x` now"', "    gh issue edit 5 --title '<title>'\n"),
        # too long to parse, and holding the start of an entry with a middle `*` (re-review)
        ('bash "%s/proj/../evil/tools/remote/run.sh" ' % root + 'a' * 32000,
         'longer than 32000 characters'),
    ]
    # kind 5 (#135): refused as written, passed when the call asks to leave the sandbox
    kept = [
        ('gh issue view 5 | head', '    gh issue view 5\n'),
        ("gh pr view 5 --json title | python3 -c 'pass'", '    gh pr view 5 --json title\n'),
        ('gh pr diff 5 > out.txt', '    gh pr diff 5\n'),
        ('gh pr view 5 2>/dev/null; true', '    gh pr view 5\n'),
        ('x=$(gh pr view 5 --json state --jq .state); echo "$x"',
         '    gh pr view 5 --json state --jq .state\n'),
        ('echo "$(gh pr list -L 3)"', '    gh pr list -L 3\n'),
        ('make test && gh pr checks 5', '    gh pr checks 5\n'),
        ('for n in 12 13; do gh issue view $n; done', '    gh issue view 12\n'),
        ('for n in 1 2; do [ $n = 2 ] && gh issue close $n; done', '    gh issue close $n\n'),
        ('for n in $(seq 3); do gh issue view $n; done', "Write a variable's value in literally."),
        ('if gh pr view 5; then echo yes; fi', '    gh pr view 5\n'),
        ('timeout 60 gh pr checks 5 --watch', '    gh pr checks 5 --watch\n'),
        ("gh issue comment 5 --body-file - <<'EOF'\nhi\nEOF",
         '    gh issue comment 5 --body-file "<file>"\n'),
        ('echo hi | gh issue comment 5 --body-file -',
         '    gh issue comment 5 --body-file "<file>"\n'),
        ("gh issue comment 5 --body 'a `x`' > out.txt", '    gh issue comment 5 --body-file'),
        ('cd %s && gh pr list | python3 x.py' % q, '    gh pr list -R %s\n' % O),
        ('cd %s && gh pr list | sort -o out.txt' % q, '    gh pr list -R %s\n' % O),
        ("cd %s && gh pr view 5 | sed -n 's/a/b/w out.txt'" % q, 'gh pr view -R %s 5\n' % O),
        ("cd %s && gh issue comment 5 --body-file - <<'EOF'\nhi\nEOF" % q,
         'gh issue comment -R %s 5 --body-file "<file>"\n' % O),
        ('cd %s && for n in 1 2; do gh issue view $n; done' % q, 'gh issue view -R %s 1\n' % O),
        ('cd %s || exit 1; gh issue view 5' % q, 'gh issue view -R %s 5\n' % O),
        ('cd %s && ( gh issue view 5 )' % q, 'gh issue view -R %s 5\n' % O),
        ('cd %s && gh issue view 5 && cd - && gh pr list' % q, 'gh issue view -R %s 5\n' % O),
        # the repository is named in the call: no need to know the folder's
        ('cd "%s" && gh pr list -R example-org/x | python3 x.py' % plain,
         '    gh pr list -R example-org/x\n'),
        ('cd "%s" && gh api repos/example-org/x/pulls | python3 x.py' % plain,
         '    gh api repos/example-org/x/pulls\n'),
        # the order and the conditions of the call stay (review of #270, 1)
        ('make test && gh pr merge 5 --squash', 'same order, each under the condition it had in the call'),
        ('gh pr view agent/x 2>/dev/null || gh pr create --title t --body b --head agent/x',
         'each under the condition it had in the call'),  # `||`: only if the first failed
        ('gh pr checks 5 | cat; gh pr merge 5', '    gh pr checks 5\n    gh pr merge 5\n'),
        # a folder counts where the cd surely ran, or in the chain behind it (3)
        # a variable no longer certain stays, with the note (4)
        ('if [ -f zz ]; then n=5; fi; gh issue close $n | cat', '    gh issue close $n\n'),
        ('false && n=5; gh issue close $n | cat', '    gh issue close $n\n'),
        ('for n in 1 2; do sleep 1; done; gh issue close $n', '    gh issue close $n\n'),
        ('(n=5); gh issue close $n | cat', '    gh issue close $n\n'),
        ('x=$(false) && n=5; gh issue close $n | cat', '    gh issue close $n\n'),
        ('n=5; gh issue close $n | cat', '    gh issue close 5\n'),
        ('true && n=5 && gh issue close $n | cat', '    gh issue close $n\n'),
        # second review of #270: a value the shell would split, an input a lone call lacks, a
        # body in the session's folder, a text that is no command
        ("F='--state all'; gh pr list $F | cat", '    gh pr list $F\n'),
        ('cat ids | while read n; do gh issue comment $n --body-file -; done',
         '    gh issue comment $n --body-file "<file>"\n'),
        ('cd %s && gh api repos/:owner/:repo/pulls | python3 x' % q, '    gh api repos/%s/pulls\n' % O),
        ("gh pr create --title t --body \"$(cat <<'EOF'\nit's gh\nEOF\n)\"",
         '    gh pr create --title t --body-file "<file>"\n'),
        ('cd %s && x=$(gh pr view 5); cd "%s"; echo "$x"' % (q, plain), 'gh pr view -R %s 5\n' % O),
        ('gh auth status | cat', 'fails. Run as its own call, sandbox on:\n    gh auth status\nOther'),
        ("make x # it's; gh pr merge 5\ngh pr list", '    gh pr list\n'),  # (6)
        ("cat > c.md <<'EOF'\nset GH_TOKEN=x\nEOF\ngh issue comment 5 --body-file c.md",
         '    gh issue comment 5 --body-file c.md\n'),
        # an unquoted brace beside a quote keeps even a lone call inside: named in quotes
        ('gh api repos/{owner}/{repo}/pulls -q ".[0]"',
         '    gh api "repos/{owner}/{repo}/pulls" -q ".[0]"\n'),
    ]
    if repo.startswith(os.path.expanduser('~') + '/'):
        block.append(('cd "$HOME/%s" && gh issue view 3' % repo[len(os.path.expanduser('~')) + 1:],
                      'gh issue view -R %s 3' % O))

    passing = [
        # already a lone excluded call, or no network at all
        'gh issue view 5', 'ssh box uptime', 'gh api repos/{owner}/{repo}/pulls',
        'gh api "repos/{owner}/{repo}/pulls" -q ".[0]"', 'gh pr view 5 2>&1; gh pr list',
        # kind 5 leaves what works inside or was not measured (#135)
        'gh pr view --help | head', 'gh --version; true', 'gh help api | head',
        'export GH_CONFIG_DIR=/tmp/x; gh pr list | head', 'gh() { :; }; gh pr list | head',
        'ssh box uptime | head', 'echo gh pr list | cat', "cat <<'EOF'\ngh pr list\nEOF",
        # second review of #270: a here-document's text is no command, a folder whose cd failed
        "git commit -m \"$(cat <<'EOF'\nFix it's\n\ngit push origin main is refused\nEOF\n)\"",
        "git commit -m \"$(cat <<'EOF'\ngh pr merge 7 now runs alone\nEOF\n)\" && ls",
        'cd %s || { echo no; gh issue close 5; exit 1; }' % q,
        'if ! cd %s; then gh issue close 5; fi' % q, 'until cd %s; do gh issue close 5; done' % q,
        'case $x in\n(a)\ncd %s\n;;\n(b)\ngh issue close 5\n;;\nesac' % q,
        'if true; then cd %s; gh issue close 5; fi' % q,
        'cd "%s/gone"; gh issue close 5 -R a/b | python3 x' % root,
        'cd %s && git switch -c new && gh pr create --title t --body b' % q,
        'cd %s && git checkout main; gh pr view | python3 x' % q,
        'cd %s && git -C . switch -c new && gh pr create --title t --body b' % q,
        'cd %s && git branch -m new && gh pr create --title t --body b' % q,
        'x="$(export GH_TOKEN=y; gh pr list)"; echo "$x"',
        'unset GITHUB_TOKEN && gh pr merge 5', 'cd %s && unset GITHUB_TOKEN && gh pr list' % q,
        'export GH_TOKEN; gh pr list | cat', 'f() {\ngh pr merge 5\n}\nls',
        'cd "%s" && gh pr new -R example-org/demo --title t --body b' % fork,
        'cd "%s" && gh pr new --title t --body b' % fork, 'cat t | gh secret set FOO',
        'cd %s && test -f x && { ls; cd "%s"; }; gh issue close 5' % (q, other_repo),
        'gh version | head -1', 'git push -h | head', 'git ls-remote --get-url origin | cat',
        'export GITHUB_TOKEN=x; gh pr list | head', 'cd %s && export GH_TOKEN=x; gh pr list' % q,
        # a comment is no command (review of #270, 6)
        'make test  # build first; git push origin agent/x later', '# later; gh pr merge 5\nls',
        'ls # later (gh issue view 5)',
        # the shell's folder is not certain: no repository is named (3), nor a head branch (5)
        'cd %s || cd "%s"; gh issue close 5 | cat' % (q, other_repo),
        'if [ -d x ]; then cd %s; else cd "%s"; fi; gh issue close 5' % (q, other_repo),
        'true && cd %s; gh issue close 5' % q, 'f() { cd %s; }; gh issue close 5 | cat' % q,
        'f() {\ncd %s\n}\ngh issue close 5' % q, 'ls | cd %s; gh issue close 5' % q,
        'cd %s || gh issue close 5' % q, 'eval "cd %s"; gh issue close 5' % repo,
        'case $x in\na)\ncd %s\n;;\nb)\ngh issue close 5\n;;\nesac' % q,
        '{ cd %s; }; gh issue close 5' % q, 'cd %s && true && cd ../x; gh issue close 5' % q,
        'while read d; do gh --version; cd %s; done; gh issue close 5' % q,
        'cd "%s" && gh pr create -R example-org/demo --title t --body b' % fork,
        # ... and what has no faithful lone form: no command is better than a wrong one
        'cd "$X" && gh pr list | python3 x.py', 'gh issue close 5 --comment "$(cat c.md)"',
        'cd %s && git fetch origin | python3 x.py' % q,
        'git -C %s fetch origin 2>&1 | tail -3' % q,
        # #208: a body through a file, a body or title without a backtick, a backtick outside
        # gh, and -b/-t where they are not a body or title (a branch, an output template)
        'gh issue comment 5 --body-file b.md', "gh issue comment 5 --body 'plain text'",
        "gh pr create --title 'a b' --body x --head agent/x", "echo 'a `x`'",
        "git commit -m 'fix `x`'", "gh run list -b 'a`b'", "gh issue view 5 -t '{{.title}}`'",
        "gh issue comment 5 --body 'a `x`' --jq '`'",
        "cd %s && gh pr view 5 --jq '`'" % q,  # no form runs outside: it keeps its backtick
        # another flag's value is not a body, in a group too (`-dm` ends in --milestone)
        "gh issue create --type '-b`x`' --body x", "gh pr create -dm '-b`x`' --body x",
        # an escaped `$` in double quotes is a literal folder or file, not a variable (round 4)
        r'cd %s && ssh -i "\$k" box uptime' % q,
        'bash "%s/tools/remote/wait.sh" lane x' % proj_wt,
        'bash "%s/tools/remote/wait.sh" lane x 2>&1' % proj_wt,
        'bash "%s/tools/remote/wait.sh" a && bash "%s/tools/remote/status.sh" b' % (proj_wt, proj),
        'bash "%s/tools/remote/wait.sh" a && gh pr list' % proj_wt,
        '"%s/tools/remote/wait.sh" lane x' % repo,          # no entry for this path
        'bash "%s/tools/remote/lib.sh" x' % proj,            # no entry for this script
        'cd %s && tools/remote/wait.sh x' % q,               # a script with no entry
        'bash "%s/bin/remote-ssh" uptime' % lab, 'cd %s && ./configure && make' % q,
        'git -C %s push origin main' % q, 'cd %s && git status && git log -1' % q,
        'cd %s && git fetch origin 2>&1 | tail -2; git status' % q,  # git for another folder only
        'cd %s && git -C sub push origin main' % q, 'cd %s && python3 tools/x.py | head' % q,
        'cd %s && cargo test' % q, 'cd %s && rsync -a assets/ build/assets/' % q,
        'cd %s && scp a.txt b.txt' % q,
        # gh cannot be pointed at the same repository from another folder
        'cd "%s" && gh issue view 1' % plain, 'cd "%s" && gh api repos/{owner}/{repo}' % plain,
        'cd "%s" && gh issue list' % fork,               # two remotes, none marked: gh would ask
        'cd "%s" && gh pr list' % enterprise,            # not github.com
        'cd %s && gh repo rename x' % q, 'cd %s && gh frobnicate' % q,
        'cd %s && gh pr checkout 5' % q, 'cd %s && gh pr status' % q,
        'cd %s && gh pr create --fill' % q, 'cd %s && gh issue develop 5 --checkout' % q,
        'cd %s && gh repo clone example-org/x' % q, 'cd %s && gh run download 7' % q,
        'cd %s && gh release download v1' % q, 'cd %s && gh gist create notes.md' % q,
        # a pull request chosen by the folder's branch, for a command that changes it
        'cd %s && gh pr merge --squash' % q, 'cd %s && gh pr comment --body x' % q,
        'cd %s && gh pr close' % q, 'cd %s && gh pr edit --add-label x' % q,
        'cd %s && gh pr ready' % q, 'cd %s && gh pr review --approve' % q,
        # input, output to a file, substitutions, assignments, wrappers
        'cd %s && gh issue create --title "$(date)"' % q, 'cd %s && ssh box bash < run.sh' % q,
        'cd %s && gh secret set FOO < secret.txt' % q, 'cd %s && GH_TOKEN=x gh api user' % q,
        'cd %s && GH_REPO=a/b gh pr list' % q,
        "cd %s && ssh host bash -s <<'EOF'\nuptime\nEOF" % q,
        'cd %s && gh issue comment 5 --body "$(cat <<\'EOF\'\nhi\nEOF\n)" && echo done' % q,
        'cd %s && gh issue comment 5 --body "$(cat <<\'EOF\'\nhi\nEOF\n)" > out.txt' % q,
        'cd "%s" && bash tools/remote/wait.sh l > "$TMPDIR/o"' % proj_wt,
        'cd "%s" && tools/remote/status.sh l | tee s.txt' % proj_wt,
        'bash "%s/tools/remote/wait.sh" lane1 > /tmp/w.txt' % proj_wt,
        'bash "%s/tools/remote/wait.sh" lane1 $(git rev-parse HEAD)' % proj_wt,
        'cd %s && rsync -a --frobnicate x d/ host:x/' % q,
        'cd %s && gh api graphql -F owner={owner} -f query=q' % q,
        'cd %s && gh pr list &' % q,
        # globs: the shell would expand them against another folder (Fable audit finding 2)
        'cd %s && gh release create v1 dist/*' % q, 'cd %s && scp out/*.txt host:/tmp/' % q,
        'cd %s && rsync -a build/[ab] host:x/' % q, 'cd %s && gh release upload v1 dist/?.zip' % q,
        # ssh option values the rewrite cannot place
        'cd %s && ssh -o IdentityFile=k box uptime' % q,
        'cd %s && ssh -oIdentityFile=keys/k box uptime' % q,
        'cd %s && ssh -o "ProxyCommand=./jump %%h" box uptime' % q,
        'cd %s && rsync -a -e "ssh -i k" d/ host:x/' % q,
        'cd %s && scp -S ./myssh a.txt host:/tmp/' % q,
        'cd %s && scp -o IdentityFile=k a.txt host:/tmp/' % q,
        # a listed script from another folder, but its interpreter is not bash
        'cd "%s" && tools/remote/run.sh x' % proj, '"%s/tools/remote/run.sh" x' % proj,
        # a script with an entry, after a cd to another folder, not listed in sandbox-scripts
        'cd "%s" && bin/remote-ssh uptime' % lab,
        # rewrites that would name another file, branch or folder (review of #20)
        'cd "%s/link" && scp ../secret.txt host:/tmp/' % root,
        'cd %s && scp "~/notes.txt" host:/tmp/' % q, 'cd %s && rsync -a . host:/dst/' % q,
        'cd %s && rsync -a sub/. host:/dst/' % q,
        'cd %s && rsync -aR sub/file.txt host:/dst/' % q,
        'cd %s && rsync -a --relative sub/file.txt host:/dst/' % q,
        "cd %s && rsync -a -f 'merge rules.txt' src/ host:/dst/" % q,
        "cd %s && rsync -a --filter='. rules.txt' src/ host:/dst/" % q,
        'cd "%s" && gh pr create --title t --body b' % resolved,
        'cd "%s" && gh pr view' % resolved,
        'cd "%s" && gh pr create --title t --body b' % tracking,
        'cd "%s" && gh pr checks' % tracking,
        'f=draft.md; f="$TMPDIR/body.md"; cd %s && gh pr comment 5 --body-file "$f"' % q,
        'f=a.md || f=b.md; cd %s && gh issue comment 5 --body-file "$f"' % q,
        'cd %s && gh issue comment 5 --body-file "notes-$n.md"' % q,
        'cd %s && ssh host -i id_test uptime' % q,
        'cd "%s/data" && ../tools/remote/wait.sh ./input.txt' % proj,
        'cd "%s" && tools/remote/wait.sh ./input.txt' % proj_wt,
        'cd "%s" && tools/remote/wait.sh input.txt' % proj_wt,
        'cd "%s" && sh tools/remote/wait.sh x' % proj_wt,
        'cd %s && gh ruleset check' % q, 'cd %s && gh pr merge 5 --delete-branch' % q,
        'cd %s && gh pr merge 5 -d' % q,
        'bash "%s"/proj*/tools/remote/wait.sh x' % root,
        'cd %s && gh pr list ' % q + 'x' * 40000,
        # variables whose value is not certain, and more paths (re-review of #20)
        'f=a.md; declare f=b.md; cd %s && gh pr comment 5 -F "$f"' % q,
        'f=a.md; unset f; cd %s && gh pr comment 5 -F "$f"' % q,
        'f=a.md; read -r f < name.txt; cd %s && gh pr comment 5 -F "$f"' % q,
        'f=b.md; test -e a.md && f=a.md; cd %s && gh pr comment 5 -F "$f"' % q,
        'f=a; f+=.md; cd %s && gh pr comment 5 -F "$f"' % q,
        'cd "%s" && tools/remote/wait.sh newfile.txt' % proj_wt,
        'cd "%s" && tools/remote/wait.sh --input=input.txt' % proj_wt,
        'cd %s && gh issue comment 5 --body "$(cat \'body.md\')"' % q,
        'cd %s && scp "$TMPDIR/a.txt" host:/tmp/' % q,
        'cd %s && gh issue comment 5 -F "$TMPDIR/b.md"' % q,
        # loops, conditionals, other shapes
        'bash "%s/tools/remote/run.sh" lane1 -- \'cd /work/../x && ls\'' % proj_wt,
        'cd %s && if true; then git push; fi' % q,
        'cd "$W" && gh issue view 5', 'cd - && gh issue view 5', 'cd && gh issue view 5',
'echo cd %s && echo gh' % q,
        "cd %s && echo 'gh issue view 5'" % q, "cd %s && git commit -m 'git push later'" % q,
        'cd %s && gh issue view "5' % q,
        "ssh host 'cat /a/../b'", 'scp %s/../x host:' % repo, "bash <<< 'gh pr list'",
    ]

    def run(args, claude, stdin=None, xdg=xdg, extra=None):
        env = {k: v for k, v in os.environ.items()
               if k not in ('GH_REPO', 'GH_HOST', 'CLAUDE_PROJECT_DIR')}
        env.update(CLAUDE_CONFIG_DIR=claude, XDG_CONFIG_HOME=xdg, **(extra or {}))
        if args[:1] == ['--check'] and len(args) > 1:  # the command through stdin: Windows
            stdin, args = args[1], ['--check', '-'] + args[2:]  # caps a command line at 32,767
        return subprocess.run([sys.executable, HOOK, *args], input=stdin, capture_output=True,
                              text=True, env=env)

    failures = []
    # the calls judged from `elsewhere` do not depend on each other: run a few at a time
    wanted = [(c, ()) for c, _ in block + kept] + [(c, ()) for c in passing] + [
        (c, ('--escape',)) for c, _ in kept]
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
        done = dict(zip(wanted, pool.map(
            lambda item: run(['--check', item[0], '--cwd', elsewhere, *item[1]], full), wanted)))
    for command, expected in block:
        result = done[command, ()]
        if result.returncode != 2 or expected not in result.stdout:
            failures.append('BLOCK %r: rc %d, wanted %r in:\n%s%s' % (
                command, result.returncode, expected, result.stdout, result.stderr))
        elif 'dangerouslyDisableSandbox' in result.stdout or 'escape' in result.stdout:
            failures.append('BLOCK %r: the reason advises an escape:\n%s' % (command,
                                                                            result.stdout))
    for command in passing:
        result = done[command, ()]
        if result.returncode != 0:
            failures.append('PASS %r: rc %d:\n%s%s' % (command, result.returncode, result.stdout,
                                                      result.stderr))
    # kind 5: refused as written, passed with the flag, since no lone form does the whole
    for command, expected in kept:
        result = done[command, ()]
        if result.returncode != 2 or expected not in result.stdout:
            failures.append('KEPT %r: rc %d, wanted %r in:\n%s%s' % (
                command, result.returncode, expected, result.stdout, result.stderr))
        flagged = done[command, ('--escape',)]
        ticked = "'a `x`'" in command or 'repos/{owner}' in command
        if flagged.returncode != 0 and not ticked:
            failures.append('KEPT %r with the flag: %s' % (command, flagged.stdout))
        block.append((command, expected))
    # kind 6: every part matches an entry, so the flag is not needed; kinds 1 to 4 do not read it
    for command, rc, expected in (
            ('gh pr list', 2, 'without that flag:\n    gh pr list\n'),
            ('gh pr list 2>&1; git push origin main', 2, 'without that flag:\n    gh pr list 2>&1;'),
            ('gh issue create --title t --body "%s"' % ('x' * 600), 2, 'that flag, unchanged.'),
            ('cd %s && gh pr list' % q, 2, 'gh pr list -R %s' % O),
            ('python3 x.py', 0, ''), ('gh pr list && make', 0, ''), ('gh pr diff 5 > f', 0, ''),
            ('gh issue close 5 --comment "$(cat c.md)"', 0, '')):
        result = run(['--check', command, '--cwd', elsewhere, '--escape'], full)
        if result.returncode != rc or expected not in result.stdout:
            failures.append('FLAG %r: rc %d: %s' % (command, result.returncode, result.stdout))
    # every refusal: about 500 bytes beyond a long command, and never a key as the cause
    for command, _ in block:
        text = done[command, ()].stdout.strip()
        first = next((x for x in text.split('\n') if x.startswith('    ')), '')
        if len(text.encode()) > max(500, 420 + len(first.encode())):
            failures.append('BYTES %r: %d:\n%s' % (command[:80], len(text.encode()), text))
        if 'longer than' not in text and 'loosely' not in text and not ('hides ~/.ssh' in text and 'not a missing key' in text):
            failures.append('CAUSE %r: %s' % (command[:80], text))
    checks = 2 * len(block) + len(kept) + 8 + len(passing)

    # the session's own folder: gh needs no -R, git and listed or unlisted scripts lose the cd
    same = ((repo, 'cd %s && gh issue view 3 | head' % q, '    gh issue view 3\n'),
            (repo, 'cd %s && git fetch origin 2>&1 | tail -2; git status' % q,
             '    git fetch origin\n'),
            (repo, 'cd %s && git ls-remote origin' % q, '    git ls-remote origin\n'),
            (repo, 'cd %s && gh pr merge --squash' % q, '    gh pr merge --squash\n'),
            (fork, 'cd "%s" && gh issue list' % fork, '    gh issue list\n'),
            (lab, 'cd "%s" && bin/remote-ssh uptime' % lab, 'bash "%s/bin/remote-ssh" uptime' % lab),
            (repo, 'cd %s && gh release create v1 dist/*' % q, '    gh release create v1 dist/*\n'))
    for cwd, command, expected in same:
        result = run(['--check', command, '--cwd', cwd], full)
        if result.returncode != 2 or expected not in result.stdout:
            failures.append('same folder %r: %s%s' % (command, result.stdout, result.stderr))
    checks += len(same)

    # git's network commands through -C, --git-dir or a cd, from a worktree of the same
    # repository (#122): the session works in `wt_a`; `wt_b` and the main checkout share its
    # branches and remotes
    checks += git_worktrees(tmp, run, full, failures)

    # nothing is refused where the sandbox is off, unset, has no entries, or has no settings
    sample = [c for c, _ in block[:5] + block[-8:]]
    for claude, what in ((off, 'sandbox off'), (unset, 'sandbox not enabled'),
                         (empty, 'no settings')):
        for command in sample:
            result = run(['--check', command, '--cwd', elsewhere], claude)
            if result.returncode != 0:
                failures.append('%s refused %r: %s' % (what, command, result.stdout))
        checks += len(sample)
    # an entry that spans `cd` or `git -C` does not let one out: the lone form is still named, and
    # the flag is not called needless (review of #270, 2)
    wide = settings('claude-wide', ['gh *', 'git *', 'cd *', 'git -C *'])
    for command, cwd, expected in (
            ('git -C %s push origin agent/x' % q, repo, '    git push origin agent/x\n'),
            ('cd %s && gh issue view 5' % q, elsewhere, '    gh issue view -R %s 5\n' % O)):
        for flag in ((), ('--escape',)):
            result = run(['--check', command, '--cwd', cwd, *flag], wide)
            if result.returncode != 2 or expected not in result.stdout:
                failures.append('wide entries %r %s: %s' % (command, flag, result.stdout))
            checks += 1
    for command in ('git commit -C HEAD~1 && git push origin main', 'git grep -C3 f; gh pr list'):
        result = run(['--check', command, '--cwd', repo], wide)  # every part matches
        if result.returncode != 0:
            failures.append('wide entries, runs outside %r: %s' % (command, result.stdout))
        checks += 1
    for command in ('git -C %s push origin agent/x' % q, 'gh pr list # a `b`',
                    'gh pr list # x | y > z'):  # no lone form, or not certainly outside
        result = run(['--check', command, '--cwd', elsewhere, '--escape'], wide)
        if 'without that flag' in result.stdout:
            failures.append('wide entries, the flag %r: %s' % (command, result.stdout))
        checks += 1
    # without the script entries no script call is refused
    for command in ('cd "%s" && tools/remote/status.sh lane2' % proj_wt,
                    '"%s/tools/remote/wait.sh" l' % proj_wt):
        result = run(['--check', command, '--cwd', elsewhere], core)
        if result.returncode != 0:
            failures.append('core settings refused %r: %s' % (command, result.stdout))
        checks += 1
    # without sandbox-scripts, a script after a cd to another folder passes
    result = run(['--check', 'cd "%s" && tools/remote/status.sh lane2' % proj_wt, '--cwd',
                  elsewhere], full, xdg=no_xdg)
    if result.returncode != 0:
        failures.append('no sandbox-scripts file, still refused: %s' % result.stdout)
    # GH_REPO in the environment picks gh's repository, not the folder: pass
    result = run(['--check', 'cd %s && gh pr list' % q, '--cwd', elsewhere], full,
                 extra={'GH_REPO': 'example-org/other'})
    if result.returncode != 0:
        failures.append('GH_REPO set, still refused: %s' % result.stdout)
    checks += 2
    # one folder named in many parts costs its git lookups once (re-review: 58 s before)
    started = time.time()
    run(['--check', ('cd "%s" && ' % repo) + ' && '.join(['gh pr view 1'] * 1500), '--cwd',
         elsewhere], full)
    if time.time() - started > 5:
        failures.append('1,500 gh parts took %.1f s' % (time.time() - started))
    checks += 1

    # the hook contract
    def hook(payload, claude=full):
        text = payload if isinstance(payload, str) else json.dumps(payload)
        return run([], claude, stdin=text)

    result = hook({'tool_name': 'Bash', 'cwd': elsewhere,
                   'tool_input': {'command': 'cd %s && gh issue view 3' % q}})
    decision = json.loads(result.stdout)['hookSpecificOutput'] if result.stdout.strip() else {}
    text = decision.get('permissionDecisionReason', '')
    if result.returncode != 0 or decision.get('permissionDecision') != 'deny' \
            or '-R %s' % O not in text or 'sandbox-network guard' not in text:
        failures.append('hook contract, deny: %r' % result.stdout)
    passes = ({'tool_name': 'Bash', 'cwd': elsewhere, 'tool_input': {'command': 'gh issue view 3'}},
              {'tool_name': 'Read', 'tool_input': {'file_path': '/x'}},
              {'tool_name': 'mcp__terminal__run_in_terminal', 'cwd': elsewhere,
               'tool_input': {'command': 'cd %s && gh issue view 3' % q}},
              {'tool_name': 'Bash', 'tool_input': {'command': 5}}, 'not json', '[]', '"x"')
    for payload in passes:
        result = hook(payload)
        if result.stdout.strip() or result.returncode != 0:
            failures.append('hook contract, pass: %r: %r' % (payload, result.stdout))
    broken = os.path.join(tmp, 'claude-broken')
    os.makedirs(broken)
    with open(os.path.join(broken, 'settings.json'), 'w') as handle:
        handle.write('{"sandbox": ')
    result = hook({'tool_name': 'Bash', 'cwd': elsewhere,
                   'tool_input': {'command': 'cd %s && gh issue view 3' % q}}, broken)
    if result.stdout.strip() or result.returncode != 0:
        failures.append('unreadable settings refused a call: %r' % result.stdout)
    if run(['--check'], full).returncode != 64:
        failures.append('--check without a command')
    checks += 1 + len(passes) + 2

    # the flag reaches the hook, and the sentence at the start of a session or subagent
    result = hook({'tool_name': 'Bash', 'cwd': elsewhere, 'tool_input': {
        'command': 'gh pr list', 'dangerouslyDisableSandbox': True}})
    if 'without that flag' not in result.stdout:
        failures.append('hook contract, the flag: %r' % result.stdout)
    for event, claude, wanted in (('SessionStart', full, True), ('SubagentStart', full, True),
                                  ('SessionStart', off, False), ('SessionStart', empty, False),
                                  ('Stop', full, False)):
        env = dict(os.environ, CLAUDE_CONFIG_DIR=claude)
        result = subprocess.run([sys.executable, START], capture_output=True, text=True, env=env,
                                input=json.dumps({'hook_event_name': event}))
        out = json.loads(result.stdout)['hookSpecificOutput'] if result.stdout else {}
        text = out.get('additionalContext', '')
        if result.returncode or bool(text) != wanted or (wanted and (
                out['hookEventName'] != event or '`git push *`' not in text
                or 'not a missing key' not in text or text.count('. '))):
            failures.append('start sentence, %s: %r' % (event, result.stdout))
    checks += 6
    # the sentence claims no more than the entries (review of #270)
    narrow = settings('claude-narrow', ['gh pr *', 'git push *'])
    result = subprocess.run([sys.executable, START], capture_output=True, text=True,
                            env=dict(os.environ, CLAUDE_CONFIG_DIR=narrow),
                            input=json.dumps({'hook_event_name': 'SessionStart'}))
    if '(`gh pr *`, `git push *`)' not in result.stdout:
        failures.append('start sentence, narrow entries: %r' % result.stdout)
    checks += 1

    # the plugin does not wire it: it is opt-in through the installer (--guards sandbox)
    with open(HOOKS_JSON) as handle:
        if 'sandbox_network.py' in handle.read():
            failures.append('hooks.json wires the opt-in guard for everyone')
    checks += 1

    for line in failures:
        print('FAIL', line)
    print('sandbox_network_guard: %d/%d ok (%d refused with a rewrite, %d passed)' % (
        checks - len(failures), checks, len(block), len(passing)))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
