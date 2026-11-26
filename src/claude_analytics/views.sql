-- The views over a store, which store.py makes on a DuckDB connection holding `prices` and the
-- facts of the runs, `facts_<table>`, each row with its run's id and its transcript's path.

-- spend: usage times its model's prices per million tokens, twice that at fast speed; null for a
-- model without a price.
create macro spend_of(on_model, at_speed, uncached, writes_5m, writes_1h, reads, outputs) as (
    select (uncached * p.input_price + writes_5m * p.write_5m_price
            + writes_1h * p.write_1h_price + reads * p.read_price + outputs * p.output_price)
           / 1e6 * if(at_speed = 'fast', 2, 1)
    from prices as p where p.model = on_model
);

-- language: the languages of files by their extensions, Markdown and Org among them.
create table extensions as
select * from (values
    ('py', 'Python'), ('pyi', 'Python'), ('ipynb', 'Python'), ('rs', 'Rust'), ('go', 'Go'),
    ('java', 'Java'), ('kt', 'Kotlin'), ('scala', 'Scala'), ('clj', 'Clojure'),
    ('cljs', 'Clojure'), ('cljc', 'Clojure'), ('edn', 'Clojure'), ('el', 'Emacs Lisp'),
    ('js', 'JavaScript'), ('mjs', 'JavaScript'), ('cjs', 'JavaScript'), ('jsx', 'JavaScript'),
    ('ts', 'TypeScript'), ('tsx', 'TypeScript'), ('c', 'C'), ('h', 'C'), ('cc', 'C++'),
    ('cpp', 'C++'), ('hpp', 'C++'), ('cs', 'C#'), ('rb', 'Ruby'), ('php', 'PHP'),
    ('swift', 'Swift'), ('hs', 'Haskell'), ('ml', 'OCaml'), ('ex', 'Elixir'),
    ('exs', 'Elixir'), ('erl', 'Erlang'), ('lua', 'Lua'), ('sh', 'Shell'), ('bash', 'Shell'),
    ('zsh', 'Shell'), ('sql', 'SQL'), ('html', 'HTML'), ('css', 'CSS'), ('scss', 'CSS'),
    ('nix', 'Nix'), ('tf', 'Terraform'), ('r', 'R'), ('jl', 'Julia'), ('dart', 'Dart'),
    ('vue', 'Vue'), ('svelte', 'Svelte'), ('tex', 'TeX'), ('md', 'Markdown'), ('org', 'Org')
) as e(extension, language);

-- store: each fact once, of the rows that one transcript gave one identity, the latest run's.
create view stored_responses as
select * from facts_responses
qualify row_number() over (partition by path, message_id order by run desc) = 1;

create view stored_call_uses as
select * from facts_call_uses
qualify row_number() over (partition by path, tool_use_id order by run desc) = 1;

create view stored_call_results as
select * from facts_call_results
qualify row_number() over (partition by path, tool_use_id order by run desc) = 1;

create view stored_threads as
select * from facts_threads
qualify row_number() over (partition by path, session, agent order by run desc) = 1;

create view stored_titles as
select * from facts_titles
qualify row_number() over (partition by path, byte_offset order by run desc) = 1;

create view stored_refusals as
select * from facts_refusals
qualify row_number() over (partition by path, uuid order by run desc) = 1;

-- Session: the times of the first and last records that name it, and its project, the working
-- directory of its first record cut before a worktree's marker. Forks copy their parent's
-- records with their times: of two sessions that began at once, the one that ended first is
-- taken for the parent.
create view session_starts as
select session, min(time) as beginning, max(time) as ending,
    regexp_replace(arg_min(cwd, time), '/(\.worktrees?|\.claude/worktrees)/.*$', '') as project
from stored_responses group by session;

-- Request: each response once, in the session that began first of those whose records hold it.
create view counted_responses as
select r.*, r.input_tokens + r.cache_write_5m + r.cache_write_1h + r.cache_read as input_total,
    r.output_tokens is not null as output_known
from stored_responses as r join session_starts as s using (session)
qualify row_number() over (
    partition by r.message_id order by s.beginning, s.ending, r.session, r.path) = 1;

-- Thread: each thread once, as transcripts that copy one repeat it.
create view threads as
select * exclude (run, path) from stored_threads
qualify row_number() over (partition by session, agent order by path) = 1;

