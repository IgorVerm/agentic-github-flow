#!/usr/bin/env python3
"""May an excluded script run git in this folder? The check of #220, for the scripts the user's
`sandbox.excludedCommands` runs outside the Claude Code sandbox.

git honours the configuration and the hooks of the repository it runs in: `core.fsmonitor`, a
hook file and many other settings run a command of the repository's choosing. A sandboxed call
cannot write the config and hooks of the repository its session works in (in and below its
working folder: the client's built-in write protection), but it can write those of every other
repository it may write to, and create a new repository with a config of its choosing (measured
on Claude Code 2.1.322, macOS, 2026-12-06: the 7 sibling repositories, `git init` under the
parent folder and under the temporary folder, another worktree's `.git` file). An excluded
script that then runs git there runs that command outside the sandbox. Cross-repository calls
are routine (about 600 in six weeks, issue #220), so they are checked, not refused:

- **Own repository:** the folder belongs to the repository of the script's working folder (the
  same git common dir) and its git dir is that common dir or lies under `<common>/worktrees/`.
  git runs as before.
- **Another repository** (also when the working folder is no repository): the script reads the
  target's `.git`, `commondir`, `config` and, with `extensions.worktreeConfig`, its
  `config.worktree`, without running git in the target (`git config --file` reads one file and
  runs nothing). It refuses an include, any key outside ALLOWED, and a remote URL that is not
  https or ssh (an `ext::` URL runs a command, a local path runs upload-pack under another
  repository's configuration). Then every git it starts runs with OFF (`GIT_CONFIG_*`, the
  command-line scope, which beats every file): no fsmonitor, no submodule recursion, and no
  hooks, except for a push, whose hooks (PUSH_HOOKS) must be absent or byte for byte a version
  of `templates/pre-push` in the clone this script was installed from (the installed clone,
  which a sandboxed call cannot write: measured).

The check reads files at one moment; a sandboxed call that rewrites them in the instant between
the check and git's start is not covered. `apply()` refuses with exit 2 and a message that names
the file or key and what to do; a folder that is no repository at all passes (git refuses it).
"""
import os
import subprocess
import sys

# (section, name) pairs a repository's own config may hold, for any subsection: what `git init`,
# `git clone`, `git worktree`, sparse checkout, gh and git-lfs write, measured on the 11
# repositories of one user (20 config files, #220). None of them runs a command or names
# another configuration file.
ALLOWED = {
    ('core', k) for k in ('repositoryformatversion', 'filemode', 'bare', 'logallrefupdates',
                          'ignorecase', 'precomposeunicode', 'symlinks', 'sparsecheckout',
                          'sparsecheckoutcone', 'untrackedcache', 'autocrlf', 'eol')
} | {
    ('remote', k) for k in ('url', 'pushurl', 'fetch', 'push', 'tagopt', 'prune', 'gh-resolved')
} | {
    ('branch', k) for k in ('remote', 'merge', 'pushremote', 'rebase', 'description',
                            'vscode-merge-base')
} | {('extensions', 'worktreeconfig'), ('extensions', 'objectformat'),
     ('lfs', 'repositoryformatversion'), ('user', 'name'), ('user', 'email')}
URL_KEYS = {('remote', 'url'), ('remote', 'pushurl')}
PUSH_HOOKS = ('pre-push', 'reference-transaction')
OFF = (('core.fsmonitor', 'false'), ('submodule.recurse', 'false'))
NO_HOOKS = ('core.hooksPath', os.devnull)
TEMPLATE = 'templates/pre-push'
CLONE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))


class Refused(Exception):
    pass


def _read(path):
    with open(path, encoding='utf-8', errors='replace') as f:
        return f.read().strip()


def locate(folder):
    """(git dir, common dir) of the repository git would find from <folder>, read from the
    files without running git; None when there is none."""
    p = os.path.realpath(folder or '.')
    while True:
        dotgit = os.path.join(p, '.git')
        if os.path.isdir(dotgit):
            gitdir = dotgit
            break
        if os.path.isfile(dotgit):
            line = _read(dotgit)
            if not line.startswith('gitdir:'):
                raise Refused('%s is no git link (it does not start with "gitdir:")' % dotgit)
            gitdir = os.path.join(p, line[len('gitdir:'):].strip())
            break
        if all(os.path.exists(os.path.join(p, n)) for n in ('HEAD', 'objects', 'config')):
            gitdir = p  # a bare repository or a git dir given as the folder
            break
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent
    gitdir = os.path.realpath(gitdir)
    common = gitdir
    if os.path.isfile(os.path.join(gitdir, 'commondir')):
        common = os.path.realpath(os.path.join(gitdir, _read(os.path.join(gitdir, 'commondir'))))
    return gitdir, common


def own(gitdir, common, start=None):
    """Is this the repository of the working folder <start> (default: the current one)?"""
    try:
        mine = locate(start or os.getcwd())
    except Refused:
        return False
    if not mine or mine[1] != common:
        return False
    return gitdir == common or gitdir.startswith(os.path.join(common, 'worktrees') + os.sep)


