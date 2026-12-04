#!/usr/bin/env python3
"""Usage: python3 tests/codex_policy.py   (exits non-zero on any mismatch; CODEX=<path> overrides the binary)

Protects: plugins/guards/policy/*.rules (loss)

Checks every command below with `codex execpolicy check` against the guards plugin's
policy/git-safety.rules ALONE and COMBINED with ~/.codex/rules/default.rules (when present; only
read). Exits 77 (skipped) when no codex command is found.
  CASES: alone must equal the expected decision; combined must keep forbidden/prompt, and "none"
         may only become "allow" (default.rules' accumulated approvals).
  GAPS:  option-order and `git -C` cases prefix rules cannot see. Expected = the ACTUAL decision,
         alone and combined, so the matrix records each gap and fails if it ever changes. The tag
         names what does cover it.
Part 2 checks policy/delete-guard.rules: DELETE_CASES alone and combined with git-safety.rules
(and default.rules when present), DELETE_GAPS alone (what prefix rules cannot see, pinned).
Part 3 checks the opt-in policy/gcloud.rules (--guards gcloud, #89) the same way: GCLOUD_CASES
alone and combined with the other two (and default.rules), GCLOUD_GAPS alone.
Run before committing any change to either rules file: one failing match/not_match example stops
the whole file from loading.
"""
import json, os, shlex, shutil, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
RULES = os.path.join(HERE, "..", "plugins", "guards", "policy", "git-safety.rules")
DELETE_RULES = os.path.join(HERE, "..", "plugins", "guards", "policy", "delete-guard.rules")
GCLOUD_RULES = os.path.join(HERE, "..", "plugins", "guards", "policy", "gcloud.rules")
DEFAULT = os.path.expanduser("~/.codex/rules/default.rules")
BUNDLED = ("/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex",)  # macOS app
CODEX = (os.environ.get("CODEX") or shutil.which("codex")
         or next((p for p in BUNDLED if os.path.exists(p)), BUNDLED[0]))

CASES = [
("git push --force origin main","forbidden"),("git push -f","forbidden"),("git push --force-with-lease","forbidden"),
("git push --delete origin x","prompt"),("git push -d origin x","prompt"),("git push --mirror","forbidden"),("git push --prune origin","forbidden"),
("git push --no-verify origin main","forbidden"),
("git reset --hard HEAD","forbidden"),("git branch -D x","forbidden"),("git branch -f main HEAD~1","forbidden"),("git branch --force main x","forbidden"),
("git clean -fd","forbidden"),("git restore a.txt","forbidden"),("git restore --staged a.txt","forbidden"),
("git checkout -- a.txt","forbidden"),("git checkout .","forbidden"),("git checkout -f main","forbidden"),("git switch -f main","forbidden"),("git switch --discard-changes main","forbidden"),
("git stash drop","forbidden"),("git stash clear","forbidden"),("git rebase main","forbidden"),
("git tag -d v1","forbidden"),("git tag -f v1","forbidden"),("git worktree remove --force ../wt","forbidden"),
("git filter-branch --tree-filter x","forbidden"),("git filter-repo --path x","forbidden"),("git replace a b","forbidden"),("git prune","forbidden"),
("git reflog expire --all","forbidden"),("git reflog delete HEAD@{1}","forbidden"),("git gc --prune=now","forbidden"),("git gc --prune","forbidden"),
("git update-ref -d refs/heads/x","forbidden"),("git update-ref refs/heads/main abc","prompt"),
("git commit --amend -m x","prompt"),("git commit --no-verify -m x","forbidden"),("git commit -n -m x","forbidden"),("git commit -a -m x","forbidden"),("git commit --all -m x","forbidden"),
("git add -A","forbidden"),("git add --all","forbidden"),("git add .","forbidden"),("git add -f .env","forbidden"),("git add --force x","forbidden"),
("git -c core.hooksPath=/dev/null commit -m x","prompt"),
("git config --global user.email x","forbidden"),("git config --system x y","forbidden"),("git config --local core.bare true","forbidden"),("git config --unset user.name","forbidden"),
("git config core.hooksPath /dev/null","forbidden"),("git config credential.helper x","forbidden"),("git config user.email x","forbidden"),("git config user.name x","forbidden"),
("git remote add up x","prompt"),("git remote set-url origin x","prompt"),("git remote remove origin","prompt"),("git remote rm origin","prompt"),("git remote rename a b","prompt"),
("gh repo delete o/r","forbidden"),("gh repo archive o/r","forbidden"),("gh repo edit --visibility public","forbidden"),("gh repo rename x","forbidden"),
("gh release delete v1","forbidden"),("gh issue delete 5","forbidden"),("gh label delete x","forbidden"),
("gh secret set X","forbidden"),("gh ssh-key add k.pub","forbidden"),("gh auth token","forbidden"),("printenv","forbidden"),("printenv GITHUB_TOKEN","forbidden"),
("gh auth status","prompt"),("gh auth refresh -s delete_repo","prompt"),("gh api repos/o/r","prompt"),("gh api -X DELETE repos/o/r/git/refs/heads/x","prompt"),
("gh repo create x --private","prompt"),("gh pr merge 3","prompt"),("gh release create v1","prompt"),("gh gist create f","prompt"),
("git push origin main","prompt"),("git push origin main --force","prompt"),("git push origin +main","prompt"),("git push origin :feature","prompt"),
# must stay usable: no rule in git-safety.rules
("git status","none"),("git add src/main.rs","none"),("git commit -m x -- a.txt","none"),("git diff","none"),("git log --oneline","none"),
("git checkout main","none"),("git switch -c lane/x","none"),("git branch -d x","none"),("git stash push -m wip -- a","none"),("git merge --no-ff lane/x","none"),
("git worktree add ../wt -b lane/x","none"),("git worktree remove ../wt","forbidden"),("git worktree prune","none"),
("python3 remove_merged_worktree.py ../wt","none"),("git config --get user.email","none"),("git remote -v","none"),("git reflog","none"),
("git gc","none"),("git tag v2","none"),("git reset -q -- a.txt","none"),("gh issue view 3","none"),("gh issue close 3 --comment x","none"),("gh issue list","none"),("gh label list","none"),
("git add -A","forbidden"),
("git checkout --detach --force HEAD","forbidden"),
]