-- Call: each call once, in the session that began first of those whose records hold it, with the
-- language of the file it names, and its result's status, size and duration: `missing` without.
create view calls as
with uses as (
    select u.* from stored_call_uses as u join session_starts as s using (session)
    qualify row_number() over (
        partition by u.tool_use_id order by s.beginning, s.ending, u.session, u.path) = 1
)
select u.tool_use_id, u.session, u.agent, u.message_id, u.time, u.tool,
    if(u.server = 'lsp', 'lsp:' || coalesce(e.language, 'unknown'), u.server) as server,
    u.target, e.language, u.input_chars, coalesce(r.status, 'missing') as status,
    r.result_chars, r.spawned_agent, (epoch_ms(r.time) - epoch_ms(u.time)) / 1000 as duration_seconds
from uses as u
left join extensions as e
    on u.names_file and e.extension = lower(regexp_extract(u.target, '\.([^./]+)$', 1))
left join stored_call_results as r using (path, tool_use_id);

-- spend: each request's, its output counted as 0 while unknown; null without a price.
create view spend as
select message_id,
    spend_of(model, speed, input_tokens, cache_write_5m, cache_write_1h, cache_read,
             coalesce(output_tokens, 0)) as spend
from counted_responses;

-- estimated spend: each request's, its output counted while unknown at the mean known output of
-- its model, else as none; null without a price.
create view estimated_spends as
with typical as (
    select model, avg(output_tokens) as output from counted_responses where output_known
    group by model
)
select r.message_id, r.time,
    spend_of(r.model, r.speed, r.input_tokens, r.cache_write_5m, r.cache_write_1h, r.cache_read,
             coalesce(r.output_tokens, t.output, 0)) as estimated_spend
from counted_responses as r left join typical as t using (model);

-- Limit: each refusal once, in the session that began first of those whose records hold it, a
-- session without a request beginning at its first refusal.
create view refusals as
with own as (
    select session, min(time) as beginning, max(time) as ending from stored_refusals
    group by session
)
select r.* from stored_refusals as r
join own as o using (session)
left join session_starts as s using (session)
qualify row_number() over (
    partition by r.uuid
    order by coalesce(s.beginning, o.beginning), coalesce(s.ending, o.ending), r.session, r.path
) = 1;

-- hit: the refusals of one limit that name one reset, the hours from the first to the reset, and
-- the states of extra usage they state.
create view hits as
select kind, resets_at as reset, min(time) as first_refusal,
    epoch(resets_at - min(time)) / 3600 as hours, count(*) as refusals,
    count(distinct session) as sessions, count(distinct (session, agent)) as threads,
    string_agg(distinct concat_ws(', ',
        case using_overage when true then 'on' when false then 'off' end,
        overage_status, overage_disabled_reason), '; ') as extra_usage
from refusals where resets_at is not null group by kind, resets_at;

-- cycle: of each limit whose refusals name a reset, the spans in which it counts what requests
-- use, from the requests of every session and thread. Weekly: the seven days that end at a named
-- reset or a whole number of weeks before the next, never before the one before it; after the
-- latest, a whole number of weeks after it. Five-hourly, a chain from the first request: five
-- hours from the first request at or after the last cycle's end, cut short where a cycle that
-- ends at a named reset begins, or that cycle when the request lies in it.
create view cycles as
with recursive times as materialized (
    select distinct time from counted_responses
), named as (
    select distinct kind, resets_at as reset from refusals
    where resets_at is not null and kind in ('five_hour', 'seven_day')
), weekly as (
    select reset, lag(reset) over (order by reset) as previous from named where kind = 'seven_day'
), weeks as (
    select if(w.reset is null,
              l.latest + to_hours(168 * (floor(epoch(t.time - l.latest) / 604800) + 1)::bigint),
              w.reset - to_hours(168 * (ceil(epoch(w.reset - t.time) / 604800) - 1)::bigint))
           as finish, w.previous
    from times as t
    asof left join weekly as w on t.time < w.reset
    cross join (select max(reset) as latest from weekly) as l
    where l.latest is not null
), chain(start, finish) as (
    select null::timestamptz, '-infinity'::timestamptz
    where exists (from named where kind = 'five_hour')
    union all
    select if(n.reset - interval 5 hour <= t.time, n.reset - interval 5 hour, t.time),
        if(n.reset - interval 5 hour <= t.time, n.reset,
           least(t.time + interval 5 hour, n.reset - interval 5 hour))
    from chain,
    lateral (select min(time) as time from times where time >= chain.finish) as t,
    lateral (select min(reset) as reset from named where kind = 'five_hour' and reset > t.time) as n
    where t.time is not null
), spans as (
    select distinct 'seven_day' as kind, greatest(finish - interval 168 hour, previous) as start,
        finish
    from weeks
    union all
    select 'five_hour', start, finish from chain where start is not null
)
select s.*, exists (
    from hits as h
    where h.kind = s.kind and h.first_refusal >= s.start and h.first_refusal < s.finish
) as hit
from spans as s;

