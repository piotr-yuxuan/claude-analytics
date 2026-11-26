"""The report: one HTML page of where the tokens went and what would spend fewer.

It reads the store's views alone, escapes every text it shows, and holds no script: a mark's
value shows on hover and in the table under its chart.
"""

from html import escape
from typing import TYPE_CHECKING

from claude_analytics.store import DIMENSIONS, breakdown

if TYPE_CHECKING:
    import duckdb

STYLE = """
:root{color-scheme:light;--surface:#fcfcfb;--page:#f9f9f7;--ink:#0b0b0b;--ink-2:#52514e;
--muted:#898781;--grid:#e1e0d9;--axis:#c3c2b7;--series:#2a78d6;--ring:rgba(11,11,11,.1)}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--surface:#1a1a19;--page:#0d0d0d;
--ink:#f0efec;--ink-2:#c3c2b7;--grid:#2c2c2a;--axis:#383835;--series:#3987e5;
--ring:rgba(255,255,255,.1)}}
body{margin:0;background:var(--page);color:var(--ink);
font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:960px;margin:0 auto;padding:16px}h1{font-size:22px}h2{font-size:17px;margin:0}
h3{font-size:14px;margin:18px 0 4px}section{background:var(--surface);padding:16px;
margin:16px 0;border-radius:8px;box-shadow:0 0 0 1px var(--ring)}
.tiles{display:flex;flex-wrap:wrap;gap:12px 28px;margin:12px 0}.tile p{margin:0}
.label,.note,summary,.lead{color:var(--ink-2);font-size:12px}.value{font-size:24px;font-weight:600}
.hero{font-size:48px}.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%}
th,td{padding:3px 8px;border-bottom:1px solid var(--grid);text-align:left;vertical-align:top}
.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
svg{display:block;max-width:100%}.bar{fill:var(--series)}.bar:hover{opacity:.8}
.grid{stroke:var(--grid)}.axis{stroke:var(--axis)}text{fill:var(--muted);font-size:11px}
.spark polyline{fill:none;stroke:var(--series);stroke-width:1.5}.spark circle{fill:var(--series)}
"""
LABELS = dict(
    zip(
        DIMENSIONS,
        (
            *("Project", "Working directory", "Thread kind", "Agent type", "Workflow phase"),
            *("Model", "Effort", "Speed", "Skill", "Plugin", "Language", "Hour", "Weekday"),
            *("Claude Code version", "Entrypoint", "Git branch"),
        ),
        strict=True,
    )
)
# A chart of so many columns or fewer names each one; a longer one, its first and last.
NAMED = 8
NUMBERS = {"$": "${:,.2f}", "#": "{:,.0f}", "s": "{:,.1f}", "m": "{:,.0f}"}
UNITS = ((1e9, "B"), (1e6, "M"), (1e3, "K"))
STATUSES = ("ok", "error", "denied", "interrupted", "missing")
CALL_SUMS = ", ".join(
    ["count(*) as calls"]
    + [f"count(*) filter (status = '{status}')" for status in STATUSES]
    + ["sum(input_chars)", "sum(result_chars)", "median(duration_seconds)"]
)
CALL_HEADERS = ("Calls", "OK", "Error", "Denied", "Interrupted", "Missing")
CALL_HEADERS += ("Characters in", "Characters out", "Median seconds")
# How sessions spread: by a measure, into bins below each bound, the last bin above them all.
SPREADS = {
    "spend": (
        "spend",
        ((0.1, "under $0.10"), (1, "$0.10 to $1"), (10, "$1 to $10"), (100, "$10 to $100")),
        "$100 or more",
    ),
    "duration": (
        "duration_minutes",
        ((1, "under a minute"), (10, "1 to 10 minutes"), (60, "10 to 60 minutes")),
        "an hour or more",
    ),
}
TOTALS = (
    "select count(*), sum(spend), count(*) filter (not priced), "
    "count(*) filter (not output_known), sum(input_tokens), sum(cache_write_5m), "
    "sum(cache_write_1h), sum(cache_read), sum(output_tokens), sum(thinking_tokens) "
    "from requests"
)
# Requests whose output is unknown: their input's spend, and what their estimated spend adds.
LEFT_OUT = (
    "select count(*), sum(r.spend), sum(e.estimated_spend - r.spend) from requests as r "
    "join estimated_spends as e using (message_id) where not r.output_known"
)
# Spend by day, the days without a request at none.
DAYS = (
    "with days as (select unnest(generate_series(min(day), max(day), interval 1 day))::date "
    "as day from requests) select day, coalesce(sum(spend), 0) from days "
    "left join requests using (day) group by 1 order by 1"
)
KINDS = ("Input, uncached", "Cache write, 5 minutes", "Cache write, 1 hour", "Cache read")
KINDS += ("Output, as known", "Thinking, as known")
LIMITS = ("five_hour", "seven_day")
FLOORS = (50, 70, 80, 90, 95, 97, 98, 99)
HIT_HEADERS = ("Limit", "First refusal", "Reset", "Hours blocked", "Refusals", "Sessions")
HIT_HEADERS += ("Threads", "Extra usage, as refusals state it")
BAND_HEADERS = ("Requests", "Spend at list price", "Unpriced or output unknown")
BAND_HEADERS += ("Active hours", "Sessions")
GRAINS = ("month", "billing period", "week", "five_hour cycle", "seven_day cycle", "day")
ASSUMED = (
    "A limit refuses requests once a cycle's use reaches what it allows; the transcripts record "
    "its refusals and the resets they name, not its allowance. Allowances and shares are "
    "estimated in list-price dollars, assuming that this machine's requests count against one "
    "account's limits and nothing else does (claude.ai, other machines and sessions on an API key "
    "go unseen), that a limit weighs models and tokens as list prices do, that an allowance did "
    "not change, and that an unknown output was its model's mean. Between hits, a five-hour cycle "
    "begins at this machine's first request after the cycle before."
)


