# Decisions

What `claude-analytics` is for, what it promises, and what it leaves out. Its terms are
defined in `docs/concepts.md`.

## What it is for

It reads the transcripts that Claude Code writes on this machine and answers, for one
person: where did the tokens go, how close did the account come to its usage limits,
what fills the context and why, and what change would spend fewer tokens for the same
work. The reader is the owner; the decisions it serves
are which settings, effort levels, models, agents, tools, servers, skills and
instruction files to change.

It answers in three places: a run folder, which keeps the facts; an HTML summary in each
run folder, which puts the possible savings first; and a marimo notebook, which explores
the store, filtered by any dimension and by a session's spend and length.

Runs are made by hand or by a timer, at any cadence: each catches up whatever the run
before it had not read. A transcript that Claude Code deletes before a run has read it
is lost to the store, so runs should come more often than Claude Code's
`cleanupPeriodDays`, 30 days unless set.

## Rulings

- R1. Python 3.14 or later, with uv, ruff and pytest; DuckDB for queries over Parquet;
  pyarrow to write tables. The notebook's libraries, marimo, polars and altair, are a
  dependency group of their own, so that `collect` needs none of them.
- R2. A run reads settled lines only, and only those past its transcript's watermark, so
  that two runs never read one line twice and a run catches up whatever the run before
  it had not read, however long ago that run was.
- R3. A run writes one folder under `runs/` and never changes another: the store is the
  union of the folders that hold a manifest. A run holds the data directory's lock; a
  folder is written under a temporary name and renamed once complete, so that a run
  that fails leaves no folder that the store reads.
- R4. The store holds no text from a transcript: no prompt, file, instruction, command,
  command output or model text. It holds identifiers, names, paths, sizes, counts, times
  and tokens, and labels: a session's title, an agent's description, a workflow agent's
  label and phase, a limit's kind, and the status of extra usage and the reason it is
  off, as a refusal states them. A command's program name and a URL's host are kept as a
  call's target.
- R5. Spend is in US dollars at list price, from `prices.toml`, whose rows give their
  source and date. A model without a row has an unknown spend, never zero; a request
  whose output its transcript never gave, as in most responses of Claude Code before
  2.1.309, has at least its input's spend; and a sum that includes either says "at
  least", with the count of such requests. Fast speed costs twice the standard price for every
  kind of token, as the price list gives it for input and output; Haiku 5.5's price for
  prompts over 100,000 tokens is not modelled.
- R6. A transcript that cannot be read fails its own row of the run's manifest; the
  others are read, and the command exits with status 1. A fault of the command itself,
  its options, the data directory or its lock, refuses the run with status 2.
- R7. A saving is claimed only by the rules of its entry in `docs/concepts.md`; a
  figure that no rule turns into a saving, such as an agent's start-up or the thinking
  tokens of an effort level, is shown as a figure.

## Promises

- P1. The views count each fact once, whatever the number of runs that read it, and a
  response or a call that several transcripts hold once, in the session that began
  first.
- P2. The spend of a request is computed from the usage of its response alone.
- P3. Every figure of the report can be found again in the notebook from the same
  views.

## Scope

In: the transcripts of Claude Code under the Claude directory, main threads, subagents'
and workflows' agents; subagents' meta files and workflows' journals; the refusals of
usage limits that the transcripts record.

Out, until a plan brings them in: what fills the context, which a plan of its own
brings; the desktop app's own session files; Codex and other tools; copies of
transcripts; prices fetched online; Anthropic's usage and cost reports; hooks' runs as
such; API errors other than refusals, and retries; agents' cache-state files; which
language server answered an LSP call, beyond its language.

## Open questions

- Q1. Whether to read the desktop app's session files for titles, forks and the
  sessions' effort settings.