-- allowance: of each limit, the median of its hits' amounts, each the estimated spend of the
-- requests of the cycle that holds the hit's first refusal, before it; with the hits it rests on,
-- and the lowest and highest amounts over it.
create view allowances as
with amounts as (
    select h.kind, sum(e.estimated_spend) as amount
    from hits as h
    join cycles as c
        on c.kind = h.kind and h.first_refusal >= c.start and h.first_refusal < c.finish
    join estimated_spends as e on e.time >= c.start and e.time < h.first_refusal
    group by h.kind, h.reset
)
select kind, median(amount) as allowance, count(*) as hits,
    min(amount) / median(amount) as lowest, max(amount) / median(amount) as highest
from amounts group by kind;

-- estimated share: of each request, for each limit with an allowance, the estimated spend of the
-- requests of its cycle before it, over the allowance.
create view estimated_shares as
with shares as (
    select e.message_id, c.kind, coalesce(sum(e.estimated_spend) over (
            partition by c.kind, c.start order by e.time, e.message_id
            rows between unbounded preceding and 1 preceding), 0) / a.allowance as share
    from estimated_spends as e
    join cycles as c on e.time >= c.start and e.time < c.finish
    join allowances as a using (kind)
)
select message_id, max(share) filter (kind = 'five_hour') as five_hour_share,
    max(share) filter (kind = 'seven_day') as seven_day_share
from shares group by message_id;

-- time blocked: the spans from hits' first refusals to their resets, overlaps merged, of all hits,
-- of each limit's, and of each session's from its first refusal in each hit that refused it.
create view blocked_spans as
with spans as (
    select null as kind, null as session, first_refusal as start, reset as finish from hits
    union all
    select kind, null, first_refusal, reset from hits
    union all
    select null, session, min(time), resets_at from refusals where resets_at is not null
    group by session, kind, resets_at
), marked as (
    select *, coalesce(start > max(finish) over (
        partition by kind, session order by start, finish
        rows between unbounded preceding and 1 preceding), true) as fresh
    from spans
)
select kind, session, min(start) as start, max(finish) as finish
from (select *, sum(fresh::int) over (
          partition by kind, session order by start, finish rows unbounded preceding) as island
      from marked)
group by kind, session, island;

-- time blocked in each period: of a cycle, by its own limit's hits; of a day, a week from Monday,
-- a month or a billing period, in the connection's time zone, by all hits. A billing period begins
-- at midnight on the day `billing_day` of a month, or its last day when shorter; none without it.
create view blocked_periods as
with blocked as (
    select * from blocked_spans where session is null
), calendar as (
    select grain, unnest(generate_series(
        date_trunc(grain, min(start)) - step, max(finish) + step, step)) as start
    from blocked,
        (values ('day', interval 1 day), ('week', interval 7 day), ('month', interval 1 month))
        as g(grain, step)
    where blocked.kind is null
    group by grain, step
), periods as (
    select null as kind, grain, start, lead(start) over (partition by grain order by start) as finish
    from calendar
    union all
    select null, 'billing period', start, lead(start) over (order by start)
    from (select start + (least(getvariable('billing_day'), day(last_day(start))) - 1)
                 * interval 1 day as start
          from calendar where grain = 'month' and getvariable('billing_day') is not null)
    union all
    select kind, kind || ' cycle', start, finish from cycles
)
select p.grain, p.start, p.finish,
    sum(epoch(least(b.finish, p.finish) - greatest(b.start, p.start))) / 3600 as hours
from periods as p
join blocked as b
    on b.kind is not distinct from p.kind and b.start < p.finish and p.start < b.finish