def show(value: object, kind: str) -> str:
    """Write a value: `$` dollars, `#` a count, `k` tokens, `s` seconds, `m` minutes, else text."""
    if value is None:
        return "unknown" if kind == "$" else "none"
    if kind == "k" and isinstance(value, int | float):
        size, unit = next(((size, unit) for size, unit in UNITS if value >= size), (1, ""))
        return f"{value / size:,.1f}{unit}" if unit else f"{value:,.0f}"
    return NUMBERS.get(kind, "{}").format(value)


def table(
    headers: tuple[str, ...], rows: list[tuple], kinds: str, graphics: list[str] | None = None
) -> str:
    """Lay rows out as a table, each cell written by its column's kind, a graphic ending a row."""
    head = "".join(f"<th>{escape(name)}</th>" for name in headers)
    body = "".join(
        "<tr>"
        + "".join(
            f'<td class="{"n" if kind in "$#ksm" else "t"}">{escape(show(cell, kind))}</td>'
            for cell, kind in zip(row, kinds, strict=True)
        )
        + f"<td>{graphic}</td></tr>"
        for row, graphic in zip(rows, graphics or [""] * len(rows), strict=True)
    )
    return (
        f'<div class="scroll"><table><thead><tr>{head}</tr></thead>'
        f"<tbody>{body}</tbody></table></div>"
    )


def tile(label: str, value: str, ident: str, note: str = "") -> str:
    """Show one figure under its label, the figure and its note with ids by which they are read."""
    size = "value hero" if ident == "total-spend" else "value"
    return (
        f'<div class="tile"><p class="label">{escape(label)}</p>'
        f'<p class="{size}" id="{escape(ident)}">{escape(value)}</p>'
        f'<p class="note" id="{escape(ident)}-note">{escape(note)}</p></div>'
    )


