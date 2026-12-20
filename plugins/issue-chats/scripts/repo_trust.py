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
  same git common dir), its git dir is that common dir or one under `<common>/worktrees/`, and no
  other repository encloses the working folder: a `cd` into a subfolder of the session's folder
  stays for the next call, and a sandboxed call can write a `.git` there (both measured,
  2026-12-20). So a session that works in a submodule, or in a clone inside another checkout, is
  judged as in another repository. In the own one git runs as before, with one setting: no fetch
  goes on into submodules. Every populated submodule is judged by its own files, wherever its git
  dir lies, because a sandboxed call can write the index, a `.git` file in a submodule's folder
  and new folders in the common dir (measured): its config holds only ALLOWED keys, it has no hook
  of SUBMODULE_HOOKS (what `git status` and a fetch there run), and it is checked out in its folder.
- **Another repository** (also when the working folder is no repository): the script reads the
  target's `.git`, `commondir`, `config` and every `config.worktree` git may read (the common
  dir's and the git dir's, whatever `extensions.worktreeConfig` says), without running git in
  the target (`git config --file` reads one file and runs nothing). It refuses an include, any
  key outside ALLOWED, a remote without a URL or with one that is not https or ssh (an `ext::`
  URL runs a command, a local path runs upload-pack or receive-pack under another repository's
  configuration and hooks; without a URL git looks in `.git/remotes` and `.git/branches`, then
  takes the name for a path, so files there are refused too), files checked out elsewhere
  (`core.worktree`), and a populated submodule, whose own config `git status` follows. Then
  every git it starts runs with OFF (`GIT_CONFIG_*`, the command-line scope, which beats every
  file): no fsmonitor, no submodule recursion, no hooks. git before 2.31 ignores those settings, so the script reads one back and
  refuses where it does not hold. Only the push itself runs a hook (`push_env()`): the
  `templates/pre-push` of the clone this script was installed from, which a sandboxed call
  cannot write (measured). The repository's own pre-push must be a version of that file, and a
  `reference-transaction` hook is refused, so no check of its owner is skipped unseen.
- **Both:** after reading the files, the script asks git which repository it finds from the
  folder (`git rev-parse` under OFF, which runs no command) and refuses a different answer, so
  a `.git` that git reads otherwise than this script does not pass.

`apply()` sees the folders a script was given. A script that goes on to other worktrees of the
repository (the sweep of remove_merged_worktree.py, the primary checkout that script,
promote_main.py and chat_archivable.py go on to) asks `worktree_problem()` for each.