group by p.grain, p.start, p.finish;

-- time blocked of each session that a hit refused: its hits, refusals in them, and hours.
create view blocked_sessions as
select session, count(distinct (kind, resets_at)) as hits, count(*) as refusals,
    (select sum(epoch(b.finish - b.start)) / 3600 from blocked_spans as b
     where b.session = r.session) as hours
from refusals as r where resets_at is not null group by session;

-- language: of the last file with a listed extension that a call of its thread named before it.
create view languages as
select r.message_id, coalesce(c.language, 'none') as language
from counted_responses as r
asof left join (select * from calls where language is not null) as c
    on r.session = c.session and r.agent = c.agent and r.time > c.time;

-- day, hour, weekday: of a request's time, in the connection's time zone.
create view calendar as
select message_id, time::date as day, date_trunc('week', time)::date as week,
    hour(time) as hour, strftime(time, '%A') as weekday, isodow(time) as weekday_number
from counted_responses;

-- pause: the seconds between a request's time and that of the previous request of its thread.
create view pauses as
select message_id, (epoch_ms(time) - epoch_ms(lag(time) over thread)) / 1000 as pause,
    lag(input_total) over thread as previous_input_total
from counted_responses
window thread as (partition by session, agent order by time, message_id);

-- fill: a request's input total over its model's context window; null without one.
create view fills as
select r.message_id, r.input_total / w.tokens as fill
from counted_responses as r left join context_windows as w using (model);

-- active time: the seconds since the account's previous request, of any session or thread, when
-- at most five minutes, else none.
create view active_times as
select message_id, if(gap <= 300, gap, 0) as active_seconds
from (select message_id,
          (epoch_ms(time) - epoch_ms(lag(time) over (order by time, message_id))) / 1000 as gap
      from counted_responses);

-- Request: each request with its spend, pause, thread, project, language, time parts, fill,
-- estimated shares and active time.
create view requests as
select r.*, s.spend, s.spend is not null as priced, p.pause, p.previous_input_total,
    t.kind as thread_kind, t.agent_type, t.workflow, t.label as workflow_label,
    t.phase as workflow_phase, b.project, l.language, c.day, c.week, c.hour, c.weekday,
    c.weekday_number, f.fill, e.five_hour_share, e.seven_day_share, a.active_seconds
from counted_responses as r
join spend as s using (message_id)
join pauses as p using (message_id)
join languages as l using (message_id)
join calendar as c using (message_id)
join fills as f using (message_id)
join active_times as a using (message_id)
left join estimated_shares as e using (message_id)
join session_starts as b using (session)
left join threads as t using (session, agent);

-- Cycles and requests, computed once for the connection before the views over requests, as
-- the views at the end of this file are.
create temp table cycles as from cycles;
create temp table requests as from requests;

-- band: for each floor of 50 to 99%, the requests whose estimated share of a limit, or whose fill,
-- is at or above it: their count, their spend and how many lack a price or an output, their
-- active hours and sessions; a floor that no request reaches holds none.
create view bands as
with scales(scale) as (
    values ('five_hour'), ('seven_day'), ('fill')
), levels as (
    select r.*, s.scale, case s.scale when 'fill' then r.fill
        when 'five_hour' then r.five_hour_share else r.seven_day_share end as level
    from requests as r, scales as s
)
select s.scale, f.floor, count(l.message_id) as requests,
    if(count(l.message_id) = 0, 0, sum(l.spend)) as spend,
    count(*) filter (not l.priced or not l.output_known) as lacking,
    coalesce(sum(l.active_seconds), 0) / 3600 as active_hours,
    count(distinct l.session) as sessions
from scales as s
cross join (values (50), (70), (80), (90), (95), (97), (98), (99)) as f(floor)
left join levels as l on l.scale = s.scale and l.level >= f.floor / 100
group by s.scale, f.floor;

-- rewrite: in a request after a pause longer than its writes' lifetime, the tokens that it
-- writes beyond its input's growth since the previous request, and their spend.
create view rewrites as
with eligible as (
    select *, if(pause > 300, cache_write_5m, 0) + if(pause > 3600, cache_write_1h, 0) as writes,
        greatest(input_total - previous_input_total, 0) as growth,
        spend_of(model, speed, 0, if(pause > 300, cache_write_5m, 0),
                 if(pause > 3600, cache_write_1h, 0), 0, 0) as writes_spend
    from requests where pause > 300
)
select message_id, session, agent, pause, writes, growth,
    greatest(writes - growth, 0) as rewrite,
    writes_spend * greatest(writes - growth, 0) / nullif(writes, 0) as rewrite_spend