def band_table(connection: duckdb.DuckDBPyConnection, scale: str) -> str:
    """Lay out the bands of an estimated share or of fill, every floor, each figure with an id."""
    sql = "select floor, requests, spend, lacking, active_hours, sessions from bands "
    rows = connection.execute(sql + "where scale = ?", [scale]).fetchall()
    found = {floor: rest for floor, *rest in rows}
    label = "Fill, at least" if scale == "fill" else f"Share of {scale}, estimated, at least"
    head = "".join(f"<th>{escape(name)}</th>" for name in (label, *BAND_HEADERS))
    body = "".join(
        f"<tr><td>{floor}%</td>"
        + "".join(
            f'<td class="n" id="band-{scale}-{floor}-{measure}">{escape(text)}</td>'
            for measure, text in (
                ("requests", show(requests, "#")),
                ("spend", ("at least " if lacking else "") + show(spend, "$")),
                ("lacking", show(lacking, "#")),
                ("active-hours", show(hours, "s")),
                ("sessions", show(sessions, "#")),
            )
        )
        + "</tr>"
        for floor in FLOORS
        for requests, spend, lacking, hours, sessions in [found.get(floor, [0, 0, 0, 0, 0])]
    )
    return (
        f'<div class="scroll"><table><thead><tr>{head}</tr></thead>'
        f"<tbody>{body}</tbody></table></div>"
    )


def section(title: str, *parts: str) -> str:
    """Put parts of the page under a heading."""
    return f"<section><h2>{escape(title)}</h2>{''.join(parts)}</section>"


def columns(points: list[tuple], kind: str, label: str) -> str:
    """Draw values as the columns of one series on a baseline, each on hover, a table under them."""
    width, base, left = 720, 130, 56
    peak = max((value or 0 for _, value in points), default=0) or 1
    slot = (width - left) / max(len(points), 1)
    bar = min(24.0, slot * 0.7)
    marks = "".join(
        f'<path class="bar" d="M{x:.1f},{base}v{r - tall:.1f}q0,{-r:.1f} {r:.1f},{-r:.1f}'
        f'h{bar - 2 * r:.1f}q{r:.1f},0 {r:.1f},{r:.1f}v{tall - r:.1f}z">'
        f"<title>{escape(show(name, 't'))}: {escape(show(value, kind))}</title></path>"
        for x, tall, r, name, value in (
            (left + i * slot + (slot - bar) / 2, h, min(4, h, bar / 2), name, value)
            for i, (name, value) in enumerate(points)
            for h in [(value or 0) / peak * (base - 12)]
        )
    )
    grid = "".join(
        f'<line class="grid" x1="{left}" x2="{width}" y1="{y:.1f}" y2="{y:.1f}"/>'
        f'<text x="{left - 6}" y="{y + 4:.1f}" text-anchor="end">{escape(show(tick, kind))}</text>'
        for tick, y in ((peak, 12.0), (peak / 2, 12 + (base - 12) / 2))
    )
    # Past NAMED columns, the first and last names alone, held within the chart by their ends.
    shown = (
        [(left + (i + 0.5) * slot, "middle", name) for i, (name, _) in enumerate(points)]
        if len(points) <= NAMED
        else [(left, "start", points[0][0]), (width, "end", points[-1][0])]
    )
    names = "".join(
        f'<text x="{x:.1f}" y="{base + 16}" text-anchor="{anchor}">{escape(show(name, "t"))}</text>'
        for x, anchor, name in shown
    )
    axis = f'<line class="axis" x1="{left}" x2="{width}" y1="{base}" y2="{base}"/>'
    return (
        f'<svg viewBox="0 0 {width} {base + 22}" role="img" aria-label="{escape(label)}">'
        f"{grid}{axis}{marks}{names}</svg><details><summary>Table</summary>"
        f"{table(('', label), points, 't' + kind)}</details>"
    )


def sparkline(values: list[float]) -> str:
    """Draw a row's weekly values as a small line, its last week marked."""
    peak, step = max(values, default=0) or 1, 76 / max(len(values) - 1, 1)
    points = [(4 + i * step, 18 - 14 * value / peak) for i, value in enumerate(values)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in points or [(4, 18)])
    x, y = (points or [(4, 18)])[-1]
    return (
        '<svg class="spark" viewBox="0 0 84 22" width="84" height="22" aria-hidden="true">'
        f'<polyline points="{line}"/><circle cx="{x:.1f}" cy="{y:.1f}" r="2.5"/></svg>'
    )


