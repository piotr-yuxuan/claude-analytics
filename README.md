# claude-analytics

Where the tokens of Claude Code went and what they cost at list price, by any of sixteen
dimensions such as project, model, agent type, skill or language; which change would
spend fewer; how close the account came to its usage limits; and how full each request's
context window ran. It reads the transcripts that Claude Code keeps on this machine,
needs Python 3.14 or later and uv, and sends nothing anywhere.

[![Last commit](https://img.shields.io/github/last-commit/piotr-yuxuan/claude-analytics)](https://github.com/piotr-yuxuan/claude-analytics/commits/main)
[![Issues](https://img.shields.io/github/issues/piotr-yuxuan/claude-analytics)](https://github.com/piotr-yuxuan/claude-analytics/issues)
[![Licence](https://img.shields.io/github/license/piotr-yuxuan/claude-analytics)](https://github.com/piotr-yuxuan/claude-analytics/blob/main/LICENSE)
[![Python 3.14+](https://img.shields.io/badge/python-3.14%2B-informational)](https://github.com/piotr-yuxuan/claude-analytics/blob/main/pyproject.toml)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Claude Code](https://img.shields.io/badge/Claude_Code-transcripts-D97757?logo=claude&logoColor=white)](https://github.com/anthropics/claude-code)

## Running it

```bash
git clone https://github.com/piotr-yuxuan/claude-analytics.git
cd claude-analytics
uv run claude-analytics collect
```

reads the transcripts under Claude Code's directory, `~/.claude` unless an option says
otherwise, into a new run folder, prints the folder, and writes there `report.html`, the
summary to open in a browser. Run it again at any time: each run reads only what the runs
before it had not.

```bash
uv run --group notebook marimo edit notebooks/explore.py
```

opens the same store in marimo, to break any measure down by any dimension, filtered.

## What the report shows

- Spend at list price, and the savings that usage shows: one cache lifetime for every
  write, another model for an agent type.
- How close the account came to its usage limits: each limit's hits, the time they
  blocked by month, billing period, week, cycle and day, the extra usage that refusals
  state, each limit's estimated allowance, and the work done at each estimated share of
  it.
- How full each request's context window was, in bands from 50 to 99%.
- Spend by day and by every dimension, sessions by spend and length, and the calls of
  each server and tool with their statuses.

## How a run works

A run reads, in each transcript, the settled lines past the point where the last run
stopped, and writes them as Parquet tables into a folder of its own under the data
directory, beside its `manifest.json` and its report. The store is the union of those
folders, each fact counted once. It keeps names, paths, sizes, counts, times and labels,
never the text of a prompt, a file, a command or an output.

Claude Code deletes its transcripts after 30 days unless `cleanupPeriodDays` says
otherwise, so runs should come more often than that, by hand or by a timer.

## Options

- `--claude-dir DIR`: Claude Code's directory, else `$CLAUDE_CONFIG_DIR`, else
  `~/.claude`.
- `--data-dir DIR`: where runs go, else `$CLAUDE_ANALYTICS_DATA_DIR`, else
  `$XDG_DATA_HOME/claude-analytics`, else `~/.local/share/claude-analytics`.
- `--settle MINUTES`: how long a transcript must stay unmodified for its last lines to be
  read, ten by default.
- `--tz ZONE`: the time zone of days, weeks and hours, else the machine's.
- `--billing-day DAY`: the day of the month that a billing period begins, else
  `$CLAUDE_ANALYTICS_BILLING_DAY`; without it, no billing period. The notebook reads the
  variable alone.

`uv run claude-analytics report --data-dir DIR` builds the latest run's report again
from the whole store, with `--tz` and `--billing-day` as `collect` takes them. The status
is 0 when all went well, 1 when a transcript could not be read, and 2 when the command,
its options, the data directory or its lock refused the run.

## What it does not know

- What you pay: spend is at list price, from `prices.toml`, and a subscription is not
  priced per token.
- Outputs that the transcripts never gave, as in most responses before Claude Code
  2.1.309: their spend counts the input alone, and sums say "at least".
- Allowances: no transcript records them. They are estimated from the refusals, assuming
  that this machine's requests are all that the account's limits count and that a limit
  weighs models as list prices do.
- Which requests ran on extra usage: refusals state whether it was on, nothing more.

## Developing it

`make check` runs Ruff and the tests, `make size` counts the lines of code.
`docs/decisions.md` says what the tool is for and what it leaves out, `docs/concepts.md`
defines its terms, and `AGENTS.md` says how changes are made.

## Licence

The [EUPL-1.2](LICENSE).
