-- One row per workspace x event date x credit type: the business grain of usage metering. Rows
-- are kept whichever monthly file they were ingested into (late rows land in the next file).
-- A row delivered again replaces the earlier delivery: the latest `ingested_at` wins, as a
-- reseller's restatement replaces its period (#6: the metering vendor re-delivered September
-- 2026 in November).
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
)

select *
from typed
qualify row_number() over (
    partition by workspace_id, event_date, credit_type
    order by ingested_at desc, source_file desc
) = 1
