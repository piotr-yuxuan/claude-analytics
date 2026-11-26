# claude-analytics

Reads the transcripts that Claude Code writes on this machine and says where the tokens
went and what change would spend fewer: run folders of facts, an HTML summary in each
run folder, and a marimo notebook over the same store.

`docs/decisions.md` says what it is for and what it leaves out; `docs/concepts.md`
defines its terms.

## Running it

It needs Python 3.14 or later and uv.

```bash
uv run claude-analytics collect
```

reads Claude Code's directory (`--claude-dir`, else `$CLAUDE_CONFIG_DIR`, else
`~/.claude`) into a new run folder under the data directory (`--data-dir`, else
`$CLAUDE_ANALYTICS_DATA_DIR`, else `$XDG_DATA_HOME/claude-analytics`, else
`~/.local/share/claude-analytics`), and prints the folder. A run reads only what the runs
before it had not, and only settled lines: those up to a transcript's last `api-request`
line, or all of them once the transcript has been left unmodified for ten minutes
(`--settle MINUTES`). Days and hours are those of the machine's time zone, else of
`--tz ZONE`. Billing periods begin at midnight on the day of the month that
`--billing-day DAY` gives, else `$CLAUDE_ANALYTICS_BILLING_DAY`, or on the month's last
day when it is shorter; without either, the report shows none.

A run's folder holds its facts, one Parquet file per table; its `manifest.json`, which
says where it began and stopped reading each transcript; and `report.html`, the summary:
spend at list price and the savings that usage shows; how close the account came to its
usage limits, from the refusals that the transcripts record: each limit's hits, the time
they blocked by month, billing period, week, cycle and day, the extra usage that refusals
state, and each limit's allowance with the work done at each share of it, both
estimated; how full each request's context window was; spend by day and by every
dimension, how sessions spread by spend and length, and the calls of each server and
tool.

```bash
uv run claude-analytics report
```

builds the latest run's report again from the whole store, as after a change of the
code, with `--tz` and `--billing-day` as `collect` takes them.

The status is 0 when all went well; 1 when a transcript could not be read, the others
being read, the manifest naming it and the report's headline counting it; 2 when the
command, its options, the data directory or its lock refused the run, as when another run
holds the lock.

Runs can be made by hand or by a timer, at any cadence, but more often than Claude Code
deletes its transcripts: after 30 days, unless `cleanupPeriodDays` says otherwise.

## The notebook

```bash
uv run --group notebook marimo edit notebooks/explore.py
```

opens the store of the data directory, `$CLAUDE_ANALYTICS_DATA_DIR` or else as above, in
marimo: pick a dimension, a measure and a period, keep the values of any dimension, the
sessions whose spend, requests, minutes or largest input fall within bounds, and the
requests whose fill or estimated share of a limit is at least a percentage, and read the
chart and the table that follow; the tables of hits, allowances, bands, time blocked and
requests of unknown fill come after them. Its billing periods begin on the day that
`$CLAUDE_ANALYTICS_BILLING_DAY` gives, which the notebook reads alone.

## Developing

`make check` runs ruff and the tests; `make size` counts the lines of code.
