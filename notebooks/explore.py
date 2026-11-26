"""Explore the store: a measure by a dimension, by day or week, filtered; the usage limits.

Filters keep the values of any dimension, the sessions of a range of spend and length, and the
requests of a fill or an estimated share at least. Billing periods begin on the day that
$CLAUDE_ANALYTICS_BILLING_DAY gives. The notebook reads the store through
`claude_analytics.store` and its views alone:

    uv run --group notebook marimo edit notebooks/explore.py
"""

import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium")

with app.setup:
    import altair as alt
    import marimo as mo
    import polars as pl

    from claude_analytics import report, store

    # The categorical slots in their fixed order: the seven values of most spend, then the rest.
    SLOTS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6"]
    OTHER = "#898781"
    MEASURES = {
        "Spend at list price": "spend",
        "Requests": "requests",
        "Input tokens": "input_tokens",
        "Output tokens, as known": "output_tokens",
        "Active hours": "active_hours",
    }
    LENGTHS = {
        "spend": "Session spend, $",
        "requests": "Session requests",
        "duration_minutes": "Session minutes",
        "largest_input_total": "Session's largest input",
    }


@app.cell
def _() -> tuple:
    periods = store.Periods(billing_day=store.billing_day())
    connection = store.connect(store.data_dir(), periods=periods)
    [(first, last)] = connection.sql("select min(day), max(day) from requests").fetchall()
    return connection, first, last


@app.cell
def _(first: object, last: object) -> tuple:
    controls = mo.ui.dictionary(
        {
            "dimension": mo.ui.dropdown(store.DIMENSIONS, value="model", label="Dimension"),
            "measure": mo.ui.dropdown(MEASURES, value="Spend at list price", label="Measure"),
            "grain": mo.ui.dropdown(["day", "week"], value="day", label="By"),
            "period": mo.ui.date_range(start=first, stop=last, label="Period"),
            "filter": mo.ui.dropdown(store.DIMENSIONS, label="Filter on"),
            "fill": mo.ui.number(label="Fill, at least, %"),
            "limit": mo.ui.dropdown(
                {kind: f"{kind}_share" for kind in report.LIMITS}, label="Limit"
            ),
            "share": mo.ui.number(label="Estimated share, at least, %"),
            **{
                f"{name} {end}": mo.ui.number(label=f"{label}, {end}")
                for name, label in LENGTHS.items()
                for end in ("from", "to")
            },
        }
    )
    mo.output.replace(controls.hstack(justify="start", wrap=True))
    return (controls,)


@app.cell
def _(connection: object, controls: mo.ui.dictionary) -> tuple:
    found, filtered_on = [], controls.value["filter"]
    if filtered_on:
        found = connection.view("requests").select(filtered_on).distinct().fetchall()
    values = mo.ui.multiselect({str(value): value for (value,) in found}, label="Values")
    mo.output.replace(values)
    return (values,)


@app.cell
def _(connection: object, controls: mo.ui.dictionary, values: mo.ui.multiselect) -> None:
    given = controls.value
    where = {given["filter"]: values.value} if given["filter"] and values.value else {}
    ranges = {name: (given[f"{name} from"], given[f"{name} to"]) for name in LENGTHS}
    ranges["day"] = given["period"]
    ranges["fill"] = (None if given["fill"] is None else given["fill"] / 100, None)
    if given["limit"]:
        ranges[given["limit"]] = (None if given["share"] is None else given["share"] / 100, None)
    chosen, column, grain = given["dimension"], given["measure"], given["grain"]
    # A value keeps its colour whatever the filters: the seven of most spend in the whole store.
    ranked = store.breakdown(connection, chosen).order("spend desc nulls last").limit(7)
    slotted = [str(value) for (value, *_) in ranked.fetchall()]
    totals = store.breakdown(connection, chosen, where=where, ranges=ranges)
    series = store.breakdown(connection, chosen, grain=grain, where=where, ranges=ranges)
    frame = series.pl().with_columns(
        pl.col(chosen).cast(pl.String).replace_strict(slotted, slotted, default="Other").alias("as")
    )
    colours = alt.Scale(domain=[*slotted, "Other"], range=[*SLOTS[: len(slotted)], OTHER])
    chart = (
        alt.Chart(frame)
        .mark_bar()
        .encode(
            x=alt.X(f"{grain}:T", title=None),
            y=alt.Y(f"sum({column}):Q", title=controls["measure"].selected_key),
            color=alt.Color("as:N", title=chosen, scale=colours),
            tooltip=["as:N", f"{grain}:T", alt.Tooltip(f"sum({column}):Q", format=",.2f")],
        )
    )
    table = mo.ui.table(
        totals.order(f"{column} desc nulls last").pl(),
        format_mapping={"spend": report.NUMBERS["$"], "active_hours": report.NUMBERS["s"]},
    )
    mo.output.replace(mo.vstack([mo.ui.altair_chart(chart), table]))


@app.cell
def _(connection: object) -> None:
    limits = ("hits", "allowances", "bands", "blocked_periods", "blocked_sessions")
    unknown = connection.view("requests").filter("fill is null").aggregate("model, count(*)")
    tables = [mo.ui.table(connection.view(name).pl(), label=name) for name in limits]
    unfilled = mo.ui.table(unknown.pl(), label="Requests of unknown fill, by model")
    mo.output.replace(mo.vstack([mo.md(report.ASSUMED), *tables, unfilled]))


if __name__ == "__main__":
    app.run()
