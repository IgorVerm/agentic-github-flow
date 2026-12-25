#!/usr/bin/env python3
"""Usage: python3 tests/claude_permissions.py   (exits non-zero on any finding)

Protects: plugins/guards/policy/claude-permissions.json (loss)

Checks the guards plugin's policy/claude-permissions.json, the one owner of the Claude Code ask
and deny rules that the installer merges with --guards: it parses, no rule appears twice or in
both lists, there is no allow list, and no git rule has a `*` that can reach into a commit
message (`git -C * …`, `git -c * …`, `git * …`, `git commit * …`, #33). Claude rules match
command text, and such a `*` spans the whole rest of the command, so `git -C * clean*` stopped
`git -C r commit -m "a clean step"`. The `git -C <dir>` spellings are the git guard hook's
(`--claude`); tests/claude_git_rules.py checks that the rules and the guard together still stop
every former form. The opt-in `gcloud` lists (--guards gcloud, #89): ask and deny only, no
duplicate and no rule the default lists already hold, each program both bare and with arguments,
and the gcloud configuration folder closed to reads.

Edits (#249): the deny rules refuse Claude's file tools the installed clone and the user's own
settings files, and leave a file of the same name in a repository checkout alone. edit_denied()
below reads the rules the way Claude Code documents them. Claude Code 2.1.322 itself gave the same
answer for the ten paths tried (seven denied, three not; the Write tool in a temporary home,
2026-12-20, on #249).

`gh api` (#282): the git guard hook judges it, because an ask rule for a field also stops a pure
read and nothing can take an ask back. So no ask or deny rule may match a call of
tests/gh_api_cases.py's READS, but for those in READS_ASKED, the known cost; the rules and the
hook together stop every one of its WRITES; and the rules alone stop its NET, for a call the hook
never saw.
"""
import importlib.util
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
POLICY = os.path.join(HERE, '..', 'plugins', 'guards', 'policy', 'claude-permissions.json')
_spec = importlib.util.spec_from_file_location(
    'installer', os.path.join(HERE, '..', 'tools', 'installer.py'))
_installer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_installer)
REACHES = _installer.REACHES_COMMIT  # owner: the installer, which also reports them

sys.path.insert(0, HERE)
import claude_git_rules as together  # noqa: E402 (the client's rule matching, and the git guard)
import gh_api_cases as gh  # noqa: E402

READS_ASKED = ('mutation', '-X POST')  # texts in a read that a rule for a hook that is away stops

HOME = '/me'
REPO = HOME + '/work/repo'  # where the session works
EDIT_DENIED = (
    '~/.agentic-github-flow/plugins/core/scripts/landing.py',
    '~/.agentic-github-flow/rules/core.md',
    '~/.agentic-github-flow/overlays/team/AGENTS.md',
    '~/.agentic-github-flow/tools/installer.py',
    '~/.agentic-github-flow/templates/pre-push',
    '~/.agentic-github-flow/install.sh',
    '~/.agentic-github-flow/.state/install.json',
    '~/.agentic-github-flow/.git/hooks/post-merge',
    '~/.claude/settings.json',
    '~/.claude/settings.local.json',
)
EDIT_PASSES = (
    REPO + '/plugins/core/scripts/landing.py',
    REPO + '/rules/core.md',
    REPO + '/install.sh',
    REPO + '/.claude/settings.json',
    REPO + '/.claude/settings.local.json',
    HOME + '/work/agentic-github-flow/plugins/core/scripts/landing.py',
    '~/.claude/CLAUDE.md',
)


def edit_denied(path, deny):
    """Whether an Edit(...) rule of `deny` covers path: `~/` anchors at the home folder, `//` at
    the root, anything else at any depth under the session's folder; `*` stays within a folder,
    `**` does not, and a matched folder covers what is in it. Edit rules cover Write too."""
    path = HOME + path[1:] if path.startswith('~/') else path
    for rule in deny:
        if not rule.startswith('Edit('):
            continue
        pattern = rule[5:-1]
        if pattern.startswith('~/'):
            pattern = HOME + pattern[1:]
        elif pattern.startswith('//'):
            pattern = pattern[1:]
        else:
            pattern = REPO + '/**/' + pattern
        regex = ''.join({'**/': '(?:.*/)?', '**': '.*', '*': '[^/]*'}.get(part, re.escape(part))
                        for part in re.split(r'(\*\*/|\*\*|\*)', pattern))
        if re.fullmatch(regex + '(?:/.*)?', path):
            return True
    return False