Not covered: the check runs once, so a sandboxed call that rewrites a file after it, while the
script still runs (a fetch and several GitHub calls can lie between), is not seen: a command it
writes into another repository's config then runs with the script's next git there. Hooks are
not exposed to that: none runs but the installed clone's. Nor is a working folder covered that no
other repository encloses and that is not the session's own: where the session's folder lies in no
repository, a `cd` into a repository written below it makes that one the own repository. (A `cd`
out of the session's folder, also through a link, is reset by the client, measured; for a folder
added to the session that is not measured.) On git before 2.31 a fetch in the own repository can
still go on into submodules.
`apply()` refuses with exit 2 and a message that names the file or key and leaves it to the user;
a folder that is no repository at all passes (git refuses it).
"""
import os
import subprocess
import sys

# (section, name) pairs a repository's own config may hold, for any subsection: what `git init`,
# `git clone`, `git worktree`, sparse checkout, gh and git-lfs write. Most were measured on the 11
# repositories of one user (20 config files, #220); `pushurl`, `push`, `tagopt`, `prune` and a few
# others come from the documentation of git, gh and git-lfs. None of them runs a command or names
# another configuration file. `core.worktree` is judged by where it leads (check()).
ALLOWED = {
    ('core', k) for k in ('repositoryformatversion', 'filemode', 'bare', 'logallrefupdates',
                          'ignorecase', 'precomposeunicode', 'symlinks', 'sparsecheckout',
                          'sparsecheckoutcone', 'untrackedcache', 'autocrlf', 'eol')
} | {
    ('remote', k) for k in ('url', 'pushurl', 'fetch', 'push', 'tagopt', 'prune', 'gh-resolved')
} | {
    ('branch', k) for k in ('remote', 'merge', 'pushremote', 'rebase', 'description',
                            'vscode-merge-base', 'gh-merge-base', 'github-pr-owner-number')
} | {('extensions', 'worktreeconfig'), ('extensions', 'objectformat'), ('pull', 'rebase'),
     ('lfs', 'repositoryformatversion'), ('lfs', 'access'), ('user', 'name'), ('user', 'email'),
     ('core', 'worktree'), ('submodule', 'url'), ('submodule', 'active')}
SUBMODULE_HOOKS = ('post-index-change', 'reference-transaction', 'pre-auto-gc')
URL_KEYS = {('remote', 'url'), ('remote', 'pushurl'), ('submodule', 'url')}
REMOTE_NAMES = {('branch', 'remote'), ('branch', 'pushremote')}
PUSH_HOOKS = ('pre-push', 'reference-transaction')
LEGACY_REMOTES = ('remotes', 'branches')  # folders git reads a remote without a URL from
ALWAYS = (('fetch.recurseSubmodules', 'false'),)  # a fetch also enters .git/modules/<name>
OFF = (('core.fsmonitor', 'false'), ('submodule.recurse', 'false'),
       ('fetch.recurseSubmodules', 'false'), ('core.hooksPath', os.devnull))
ASK = 'show this to the user and change nothing there yourself'
TEMPLATE = 'templates/pre-push'
CLONE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))


class Refused(Exception):
    """The reason, a fact only; guard() adds what to do. <there>: a session whose working folder is
    in the refused repository would run git there without this refusal."""

    def __init__(self, reason, there=False):
        super().__init__(reason)
        self.there = there


def _read(path):
    """The text of a `.git` or `commondir` file as git takes it: only line ends come off."""
    with open(path, 'rb') as f:
        return os.fsdecode(f.read().rstrip(b'\r\n'))


def _git(folder, *args):
    """git in <folder> under OFF."""
    return subprocess.run(['git', '-C', folder, *args], capture_output=True,
                          stdin=subprocess.DEVNULL, env=set_env(OFF, dict(os.environ)))


def same(a, b):
    """One file system object, whatever the spelling (letter case, links)."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def find(folder):
    """(folder of the `.git`, git dir, common dir) of the repository the files from <folder> up
    name, without running git; None when there is none."""
    p = os.path.realpath(folder or '.')
    while True:
        dotgit = os.path.join(p, '.git')
        if os.path.isdir(dotgit):
            gitdir = dotgit
            break
        if os.path.isfile(dotgit):
            line = _read(dotgit)
            if not line.startswith('gitdir: '):
                raise Refused('%s is no git link (it does not start with "gitdir: ")' % dotgit)
            gitdir = os.path.join(p, line[len('gitdir: '):])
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
    return p, gitdir, common


def locate(folder):
    """(git dir, common dir) as find() reads them; None when there is no repository."""
    found = find(folder)
    return found and found[1:]


def enclosed(found):
    """Does another repository enclose the one find() gave as <found>? Also when a `.git` above
    it cannot be read."""
    top, _, common = found
    while os.path.dirname(top) != top:
        try:
            outer = find(os.path.dirname(top))
        except (Refused, OSError):
            return True
        if not outer:
            return False
        if not same(outer[2], common):
            return True
        top = outer[0]
    return False


def agrees(folder, found):
    """Refused unless git finds from <folder> the repository <found> that locate() read there
    (None: no repository). False when git opens no repository there, and so will run nothing."""
    r = _git(folder, 'rev-parse', '--absolute-git-dir', '--git-common-dir')
    if r.returncode:
        return False
    lines = os.fsdecode(r.stdout).splitlines()
    if not found or len(lines) != 2 or not all(
            same(os.path.join(folder, a), b) for a, b in zip(lines, found)):
        raise Refused('git finds another repository from %s (%s) than its files name (%s)'
                      % (folder, ', '.join(lines[:2]), found[0] if found else 'none'))
    return True


def own(gitdir, common, start=None):
    """Is this the repository of the working folder <start> (default: the current one), which no
    other repository encloses?"""
    try:
        mine = find(start or os.getcwd())
        if not mine or not same(mine[2], common) or enclosed(mine):
            return False
    except (Refused, OSError):  # OSError: the current folder was deleted
        return False
    return same(gitdir, common) or same(os.path.dirname(gitdir), os.path.join(common, 'worktrees'))


def entries(path):
    """The (key, value) pairs of one config file, includes not followed; git runs nothing."""
    r = subprocess.run(['git', 'config', '--file', path, '--no-includes', '--null', '--list'],
                       capture_output=True, stdin=subprocess.DEVNULL,
                       cwd=os.path.abspath(os.sep))  # the current folder may be deleted
    if r.returncode:
        raise Refused('git cannot read %s: %s' % (path, r.stderr.decode(errors='replace').strip()))
    out = []
    for item in r.stdout.decode('utf-8', errors='replace').split('\0'):
        if item:
            key, _, value = item.partition('\n')
            out.append((key, value))
    return out