def entries(path):
    """The (key, value) pairs of one config file, includes not followed; git runs nothing."""
    r = subprocess.run(['git', 'config', '--file', path, '--no-includes', '--null', '--list'],
                       capture_output=True, stdin=subprocess.DEVNULL)
    if r.returncode:
        raise Refused('git cannot read %s: %s' % (path, r.stderr.decode(errors='replace').strip()))
    out = []
    for item in r.stdout.decode('utf-8', errors='replace').split('\0'):
        if item:
            key, _, value = item.partition('\n')
            out.append((key, value))
    return out


def safe_url(url):
    """https, ssh, or the scp form user@host:path; never a local path or a transport helper."""
    u = url.strip()
    if u.startswith('-') or '::' in u:
        return False
    low = u.lower()
    if low.startswith(('https://', 'ssh://', 'git+ssh://', 'ssh+git://')):
        return True
    head, sep, _ = u.partition(':')
    return bool(sep) and '/' not in head and '@' in head and len(head.split('@')[-1]) > 1


def config_problem(gitdir, common):
    files = [os.path.join(common, 'config')]
    keys = []
    for f in files:
        if os.path.exists(f):
            keys += [(f, k, v) for k, v in entries(f)]
    if any(k.lower() == 'extensions.worktreeconfig' and v.strip().lower() in ('true', 'yes', 'on', '1')
           for _, k, v in keys):
        wt = os.path.join(gitdir, 'config.worktree')
        if os.path.exists(wt):
            keys += [(wt, k, v) for k, v in entries(wt)]
    for f, key, value in keys:
        parts = key.split('.')
        pair = (parts[0].lower(), parts[-1].lower())
        if pair not in ALLOWED:
            return '%s sets %s, which this check does not know to be harmless' % (f, key)
        if pair in URL_KEYS and not safe_url(value):
            return ('%s sets %s to a URL that is not https or ssh (a local path or a transport '
                    'helper runs git or a command elsewhere)' % (f, key))
    return None


_versions = None


def template_versions():
    """Every version of templates/pre-push in the clone this script came from."""
    global _versions
    if _versions is None:
        found = set()
        try:
            with open(os.path.join(CLONE, TEMPLATE), 'rb') as f:
                found.add(f.read())
        except OSError:
            pass
        if os.path.exists(os.path.join(CLONE, '.git')):
            log = subprocess.run(['git', '-C', CLONE, 'log', '--format=%H', '--', TEMPLATE],
                                 capture_output=True, text=True, stdin=subprocess.DEVNULL)
            for sha in log.stdout.split():
                blob = subprocess.run(['git', '-C', CLONE, 'show', '%s:%s' % (sha, TEMPLATE)],
                                      capture_output=True, stdin=subprocess.DEVNULL)
                if blob.returncode == 0:
                    found.add(blob.stdout)
        _versions = found
    return _versions


def hook_problem(common):
    hooks = os.path.join(common, 'hooks')
    for name in PUSH_HOOKS:
        path = os.path.join(hooks, name)
        if not os.path.lexists(path):
            continue
        if name == 'pre-push':
            try:
                with open(path, 'rb') as f:
                    if f.read() in template_versions():
                        continue
            except OSError:
                pass
            return ('%s is not a version of %s from %s: copy that file over it, or remove the '
                    'hook' % (path, TEMPLATE, CLONE))
        return '%s would run on the push: remove it, or push from a session in that repository' % path


def check(folder, push=False, start=None):
    """None for the own repository or no repository, 'foreign' for another repository that
    passes; raises Refused with the reason otherwise."""
    found = locate(folder)
    if not found:
        return None
    gitdir, common = found
    if own(gitdir, common, start):
        return None
    problem = config_problem(gitdir, common) or (hook_problem(common) if push else None)
    if problem:
        raise Refused(problem)
    return 'foreign'


def options(push=False):
    """The settings every git of this process gets for another repository (command-line scope)."""
    return list(OFF) + ([] if push else [NO_HOOKS])


def set_env(pairs, env=None):
    """Add <pairs> to GIT_CONFIG_COUNT/KEY/VALUE in <env> (default os.environ), after any there."""
    env = os.environ if env is None else env
    try:
        n = int(env.get('GIT_CONFIG_COUNT') or 0)
    except ValueError:
        n = 0
    for key, value in pairs:
        env['GIT_CONFIG_KEY_%d' % n] = key
        env['GIT_CONFIG_VALUE_%d' % n] = value
        n += 1
    env['GIT_CONFIG_COUNT'] = str(n)
    return env


def apply(*folders, push=False, start=None):
    """Check every folder an excluded script will run git in; on another repository, switch off
    fsmonitor, submodule recursion and (except for a push) hooks for every git this process
    starts. Exit 2 with the reason when one is refused."""
    foreign = False
    for folder in folders:
        if folder is None:
            continue
        try:
            foreign = check(folder, push=push, start=start) == 'foreign' or foreign
        except Refused as e:
            sys.stderr.write('refused (#220): %s. git in %s could run a command outside the '
                             'sandbox; run this from a session whose working folder is in that '
                             'repository, or have a person look at it first.\n' % (e, folder))
            sys.exit(2)
    global _applied
    if foreign and not _applied:
        set_env(options(push))
        _applied = True
    return foreign


_applied = False
