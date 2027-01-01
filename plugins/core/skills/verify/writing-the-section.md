# Writing a repository's Verification section

Read when a repository's `## Verification` section is first written, when a CI workflow is
switched off, and at every audit (§What `full` leaves out, §The list of critical paths). Its
rows and their defaults: the `repo-docs` skill's `skeleton.md`. Every repository that installs
the method gets the section; when `full` runs: `SKILL.md` step 2.

## Test kinds per project type

| Project | Fast | End to end (`drive`) | Property tests | Differential tests |
|---|---|---|---|---|
| Rust, including Bevy | `cargo fmt --check`; `cargo clippy --all-targets -- -D warnings`; `cargo test` for the changed crates | The application run headless for a fixed number of frames from a fixed seed: no panic, and a state the test can compare. A screenshot for what only eyes can judge, recorded as `seen` | `proptest` on pure logic: save and load round trips, invariants of the simulation, idempotent systems | Old against new across a refactor of the simulation: same seed, same inputs, same state after N steps |
| Python service or tool | Linter, type checker, tests of the changed package | The service started locally and called through its real interface | Hypothesis on parsers, serialisers, anything with an inverse | Old against new for a rewrite or migration, on sampled inputs |
| Web application | Linter, type check, unit tests of the changed module | A browser flow per user journey, with the trace kept on failure | fast-check on reducers, formatters, validation | A visual or response comparison across a framework migration |
| Rules, skills and scripts | The test scripts whose trigger matches | Hooks fed the input the client sends; the installer in a temporary home | Seeded generators from the standard library | A guard against its previous version |

- **Clippy with warnings denied belongs in the Rust fast check:** exact, fast, and not written
  by the author.
- **End to end pays most where there is a running product;** with one kind only, have this one.
- **Property tests pay where a statement holds for all inputs;** their inputs do not share the
  author's bias.
- **Differential tests pay during a rewrite** and are pruned after it.
- A dependency the project does not have yet is asked for first.
- `fast` selects by the changed paths (the changed crate or package, the test files whose
  trigger matches); a path the selection does not know runs everything, so selection costs
  speed, never a check. How `verify.py` reads the `fast` and `full` cells, and the changed paths
  it hands `fast` (`VERIFY_CHANGED`, `VERIFY_BASE`): its header
  ([verify.py](../../scripts/verify.py)).
- A project with a performance budget names in a line under the table its heaviest events, when
  they are measured again and who starts that.
- A project with a heavy harness (a game, a mobile app) keeps it as its own skill or script and
  names it under `drive`.

## What `full` leaves out

A check that someone must remember to run is one day forgotten, and a green `full` hides it. At
the first writing and at every audit, compare `full` with every check the repository holds: each
step of its CI workflows, a workflow that is switched off included, each check script and test
folder, and each check a document tells someone to run by hand. What `full` can run belongs in
it, also when a document names the moment to run it by hand. Only what `full` cannot run (it
needs another machine, a paid service, hours) gets a line under the table:
``- not in `full`: `<check>`: <why>; run by <who or what>, <when>``. Whoever switches a workflow
off, or takes a step out of one, makes the same comparison in that change. An audit change holds
the list of critical paths alone: the audit names in its text what `full` misses and opens an
issue for it, and a change of its own, on the maintainer's word, mends it.

## The list of critical paths

An audit agent writes it: a session with a fresh context that reads the repository, not the
history of one change. For each part of the code it asks: if this broke unnoticed, what would be
lost? A part is critical when the answer falls in one of these categories:

- **`loss`:** what cannot be taken back: data, money, security, a release.
- **`stop`:** the work stops.
- **`gate`:** one of the method's own gates, or an instrument the method's decisions rest on,
  even one that blocks nothing: `verify.py`'s record, the report on how the checks perform
  (`verify_report.py`) from which the gates to enforce are chosen.
- **`daily`:** a script every chat relies on daily (hand-over, start, archive, worktree,
  landing) whose silent failure stops or misleads all chats.
- **`silent`:** a wrong result that nothing shows, even one that can be undone. Silence
  decides: no estimate of the work a wrong result would cost keeps a part off the list, because
  agents misjudge that amount.

A part that fails loudly, so that it is noticed at once, and is redone by running it again
stays off, unless a category above holds it.

**The bound.** One line per part, no deep analysis: in the audit's pull request (in local-main
mode, its landing comment) each part read gets its category, or `none`, and one reason. A part
the audit doubts is listed with its line, not investigated further. The first audit reads every
part; a later one reads the parts changed or added since the commit the last audit read, and
every part only against a category that is new since then. The same place states the commit
the audit read and how many parts it read.

It writes the `critical paths` row with one line per entry under the table, naming the category
and the loss (``- `<pattern>`: <category>: <loss>``), as an audit change: a landing that changes
those lines and nothing else, for an issue of its own, approved by an independent reviewer. It
runs when the section is first written, again at each `Review by:` date of the repository's
`DESIGN_DECISIONS.md` entry for its verification settings, and when a category is added here.

The reviewer of an audit change checks; it does not audit again. It checks that the change
belongs to an audit issue and its session has no other change open or in hand that the list
bears on (otherwise it is refused, whatever it says); that every entry names its category and
the loss; that every removed entry says what changed in the code since it was listed (a removal
without that is refused); that no part of any category is missing; that
its text says what `full` misses, or that it misses nothing; that the number of parts read grows
with what changed, not with the whole repository, where what changed would do (otherwise it is sent back); and that the change holds nothing else. A missing part refuses the change only
when the finding names the part, its category and the loss in one line; a finding without that
is advice.

Then the first pruning pass applies the pruning rule (`SKILL.md`) to the checks that exist.

Each test file names in its header what it protects, in one paragraph:
`Protects: <critical path> (<category>), ...`, each path matching an entry of the list and
carrying that entry's category, or `Protects: none: <reason>`. In this method's repository
`tests/repo_checks.py` owns the format and fails a test file without it.