def safe_url(url):
    """https, ssh, or the scp form [user@]host:path (a host of one letter is a Windows drive);
    never a local path or a transport helper."""
    u = url.strip()
    if u.startswith('-') or '::' in u:
        return False
    low = u.lower()
    if low.startswith(('https://', 'ssh://', 'git+ssh://', 'ssh+git://')):
        return True
    if '://' in u:
        return False
    head, sep, _ = u.partition(':')
    return bool(sep) and not set('/\\') & set(head) and len(head.split('@')[-1]) > 1


def config_problem(gitdir, common, push=False):
    files = [os.path.join(common, 'config')]
    for d in dict.fromkeys((common, gitdir)):  # read whatever extensions.worktreeConfig says
        files.append(os.path.join(d, 'config.worktree'))
    keys = [(f, k, v) for f in files if os.path.lexists(f) for k, v in entries(f)]
    remotes, with_url, targets = {}, set(), set()
    for f, key, value in keys:
        parts = key.split('.')
        pair = (parts[0].lower(), parts[-1].lower())
        if pair not in ALLOWED:
            return '%s sets %s, which this check does not know to be harmless' % (f, key)
        if pair in URL_KEYS and not safe_url(value):
            return ('%s sets %s to a URL that is not https or ssh (a local path or a transport '
                    'helper runs git or a command elsewhere)' % (f, key))
        if pair[0] == 'remote':
            name = '.'.join(parts[1:-1])
            remotes.setdefault(name, f)
            if pair[1] == 'url':
                with_url.add(name)
            if name == 'origin' and pair in URL_KEYS:
                targets.add(value)
    for name, f in remotes.items():
        if name not in with_url:
            return '%s names the remote %s without a url, so git looks for it elsewhere' % (f, name)
    for f, key, value in keys:
        parts = key.split('.')
        if (parts[0].lower(), parts[-1].lower()) in REMOTE_NAMES and value != '.' \
                and value not in with_url and not safe_url(value):
            return '%s sets %s to %s, which is no remote with a url' % (f, key, value)
    for d in LEGACY_REMOTES:
        folder = os.path.join(common, d)
        if os.path.isdir(folder) and os.listdir(folder):
            return '%s holds files, an old form of remotes this check does not read' % folder
    if push and 'origin' not in with_url:
        raise Refused('%s has no remote.origin.url to push to' % files[0])  # nor for a session there
    if push and len(targets) > 1:
        return '%s gives origin more than one place to push to (url, pushurl)' % files[0]
    return None


def toplevel(folder):
    """The top of the checkout git works on from <folder>; None in a bare repository."""
    r = _git(folder, 'rev-parse', '--show-toplevel')
    return None if r.returncode else os.fsdecode(r.stdout).rstrip('\r\n')


def submodule_problem(folder, mine, start=None, seen=None):
    """Why git in <folder> would follow a submodule's configuration that may run a command."""
    top = toplevel(folder)
    seen = set() if seen is None else seen
    if top is None or os.path.realpath(top) in seen:
        return None
    seen.add(os.path.realpath(top))
    r = _git(top, 'ls-files', '-s', '-z')
    if r.returncode:
        return 'git cannot list the files of %s' % top
    for item in r.stdout.split(b'\0'):
        if not item.startswith(b'160000 '):
            continue
        sub = os.path.join(top, os.fsdecode(item.split(b'\t', 1)[1]))
        if not os.path.lexists(os.path.join(sub, '.git')):
            continue
        if not mine:
            return '%s is a submodule with a configuration of its own' % sub
        found = locate(sub)
        if not found:
            continue
        gitdir, common = found
        if not own(gitdir, common, start):  # the own config is the session's, no other is
            problem = config_problem(gitdir, common)
            hooks = [h for h in SUBMODULE_HOOKS if os.path.lexists(os.path.join(common, 'hooks', h))]
            if hooks and not problem:
                problem = 'its hook %s would run' % os.path.join(common, 'hooks', hooks[0])
            if problem:
                return 'the submodule %s: %s' % (sub, problem)
        if not agrees(sub, found):
            continue
        if not same(toplevel(sub) or '', sub):
            return 'the submodule %s has its files checked out elsewhere' % sub
        deeper = submodule_problem(sub, mine, start, seen)
        if deeper:
            return deeper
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
    template = os.path.join(CLONE, TEMPLATE)  # the hook push_env() runs
    if not os.path.isfile(template) or (os.name != 'nt' and not os.access(template, os.X_OK)):
        return '%s is missing or not executable, so the push would run no hook' % template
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
            return ('%s is not a version of %s from %s (someone may have added to it), and a push '
                    'from here would not run it' % (path, TEMPLATE, CLONE))
        return '%s would not run on a push from here' % path
    return None