# (command, alone, combined, what covers it)
GAPS = [
("git add example.txt -A", "none", "allow", "known-gap:Claude deny; git guard hook"),
("git add example.txt --all", "none", "allow", "known-gap:Claude deny; git guard hook for Codex"),
("git add src -f", "none", "allow", "known-gap:Claude deny; git guard hook for Codex"),
("git commit -m probe --no-verify", "none", "allow", "known-gap:Claude deny; git guard hook for Codex"),
("git commit -m probe -n", "none", "allow", "known-gap:Claude deny; git guard hook for Codex"),
("git commit -m probe --amend", "none", "allow", "known-gap:Claude ask; pre-push hook if the commit was pushed; else git guard hook for Codex"),
("git commit -m probe -a", "none", "allow", "known-gap:Claude deny; git guard hook for Codex"),
("git reset HEAD~1 --hard", "none", "none", "known-gap:Claude deny; git guard hook for Codex"),
("git -C /tmp push origin main", "none", "none", "known-gap:Claude ask; Codex push not prompted; pre-push hook refuses force, unmerged deletes, secrets and personal data, not the push itself; the written rule"),
("git -C /tmp push --force origin main", "none", "none", "known-gap:pre-push hook; Claude deny"),
("git -C /tmp commit --no-verify -m x", "none", "none", "known-gap:Claude deny; git guard hook for Codex"),
("git -C /tmp tag -d x", "none", "none", "known-gap:Claude deny (git -C twin); git guard hook for Codex"),
("git -C /tmp worktree remove ../wt", "none", "none", "known-gap:Claude deny; git guard hook for Codex"),
]

DELETE_CASES = [
("rm -r build","prompt"),("rm -R build","prompt"),("rm -rf build","prompt"),("rm -fr build","prompt"),("rm -Rf x","prompt"),
("rm -rfv x","prompt"),("rm --recursive x","prompt"),("/bin/rm -rf x","prompt"),("rm -f -r x","prompt"),("rm -v -rf x","prompt"),
("rm --force --recursive x","prompt"),("rm -iR x","prompt"),("rm -Rfv x","prompt"),("rm -rI x","prompt"),("rm -dr x","prompt"),
("xargs -n 2 rm","prompt"),("xargs -P 2 rm","prompt"),("xargs -0r rm","prompt"),("xargs -I% rm %","prompt"),("xargs rm","prompt"),
("xargs rm -rf","prompt"),("xargs -0 rm -f","prompt"),("xargs -n1 rm -rf","prompt"),("xargs -n 1 rm -rf","prompt"),
("xargs -I {} rm {}","prompt"),("xargs -0 -n 1 rm -f","prompt"),
# must stay usable
("rm a.txt","none"),("rm -f a.txt","none"),("rmdir x","none"),("trash x","none"),("xargs grep x","none"),
("xargs -0 grep x","none"),("find . -name x","none"),("git rm --cached a.txt","none"),
]

# (command, decision, what covers it): prefix rules cannot see these; Codex's own check of
# `rm -f` or its sandbox's write roots do, and the written rule binds where those do not reach.
DELETE_GAPS = [
("find . -name x -delete", "none", "known-gap:sandbox write roots only"),
("find . -name x -exec rm {} +", "none", "known-gap:sandbox write roots only"),
("rm -i -v -r x", "none", "known-gap:third flag position; sandbox only"),
("rsync -a --delete src/ dst/", "none", "known-gap:sandbox write roots only"),
("sudo rm -rf x", "none", "known-gap:unmeasured; sudo needs a password Codex cannot give"),
("rm -rfvi x", "none", "known-gap:cluster of four letters; sandbox only"),
("xargs -n 1000 rm", "none", "known-gap:unlisted number; sandbox only"),
("xargs -s 4096 rm", "none", "known-gap:unlisted flag; sandbox only"),
("xargs -d '\\n' rm -rf", "none", "known-gap:unlisted flag value; sandbox only"),
]

