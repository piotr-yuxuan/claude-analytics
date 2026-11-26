# Concepts

The kernel of `claude-analytics`: the few concepts from which every other term, type
and command is defined. Each entry says what the concept means, what it is not, the
words it rejects, its home in the code, its operations, and scenarios with a verdict. A
scenario's identifier is carried by the test that checks it.

- A kernel concept holds a fact that no other concept holds. A derived term holds none:
  it is defined from the kernel, and overlap between derived terms is harmless.
- Every type in the code, a class, a dataclass, an enum, a protocol or a type alias
  outside tests, and every view of `views.sql`, belongs to one concept or derived term,
  whose `home` line or Home cell names it in backticks. The concept check,
  `tests/test_concepts.py`, fails otherwise, on a home that names no type or view, and
  on a name defined twice.
- An entry's `operations` lists, one line each, the functions through which other
  modules act on the concept. An item opens with the function in backticks, `name` for
  a module's function or `Type.name` for a method, then says in a few words what it
  does. The list is chosen, not complete. The concept check fails on an item that names
  no such function.
- This file changes only through a plan whose section *Concepts* declares the change,
  approved by the owner. It is never edited to make a check pass.
- Definitions are timeless. Where the code differs from one goes in
  `docs/differences.md`, not here.

Tiers: *kernel*; *part of* a kernel concept; *derived*; *format*, words of Claude
Code's files, which the program reads and no answer names.

## Scenarios

Unless a scenario says otherwise, it holds with:

- one session `s`, whose main thread's transcript is under `projects/` of the Claude
  directory, and whose records are settled;
- the price of `claude-opus-5-5`: input $4, cache write 5 minutes $5, cache write 1 hour
  $8, cache read $0.20, output $20, per million tokens.

An accept scenario names what the store or the report must hold. A reject scenario
names what it must not hold.

## Run

- tier: kernel
- means: one execution of `claude-analytics collect`: when it began, the transcripts it
  read and where it began and stopped in each, and the facts it added to the store. A
  run writes its own folder and no other, and holds the data directory's lock while it
  runs.
- identity: the time it began, in UTC to the second, which names its folder,
  `runs/<YYYYMMDDTHHMMSSZ>/` under the data directory. A run whose folder exists is
  refused.
- part, watermark: for one transcript, the offset where a run began reading it and the
  offset where it stopped, the file's size, and a fingerprint, the SHA-256 of its first
  bytes up to the smaller of 4,096 and the stop offset. The latest run's manifest holds
  the watermark of every transcript the store has read. A transcript shorter than its
  stop offset, or whose fingerprint differs, is read again from its start.
- part, settled line: a complete line at or before the last `api-request` line of its
  file, or any complete line of a file left unmodified for the settle period, ten
  minutes unless the command says otherwise. A run reads settled lines only; the others
  wait for a later run.
- part, lock: an exclusive lock on the data directory, which a run holds from its start
  to its end. A folder under `runs/` without a manifest belongs to no run: the store
  never reads it, and the next run removes it.
- not: a copy of the Claude directory. A run keeps names, paths, sizes, counts, times
  and labels; it keeps no text of a prompt, a file, an instruction, a command or an
  output.
- avoid: snapshot, backup, sync, import.
- home: the type `Watermark`.
- operations:
  - `collect`: makes a run of a Claude directory's transcripts in a new folder of the data
    directory, with its manifest and report
  - `rebuild`: builds the latest run's report again from the whole store
  - `settled_end`: says where the settled lines of a chunk of a transcript end
  - `facts`: reads the complete lines of a chunk of a transcript into rows of facts
  - `run_folders`: lists the folders of the runs that hold a manifest
  - `data_dir`: chooses the data directory from an option and the environment
  - `connect`: opens the store of a data directory, its views over the runs' facts
  - `render`: writes the report of a store
- accept `run.catch-up`: run A reads a transcript of three settled lines from offset 0
  to its end; two settled lines are appended; run B reads it from A's stop offset to its
  new end, and the store counts the facts of the five lines, each once.
- reject `run.read-twice`: run B's watermark for that transcript beginning at 0.
- accept `run.unsettled-tail`: a transcript modified a minute ago, whose last
  `api-request` line is its 10th of 14: the run reads lines 1 to 10 and stops at the end
  of line 10.
- accept `run.idle-tail`: the same transcript left unmodified for longer than the
  settle period: the run reads its 14 lines.
