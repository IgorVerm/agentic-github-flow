---
name: review-security
description: Review a change or a whole repository for security defects, committed secrets and vulnerable dependencies. Use when a change touches authentication, authorization, access policies, secrets or environment configuration, dependencies, deployment configuration or input handling of a public service; when reviewing such a change for another agent; or when the user asks for a security review or audit.
---

# Security review of a change or a repository

A review finds and reports; it changes code only when the task asked for fixes. It never rotates
or creates a key, changes a live system, installs a tool, pushes, or weakens a gate or a test to
get a pass. A real secret found stops everything else: tell the user the file and the commit;
the secret is revoked first, and history is cleaned up only on the user's word (it needs a
force-push).

`<plugin>` is the folder two levels above this skill's folder. The checks are in
[checklist.md](checklist.md), each with its source; the sources, with the date they were read,
are in [sources.md](sources.md).

1. **Scope and context.** A change: the diff of the branch against the default branch and the
   files it touches. An audit: the whole repository. Read the repository's `AGENTS.md`,
   `HANDOFF.md` and any security document they name first, and the company overlay's data
   classes if one is installed; note what the repository already enforces, so the review judges
   the change against it instead of restating it.
2. **Secrets.** `python3 <plugin>/scripts/scan_secrets.py <repo>` for the tree, with
   `--history` for an audit or when the change touches configuration. It prints the pattern,
   the file, the line and the commit, never the value. History can take minutes: run it in the
   background, waiting in this turn. A finding on a test fixture or a regular expression is
   dismissed with one line saying why; anything else goes to the user as above. One the
   pre-push hook refuses goes, on the user's word, into `.secret-scan-allow` (`--fingerprints`;
   the script's header owns the form); a review reads every new entry.
3. **Dependencies.** `python3 <plugin>/scripts/audit_dependencies.py <repo>` checks every
   lockfile (npm, pnpm, Cargo, poetry, uv, composer, pinned requirements) against the OSV
   database, with `npm audit` as a cross-check where npm is present. It sends package names and
   versions to osv.dev, to the public npm registry (`npm audit`, always registry.npmjs.org;
   `--no-npm` leaves it out) and, with `--upgrades`, to the npm and PyPI registries and
   endoflife.date: ask the user before the first run in a repository, naming those
   destinations, and skip it where the company overlay forbids it. Default threshold `high`; `--level moderate` before a deploy.
   `--upgrades` adds the latest release of each direct dependency and the support status of
   frameworks and runtimes: a cycle past its end of support is a finding, a major behind is
   advice. A transitive finding is fixed through the direct dependency that pulls it in; a
   finding with no fix is suppressed only per advisory id, with the reason on the issue. A
   requirement it cannot audit (not pinned with `==`, a URL, a path, an include it does not read)
   is listed as `unaudited` with its file and line, and ranks as moderate.
   Where the user has installed osv-scanner ([sources.md](sources.md) §Installing osv-scanner),
   the same run asks it for a second opinion, sending only package names and versions to
   api.osv.dev, and lists what only one side found: an `only-osv-scanner` advisory is checked
   like any finding of the script, whose exit code stays the verdict (on a requirement the
   script lists as unaudited it is for the lower bound, not an installed version). For a Rust
   repository on Linux, an audit may add `--reachability`, which marks each advisory that names
   functions reachable or not: context for the report, never a reason to suppress. It runs
   `cargo build`, which executes the branch's build scripts and procedural macros, fetches from
   crates.io and writes `target/release`, so ask the user first, naming that, and run it on an
   exported copy of the branch (as for the base below), not on the checkout.
   For a change, run it with `--json` on the branch and on the default branch's lockfiles, and
   compare advisory id and package: what both show already stood on the base (`checklist.md`
   §Severity says what that means for the merge). The base needs no checkout: list its
   lockfiles with `git ls-tree -r --name-only origin/HEAD`, export them into a new empty folder
   outside every checkout with `git archive -o <folder>/base.tar origin/HEAD -- <those paths>`
   and `tar -xf <folder>/base.tar -C <folder>`, and run the audit there with `--no-npm`. A worktree of the default branch instead would have
   to be removed again, and in a large repository it copies every asset.
4. **The client's own review.** In Claude Code, `/security-review` on the branch. In another
   client, its own review command with the focus text in `checklist.md` §Focus for a client
   review. Their findings
   are input: check each against the code before it becomes yours, and keep the ones they
   missed.
5. **The checks** of `checklist.md`, area by area, for the files in scope (access control and
   ownership, authentication and sessions, input, injection and output, secrets and
   configuration, supply chain, error handling and logging, agents and tools), plus the stack
   notes that match the repository. Trace each user input to where it is used; the diff alone
   does not show the sink.
6. **Report** on the owning issue or pull request, signed `🤖 <model> (reviewer):`, in the
   format of `checklist.md` §Report, severity first; then the areas confirmed clean, one line
   each; then what was not checked. No secret value, no personal data, environment variables by
   name only. A finding that blocks the merge says so; `checklist.md` §Severity owns what each
   level means for a merge and a release, the due dates, and the tracking issue of a finding
   that already stands on the default branch.

Optional cross-checks, never requirements: Gitleaks for `scan_secrets.py`, osv-scanner (built
into the audit, above), and the vendors' own deep-scan tools when the user installs them.
