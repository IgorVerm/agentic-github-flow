# Writing a skill: the Agent Skills standard

The fixed reference for writing and changing a skill is the **Agent Skills standard** at
[agentskills.io](https://agentskills.io/home), an open standard that originated at Anthropic and
that Claude Code follows, as do other clients. Each client's own documentation stays the guidance
for that client: Anthropic's for Claude Code. This file copies nothing from the standard beyond
what the checks below need. Before you write or change a skill, read the page for that kind of
change; check the [index](https://agentskills.io/llms.txt) for new pages.

The pages were read on 2026-10-30. None shows a version or a date.

## The standard

| Source | Read it for |
|---|---|
| [Overview](https://agentskills.io/home) | What loads when: discovery, activation, execution |
| [Specification](https://agentskills.io/specification) | The format: every check below |
| [Quickstart](https://agentskills.io/skill-creation/quickstart) | The smallest working skill |
| [Best practices](https://agentskills.io/skill-creation/best-practices) | Writing or revising a body: what to cut, scope, when to load a support file, gotchas, checklists, validation loops |
| [Optimizing descriptions](https://agentskills.io/skill-creation/optimizing-descriptions) | Changing a description |
| [Evaluating skills](https://agentskills.io/skill-creation/evaluating-skills) | Judging whether a change made a skill better |
| [Using scripts](https://agentskills.io/skill-creation/using-scripts) | A skill that runs commands, and any script it calls: no prompts, `--help`, errors, stdout and stderr, exit codes, output size |
| [Adding skills support](https://agentskills.io/client-implementation/adding-skills-support) | What a client does with a skill: a bad file is warned about or skipped, the `.agents/skills/` convention, opting out of model invocation |

## The clients and the validator

| Source | Backs |
|---|---|
| [Claude Code: skills](https://code.claude.com/docs/en/skills) | The fields Claude Code adds; the skill listing has a budget of about 1% of the context window and drops the least-used descriptions when it overflows; malformed YAML leaves a skill with empty metadata, so it is never picked; `claude plugin validate` |
| [`skills-ref` validator source](https://github.com/agentskills/agentskills/blob/main/skills-ref/src/skills_ref/validator.py) | What the standard's own validator checks: six fields, an unknown field is an error, the name, description and `compatibility` rules |

## The checks

| The specification says | Check it as |
|---|---|
| `name`: 1-64 characters, lowercase letters, digits, single inner hyphens, equal to the folder | The same |
| `description`: 1-1024 characters | 40-500 (below) |
| `compatibility`: 1-500 characters if present | The same |
| Frontmatter is YAML | Each value on one line, except the keys indented under `metadata:`; a plain value holds no `: ` (an error to a strict parser) and no ` #` (starts a comment and cuts the value) |
| Six fields | Those six, plus `disable-model-invocation` (below) |
| `SKILL.md` under 500 lines | The same, the whole file |
| Body under 5000 tokens (recommended) | Estimated as characters divided by 4 |
| File references one level deep | Every file that a linked `.md` support file links to is linked from `SKILL.md` itself; every relative link resolves |

## Where these checks are stricter, on purpose

| Subject | The standard | Here | Why |
|---|---|---|---|
| Description length | 1-1024 | 40-500 | Every description sits in every session's list. At 1024 characters, eight skills already pass a listing budget of 8,000 characters, the smallest a client here gives; at 500, sixteen fit. The floor stops a description too short to pick its skill |
| `disable-model-invocation` | Not a field | Allowed for a skill only the user starts, always together with each other client's own switch for it (`tests/skills_format.py` checks both) | Claude Code's way to keep a skill from the model; such a skill fails `skills-ref` and cannot be uploaded to claude.ai |
| Description wording | Err on the side of triggering | Narrow triggers where a skill can do damage or costs much | Broad descriptions load cleanup procedures for unrelated tasks |
| Testing a description | About 20 queries, 3 runs each | One request that should pick the skill and one that should not | A mini test catches a wrong trigger at a fraction of the cost |
| Scripts | `scripts/`, `references/`, `assets/` recommended | Support files beside `SKILL.md`; scripts in a `scripts/` folder the skill names by a relative path | One script can serve several skills of a plugin |

## Where skills live

In a repository, Claude Code reads a skill at `.claude/skills/<name>/SKILL.md`. Where another
client reads skills from another folder, one of the two is a symlink to the other, so a skill is
written once; that client's rules say which. No client command checks a skill against the table
above. `claude plugin validate` takes a plugin, a project or a `skills` folder, not one skill's
own folder; it fails on frontmatter that is not valid YAML and warns about a missing description,
but passes a name that is not the folder's, a description over 1024 characters and an unknown
field (CLI 2.1.322, measured 2026-12-20). So run it, check the skill against the table yourself,
and after changing a description, try the two requests in a fresh session of each client.