from eligible;

-- replay: a thread's cache spend again as if all its writes had one lifetime: within it, a
-- request reads the smaller of its input total and the previous one's, and writes the rest; the
-- first request, and any after a longer pause, writes its whole input total.
create view replays as
with steps as (
    select session, agent, model, speed, input_total, pause,
        least(input_total, previous_input_total) as kept,
        spend_of(model, speed, 0, cache_write_5m, cache_write_1h, cache_read, 0) as actual
    from requests where priced
)
select session, agent, sum(actual) as actual,
    sum(if(pause <= 300, spend_of(model, speed, 0, input_total - kept, 0, kept, 0),
           spend_of(model, speed, 0, input_total, 0, 0, 0))) as replay_5m,
    sum(if(pause <= 3600, spend_of(model, speed, 0, 0, input_total - kept, kept, 0),
           spend_of(model, speed, 0, 0, input_total, 0, 0))) as replay_1h
from steps group by session, agent;

-- start-up: an agent thread's first request's cache writes, the price of starting an agent.
create view start_ups as
select session, agent, agent_type, cache_write_5m + cache_write_1h as writes,
    spend_of(model, speed, 0, cache_write_5m, cache_write_1h, 0, 0) as writes_spend
from requests where thread_kind <> 'main'
qualify row_number() over (partition by session, agent order by time, message_id) = 1;

-- saving: what a named change would have avoided, by its rule, never below zero: one lifetime for
-- all writes, per thread kind and in all; another model for an agent type, quality not assessed.
create view savings as
with lifetimes as (
    select if(grouping(t.kind) = 1, 'all', t.kind) as scope, sum(r.actual) as actual,
        sum(r.replay_5m) as replay_5m, sum(r.replay_1h) as replay_1h
    from replays as r left join threads as t using (session, agent)
    group by grouping sets ((t.kind), ())
), models as (
    select agent_type as scope, sum(spend) as actual,
        sum(spend_of('claude-sonnet-5-5', speed, input_tokens, cache_write_5m, cache_write_1h,
                     cache_read, coalesce(output_tokens, 0))) as alternative
    from requests where priced and thread_kind <> 'main' group by agent_type
)
select 'lifetime' as rule, scope, actual,
    if(replay_5m <= replay_1h, '5 minutes', '1 hour') as change,
    least(replay_5m, replay_1h) as alternative,
    greatest(actual - least(replay_5m, replay_1h), 0) as saving
from lifetimes
union all
select 'model', scope, actual, 'claude-sonnet-5-5', alternative, greatest(actual - alternative, 0)
from models;

-- session length: a session's requests, the minutes from its first to its last request, and its
-- largest input total.
create view session_lengths as
select session, count(*) as requests,
    (epoch_ms(max(time)) - epoch_ms(min(time))) / 60000 as duration_minutes,
    max(input_total) as largest_input_total
from requests group by session;

-- Session: each session's project, beginning and title, with its spend, length, threads, calls.
create view sessions as
select b.session, b.project, b.beginning, t.title, l.requests, l.duration_minutes,
    l.largest_input_total, s.spend, s.unpriced, h.threads, c.calls
from session_starts as b
join session_lengths as l using (session)
join (select session, sum(spend) as spend, count(*) filter (not priced) as unpriced
      from requests group by session) as s using (session)
left join (select session, arg_max(title, byte_offset) as title
           from stored_titles group by session) as t using (session)
left join (select session, count(*) as threads from threads group by session) as h
    using (session)
left join (select session, count(*) as calls from calls group by session) as c using (session);

-- span: the times of the first and last requests that the store holds, and the runs that read
-- them.
create view span as
select min(time) as first_request, max(time) as last_request, count(distinct run) as runs,
    min(run) as first_run, max(run) as last_run
from counted_responses;

-- The views that the report and the notebook ask most, computed once for the connection: a
-- temporary table of each one's name stands for it, and the views over it read the table.
create temp table calls as from calls;
create temp table sessions as from sessions;
