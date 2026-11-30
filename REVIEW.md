# Review checklist

The reviewer reads this file from the base branch (the `review-change` skill, step 4) and, for
each item whose trigger matches the diff, answers its question; a "no" is a finding.

An item enters when its pattern was seen in two pull requests and its trigger can be read from
a diff; it names those two. At most 10 items and 3,000 bytes (`tests/skills_format.py`): a new
item over the cap replaces a weaker one. An item leaves, without ceremony, when a test, hook or
script catches the pattern, or when it no longer occurs. Git history keeps what left.

- **Windows.** Trigger: a script or test that builds or compares paths, uses symlinks, starts a
  child process or writes to stdout or a pipe. Ask: does it hold on Windows: `\` and `/`, no
  symlinks, cp1252 output, EINVAL on a closed pipe? Seen: #81, #119.
- **The same fact elsewhere.** Trigger: the diff changes a behaviour, option, mode or route
  that another skill, header or document also states. Ask: is every other statement of it
  (search for it) updated in this change? Seen: #114, #190.
- **Absolute words.** Trigger: added prose says the code does something "never", "only",
  "always" or for "every" case. Ask: which line makes it true, and does the case it rules out
  fail when you run it? Seen: #61, #179.
- **A named next step.** Trigger: a refusal or error message, or a skill step, that names what
  to do next or how to back out. Ask: followed literally from that state, does it succeed,
  without looping, being refused again or needing a forbidden git operation? Seen: #54, #109.
- **Lookalikes.** Trigger: a regex or matcher that decides an identity or a permission (an
  issue number, a row, a list line, a host, an answer). Ask: what else matches, and does any
  of it widen what passes? Seen: #76, #175.
- **Git by hand.** Trigger: code that parses git output or resolves a path, pathspec or ref
  itself. Ask: is the output pinned (`-z`, quoting) and does it behave as git does from a
  subfolder and with non-ASCII names? Seen: #109, #176.
- **Stale state.** Trigger: code that writes a state, marker or manifest file a later run
  reads. Ask: is it overwritten or cleared on every exit path (failure, empty result, abort)?
  Seen: #78, #150.