def dimension_table(connection: duckdb.DuckDBPyConnection, dimension: str, weeks: list) -> str:
    """Give a dimension's top rows by spend, with their requests, tokens and weekly spend."""
    tops = breakdown(connection, dimension).order("spend desc nulls last").limit(10)
    rows = tops.select(f"{dimension}, requests, input_tokens + output_tokens, spend, unpriced")
    found = rows.fetchall()
    weekly: dict[object, dict] = {}
    series = breakdown(connection, dimension, grain="week").select(f"{dimension}, week, spend")
    for value, week, spend in series.fetchall():
        weekly.setdefault(value, {})[week] = spend or 0
    lines = [sparkline([weekly.get(row[0], {}).get(week, 0) for week in weeks]) for row in found]
    headers = (LABELS[dimension], "Requests", "Tokens", "Spend", "Unpriced", "Weekly")
    return f"<h3>{escape(LABELS[dimension])}</h3>" + table(headers, found, "t#k$#", lines)


def render(connection: duckdb.DuckDBPyConnection) -> str:
    """Write a store's report: headline, savings and figures, days, sessions, dimensions, calls."""
    ask = connection.sql
    [(requests, spend, unpriced, unknown, *tokens)] = ask(TOTALS).fetchall()
    [(first, last, first_run, last_run)] = ask(
        "select strftime(first_request, '%Y-%m-%d'), strftime(last_request, '%Y-%m-%d'), "
        "first_run, last_run from span"
    ).fetchall()
    models = ask("select model from requests where not priced group by 1 order by count(*) desc")
    [(rewrites, rewritten, rewrite_spend)] = ask(
        "select count(*) filter (rewrite > 0), sum(rewrite), sum(rewrite_spend) from rewrites"
    ).fetchall()
    [(left_out, input_spend, estimate)] = ask(LEFT_OUT).fetchall()
    [(unread,)] = ask("select count(*) from transcripts where status = 'failed'").fetchall()
    hits = ask(
        "select kind, strftime(first_refusal, '%Y-%m-%d %H:%M'), "
        "strftime(reset, '%Y-%m-%d %H:%M'), hours, "
        "refusals, sessions, threads, extra_usage from hits order by first_refusal"
    ).fetchall()
    ended = ask("select kind, count(*) filter (hit), count(*) from cycles group by 1 order by 1")
    [(refused, stated_on, stated_off, reasons)] = ask(
        "select count(*), count(*) filter (using_overage), count(*) filter (not using_overage), "
        "string_agg(distinct overage_disabled_reason, ', ') from refusals"
    ).fetchall()
    allowances = {
        kind: rest
        for kind, *rest in ask(
            "select kind, allowance, hits, lowest, highest from allowances"
        ).fetchall()
    }
    periods: dict[str, list] = {}
    for grain, *period in ask(
        "select grain, strftime(start, '%Y-%m-%d %H:%M'), strftime(finish, '%Y-%m-%d %H:%M'), "
        "hours "
        "from blocked_periods order by start"
    ).fetchall():
        periods.setdefault(grain, []).append(period)
    [(billing_day, unfilled, unwindowed)] = ask(
        "select getvariable('billing_day'), count(*), string_agg(distinct model, ', ') "
        "from requests where fill is null"
    ).fetchall()
    lifetimes = ask(
        "select scope, actual, change, alternative, saving from savings "
        "where rule = 'lifetime' order by scope = 'all' desc, actual desc"
    ).fetchall()
    weeks = [week for (week,) in ask("select distinct week from requests order by 1").fetchall()]
    spreads = []
    for name, (measure, bins, top) in SPREADS.items():
        cases = "".join(f"when {measure} < {bound} then '{label}' " for bound, label in bins)
        case = f"case when {measure} is null then 'unknown' {cases}else '{top}' end"
        counts = dict(connection.view("sessions").aggregate(f"{case}, count(*)", case).fetchall())
        labels = [label for _, label in bins] + [top] + (["unknown"] if "unknown" in counts else [])
        points = [(label, counts.get(label, 0)) for label in labels]
        spreads.append(f"<h3>Sessions by {name}</h3>" + columns(points, "#", "Sessions"))
    calls = [
        f"<h3>Calls by {keys}</h3>"
        + table(
            (*(key.capitalize() for key in keys.split(", ")), *CALL_HEADERS),
            connection.view("calls")
            .aggregate(f"{keys}, {CALL_SUMS}", keys)
            .order("calls desc")
            .limit(30)
            .fetchall(),
            "t" * (keys.count(",") + 1) + "######kks",
        )
        for keys in ("server", "server, tool")
    ]
    headline = [
        tile(
            "Spend at list price" + (", at least" if unpriced or unknown or unread else ""),
            show(spend, "$"),
            "total-spend",
            f"{unpriced:,} requests unpriced, {unknown:,} outputs unknown, "
            f"{unread:,} transcripts unread",
        ),
        tile(
            "Requests", show(requests, "#"), "requests", f"read by runs {first_run} to {last_run}"
        ),
        tile("Span", f"{show(first, 't')} to {show(last, 't')}", "span", "first to last request"),
        tile("Unknown outputs", show(unknown, "#"), "unknown-outputs", "no stop reason given"),
        tile(
            "Unpriced models",
            ", ".join(show(m, "t") for (m,) in models.fetchall()) or "none",
            "unpriced-models",
        ),
        tile(
            "Transcripts unread",
            show(unread, "#"),
            "unread-transcripts",
            "failed in the latest run: what they hold past their last read is missing",
        ),
    ]
    savings = [
        tile(
            f"One cache lifetime, {scope} threads".replace("all threads", "all"),
            show(saving, "$"),
            f"saving-lifetime-{scope}",
            f"{change} for every write: {show(alternative, '$')} instead of {show(actual, '$')}",
        )
        for scope, actual, change, alternative, saving in lifetimes
    ]
    figures = [
        tile(
            "Rewrites after pauses",
            show(rewrite_spend, "$"),
            "rewrites",
            f"{rewrites:,} requests wrote again {show(rewritten, 'k')} tokens their cache had lost",
        ),
        tile(
            "Spend that unknown outputs leave out, about",
            show(estimate, "$"),
            "unknown-left-out",
            f"{left_out:,} requests at their models' mean output; their input's "
            f"{show(input_spend, '$')} is counted",
        ),
    ]
    stated = "every refusal" if stated_off == refused else f"{stated_off:,} of {refused:,} refusals"
    extra = (
        (
            "on",
            (
                f"{stated_on:,} of {refused:,} refusals stated it on; the transcripts do not "
                "show which requests ran on it"
            ),
        )
        if stated_on
        else ("off", f"{stated} stated it off" + (f", for {reasons}" if reasons else ""))
        if refused
        else ("none", "no refusal")
    )
    limits = [
        tile(
            "Hits",
            show(len(hits), "#"),
            "hits",
            "cycles that ended in a hit: "
            + ", ".join(f"{kind} {hit:,} of {total:,}" for kind, hit, total in ended.fetchall())
            if hits
            else "no refusal named a reset",
        ),
        tile(
            "Time blocked, hours",
            show(sum(hours for *_, hours in periods.get("day", [])), "s"),
            "time-blocked",
            "from each hit's first refusal to its reset, overlaps counted once",
        ),
        tile("Extra usage, as refusals state it", *extra[:1], "extra-usage", extra[1]),
        *(
            tile(
                f"Allowance of {kind}, estimated",
                show(allowance, "$"),
                f"allowance-{kind}",
                f"resting on {count:,} {'hit' if count == 1 else 'hits'}, the lowest at "
                f"{lowest:.0%} of it and the highest at {highest:.0%}",
            )
            if kind in allowances
            else tile(
                f"Allowance of {kind}, estimated",
                "none",
                f"allowance-{kind}",
                f"no hit of {kind}: no cycle, allowance or estimated share",
            )
            for kind in LIMITS
            for allowance, count, lowest, highest in [allowances.get(kind, [None] * 4)]
        ),
    ]
    parts = [
        "<h1>Where Claude Code's tokens went</h1>",
        section(
            "Headline",
            f'<div class="tiles">{"".join(headline)}</div>',
            table(("Tokens", "Count"), list(zip(KINDS, tokens, strict=True)), "tk"),
        ),
        section(
            "Savings",
            '<p class="lead">Spend that a named change would have avoided, by its rule.</p>',
            f'<div class="tiles">{"".join(savings)}</div>',
            "<h3>Another model for each agent type, at claude-sonnet-5-5's prices: "
            "quality not assessed</h3>",
            table(
                ("Agent type", "Spend", "At claude-sonnet-5-5's prices", "Saving"),
                ask(
                    "select scope, actual, alternative, saving from savings "
                    "where rule = 'model' order by saving desc nulls last limit 10"
                ).fetchall(),
                "t$$$",
            ),
        ),
        section(
            "Figures, no saving claimed",
            f'<div class="tiles">{"".join(figures)}</div>',
            "<h3>Start-up by agent type</h3>",
            table(
                ("Agent type", "Agents", "Median start-up tokens", "Start-up spend"),
                ask(
                    "select agent_type, count(*), median(writes), sum(writes_spend) "
                    "from start_ups group by 1 order by 4 desc nulls last limit 10"
                ).fetchall(),
                "t#k$",
            ),
            "<h3>Spend and thinking by effort</h3>",
            table(
                ("Effort", "Requests", "Spend", "Thinking tokens, as known"),
                ask(
                    "select effort, count(*), sum(spend), sum(thinking_tokens) from requests "
                    "group by 1 order by 3 desc nulls last"
                ).fetchall(),
                "t#$k",
            ),
        ),
        section(
            "Usage limits",
            f'<p class="lead">{escape(ASSUMED)}</p>',
            f'<div class="tiles">{"".join(limits)}</div>',
            "<h3>Hits</h3>",
            table(HIT_HEADERS, hits, "ttts###t"),
            *(
                f"<h3>Time blocked by {grain}</h3>"
                + (
                    '<p class="lead">Give the day of the month that a billing period begins on, '
                    "with --billing-day DAY or $CLAUDE_ANALYTICS_BILLING_DAY.</p>"
                    if grain == "billing period" and billing_day is None
                    else table(("Begins", "Ends", "Hours"), periods.get(grain, []), "tts")
                )
                for grain in GRAINS
            ),
            "<h3>Sessions that a limit refused</h3>",
            table(
                ("Began", "Project", "Title", "Hits", "Refusals", "Hours blocked"),
                ask(
                    "select strftime(s.beginning, '%Y-%m-%d %H:%M'), s.project, s.title, "
                    "b.hits, "
                    "b.refusals, b.hours from blocked_sessions as b "
                    "left join sessions as s using (session) order by b.hours desc limit 30"
                ).fetchall(),
                "ttt##s",
            ),
            *(
                f"<h3>Work by estimated share of {kind}</h3>" + band_table(connection, kind)
                for kind in LIMITS
                if kind in allowances
            ),
        ),
        section(
            "Context fill",
            "<p class=\"lead\">A request's input total over its model's context window, which "
            "holds its response too: inputs stay below the window by their responses' room, so "
            "the top floors may stay empty.</p>",
            '<div class="tiles">'
            + tile(
                "Fill unknown",
                show(unfilled, "#"),
                "fill-unknown",
                f"requests on models without a context window: {unwindowed}" if unfilled else "",
            )
            + "</div>",
            band_table(connection, "fill"),
        ),
        section(
            "Spend by day",
            columns(
                ask(DAYS).fetchall(),
                "$",
                "Spend",
            ),
        ),
        section(
            "Sessions",
            *spreads,
            "<h3>The costliest sessions</h3>",
            table(
                ("Began", "Project", "Title", "Spend", "Requests", "Minutes", "Largest input"),
                ask(
                    "select strftime(beginning, '%Y-%m-%d %H:%M'), project, title, spend, "
                    "requests, duration_minutes, largest_input_total from sessions "
                    "order by spend desc nulls last limit 15"
                ).fetchall(),
                "ttt$#mk",
            ),
        ),
        section(
            "Spend by dimension",
            '<p class="lead">The top rows by spend, which sums the priced requests, a lower '
            "bound where some are unpriced or their outputs unknown; the line is each week's "
            "spend.</p>",
            *(dimension_table(connection, dimension, weeks) for dimension in DIMENSIONS),
        ),
        section("Calls", *calls),
    ]
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>Claude Code spend</title><style>{STYLE}</style></head>"
        f"<body><main>{''.join(parts)}</main></body></html>"
    )
