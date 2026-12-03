-- One row per workspace x event date x credit type x booked month: the credits of a usage day,
-- booked in the month they count in. Closed usage months are frozen (#19, locked on #1): usage
-- month M closes at the end of day 7 of M+1, by `ingested_at`. Each delivery of
-- a row counts as the change it makes to the delivery before it (the first counts in full):
-- in its event month while that month is open, in the month it arrives once the month has
-- closed. A re-delivery identical to the row already counted changes nothing and leaves no row;
-- a day the vendor never delivered on time is booked when it lands (#6: September 2026 was
-- re-delivered in November with the days the pipeline had dropped).
with source as (
    select * from {{ source('raw', 'usage_daily') }}
),

typed as (
    select
        replace(lower(trim(workspace_id)), '-', '_') as workspace_id,
        cast(event_date as date) as event_date,
        lower(trim(credit_type)) as credit_type,
        cast(credits as bigint) as credits,
        strptime(trim(ingested_at), '%Y-%m-%dT%H:%M:%SZ') as ingested_at,
        _source_file as source_file
    from source
),

deliveries as (
    select
        workspace_id,
        event_date,
        credit_type,
        ingested_at,
        source_file,
        credits - coalesce(lag(credits) over delivery_order, 0) as credits_change,
        case
            when ingested_at < date_trunc('month', event_date) + interval 1 month
                + interval 7 day  -- the close: end of day 7 of M+1
                then cast(date_trunc('month', event_date) as date)
            else cast(date_trunc('month', ingested_at) as date)
        end as booked_month
    from typed
    window delivery_order as (
        partition by workspace_id, event_date, credit_type
        order by ingested_at, source_file
    )
)

select
    workspace_id,
    event_date,
    credit_type,
    booked_month,
    cast(sum(credits_change) as bigint) as credits,
    max(ingested_at) as ingested_at,
    arg_max(source_file, (ingested_at, source_file)) as source_file
from deliveries
group by workspace_id, event_date, credit_type, booked_month
having booked_month = cast(date_trunc('month', event_date) as date) or sum(credits_change) <> 0