def main():
    with open(POLICY, encoding='utf-8') as f:
        policy = json.load(f)
    rules = policy['permissions']
    findings = []
    if set(rules) != {'ask', 'deny'}:
        findings.append('permissions must hold exactly ask and deny, found %s' % sorted(rules))
    for name in ('ask', 'deny'):
        entries = rules[name]
        findings += [f'{name}: duplicate {r}' for r in sorted(set(entries))
                     if entries.count(r) > 1]
        git = [r[5:-1] for r in entries if r.startswith('Bash(git ')]
        for rule in git:
            if REACHES.match('Bash(%s)' % rule):
                findings.append(f'{name}: Bash({rule}) has a * that can reach into a commit')
        print(f'{name}: {len(entries)} rules, {len(git)} git rules')
    findings += [f'in both ask and deny: {r}' for r in sorted(set(rules['ask']) & set(rules['deny']))]
    for rule in ('Bash(git push --force*)', 'Bash(git reset --hard*)', 'Bash(git push*)'):
        if rule not in rules['deny'] + rules['ask']:
            findings.append(f'missing core rule {rule}')
    findings += [f'an edit of {p} is not denied' for p in EDIT_DENIED
                 if not edit_denied(p, rules['deny'])]
    findings += [f'an edit of {p} is denied' for p in EDIT_PASSES
                 if edit_denied(p, rules['deny'])]
    print(f'edits: {len(EDIT_DENIED)} paths to deny, {len(EDIT_PASSES)} to leave alone')
    both = rules['ask'] + rules['deny']
    for command in gh.READS:
        hits = [r for r in both if together.rule_matches(r, command)]
        if hits and not any(text in command for text in READS_ASKED):
            findings.append(f'a gh api read is stopped by {hits}: {command}')
    findings += [f'a gh api write is not stopped: {c}' for c in gh.WRITES
                 if together.decide(c, rules) == 'allow']
    findings += [f'without the hook a gh api write is not stopped: {c}' for c in gh.NET
                 if not any(together.rule_matches(r, c) for r in both)]
    print(f'gh api: {len(gh.READS)} reads, {len(gh.WRITES)} writes, {len(gh.NET)} by rules alone')
    gcloud = {k: v for k, v in policy.get('gcloud', {}).items() if k != 'description'}
    if set(gcloud) != {'ask', 'deny'}:
        findings.append('gcloud must hold exactly ask and deny, found %s' % sorted(gcloud))
    else:
        default = set(rules['ask']) | set(rules['deny'])
        for name in ('ask', 'deny'):
            entries = gcloud[name]
            findings += [f'gcloud {name}: duplicate {r}' for r in sorted(set(entries))
                         if entries.count(r) > 1]
            findings += [f'gcloud {name}: {r} is already a default rule' for r in entries
                         if r in default]
        for program in ('gcloud', 'gsutil', 'bq', 'cloud-sql-proxy', 'cloud_sql_proxy'):
            for rule in (f'Bash({program})', f'Bash({program} *)'):
                if rule not in gcloud['ask']:
                    findings.append(f'gcloud ask: missing {rule}')
        for folder in ('~/.config/gcloud/**', '~/AppData/Roaming/gcloud/**'):
            for tool in ('Read', 'Edit'):
                if f'{tool}({folder})' not in gcloud['deny']:
                    findings.append(f'gcloud deny: missing {tool}({folder})')
        print(f'gcloud: {len(gcloud["ask"])} ask and {len(gcloud["deny"])} deny rules')
    for finding in findings:
        print('FAIL ' + finding)
    print('OK' if not findings else f'{len(findings)} findings')
    return 1 if findings else 0


if __name__ == '__main__':
    sys.exit(main())