GCLOUD_CASES = [
("gcloud run deploy web --source .","prompt"),("gcloud auth list","prompt"),("gcloud auth print-access-token","prompt"),
("gcloud sql connect db --user=postgres","prompt"),("gcloud","prompt"),("gsutil cp gs://b/x .","prompt"),
("bq query --use_legacy_sql=false x","prompt"),("cloud-sql-proxy p:europe-west1:db","prompt"),("cloud_sql_proxy -instances=x","prompt"),
# must stay usable
("ls ~/.config","none"),("gcloudx","none"),("bqx","none"),("git status","none"),("psql -h localhost","none"),
]

# (command, decision, what covers it): prefix rules see the program's name at the start only.
GCLOUD_GAPS = [
("/opt/homebrew/bin/gcloud auth list", "none", "known-gap:full path; Claude with sandbox.enabled: read deny on the credentials; else the written rule"),
("env gcloud auth list", "none", "known-gap:wrapper; Claude with sandbox.enabled: read deny on the credentials; else the written rule"),
("CLOUDSDK_CORE_PROJECT=prod gcloud run deploy", "none", "known-gap:variable in front; Claude with sandbox.enabled: read deny; else the written rule"),
("terraform apply", "none", "known-gap:other tools on the same credentials; Claude with sandbox.enabled: read deny; else the written rule"),
("bash -c 'gcloud auth list'", "none", "known-gap:wrapper in execpolicy check; Codex unwraps its own bash -lc, unmeasured"),
("cat ~/.config/gcloud/application_default_credentials.json", "none", "known-gap:Codex rules cannot close a folder; the written rule"),
("psql -h 10.0.0.5 -U app prod", "none", "known-gap:a database client to production looks like any other"),
]

def decide(rule_files, cmd):
    args = [CODEX, "execpolicy", "check"]
    for r in rule_files:
        args += ["--rules", r]
    p = subprocess.run(args + ["--"] + shlex.split(cmd), capture_output=True, text=True)
    if p.returncode:
        return "LOAD-ERROR: " + p.stderr.strip().splitlines()[-1]
    return json.loads(p.stdout).get("decision", "none")

def main():
    if not (os.path.exists(CODEX) or shutil.which(CODEX)):
        print("SKIP: no codex command (install Codex, or set CODEX=<path>)")
        return 77
    combined = os.path.exists(DEFAULT)
    fails = 0
    for cmd, expected in CASES:
        exp = expected.split(" ")[0]
        alone = decide([RULES], cmd)
        ok = alone == exp
        comb = decide([RULES, DEFAULT], cmd) if combined else "-"
        if combined:
            ok = ok and (comb == exp or (exp == "none" and comb == "allow"))
        if not ok:
            fails += 1
            print(f"FAIL  {cmd!r}: expected {expected}, alone={alone}, combined={comb}")
    for cmd, alone_exp, comb_exp, tag in GAPS:
        alone = decide([RULES], cmd)
        comb = decide([RULES, DEFAULT], cmd) if combined else comb_exp
        if alone != alone_exp or comb != comb_exp:
            fails += 1
            print(f"GAP CHANGED  {cmd!r}: expected alone={alone_exp} combined={comb_exp}, got {alone}/{comb} ({tag})")
    dl_files = [DELETE_RULES, RULES] + ([DEFAULT] if combined else [])
    for cmd, expected in DELETE_CASES:
        alone = decide([DELETE_RULES], cmd)
        comb = decide(dl_files, cmd)
        if alone != expected or (comb != expected and not (expected == "none" and comb in ("allow", "none"))):
            fails += 1
            print(f"FAIL delete-guard  {cmd!r}: expected {expected}, alone={alone}, combined={comb}")
    for cmd, expected, tag in DELETE_GAPS:
        alone = decide([DELETE_RULES], cmd)
        if alone != expected:
            fails += 1
            print(f"GAP CHANGED delete-guard  {cmd!r}: expected {expected}, got {alone} ({tag})")
    gc_files = [GCLOUD_RULES, RULES, DELETE_RULES] + ([DEFAULT] if combined else [])
    for cmd, expected in GCLOUD_CASES:
        alone = decide([GCLOUD_RULES], cmd)
        comb = decide(gc_files, cmd)
        if alone != expected or (comb != expected and not (expected == "none" and comb in ("allow", "none"))):
            fails += 1
            print(f"FAIL gcloud  {cmd!r}: expected {expected}, alone={alone}, combined={comb}")
    for cmd, expected, tag in GCLOUD_GAPS:
        alone = decide([GCLOUD_RULES], cmd)
        if alone != expected:
            fails += 1
            print(f"GAP CHANGED gcloud  {cmd!r}: expected {expected}, got {alone} ({tag})")
    n = len(CASES) + len(GAPS) + len(DELETE_CASES) + len(DELETE_GAPS) + len(GCLOUD_CASES) + len(GCLOUD_GAPS)
    print(f"{n - fails}/{n} pass" + ("" if combined else " (default.rules absent: alone only)"))
    return 1 if fails else 0

if __name__ == "__main__":
    sys.exit(main())
