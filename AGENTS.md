# Working in this repository

This repository holds `claude-analytics`, a command-line tool in Python that reads
Claude Code's transcripts into run folders, writes an HTML summary of where the tokens
went and what would save some, and offers a marimo notebook over the same store.
`docs/decisions.md` says what it is for and what it leaves out; `docs/concepts.md`
defines its terms.

## Workflow

Every change follows the skill `workflow:plans`; load it before the first edit. In this
repository: plans are `docs/work/plans/NNN-slug.md`, each beside its `NNN-checks.sh`,
not tracked, since `docs/work/` is ignored; done plans move to `docs/work/changelog/`;
the order of plans and what waits on the owner are in `docs/work/roadmap.md`. The check
is `make check`.

Each plan has a section *Concepts*, which the review of its draft checks against
`docs/concepts.md` and against the other open plans:

```markdown
## Concepts

Adds: <concepts or derived terms>
Changes: <and how>
Retires: <and what replaces them>
Relies on: <concepts used unchanged>
Reuses: <functions and types at the base that the steps call or extend>
```

- Every type belongs to a concept whose `home` names it. The concept check,
  `tests/test_concepts.py`, which `make check` runs, fails otherwise.
- `docs/concepts.md` changes only in a plan that declares the change, and the pre-merge
  summary shows the diff of its kernel. It is never edited to make a check pass. Adding
  to an existing concept's `home` or `operations` a type or a function that serves it
  is not a change to declare; the pre-merge summary lists each, with why.
- Where the code differs from a definition goes in `docs/differences.md`, created at the
  first difference, each classed as a defect of the code, a defect of the definition, an
  aspiration or an intended gap.
- Tests take their expectations from `docs/concepts.md` and `docs/decisions.md`, never
  from the implementation. A scenario's test is named after its identifier, `.` and `-`
  becoming `_`. Tests build their own Claude directory and data directory under pytest's
  temporary path, and never read the owner's.
- Fixtures are synthetic: no transcript of the owner's, nor any part of one, is
  committed. One synthetic Claude directory, `tests/fixtures/claude/`, is committed
  for the end-to-end checks of `collect` and of the notebook.
- A size per plan: its draft gives an expert's estimate of the lines it adds to `src/`
  and `tests/`, as a range and a median, and its ceiling, the median plus 15%. A ceiling
  is never a target: fewer lines are better. `make size` gives the counts.
- A new dependency is named in its plan's *Decisions*.

## Reuse before repetition

Before writing a function or a type, look for one with the same job: in the `operations`
lists of `docs/concepts.md`, then in the modules concerned. A figure that the report
and the notebook both show is computed by one view of `store`, never twice.

## The kernel

```
Run       one collection: the transcripts it read, from where to where, the facts it added
Session   one conversation of Claude Code: its project, beginning and title
Thread    the requests of a session that extend one context: the main one or an agent's
Request   one request that a thread sends to the model, with its response and usage
Call      one use of a tool: its tool, server, target, sizes, status and duration
Price     what a million tokens of each kind cost on a model, at list price
Limit     a usage limit of the account: its kind, its refusals and the resets they name
Context window  the most tokens that one request may hold on a model, response included
```

Words to avoid: agent and subagent, for a thread; message, prompt or call, for a
request; cost alone, bill and usage, for spend; snapshot or sync, for a run; session or
window, for a cycle.

## Layout

```
README.md            what the tool does, how to run it, and how to open the notebook
docs/decisions.md    what the tool is for: reader, rulings, promises, scope, questions
docs/concepts.md     the kernel, its derived terms, and scenarios with their verdicts
docs/screenshots/    the README's images, which `make screenshots` makes again
docs/work/           plans, their checks and notes, and the roadmap; not tracked
src/claude_analytics/
                     the package; prices.toml, the list prices with their source, and
                     context_windows.toml, the context windows with theirs
notebooks/explore.py the marimo notebook
tests/               the tests, each building its own synthetic Claude directory
tests/demo.py        the synthetic Claude directory that the README's images show
```