def check(folder, push=False, start=None):
    """None for the own repository or no repository, 'foreign' for another repository that
    passes; raises Refused with the reason otherwise."""
    folder = folder or '.'
    if not os.path.isdir(folder):
        return None  # git cannot start there
    place = find(folder)
    if not place:
        agrees(folder, None)
        return None
    found = gitdir, common = place[1:]
    if own(gitdir, common, start):
        if agrees(folder, found):
            problem = submodule_problem(folder, True, start)
            if problem:
                raise Refused(problem)
        return None
    there = not enclosed(place)  # a session there would take it for its own repository
    problem = config_problem(gitdir, common, push) or (hook_problem(common) if push else None)
    if problem:
        raise Refused(problem, there)
    if not agrees(folder, found):
        raise Refused('git does not open the repository at %s' % gitdir)
    top = toplevel(folder)
    if top is not None and not same(top, place[0]):
        raise Refused('%s has its files checked out elsewhere (%s)' % (place[0], top))
    problem = submodule_problem(folder, False)
    if problem:
        raise Refused(problem, there)
    return 'foreign'


def worktree_problem(path, primary, start=None):
    """Why a script must not run git in <path>, a worktree git lists for the checked repository
    of <primary>; None when it may. Its `.git` file is in the worktree, where a sandboxed call
    can point it at another repository."""
    if not os.path.isdir(path):
        return None
    try:
        here, there = locate(path), locate(primary)
        if not here or not there or not same(here[1], there[1]):
            return 'its .git does not lead to this repository (#220)'
        check(path, start=start)
    except Refused as e:
        return 'refused (#220): %s; %s' % (e, ASK)
    return None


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


_before = None  # the GIT_CONFIG_COUNT/KEY/VALUE settings from before guard() added any
_off = False  # did guard() add OFF?


def _settings(env):
    return {k: v for k, v in env.items()
            if k == 'GIT_CONFIG_COUNT' or k.startswith(('GIT_CONFIG_KEY_', 'GIT_CONFIG_VALUE_'))}


def hooks_off():
    """Does every git of this process run without the repository's hooks?"""
    return _off


def plain_env():
    """The environment without the settings apply() added, for a program that is not git and
    outlives this script (the session start_issue_chat.py starts)."""
    env = dict(os.environ)
    if _before is not None:
        for key in _settings(env):
            del env[key]
        env.update(_before)
    return env


def push_env():
    """The environment for the push itself: in another repository the installed clone's pre-push
    runs, which nothing can rewrite between the check and the push."""
    env = dict(os.environ)
    if _off:
        set_env([('core.hooksPath', os.path.join(CLONE, os.path.dirname(TEMPLATE)))], env)
    return env


def guard(*folders, push=False, start=None):
    """Check every folder a script will run git in; set ALWAYS, and on another repository OFF,
    for every git this process starts. Raises Refused with the reason and what to do: a person
    looks, because an agent that clears the reason undoes the check or someone's own setting."""
    global _before, _off
    if _before is None:
        _before = _settings(os.environ)
        set_env(ALWAYS)
    for folder in folders:
        if folder is None:
            continue
        try:
            foreign = check(folder, push=push, start=start) == 'foreign'
        except Refused as e:
            raise Refused('refused (#220): %s. This script runs git in %s outside the sandbox, so '
                          '%s%s' % (e, folder, ASK, '; if it is in order, a session whose working '
                                    'folder is in that repository can do this' if e.there else '')
                          ) from None
        if foreign and not _off:
            set_env(OFF)
            _off = True
            r = subprocess.run(['git', '-C', folder, 'config', 'core.hooksPath'],
                               capture_output=True, text=True, stdin=subprocess.DEVNULL)
            if r.stdout.strip() != os.devnull:
                raise Refused('refused (#220): this git takes no settings from the environment (git '
                              '2.31 and later do), so hooks of %s would run outside the sandbox; '
                              'a newer git is needed for another repository' % folder)


def apply(*folders, push=False, start=None):
    """guard(), with exit 2 and the reason on stderr when a folder is refused."""
    try:
        guard(*folders, push=push, start=start)
    except Refused as e:
        sys.stderr.write('%s.\n' % e)
        sys.exit(2)
