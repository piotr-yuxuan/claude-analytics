# Differences

Where the code differs from a definition of `docs/concepts.md`, each classed as a defect
of the code, a defect of the definition, an aspiration or an intended gap.

## Session: beginning

- Class: intended gap.
- Definition: the time of the session's first record.
- Code: the time of the first response that names the session, in `session_starts`. The
  store keeps no fact of the records before it, such as the person's first prompt,
  written seconds earlier.

## Request and Call: the session that began first

- Class: defect of the definition.
- Definition: a response or a call that several transcripts hold belongs to the session,
  named by its own records, that began first.
- Code: forks and resumes copy their parent's records with their times, so a fork that
  copies the parent's first records begins at the same instant as the parent, and the
  definition does not say which session then holds the copies. `counted_responses` and
  `calls` take the session whose last request came first, then the lesser session id.
  On the owner's data, on 2026-11-25, this took the parent in 21 of the 22 groups of
  copied responses whose parent their first records of any type told; it takes the fork
  when the parent outlives the fork's last request. The `derived-from` records of recent
  versions name a fork's parent, and could decide.

## Request: effort

- Class: intended gap.
- Definition: the model, effort and speed that a request asked for, standard when its
  records do not say.
- Code: the speed is `standard` when the records do not say; the effort is left unknown,
  shown as `none`, since `standard` is no effort level.

## Rewrite and replay: a pause equal to a lifetime

- Class: defect of the definition.
- Definition: a rewrite follows a pause longer than its writes' lifetime; in a replay, a
  request whose pause is shorter than the lifetime reads, and one after a longer pause writes
  its whole input total.
- Code: a pause equal to the lifetime, which neither definition places, counts as within it,
  in `rewrites` and `replays` alike.
