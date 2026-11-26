# claude-analytics

See where Claude Code's tokens went and what they cost at list price, which change would
spend fewer, and how close the account came to its usage limits, in the HTML report that
`uvx --from git+https://github.com/piotr-yuxuan/claude-analytics claude-analytics collect`
writes from the transcripts on this machine. It needs uv and Python 3.14 or later, and
the tool sends nothing anywhere.

[![Last commit](https://img.shields.io/github/last-commit/piotr-yuxuan/claude-analytics)](https://github.com/piotr-yuxuan/claude-analytics/commits/main)
[![Issues](https://img.shields.io/github/issues/piotr-yuxuan/claude-analytics)](https://github.com/piotr-yuxuan/claude-analytics/issues)
[![Licence](https://img.shields.io/github/license/piotr-yuxuan/claude-analytics)](https://github.com/piotr-yuxuan/claude-analytics/blob/main/LICENSE)
[![Python 3.14+](https://img.shields.io/badge/python-3.14%2B-informational)](https://github.com/piotr-yuxuan/claude-analytics/blob/main/pyproject.toml)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Claude Code](https://img.shields.io/badge/Claude_Code-transcripts-D97757?logo=claude&logoColor=white)](https://github.com/anthropics/claude-code)

![The report's opening on synthetic data: the spend at list price, the requests and their span, the tokens by kind, and the savings that a named change would have made](docs/screenshots/report-headline.png)

The screenshots show four weeks of synthetic data.

## Running it

One command makes a run and its report, and each later run reads only what the runs
before it had not:

```bash
uvx --from git+https://github.com/piotr-yuxuan/claude-analytics claude-analytics collect
```

It reads the transcripts under Claude Code's directory, `~/.claude` unless an option says
otherwise, into a new run folder, prints the folder, and writes there `report.html`, the
summary to open in a browser. `uvx` fetches the code from GitHub at each run; for regular
or timed runs, `uv tool install git+https://github.com/piotr-yuxuan/claude-analytics`
installs it once, after which `claude-analytics collect` runs without the network. Claude
Code deletes its transcripts after 30 days unless `cleanupPeriodDays` says otherwise, so
run it more often than that. In a clone of this repository, `uv run claude-analytics
collect` does the same.

## What the report shows

It opens with the spend at list price and the savings that a named change would have
made: one cache lifetime for every write, another model for an agent type. Then:

- how close the account came to its usage limits: each limit's hits, the time they
  blocked by month, billing period, week, cycle and day, the extra usage that refusals
  state, each limit's estimated allowance, and the work done at each estimated share of
  it;
- how full each request's context window was, in bands from 50 to 99%;
- spend by day and by every dimension, sessions by spend and length, and the calls of
  each server and tool with their statuses.

![The report's usage limits on synthetic data: a five-hour and a weekly hit, the hours they blocked by period, the sessions they refused, and the work done at each estimated share of the five-hour allowance](docs/screenshots/report-limits.png)

## The notebook

A marimo notebook breaks any measure down by any of sixteen dimensions, such as project,
model, agent type, skill or language, over the same store, filtered. It needs a clone:

```bash
git clone https://github.com/piotr-yuxuan/claude-analytics.git
cd claude-analytics
uv run --group notebook marimo edit notebooks/explore.py
```

![The notebook on synthetic data: its filters, the spend at list price by day and model, and each model's totals](docs/screenshots/notebook.png)

## How a run works

A run never reads a line twice and keeps no text. In each transcript, it reads the
settled lines past the point where the last run stopped, and writes them as Parquet
tables into a folder of its own under the data directory, beside its `manifest.json` and
its report. The store is the union of those folders, each fact counted once. It keeps
names, paths, sizes, counts, times and labels, never the text of a prompt, a file, a
command or an output.

## Options

None is needed: without one, each falls back as below.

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

`uv run claude-analytics report --data-dir DIR` builds the latest run's report again from
the whole store, with `--tz` and `--billing-day` as `collect` takes them. The status is 0
when all went well, 1 when a transcript could not be read, and 2 when the command, its
options, the data directory or its lock refused the run.

## What it does not know

What you pay: its dollars are list prices, from `prices.toml`, and a subscription is not
priced per token. Nor does it know:

- outputs that the transcripts never gave, as in most responses before Claude Code
  2.1.309: their spend counts the input alone, and sums say "at least";
- allowances, which no transcript records: they are estimated from the refusals,
  assuming that this machine's requests are all that the account's limits count and that
  a limit weighs models as list prices do;
- which requests ran on extra usage: refusals state whether it was on, nothing more.

## Developing it

`make check` runs Ruff and the tests, and `make size` counts the lines of code. `make
screenshots` makes this README's images again from synthetic data, with Chromium and the
network. `docs/decisions.md` says what the tool is for and what it leaves out,
`docs/concepts.md` defines its terms, and `AGENTS.md` says how changes are made.

## Licence

The [EUPL-1.2](LICENSE).