- accept `run.small-append`: a transcript of 300 bytes read by run A, then a line
  appended: run B begins reading at offset 300.
- accept `run.rewritten`: a transcript whose first bytes changed since run A: run B
  reads it from offset 0, and the store counts each of its facts once.
- accept `run.gone`: a transcript deleted after run A: its facts stay in A's folder, and
  run B's manifest names it as gone.
- accept `run.tolerant`: a transcript that cannot be read fails its own row of the
  manifest, the others are read, and the command exits with status 1.
- accept `run.locked`: a second `collect` while a run holds the lock exits with status 2
  and writes no folder.
- accept `run.partial`: a folder under `runs/` without a manifest: the store does not
  read it, and the next run removes it.

## Session

- tier: kernel
- means: one conversation of Claude Code, known by its session id: its threads, its
  project, when it began, and its title.
- identity: the session id, a UUID.
- part, project: the working directory of the session's first record, cut before a
  worktree's marker wherever it stands in the path: `/.worktree/`, `/.worktrees/` or
  `/.claude/worktrees/`. Work in a worktree counts under the repository that holds it.
- part, beginning: the time of the session's first record.
- part, title: the last title, not empty, that the session's own main transcript gives
  it; a title record of that transcript that names another session is not read, as a
  fork writes some for its ancestors.
- not: a transcript, since a session's threads are in several; the desktop app's
  `local_` id.
- avoid: chat, workspace; conversation, for a thread.
- home: the views `sessions` and `session_starts`.
- operations: none yet.
- accept `project.worktree`: first record's working directory
  `/r/app/.worktree/001-first`: project `/r/app`.
- accept `project.worktree-subdirectory`: `/r/app/.worktree/001-first/src`: project
  `/r/app`.
- accept `project.subdirectory`: `/r/app/docs`: project `/r/app/docs`.
- accept `title.own`: `f`'s main transcript gives `f` the title `Review` and its parent
  `s` the title ``: `f`'s title `Review`, and `s`'s unchanged.

## Thread

- tier: kernel
- means: the requests of one session that extend one context: each request's input is
  an earlier request's input, cut or not, followed by new messages. The main thread is
  the one the person talks to; an agent thread is run by an agent that a call of
  another thread started, a subagent or a workflow's agent.
- identity: (session id, agent id), the agent id empty for the main thread.
- part, kind: `main`, `agent` or `workflow`.
- part, agent type: for an agent or workflow thread, such as `general-purpose`,
  `Explore` or a plugin's agent: as its meta file gives it, else as Claude Code
  attributes the thread's responses. A workflow's agents all have the type
  `workflow-subagent`; their workflow's label and phase tell them apart.
- part, description: the description that the spawning call gave the agent, a label.
- part, spawning call: the call that started an agent thread, when its meta file names
  it; a workflow's agents have none.
- part, workflow: for a workflow thread, the workflow's id, and the label and phase that
  its journal gives the agent.
- part, sequence: the order of the thread's requests, by the time of their responses.
- not: a transcript; a session.
- avoid: agent, for a thread; subagent; sidechain; conversation.
- home: the view `threads`.
- operations: none yet.
- accept `thread.main`: records with no agent id in `s`'s transcript: thread `(s, )`,
  kind `main`.
- accept `thread.agent`: a transcript `subagents/agent-a1.jsonl` beside a
  `agent-a1.meta.json` that gives agent type `Explore`, description `Find the parser`
  and tool use `toolu_9`: thread `(s, a1)`, kind `agent`, agent type `Explore`,
  spawning call `toolu_9`.
- accept `thread.workflow`: a transcript under `subagents/workflows/wf_1/` and a
  journal whose `started` entry gives agent `a2` the label `review:bugs` and the phase
  `Review`: thread `(s, a2)`, kind `workflow`, workflow `wf_1`, label `review:bugs`.

## Request

- tier: kernel
- means: one request that a thread sends to the model, with the response it gets: the
  model, effort and speed it asked for, standard when its records do not say; its time,
  that of its response's first record; its usage, the tokens that the API counted:
  input uncached, cache write 5 minutes, cache write 1 hour and cache read, and output,
  of which thinking; where it was sent from: its working directory, git branch, Claude
  Code's version and entrypoint; and the skill and plugin that Claude Code attributes
  it to.
- identity: its response's message id, `msg_...`. A response is written as several
  records, one per element of its content, each repeating the id; it is counted once.
  A response that several transcripts hold, as when a session is forked or resumed from
  another, is a request of the session, named by its own records, that began first.
- part, input total: uncached input, cache writes and cache reads summed: the size of
  its input in tokens, known from its response's first record.
- part, output: the output and thinking tokens of the response's last record that gives
  a stop reason; unknown when none does, as in responses that a transcript never
  finished, whatever placeholder their records hold.
- part, working directory: the directory that its response's records name as `cwd`; it
  can change within a session.
- not: a turn; a message; a call; an `api-request` record; an API error's record, which
  Claude Code writes as a response of the model `<synthetic>` and is no request.
- avoid: message, prompt, query, completion; call, for a request.
- home: the views `counted_responses` and `requests`.
- operations:
  - `breakdown`: sums requests, tokens and spend by a dimension, and by day or week, of
    the requests that filters on dimensions and on their sessions keep
- accept `request.counted-once`: records of one response, message id `msg_1`, with
  output 8, 8 and 456, the last giving a stop reason: one request, output 456.
- reject `request.counted-per-record`: output 472 for `msg_1`.
- accept `request.input-total`: usage input 2, cache write 1 hour 16,845, cache read
  35,767: input total 52,614.
- accept `request.output-unknown`: records of `msg_2`, none giving a stop reason, each
  with output 8: output and thinking unknown, input total known.
- reject `request.output-placeholder`: output 8 for `msg_2`.
- accept `request.api-error`: a record of model `<synthetic>` that `isApiErrorMessage`
  marks: no request.
- accept `request.copied`: `msg_1` in the transcripts of `s`, which began at 10:00, and
  of `f`, forked from it at 11:00, whose records name `f`: one request, of `s`.
- reject `request.copied-twice`: `msg_1` counted in `s` and in `f`.
- accept `request.working-directory`: responses of `s` naming `/r/app` then
  `/r/app/docs`: each request under its own working directory, both under project
  `/r/app`.

## Call

- tier: kernel
- means: one use of a tool by the model, from its tool use to its result: the tool, its
  server, its target, the characters of its input and of its result, its status and how
  long it took.
- identity: the tool use's id, `toolu_...`. A call that several transcripts hold is the
  call of the session that began first, as for a request.
- part, server: `builtin` for a tool of Claude Code's own; `lsp:<language>` for its LSP
  tool, the language of the file it names; `mcp:<server>` for an MCP server's, the
  server being the part of the tool's name between `mcp__` and the next `__`.
- part, target: what the call names: for a tool that names a file, its path; for a
  shell command, the name of its first program, after any leading `NAME=value`
  assignments and `cd <dir> &&` or `cd <dir>;`, without its directory; for a fetch, the
  URL's host; for a skill, the skill; for an agent, the agent type; else nothing.
- part, status: read from its result in this order: `interrupted`, when Claude Code
  records the denial kind `interrupted`; `denied`, when it records any other denial
  kind, by a rule, a hook, auto mode or the person; `error`, when the result says
  `is_error`; else `ok`. A call whose result the store lacks is `missing`.
- part, duration: from the record of its tool use to the record of its result; for a
  call that starts work in the background, such as an agent's, its launch.
- not: a request, which may hold several calls; a hook's run.
- avoid: invocation, function call; tool use, for the whole call.
- home: the view `calls`.
- operations: none yet.
- accept `call.mcp`: tool `mcp__plugin_codegraph_codegraph__codegraph_explore`: server
  `mcp:plugin_codegraph_codegraph`.
- accept `call.lsp`: tool `LSP` naming `src/main.rs`: server `lsp:Rust`.
- accept `call.error`: a result with `is_error` true and no denial kind: status
  `error`.
- accept `call.denied`: a result with `is_error` true and the denial kind
  `permission-rule`: status `denied`.
- accept `call.interrupted`: a result with the denial kind `interrupted`: status
  `interrupted`.
- accept `call.missing`: a tool use with no result in the store: status `missing`.
- accept `call.target-command`: command `cd /r && FOO=1 uv run pytest -q`: target `uv`.
- reject `call.target-assignment`: command `TOKEN=abc123 curl https://x`: a target that
  holds `abc123`.

## Price

- tier: kernel
- means: what a million tokens of each kind cost, in US dollars at list price, on one
  model at standard speed: input uncached, cache write 5 minutes, cache write 1 hour,
  cache read and output. The prices are a file in the repository, with their source and
  the date they were read.
- identity: the model.
- not: what the person pays: a subscription's allowance is not priced per token, and
  spend compares requests at list price.
- avoid: cost, alone; bill; usage, for spend.
- home: the type `Price`.
- operations:
  - `price_list`: reads the prices of `prices.toml`, with their source and date
- accept `spend.read`: one million cache-read tokens on `claude-opus-5-5` at standard
  speed: spend $0.20.
- accept `spend.fast`: the same tokens at fast speed: spend $0.40.
- accept `spend.unknown-model`: a request on a model without a price: spend unknown,
  and the report names the model.
- reject `spend.unknown-as-zero`: that request's spend counted as $0.
- accept `spend.unknown-in-total`: a total over a request of $2 and a request on a
  model without a price: at least $2, with one request unpriced.

## Derived terms

| Term | Definition | Home |
|---|---|---|
| store | the union of the facts of the runs of a data directory, each fact counted once: of the rows that one transcript gave one identity, the latest run's | the views `stored_responses`, `stored_call_uses`, `stored_call_results`, `stored_threads` and `stored_titles` |
| spend | a request's usage times its model's prices, twice that at fast speed; unknown without a price; at least the input's part when its output is unknown; a sum over requests with some unknown is at least the known part, and says how many requests it lacks | the view `spend` |
| language | of a request, the language of the last file that a call of its thread named before it, by the file's extension, from a table that names Markdown and Org as languages too; a file whose extension the table lacks leaves the language as it was; `none` before any | the view `languages` |
| start-up | an agent thread's first request's cache writes: the price of starting an agent of its type | the view `start_ups` |
| pause | the time between a request's time and that of the previous request of its thread | the view `pauses` |
| rewrite | in a request after a pause longer than its writes' lifetime, 5 minutes or 1 hour, the tokens it writes beyond its input's growth since the previous request | the view `rewrites` |
| replay | a thread's cache spend computed again as if all its writes had one lifetime: a request whose pause is shorter than the lifetime reads the smaller of its own input total and the previous request's, and writes the rest; the thread's first request, and any after a longer pause, writes its whole input total | the view `replays` |
| saving | spend that a named change would have avoided, with the rule it applies: one lifetime for all writes, the actual cache spend less the cheaper replay; another model for an agent type, its spend less the same usage at that model's prices, quality not assessed | the view `savings` |
| session length | a session's requests, the time from its first to its last request, and its largest input total | the view `session_lengths` |
| span | the times of the first and last requests that the store holds, and the runs that read them | the view `span` |
| day, hour, weekday | of a request's time, in the time zone the command is given, the machine's by default | the view `calendar` |

- accept `language.last-file`: a thread whose first response reads `src/a.py` and
  whose second runs a command: the first request's language `none`, the second's and
  every later one's `Python`, until a call names a file of another language.
- accept `language.unlisted`: after `src/a.py`, a call names `uv.lock`: the language
  stays `Python`.
- accept `rewrite.after-pause`: a request whose input grew by 1,000 tokens and which
  writes 51,000 for 5 minutes, 6 minutes after the previous request: rewrite 50,000.
- accept `replay.lifetime`: a thread of three requests of input totals 100,000,
  101,000 and 102,000 tokens, 2 then 30 minutes apart: under 5 minutes, writes 100,000,
  then 1,000, then 102,000; under 1 hour, writes 100,000, 1,000 and 1,000, the reads
  being 100,000 then 101,000.
- accept `saving.lifetime`: for that thread under the scenarios' prices, the saving is
  the actual cache spend less the cheaper of the two replays, and never below zero.
- accept `session-length.filter`: sessions of $1 and $60 at list price: the filter "more
  than $50" keeps the second, and every breakdown under it counts only its requests.

## Format

| Word | Meaning |
|---|---|
| Claude directory | where Claude Code keeps its files, `~/.claude` unless `CLAUDE_CONFIG_DIR` says otherwise |
| transcript | a JSONL file under `projects/` of the Claude directory, holding one thread's records |
| record | one line of a transcript, of a `type` such as `assistant`, `user`, `custom-title` or `api-request` |
| `api-request` record | written when a request is sent; every line before it is complete |
| meta file | a subagent's `agent-<id>.meta.json`, beside its transcript |
| journal | a workflow run's `journal.jsonl`, whose `started` entries name its agents, their labels and phases |
| data directory | where the runs are written, `~/.local/share/claude-analytics` unless the command or `CLAUDE_ANALYTICS_DATA_DIR` says otherwise |
| manifest | a run's `manifest.json`: its options, its watermarks, the status of each transcript and the rows it added |
